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
                    "estimate" if k in c["uncertain"] else None,
                    "cinquenta" if v == 50 else None,
                )
                for k, v in c["expected"].items()
            )
        )
        return super().extract(context)


def test_results():
    good = run(Fixture(), "test", "v1")
    assert good["passed"] == 7 and good["baseline"] == "pending" and good["complete"]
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
