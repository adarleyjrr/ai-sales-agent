import json

import pytest

from ai_sales_agent.ports import Unavailable
from evals.requests import EvaluationRequests
from evals.runner import cases, run

from .fakes import Script, change, output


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
    from ai_sales_agent.adapters.gemini import Gemini

    a = Gemini("private", "test")
    b = Gemini("private", "test", attempts=2)
    assert a.config_version != b.config_version
    assert a.schema_version == b.schema_version
    monkeypatch.setattr(
        "ai_sales_agent.adapters.gemini.schema", lambda: {"type": "object"}
    )
    assert a.schema_version != Gemini("private", "test").schema_version
    assert "private" not in a.config_version
