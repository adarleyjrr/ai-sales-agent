import json
import logging
from unittest.mock import Mock

import httpx2
import pytest

from ai_sales_agent.adapters.gemini import Gemini, GeminiUnavailable
from ai_sales_agent.ports import InvalidExtraction, Unavailable
from evals.requests import EvaluationRequests
from evals.runner import cases, run

from .fakes import Script, Wire, change, envelope, output


def scripted(c):
    changes = [
        change(
            k,
            v,
            c.get("ops", {}).get(k)
            or (
                "ambiguous"
                if v is None
                else "estimate"
                if k in c["uncertain"]
                else None
            ),
            c["text"] if k == "quantity" or v is None else None,
        )
        | {"classification": c.get("classifications", {}).get(k)}
        for k, v in c["expected"].items()
    ]
    signals = {k: c[k] for k in ("answer", "intent", "questions") if k in c}
    return output(*changes, **signals)


class Fixture(Script):
    attempts = 1

    def __init__(self, **overrides):
        super().__init__()
        self.overrides = overrides

    def extract(self, context, *, observation=None):
        c = next(c for c in cases if c["text"] == context.text)
        assert c["context"] == context.facts
        prompt = context.prompt and context.prompt.model_dump(exclude_none=True)
        assert prompt == c.get("prompt")
        assert context.unresolved == c.get("unresolved", [])
        assert [e.model_dump() for e in context.recent] == c.get("recent", [])
        self.raw = self.overrides.get(c["id"], scripted(c))
        return super().extract(context)


def evaluate(**overrides):
    return run(EvaluationRequests(Fixture(**overrides), None))


def test_results():
    good = evaluate()
    assert good.complete and good.passed == len(cases) == 25
    assert all(
        a.prompt_tokens is None and a.candidate_tokens is None for a in good.attempts
    )
    saved = type(good).model_validate_json(good.model_dump_json())
    for row, case in zip(saved.outcomes, cases, strict=True):
        assert row.extraction and row.extraction.model_dump() == scripted(case)
    bad = evaluate(aprons=output(change("quantity", 30)))
    assert bad.complete and bad.passed == 24
    assert "exact_count" in bad.outcomes[1].unsupported
    assert "quantity" in bad.outcomes[1].mismatch["uncertainty"]
    failed = evaluate(aprons=Unavailable("private"))
    assert "private" not in failed.model_dump_json() and not failed.complete
    assert failed.passed == len(failed.outcomes) == 24
    assert failed.attempts[1].reason == "unavailable"


@pytest.mark.parametrize(
    "raw, status",
    [
        (output(answer="no"), "passed"),
        (output(intent="reject_summary"), "passed"),
        (output(answer="no", intent="reject_summary"), "passed"),
        (output(), "discrepancy"),
        (output(answer="no", intent="request_person"), "discrepancy"),
        (output(intent="reject_summary", questions=["Não"]), "discrepancy"),
        (output(answer="yes", intent="reject_summary"), "invalid_extraction"),
        (output(answer="no", intent="approve_summary"), "invalid_extraction"),
    ],
)
def test_reject_summary_signals(raw, status):
    result = evaluate(**{"reject-summary": raw})
    row = next(r for r in result.outcomes if r.case_id == "reject-summary")
    assert row.status == status
    if status == "passed":
        assert row.extraction and row.extraction.model_dump() == raw


def test_discrepancy_keeps_distinct_signals_with_identical_scores():
    observed = []
    for raw in (output(answer="no", intent="reject_summary"), output()):
        result = evaluate(**{"approve-summary": raw})
        saved = type(result).model_validate_json(result.model_dump_json())
        row = next(r for r in saved.outcomes if r.case_id == "approve-summary")
        assert row.mismatch == {"signal": ["answer", "intent"]}
        assert row.extraction and row.extraction.model_dump() == raw
        observed.append(row.extraction.intent)
    assert observed == ["reject_summary", "none"]


PHONE = "Retire meu telefone do cadastro"
QUESTION = "O tecido dos uniformes é antialérgico?"


