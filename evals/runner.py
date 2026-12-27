import hashlib
import json
from pathlib import Path
from time import monotonic

from ai_sales_agent.adapters.gemini import GeminiUnavailable
from ai_sales_agent.models import Context, Exchange, Extraction, Prompt, validate_result
from ai_sales_agent.ports import Extractor, InvalidExtraction, Unavailable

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


def run(
    extractor: Extractor,
    model: str,
    prompt: str,
    baseline=None,
    *,
    schema_version="unspecified",
    config_version="unspecified",
):
    rows = []
    for case in cases:
        prompt_case = case.get("prompt")
        ctx = Context(
            text=case["text"],
            facts=case["context"],
            unresolved=case.get("unresolved", []),
            prompt=Prompt.model_validate(prompt_case) if prompt_case else None,
            recent=[Exchange.model_validate(e) for e in case.get("recent", [])],
        )
        start = monotonic()
        row = {
            "id": case["id"],
            "input_tokens": "unavailable",
            "output_tokens": "unavailable",
            "unsupported": [],
            "mismatch": {},
        }
        try:
            result = extractor.extract(ctx)
            for key in ("input_tokens", "output_tokens"):
                value = getattr(result, key)
                if value is not None:
                    row[key] = value
            row["mismatch"], row["unsupported"] = compare(
                case, Extraction.model_validate(result.raw)
            )
            validate_result(ctx, result.raw)
        except GeminiUnavailable as error:
            row["error"] = error.reason
        except Unavailable:
            row["error"] = "unavailable"
        except (InvalidExtraction, ValueError):
            row["error"] = "invalid_extraction"
        row["elapsed_ms"] = round((monotonic() - start) * 1000)
        row["passed"] = not (row.get("error") or row["unsupported"] or row["mismatch"])
        rows.append(row)
        if row.get("error") == "daily_quota":
            break
    comparable = (
        baseline
        and baseline["complete"]
        and baseline["model"] == model
        and baseline["suite"] == suite
    )
    previous = (
        {r["id"] for r in (baseline or {})["cases"] if r["passed"]}
        if comparable
        else set()
    )
    return {
        "model": model,
        "prompt": prompt,
        "schema_version": schema_version,
        "config_version": config_version,
        "suite": suite,
        "cases": rows,
        "complete": bool(rows)
        and len({r["id"] for r in rows if "error" not in r}) == len(cases) == len(rows),
        "passed": sum(r["passed"] for r in rows),
        "baseline": "compared" if comparable else "pending",
        "regressions": [
            r["id"] for r in rows if not r["passed"] and r["id"] in previous
        ],
    }
