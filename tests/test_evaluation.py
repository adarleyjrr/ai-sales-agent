import json

from ai_sales_agent.ports import Unavailable
from evals.runner import cases, run

from .fakes import Script, change, output


class Fixture(Script):
    def extract(self, context):
        c = next(c for c in cases if c["text"] == context.text)
        assert c["context"] == context.facts
        self.raw = output(
            *(
                change(
                    k,
                    v,
                    "ambiguous"
                    if v is None
                    else "estimate"
                    if k in c["uncertain"]
                    else None,
                    context.text if k == "quantity" else None,
                )
                | {"classification": c.get("classifications", {}).get(k)}
                for k, v in c["expected"].items()
            )
        )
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