@pytest.mark.parametrize(
    "id, raw, mismatch, unsupported",
    [
        (
            "approve-summary",
            output(answer="no", intent="reject_summary"),
            {"signal": ["answer", "intent"]},
            [],
        ),
        ("approve-summary", output(), {"signal": ["answer", "intent"]}, []),
        ("approve-summary", output(answer="yes"), {"signal": ["intent"]}, []),
        (
            "reject-summary",
            output(answer="yes", intent="approve_summary"),
            {"signal": ["answer", "intent"]},
            [],
        ),
        ("minimum-yes", output(), {"signal": ["answer"]}, []),
        (
            "phone-withdrawal",
            output(change("phone", None, "ambiguous", PHONE)),
            {"operation": ["phone"], "uncertainty": ["phone"]},
            [],
        ),
        ("phone-withdrawal", output(), {"missing": ["phone"]}, []),
        *(
            (
                id,
                output(change("quantity", n, span=str(n)), answer=answer),
                {
                    "value": ["quantity"],
                    "operation": ["quantity"],
                    "uncertainty": ["quantity"],
                },
                ["exact_count"],
            )
            for id, n, answer in [
                ("minimum-limit", 20, "none"),
                ("minimum-range", 40, "none"),
                ("minimum-yes-limit", 30, "yes"),
            ]
        ),
        (
            "minimum-limit",
            output(change("quantity", None, "ambiguous", "Até 20"), answer="no"),
            {"signal": ["answer"], "unexpected": ["answer"]},
            ["answer"],
        ),
        (
            "minimum-range",
            output(change("quantity", None, "ambiguous", "30 e 40"), answer="yes"),
            {"signal": ["answer"], "unexpected": ["answer"]},
            ["answer"],
        ),
        (
            "minimum-yes-limit",
            output(change("quantity", None, "ambiguous", "até 30")),
            {"signal": ["answer"]},
            [],
        ),
        (
            "minimum-yes-limit",
            output(answer="yes"),
            {"missing": ["quantity"], "uncertainty": ["quantity"]},
            [],
        ),
        ("request-person", output(), {"signal": ["intent"]}, []),
        ("product-question", output(), {"signal": ["questions"]}, []),
        (
            "product-question",
            output(questions=["O tecido"]),
            {"signal": ["questions"]},
            [],
        ),
        (
            "product-question",
            output(questions=[QUESTION], intent="request_person"),
            {"signal": ["intent"], "unexpected": ["intent"]},
            ["intent"],
        ),
        ("clarify-resolved", output(), {"missing": ["city"]}, []),
        (
            "clarify-resolved",
            output(change("city", None, "ambiguous", "Campinas")),
            {"value": ["city"], "operation": ["city"], "uncertainty": ["city"]},
            [],
        ),
        (
            "clarify-ambiguous",
            output(change("city", "Campinas")),
            {"value": ["city"], "operation": ["city"], "uncertainty": ["city"]},
            [],
        ),
    ],
)
def test_conversational_discrepancies(id, raw, mismatch, unsupported):
    result = evaluate(**{id: raw})
    assert result.complete and result.passed == len(cases) - 1
    (row,) = [r for r in result.outcomes if r.status != "passed"]
    assert row.case_id == id and row.status == "discrepancy"
    assert row.mismatch == mismatch and row.unsupported == unsupported
    assert QUESTION not in json.dumps(result.summary())


@pytest.mark.parametrize("id", ["clarify-resolved", "clarify-unknown"])
def test_evidence_from_earlier_exchange_is_invalid(id):
    stale = change("city", None, "ambiguous", "Campinas ou talvez Santos")
    result = evaluate(**{id: output(stale)})
    (row,) = [r for r in result.outcomes if r.status != "passed"]
    assert row.case_id == id and row.status == "invalid_extraction"
    assert row.extraction is None and row.invalid_output == "validation"
    assert not row.mismatch and not row.unsupported
    assert result.complete and result.passed == 24


def test_versions(monkeypatch):
    a = Gemini("private", "test")
    b = Gemini("private", "test", attempts=2)
    assert a.config_version != b.config_version
    assert a.schema_version == b.schema_version
    monkeypatch.setattr(
        "ai_sales_agent.adapters.gemini.schema", lambda: {"type": "object"}
    )
    assert a.schema_version != Gemini("private", "test").schema_version
    assert "private" not in a.config_version


SENTINEL = "sigilosa"


@pytest.fixture
def traced():
    """Collect spans the way the live entry point does."""
    from evals.runner import Tracing

    return Tracing()


def spans(traced):
    return [s.model_dump() for s in traced.projection().spans]


