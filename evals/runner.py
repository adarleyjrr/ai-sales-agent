import hashlib
import json
from pathlib import Path
from time import monotonic

from ai_sales_agent.models import Context, Extraction, validate_result
from ai_sales_agent.ports import Extractor, InvalidExtraction, Unavailable

source = Path(__file__).with_name("cases.json").read_bytes()
cases = json.loads(source)
suite = hashlib.sha256(source).hexdigest()


def compare(case, x: Extraction):
    actual = {c.field: c.value for c in x.changes}
    uncertain = {c.field for c in x.changes if c.op in ("estimate", "ambiguous")}
    expected = case["expected"]
    extra = set(actual) - expected.keys()
    if x.minimum:
        extra.add("minimum")
    if x.intent != "none":
        extra.add("intent")
    if x.answer != "none":
        extra.add("answer")
    if x.questions:
        extra.add("questions")
    fields = set(actual) | extra
    if any(c.op == "exact" for c in x.changes):
        fields.add("exact_count")
    unsupported = sorted((fields & set(case["forbidden"])) | extra)
    labels = {c.field: c.classification for c in x.changes if c.classification}
    wanted = case.get("classifications", {})
    differences = {
        "classification": sorted(
            k for k in labels.keys() | wanted.keys() if labels.get(k) != wanted.get(k)
        ),
        "missing": sorted(expected.keys() - actual.keys()),
        "unexpected": sorted(extra),
        "value": sorted(
            k for k in actual.keys() & expected.keys() if actual[k] != expected[k]
        ),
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
        ctx = Context(text=case["text"], facts=case["context"])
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
        except Unavailable:
            row["error"] = "unavailable"
        except (InvalidExtraction, ValueError):
            row["error"] = "invalid_extraction"
        row["elapsed_ms"] = round((monotonic() - start) * 1000)
        row["passed"] = not (row.get("error") or row["unsupported"] or row["mismatch"])
        rows.append(row)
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
