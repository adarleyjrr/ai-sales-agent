import json

import pytest

from ai_sales_agent.ports import Unavailable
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
    def __init__(self, **overrides):
        super().__init__()
        self.overrides = overrides

    def extract(self, context):
        c = next(c for c in cases if c["text"] == context.text)
        assert c["context"] == context.facts
        prompt = context.prompt and context.prompt.model_dump(exclude_none=True)
        assert prompt == c.get("prompt")
        assert context.unresolved == c.get("unresolved", [])
        assert [e.model_dump() for e in context.recent] == c.get("recent", [])
        self.raw = self.overrides.get(c["id"], scripted(c))
        return super().extract(context)


def test_results():
    good = run(Fixture(), "test", "v1")
    assert (
        good["passed"] == len(cases)
        and good["baseline"] == "pending"
        and good["complete"]
    )
    assert all(c["input_tokens"] == "unavailable" for c in good["cases"])
    bad = Script()
    bad.raw = output(change("quantity", 30))
    report = run(bad, "test", "v1", good)
    assert report["regressions"] and "exact_count" in report["cases"][1]["unsupported"]
    assert "quantity" in report["cases"][1]["mismatch"]["uncertainty"]
    assert not report["complete"]
    bad.raw = Unavailable("private")
    failed = run(bad, "test", "v1")
    assert "private" not in json.dumps(failed) and not failed["complete"]
    assert run(Fixture(), "other", "v1", good)["baseline"] == "pending"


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
    report = run(Fixture(**{id: raw}), "test", "v1")
    assert report["complete"] and report["passed"] == len(cases) - 1
    (row,) = [r for r in report["cases"] if not r["passed"]]
    assert row["id"] == id and "error" not in row
    assert row["mismatch"] == mismatch and row["unsupported"] == unsupported
    assert QUESTION not in json.dumps(report)


@pytest.mark.parametrize("id", ["clarify-resolved", "clarify-unknown"])
def test_evidence_from_earlier_exchange_is_invalid(id):
    stale = change("city", None, "ambiguous", "Campinas ou talvez Santos")
    report = run(Fixture(**{id: output(stale)}), "test", "v1")
    (row,) = [r for r in report["cases"] if not r["passed"]]
    assert row["id"] == id and row["error"] == "invalid_extraction"
    assert not report["complete"]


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
    report = run(
        Fixture(),
        "test",
        "v3",
        schema_version=a.schema_version,
        config_version=a.config_version,
    )
    assert (
        report["schema_version"] == a.schema_version
        and report["config_version"] == a.config_version
    )
    assert "private" not in json.dumps(report)