def test_trace_links_case_attempts_and_validation(traced):
    now = Mock(return_value=0.0)

    def sleep(seconds):
        now.return_value += seconds

    class Recovering(Fixture):
        def extract(self, context, *, observation=None):
            now.return_value += 0.5
            if context.text == cases[0]["text"] and not self.calls:
                self.calls.append(context)
                raise GeminiUnavailable("overload")
            done = super().extract(context, observation=observation)
            return done.model_copy(update={"input_tokens": 20, "output_tokens": 0})

    stale = change("city", None, "ambiguous", "Campinas ou talvez Santos")
    client = Recovering(
        **{"clarify-unknown": output(stale), "aprons": InvalidExtraction(SENTINEL)}
    )
    requests = EvaluationRequests(client, None, now, sleep, lambda: 0.25)
    result = run(requests, tracing=traced)
    assert result.complete and result.passed == 23

    rows = spans(traced)
    roots = [r for r in rows if r["stage"] == "case"]
    assert [r["case_id"] for r in roots] == [c["id"] for c in cases]
    assert all(r["parent_id"] is None for r in roots)
    assert len({r["span_id"] for r in rows}) == len(rows)
    by_case = {
        r["case_id"]: [x for x in rows if x["parent_id"] == r["span_id"]] for r in roots
    }
    assert sum(map(len, by_case.values())) + len(roots) == len(rows)

    def brief(key):
        return [
            (r["stage"], r["attempt"], r["outcome"], r["elapsed_ms"])
            for r in by_case[key]
        ]

    assert brief("uniforms") == [
        ("attempt", 1, "overload", 500),
        ("attempt", 2, "passed", 500),
        ("validation", 2, "passed", 0),
    ]
    # The case spans the retry wait that the attempts exclude.
    assert roots[0]["elapsed_ms"] == 2250 and roots[0]["outcome"] == "passed"
    # The adapter rejected this response, so application validation never ran.
    assert brief("aprons") == [("attempt", 1, "invalid_response", 500)]
    assert brief("clarify-unknown")[-1][:3] == ("validation", 1, "validation")
    measured = by_case["uniforms"][1]
    assert (measured["prompt_tokens"], measured["candidate_tokens"]) == (20, 0)
    assert by_case["uniforms"][0]["prompt_tokens"] is None


def test_trace_and_logs_exclude_content_on_every_path(traced, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    text = cases[0]["text"]
    bodies = [
        (503, {"error": {"message": SENTINEL}}),
        (429, {"error": {"message": SENTINEL}}),
        envelope(SENTINEL, modelVersion=SENTINEL, responseId=SENTINEL),
        envelope(output(questions=[SENTINEL])),
        envelope(scripted(cases[2])),
        RuntimeError(SENTINEL),
        httpx2.ReadTimeout(SENTINEL),
        (429, {"error": {"message": SENTINEL + " daily quota"}}),
    ]
    client = Gemini.live(SENTINEL, "gemini-test", 10, 1)
    client.transport = Wire(*bodies)
    result = run(EvaluationRequests(client, None, sleep=lambda _: None), tracing=traced)
    assert result.passed == 1 and len(client.transport.requests) == 8
    raw = [
        (dict(s.attributes or {}), s.events, s.status.description, s.links)
        for s in traced.exporter.get_finished_spans()
    ]
    assert raw and not any(
        events or description or links for _, events, description, links in raw
    )
    shown = traced.projection().model_dump_json() + str(raw) + caplog.text
    shown += "".join(capsys.readouterr()) + json.dumps(result.summary())
    for value in (SENTINEL, text, "Campinas", "Santos", "cinquenta"):
        assert value not in shown
    # Only a validated extraction in local results may keep synthetic text.
    assert SENTINEL not in result.model_dump_json()
    assert "Campinas" in result.model_dump_json()


def test_tracing_leaves_scores_and_requests_unchanged(traced):
    plain, observed = Fixture(), Fixture()
    first = run(EvaluationRequests(plain, None, lambda: 0.0))
    second = run(EvaluationRequests(observed, None, lambda: 0.0), tracing=traced)
    assert first == second and plain.calls == observed.calls


def test_interrupted_case_still_closes_its_span(traced):
    class Interrupted(Fixture):
        def extract(self, context, *, observation=None):
            if len(self.calls) == 1:
                raise KeyboardInterrupt
            return super().extract(context, observation=observation)

    with pytest.raises(KeyboardInterrupt):
        run(EvaluationRequests(Interrupted(), None), tracing=traced)
    last = spans(traced)[-1]
    assert (last["case_id"], last["stage"], last["outcome"]) == (
        cases[1]["id"],
        "case",
        "interrupted",
    )
