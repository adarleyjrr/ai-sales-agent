"""Local, single-writer evidence for the frozen synthetic suite."""

import fcntl
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    ValidationError,
)

from ai_sales_agent.adapters import gemini
from ai_sales_agent.models import Extraction
from ai_sales_agent.policy import FieldName

ROOT = Path(__file__).resolve().parents[1]
SUITE_DIGEST = "5fee63641feb358603a0a7dca96ba81a20afc26e1c22c2eae2e524da627b95bb"
RUN_NAME = r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$"
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
ModelId = Annotated[str, Field(pattern=r"^(models/)?[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")]


class EvidenceError(Exception):
    """Only safe field names or canonical IDs may appear in these diagnostics."""


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Limits(Record):
    timeout_seconds: PositiveInt


class Pacing(Record):
    requests_per_minute: PositiveInt | None


class RetrySettings(Record):
    sdk_attempts: PositiveInt
    client_attempts: PositiveInt
    delays_seconds: list[PositiveInt]
    jitter_seconds: NonNegativeInt


class RunManifest(Record):
    format_version: Literal[1]
    run_id: Annotated[str, Field(pattern=RUN_NAME)]
    adapter: Literal["direct", "pydantic"]
    git_sha: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    lock_digest: Digest
    requested_model_version: ModelId
    api: str
    suite_digest: Digest
    ordered_ids: list[str]
    prompt_version: str
    prompt_digest: Digest
    context_encoder_digest: Digest
    schema_digest: Digest
    model_options: dict[str, str | list[str] | dict[str, bool]]
    scorer_version: Digest
    limits: Limits
    pacing: Pacing
    retry_settings: RetrySettings


def revision() -> str:
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, text=True
        ).strip()

    try:
        sha = git("rev-parse", "--verify", "HEAD")
        if git("status", "--porcelain", "--untracked-files=all") or sha != git(
            "rev-parse", "HEAD"
        ):
            raise EvidenceError("evaluation requires a clean revision")
        return sha
    except (OSError, subprocess.CalledProcessError):
        raise EvidenceError("cannot establish revision") from None


def manifest(run_id: str, client: gemini.Gemini, rpm: int | None) -> RunManifest:
    from .requests import DELAYS, JITTER_SECONDS
    from .runner import cases, context_for, scorer_version, suite

    if not re.fullmatch(RUN_NAME, run_id):
        raise EvidenceError("unsafe run ID")
    ids = [c["id"] for c in cases]
    if suite != SUITE_DIGEST or len(set(ids)) != 25 or len(ids) != 25:
        raise EvidenceError("unexpected evaluation suite")
    if type(client) is not gemini.Gemini or client.attempts != 1:
        raise EvidenceError("expected single-attempt Gemini adapter")
    try:
        return RunManifest(
            format_version=1,
            run_id=run_id,
            adapter=gemini.ADAPTER,
            git_sha=revision(),
            lock_digest=hashlib.sha256(
                (ROOT / "requirements/locked.txt").read_bytes()
            ).hexdigest(),
            requested_model_version=client.model,
            api=gemini.API_VERSION,
            suite_digest=suite,
            ordered_ids=ids,
            prompt_version=gemini.PROMPT_VERSION,
            prompt_digest=hashlib.sha256(gemini.SYSTEM.encode()).hexdigest(),
            context_encoder_digest=gemini.version(
                [gemini.encode_context(context_for(c)) for c in cases]
            ),
            schema_digest=client.schema_version,
            model_options=gemini.OPTIONS,
            scorer_version=scorer_version(),
            limits=Limits(timeout_seconds=client.timeout),
            pacing=Pacing(requests_per_minute=rpm),
            retry_settings=RetrySettings(
                sdk_attempts=gemini.SDK_ATTEMPTS,
                client_attempts=client.attempts,
                delays_seconds=list(DELAYS),
                jitter_seconds=JITTER_SECONDS,
            ),
        )
    except (ValidationError, OSError):
        raise EvidenceError("invalid evaluation configuration") from None


Status = Literal["passed", "discrepancy", "invalid_extraction"]
Failure = Literal["timeout", "quota", "daily_quota", "overload", "unavailable"]
Category = Literal[
    "classification",
    "missing",
    "unexpected",
    "value",
    "operation",
    "signal",
    "uncertainty",
]
Claim = FieldName | Literal["answer", "intent", "questions", "exact_count"]
Rejection = Literal["validation", "invalid_response"]
SpanId = Annotated[str, Field(pattern=r"^[a-f0-9]{16}$")]
TERMINAL = ("passed", "discrepancy", "invalid_extraction")


class Attempt(Record):
    case_id: str
    sequence: PositiveInt
    session: PositiveInt
    elapsed_ms: NonNegativeInt
    call_ms: NonNegativeInt
    reason: Status | Failure
    returned_model_version: ModelId | None
    prompt_tokens: NonNegativeInt | None
    candidate_tokens: NonNegativeInt | None


class CaseOutcome(Record):
    case_id: str
    status: Status
    extraction: Extraction | None
    mismatch: dict[Category, list[Claim]]
    unsupported: list[Claim]
    invalid_output: Rejection | None
    elapsed_ms: NonNegativeInt
    attempt_numbers: list[PositiveInt]
    resumed: bool


class TraceSpan(Record):
    """The only span data that leaves memory. It has no field for content."""

    case_id: str
    span_id: SpanId
    parent_id: SpanId | None
    stage: Literal["case", "attempt", "validation"]
    attempt: PositiveInt | None
    outcome: Status | Failure | Rejection | Literal["interrupted"]
    elapsed_ms: NonNegativeInt
    prompt_tokens: NonNegativeInt | None
    candidate_tokens: NonNegativeInt | None


