import json
import os
from uuid import uuid4

import pytest

from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.api import Limits

from .evidence import EvidenceError, capture, manifest
from .requests import EvaluationRequests, requests_per_minute
from .runner import Tracing, cases, run


def live_client():
    return Gemini.live(
        os.environ["GEMINI_API_KEY"],
        os.environ["GEMINI_MODEL"],
        Limits.load().timeout,
        attempts=1,
    )


def test_live():
    name = os.getenv("EVAL_RUN_ID")
    resume = os.getenv("EVAL_RESUME")
    if resume is not None and (resume != "1" or not name):
        pytest.fail("resume requires EVAL_RESUME=1 and a named run", pytrace=False)
    if name is None:
        name = uuid4().hex
    try:
        rpm = requests_per_minute()
        client = live_client()
        conditions = manifest(name, client, rpm)
        with capture(conditions, resume=resume == "1") as writer:
            print(f"EVAL_RUN_ID={name}", flush=True)
            tracing = Tracing()
            try:
                results = run(EvaluationRequests(client, rpm), writer, tracing)
            finally:
                writer.save_trace(tracing.projection())
    except EvidenceError as exc:
        pytest.fail(str(exc), pytrace=False)
    except (KeyError, ValueError, OSError):
        pytest.fail(
            "check private configuration and local evidence storage", pytrace=False
        )

    print(json.dumps(results.summary()))
    if not results.complete or results.passed != len(cases):
        pytest.fail("incomplete or imperfect evaluation", pytrace=False)
