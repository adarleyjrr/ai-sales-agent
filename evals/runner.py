import hashlib
import inspect
import json
from pathlib import Path

from ai_sales_agent.adapters.gemini import GeminiUnavailable, version
from ai_sales_agent.models import (
    Context,
    Exchange,
    Extraction,
    Prompt,
    numeric_format,
    validate_result,
)
from ai_sales_agent.ports import InvalidExtraction, Unavailable

from .evidence import Attempt, Capture, CaseOutcome, EvidenceError, Results
from .requests import EvaluationRequests

source = Path(__file__).with_name("cases.json").read_bytes()
cases = json.loads(source)
suite = hashlib.sha256(source).hexdigest()


def compare(case, x: Extraction):
    actual = {c.field: c.value for c in x.changes}
    uncertain = {c.field for c in x.changes if c.op in ("estimate", "ambiguous")}
    expected = case["expected"]
    extra = set(actual) - expected.keys()
    # Compare each signal with the case, treating an omitted expectation as absent.
    signals = {
        "answer": (x.answer, case.get("answer", "none"), "none"),
        "intent": (x.intent, case.get("intent", "none"), "none"),
        "questions": (sorted(x.questions), sorted(case.get("questions", [])), []),
    }
    extra |= {
        k
        for k, (got, want, absent) in signals.items()
        if got != absent and want == absent
    }
    fields = set(actual) | extra
    if any(c.op == "exact" for c in x.changes):
        fields.add("exact_count")
    unsupported = sorted((fields & set(case["forbidden"])) | extra)
    labels = {c.field: c.classification for c in x.changes if c.classification}
    wanted = case.get("classifications", {})
    ops = {c.field: c.op for c in x.changes}
    differences = {
        "classification": sorted(
            k for k in labels.keys() | wanted.keys() if labels.get(k) != wanted.get(k)
        ),
        "missing": sorted(expected.keys() - actual.keys()),
        "unexpected": sorted(extra),
        "value": sorted(
            k for k in actual.keys() & expected.keys() if actual[k] != expected[k]
        ),
        "operation": sorted(
            k for k, op in case.get("ops", {}).items() if k in ops and ops[k] != op
        ),
        "signal": sorted(k for k, (got, want, _) in signals.items() if got != want),
        "uncertainty": sorted(uncertain.symmetric_difference(case["uncertain"])),
    }
    return {k: v for k, v in differences.items() if v}, unsupported


def context_for(case) -> Context:
    prompt_case = case.get("prompt")
    return Context(
        text=case["text"],
        facts=case["context"],
        unresolved=case.get("unresolved", []),
        prompt=Prompt.model_validate(prompt_case) if prompt_case else None,
        recent=[Exchange.model_validate(e) for e in case.get("recent", [])],
    )


def scorer_version() -> str:
    return version(
        [
            Extraction.model_json_schema(),
            *(
                inspect.getsource(f)
                for f in (
                    compare,
                    score,
                    validate_result,
                    numeric_format,
                    Extraction.minimum_answer,
                )
            ),
        ]
    )


def score(case, extraction: Extraction):
    mismatch, unsupported = compare(case, extraction)
    return (
        ("discrepancy" if mismatch or unsupported else "passed"),
        mismatch,
        unsupported,
    )


def verify_scores(results: Results):
    by_id = {case["id"]: case for case in cases}
    for row in results.outcomes:
        if row.extraction is None:
            continue
        case = by_id[row.case_id]
        try:
            extraction = validate_result(context_for(case), row.extraction)
            if score(case, extraction) == (row.status, row.mismatch, row.unsupported):
                continue
        except ValueError:
            pass
        raise EvidenceError(f"inconsistent score for {row.case_id}")


def run_case(
    requests: EvaluationRequests, case, results: Results, capture: Capture | None
) -> Results:
    key = case["id"]
    session = capture.session if capture else 1
    ctx = context_for(case)
    started = requests.clock()

    def checkpoint(
        reason,
        call_end,
        *,
        extraction=None,
        mismatch=None,
        unsupported=None,
        invalid=None,
    ):
        nonlocal started, results
        end = requests.clock()
        history = results.history(key)
        observation = requests.observation
        attempt = Attempt(
            case_id=key,
            sequence=len(history) + 1,
            session=session,
            reason=reason,
            elapsed_ms=round((end - started) * 1000),
            call_ms=round((call_end - requests.starts[-1]) * 1000),
            returned_model_version=observation.returned_model_version,
            prompt_tokens=observation.prompt_tokens,
            candidate_tokens=observation.candidate_tokens,
        )
        outcomes = results.outcomes
        if extraction is not None or invalid is not None:
            outcome = CaseOutcome(
                case_id=key,
                status=reason,
                extraction=extraction,
                mismatch=mismatch or {},
                unsupported=unsupported or [],
                invalid_output=invalid,
                elapsed_ms=sum(a.elapsed_ms for a in history) + attempt.elapsed_ms,
                attempt_numbers=[a.sequence for a in [*history, attempt]],
                resumed=session > 1,
            )
            outcomes = [*outcomes, outcome]
        results = Results(attempts=[*results.attempts, attempt], outcomes=outcomes)
        if capture:
            capture.save(results)
        # A new interval begins before any backoff or pacing sleep.
        started = requests.clock()

    def failure(error: GeminiUnavailable):
        checkpoint(error.reason, requests.clock())

    try:
        result = requests.extract(ctx, on_failure=failure)
    except GeminiUnavailable:
        # The scheduler has already checkpointed this attempt before retry/exit.
        pass
    except Unavailable:
        checkpoint("unavailable", requests.clock())
    except InvalidExtraction:
        checkpoint("invalid_extraction", requests.clock(), invalid="invalid_response")
    else:
        call_end = requests.clock()
        requests.observation.prompt_tokens = result.input_tokens
        requests.observation.candidate_tokens = result.output_tokens
        try:
            extraction = validate_result(ctx, result.raw)
        except ValueError:
            checkpoint("invalid_extraction", call_end, invalid="validation")
        else:
            status, mismatch, unsupported = score(case, extraction)
            checkpoint(
                status,
                call_end,
                extraction=extraction,
                mismatch=mismatch,
                unsupported=unsupported,
            )
    return results


def run(requests: EvaluationRequests, capture: Capture | None = None) -> Results:
    results = capture.results if capture else Results(attempts=[], outcomes=[])
    completed = {o.case_id for o in results.outcomes}
    for case in cases:
        if case["id"] in completed:
            continue
        results = run_case(requests, case, results, capture)
        if results.attempts[-1].reason == "daily_quota":
            break
    return results
