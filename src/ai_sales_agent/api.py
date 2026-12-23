import logging
import os
import secrets
from dataclasses import dataclass
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .intake import process_message
from .models import Model, Text
from .policy import QualificationPolicy
from .ports import Caller, Extractor, Forbidden, InvalidExtraction, Store, Unavailable


@dataclass(frozen=True)
class Limits:
    timeout: int
    attempts: int
    lock: int
    operation: int

    @classmethod
    def load(cls):
        def positive(key, default):
            v = os.getenv(key, default)
            if not v.isdecimal() or int(v) < 1:
                raise ValueError(key)
            return int(v)

        return cls(
            positive("GEMINI_TIMEOUT_SECONDS", "10"),
            positive("GEMINI_MAX_ATTEMPTS", "1"),
            positive("INTAKE_LOCK_TIMEOUT_SECONDS", "2"),
            positive("INTAKE_TIMEOUT_SECONDS", "20"),
        )


class Body(Model):
    message_id: Text
    text: Text


def error(status, code):
    return JSONResponse({"code": code}, status_code=status)


def create_app(
    store: Store | None = None,
    extractor: Extractor | None = None,
    token: str | None = None,
    policy: QualificationPolicy | None = None,
):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app):
        nonlocal store, extractor, token
        limits = Limits.load()
        if store is None:
            from .adapters.gemini import Gemini
            from .adapters.postgres import Postgres

            store = Postgres(os.environ["DATABASE_URL"], limits.lock, limits.operation)
            token = os.environ["INTAKE_SERVICE_TOKEN"]
            extractor = Gemini.live(
                os.environ["GEMINI_API_KEY"],
                os.environ["GEMINI_MODEL"],
                limits.timeout,
                limits.attempts,
            )
        if not token or not token.strip():
            raise ValueError("missing token")
        yield

    if store is not None and (not token or not token.strip()):
        raise ValueError("missing token")
    logging.getLogger("uvicorn.access").disabled = True
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/conversations/{id}/messages")
    async def messages(id: str, request: Request):
        from starlette.concurrency import run_in_threadpool

        if not store or not extractor or not token:
            return error(503, "unavailable")
        if not secrets.compare_digest(
            request.headers.get("authorization", "").encode(),
            f"Bearer {token}".encode(),
        ):
            return error(401, "unauthorized")
        owner = request.headers.get("x-customer-id", "").strip()
        if not owner:
            return error(403, "forbidden")
        try:
            uid = UUID(id)
            body = Body.model_validate_json(await request.body())
        except ValueError:
            return error(422, "invalid_request")
        try:
            return await run_in_threadpool(
                process_message,
                store,
                extractor,
                policy or QualificationPolicy(),
                Caller(owner_key=owner),
                uid,
                body.message_id,
                body.text,
            )
        except Forbidden:
            return error(403, "forbidden")
        except InvalidExtraction:
            return error(502, "invalid_extraction")
        except Unavailable:
            return error(503, "unavailable")

    return app


app = create_app()