class Trace(Record):
    spans: list[TraceSpan]


class Results(Record):
    attempts: list[Attempt]
    outcomes: list[CaseOutcome]

    @property
    def passed(self):
        return sum(o.status == "passed" for o in self.outcomes)

    @property
    def complete(self):
        return len({o.case_id for o in self.outcomes}) == 25

    def summary(self):
        return {
            "complete": self.complete,
            "passed": self.passed,
            "attempts": len(self.attempts),
            "failures": [
                (a.case_id, a.reason) for a in self.attempts if a.reason != "passed"
            ],
        }

    def history(self, case_id: str):
        return [a for a in self.attempts if a.case_id == case_id]

    def validate_history(self, ids: list[str], retries: int):
        if any(r.case_id not in ids for r in [*self.attempts, *self.outcomes]):
            raise EvidenceError("inconsistent case IDs")
        previous = None
        terminals = []
        for a in self.attempts:
            if previous and (
                a.session < previous.session
                or (
                    a.session == previous.session
                    and (
                        ids.index(a.case_id) < ids.index(previous.case_id)
                        or previous.reason == "daily_quota"
                    )
                )
            ):
                raise EvidenceError(f"inconsistent session for {a.case_id}")
            if a.reason in TERMINAL:
                terminals.append(a.case_id)
            previous = a
        for key in ids:
            history = self.history(key)
            outcomes = [o for o in self.outcomes if o.case_id == key]
            numbers = list(range(1, len(history) + 1))
            invalid = EvidenceError(f"inconsistent evidence for {key}")
            if [a.sequence for a in history] != numbers or any(
                a.call_ms > a.elapsed_ms for a in history
            ):
                raise invalid
            if any(a.reason in TERMINAL for a in history[:-1]):
                raise invalid
            for session in {a.session for a in history}:
                if sum(a.session == session for a in history) > 1 + retries:
                    raise invalid
            terminal = bool(history and history[-1].reason in TERMINAL)
            if len(outcomes) != int(terminal):
                raise invalid
            if not terminal:
                continue
            row = outcomes[0]
            # The domain permits a default, but the provider contract and
            # checkpoint both require an explicit classification, even if null.
            if row.extraction and any(
                "classification" not in change.model_fields_set
                for change in row.extraction.changes
            ):
                raise invalid
            if (
                row.status != history[-1].reason
                or row.attempt_numbers != numbers
                or row.elapsed_ms != sum(a.elapsed_ms for a in history)
                or row.resumed != (history[-1].session > 1)
                or (row.status == "discrepancy")
                != bool(row.mismatch or row.unsupported)
                or (row.status == "invalid_extraction") != (row.extraction is None)
                or (row.status == "invalid_extraction")
                != (row.invalid_output is not None)
            ):
                raise invalid
        if terminals != [o.case_id for o in self.outcomes]:
            raise EvidenceError("inconsistent terminal order")


def read_record[T: Record](path: Path, record: type[T]) -> T:
    try:
        if path.is_symlink():
            raise EvidenceError("invalid evidence path")
        data = json.loads(path.read_bytes(), object_pairs_hook=gemini.unique_object)
        return record.model_validate(data)
    except (ValueError, OSError, RecursionError):
        raise EvidenceError(f"inconsistent or unavailable {path.name}") from None


class Capture:
    def __init__(self, folder: Path, results: Results, resume: bool):
        self.folder = folder
        self.results = results
        self.session = (
            results.attempts[-1].session + 1
            if results.attempts
            else (2 if resume else 1)
        )

    def replace(self, name: str, record: Record):
        # The temporary file and destination share a filesystem. Recovery reads
        # only the final name, including after a process dies before the rename.
        with NamedTemporaryFile(dir=self.folder, delete=False) as tmp:
            path = Path(tmp.name)
            try:
                tmp.write(record.model_dump_json().encode())
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp.close()
                os.replace(path, self.folder / name)
            finally:
                path.unlink(missing_ok=True)

    def save(self, results: Results):
        self.replace("results.json", results)
        self.results = results

    def save_trace(self, trace: Trace):
        """Append this session's spans to those of the sessions it resumes."""
        path = self.folder / "trace.json"
        earlier = read_record(path, Trace).spans if path.exists() else []
        self.replace("trace.json", Trace(spans=[*earlier, *trace.spans]))


@contextmanager
def capture(conditions: RunManifest, *, resume: bool = False):
    from .runner import verify_scores

    root = Path(".evals")
    folder = root / conditions.run_id
    if root.is_symlink() or folder.is_symlink():
        raise EvidenceError("invalid run directory")
    try:
        if not resume:
            root.mkdir(mode=0o700, exist_ok=True)
            folder.mkdir(mode=0o700)
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise EvidenceError("run already exists or directory unavailable") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise EvidenceError("run locked or locking unavailable") from None
        path = folder / "manifest.json"
        if resume:
            original = read_record(path, RunManifest).model_dump()
            changed = [
                key
                for key, value in conditions.model_dump().items()
                if original[key] != value
            ]
            if changed:
                raise EvidenceError("different conditions: " + ", ".join(changed))
            results = read_record(folder / "results.json", Results)
            results.validate_history(
                conditions.ordered_ids, len(conditions.retry_settings.delays_seconds)
            )
            verify_scores(results)
            writer = Capture(folder, results, True)
        else:
            with path.open("x") as f:
                f.write(conditions.model_dump_json(indent=2))
            writer = Capture(folder, Results(attempts=[], outcomes=[]), False)
            writer.save(writer.results)
        yield writer
    finally:
        os.close(fd)
