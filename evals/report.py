"""Offline comparison of two saved runs. It reads evidence and never changes it.

Run files are untrusted. Only canonical IDs, enums, validated identifiers and counts
are printed, so no message, quote, field value or rejected input reaches the output.
"""

import argparse
import hashlib
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, cast

from pydantic import Field, NonNegativeInt, create_model

from ai_sales_agent.models import Extraction

from .evidence import (
    RUN_NAME,
    SUITE_DIGEST,
    TERMINAL,
    Attempt,
    CaseOutcome,
    EvidenceError,
    Record,
    Results,
    RunManifest,
    read_record,
)
from .requests import DELAYS

SUITE = Path(__file__).with_name("cases.json")
SIZE = 25
SHARED = (
    "requested_model_version",
    "api",
    "suite_digest",
    "ordered_ids",
    "prompt_version",
    "prompt_digest",
    "context_encoder_digest",
    "schema_digest",
    "model_options",
    "scorer_version",
    "limits",
    "pacing",
    "retry_settings",
)
SIGNALS = {"answer": "none", "intent": "none", "questions": []}
ACCEPTED = "incorrect acceptance"
REJECTED = "incorrect rejection"

# Every field may be absent, which is a gap. A present field must still be valid.
PartialManifest = create_model(
    "PartialManifest",
    __base__=Record,
    **cast(
        "dict[str, Any]",
        {
            name: (
                cast("Any", Annotated[info.annotation, Field(), *info.metadata]) | None,
                None,
            )
            for name, info in RunManifest.model_fields.items()
        },
    ),
)

CheckName = Literal[
    "intake",
    "offline",
    "sequences",
    "privacy",
    "trace",
    "measurements",
    "reproduction",
    "evals",
    "integration",
]
CheckStatus = Literal["passed", "failed", "missing evidence"]
TESTS = ("intake", "offline", "sequences", "integration")
REASONS = {
    "passed": ("verified",),
    "failed": ("assertion", "discrepancy"),
    "missing evidence": ("skipped", "blocked", "empty", "unavailable"),
}
# None marks the position of the targets derived from the case records.
CHECKS: tuple[tuple[CheckName, str] | None, ...] = (
    ("intake", "Intake acceptance"),
    ("offline", "Offline checks"),
    ("sequences", "Sequence invariants"),
    None,
    ("privacy", "Privacy review"),
    ("trace", "Trace review"),
    ("measurements", "Measurements"),
    ("reproduction", "Reproducibility"),
    ("evals", "Evals assessment"),
    ("integration", "PostgreSQL integration"),
)


class Check(Record):
    name: CheckName
    status: CheckStatus
    count: NonNegativeInt | None
    reason: Literal[
        "verified",
        "assertion",
        "discrepancy",
        "skipped",
        "blocked",
        "empty",
        "unavailable",
    ]
    evidence: (
        Annotated[str, Field(pattern=r"^\.?[a-zA-Z0-9_-]+([./#][a-zA-Z0-9_-]+)*$")]
        | None
    )


class CheckEvidence(Record):
    replacement_sha: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    checks: list[Check]


PairStatus = Literal[
    "Incomplete",
    "Incomparable",
    "Regression",
    "Improved",
    "Both passed",
    "Both failed",
]


class ComparisonRow(Record):
    case_id: str
    expectation: str
    baseline: str
    replacement: str
    status: PairStatus
    difference_reasons: list[str]
    measurements: str


@dataclass
class Side:
    name: str
    conditions: dict[str, Any]
    results: Results
    ids: list[str]
    gap: str | None = None

    @property
    def verified(self) -> dict[str, CaseOutcome]:
        """Outcomes whose score was reproduced. Everything else is a gap."""
        return {} if self.gap else {o.case_id: o for o in self.results.outcomes}

    @property
    def completed(self):
        return len(self.verified)

    @property
    def passed(self):
        return sum(o.status == "passed" for o in self.verified.values())

    @property
    def failed(self):
        return self.completed - self.passed

    @property
    def missing(self):
        return SIZE - self.completed

    @property
    def invalid(self):
        return sum(o.extraction is None for o in self.verified.values())

    @property
    def retries(self):
        return len(self.results.attempts) - len(
            {a.case_id for a in self.results.attempts}
        )

    @property
    def resumed(self):
        return [
            key
            for key in self.ids
            if any(a.session > 1 for a in self.results.history(key))
        ]

    def terminal(self, key: str) -> Attempt:
        return self.results.history(key)[-1]

    def missing_reason(self, key: str) -> str:
        if self.gap:
            return self.gap
        history = self.results.history(key)
        if not history:
            return "no attempt recorded"
        return "last attempt " + history[-1].reason.replace("_", " ")


@dataclass
class Delta:
    matched: int = 0
    baseline: int = 0
    replacement: int = 0


@dataclass
class Report:
    baseline: Side
    replacement: Side
    rows: list[ComparisonRow]
    differences: list[str]
    notices: list[tuple[str, str, str]]
    events: list[tuple[str, str, str, str]]
    deltas: dict[str, Delta]
    simulated: bool = False
    checks: list[tuple[str, str, str, int | None, str | None]] = field(
        default_factory=list
    )

    def having(self, *statuses: str) -> list[str]:
        return [r.case_id for r in self.rows if r.status in statuses]

    @property
    def sides(self):
        return self.baseline, self.replacement

    @property
    def gaps(self):
        return self.having("Incomplete")

    @property
    def incomparable(self):
        return self.having("Incomparable")

    @property
    def comparable(self) -> int:
        return SIZE - len(self.gaps) - len(self.incomparable)

    @property
    def regressions(self) -> list[str] | None:
        return None if self.differences else self.having("Regression")

    @property
    def overall(self):
        if self.gaps:
            return "Incomplete"
        return "Incomparable" if self.incomparable else "Complete"

    @property
    def blockers(self):
        return [name for name, status, *_ in self.checks if status != "passed"]


def local_ids() -> list[str] | None:
    """Load the suite and scorer only when the original fixture is present."""
    try:
        source = SUITE.read_bytes()
    except OSError:
        return None
    if hashlib.sha256(source).hexdigest() != SUITE_DIGEST:
        return None
    from . import runner

    return [case["id"] for case in runner.cases]


def load(name: str, run: str) -> Side:
    root = Path(".evals")
    folder = root / run
    if not re.fullmatch(RUN_NAME, run):
        raise EvidenceError(f"{name}: unsafe run ID")
    if root.is_symlink() or folder.is_symlink() or not folder.is_dir():
        raise EvidenceError(f"{name}: run unavailable")
    try:
        conditions = read_record(folder / "manifest.json", PartialManifest).model_dump()
        path = folder / "results.json"
        absent = not path.exists() and not path.is_symlink()
        results = (
            Results(attempts=[], outcomes=[]) if absent else read_record(path, Results)
        )
    except EvidenceError as exc:
        raise EvidenceError(f"{name}: {exc}") from None
    side = Side(name, conditions, results, [])
    if conditions["run_id"] not in (None, run):
        raise EvidenceError(f"{name}: run ID does not match its directory")
    missing = [k.replace("_", " ") for k, v in conditions.items() if v is None]
    if missing:
        side.gap = "missing provenance: " + ", ".join(missing)
    elif absent:
        side.gap = "results unavailable"
    return side


def check_identity(baseline: Side, replacement: Side):
    for side, adapter in ((baseline, "direct"), (replacement, "pydantic")):
        if side.conditions["adapter"] not in (None, adapter):
            raise EvidenceError(f"{side.name}: expected the {adapter} adapter")
    sha = replacement.conditions["git_sha"]
    if sha is not None and sha == baseline.conditions["git_sha"]:
        raise EvidenceError("replacement: both adapters claim the same revision")


def canonical_ids(baseline: Side, replacement: Side, local: list[str] | None):
    ids = local
    for side in (baseline, replacement):
        listed = side.conditions["ordered_ids"]
        if listed is None:
            continue
        if (
            len(listed) != SIZE
            or len(set(listed)) != SIZE
            or not all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+){0,7}", k) for k in listed)
            or (ids is not None and listed != ids)
        ):
            raise EvidenceError(f"{side.name}: conflicting case IDs")
        ids = listed
    if ids is None or (
        local is None
        and None in (s.conditions["ordered_ids"] for s in (baseline, replacement))
    ):
        raise EvidenceError("no agreed case IDs")
    return ids


def verify(side: Side, ids: list[str], local: list[str] | None):
    """Reject contradictions first, then find gaps, then replay saved scores."""
    side.ids = ids
    settings = side.conditions["retry_settings"]
    retries = len(settings["delays_seconds"] if settings else DELAYS)
    try:
        side.results.validate_history(ids, retries)
        if side.gap:
            return
        if local is None or side.conditions["suite_digest"] != SUITE_DIGEST:
            side.gap = "original suite unavailable"
            return
        from . import runner

        if side.conditions["scorer_version"] != runner.scorer_version():
            side.gap = "original scorer unavailable"
            return
        runner.verify_scores(side.results)
    except EvidenceError as exc:
        raise EvidenceError(f"{side.name}: {exc}") from None


def effective(name: str, value: Any) -> Any:
    """Remove differences that do not change the request Gemini receives."""
    if name != "model_options" or value is None:
        return value
    options = {"response_modalities": ["TEXT"], **value}
    # Without tools, disabled function calling has nothing to disable.
    if options.get("automatic_function_calling") == {"disable": True}:
        del options["automatic_function_calling"]
    return options


def material_differences(baseline: Side, replacement: Side) -> list[str]:
    pairs = [
        (
            k,
            effective(k, baseline.conditions[k]),
            effective(k, replacement.conditions[k]),
        )
        for k in SHARED
    ]
    return [k for k, a, b in pairs if None not in (a, b) and a != b]


def expectation(case: dict[str, Any] | None) -> str:
    if case is None:
        return "expectation unavailable"
    parts = []
    for name in case["expected"]:
        op = case.get("ops", {}).get(name)
        notes = [
            op or "",
            case.get("classifications", {}).get(name, ""),
            "uncertain" if name in case["uncertain"] and op != "ambiguous" else "",
        ]
        notes = ", ".join(n for n in notes if n)
        parts.append(f"{name} ({notes})" if notes else name)
    parts += [f"{k} {case[k]}" for k in ("answer", "intent") if k in case]
    if case.get("questions"):
        parts.append(f"questions {len(case['questions'])}")
    text = ", ".join(parts) or "no claims"
    if case["forbidden"]:
        text += "; forbidden: " + ", ".join(case["forbidden"])
    return text


def observed(x: Extraction) -> str:
    parts = [
        f"{c.op} {c.field}" + (f" ({c.classification})" if c.classification else "")
        for c in x.changes
    ]
    parts += [
        f"{k} {getattr(x, k)}" for k in ("answer", "intent") if getattr(x, k) != "none"
    ]
    if x.questions:
        parts.append(f"questions {len(x.questions)}")
    return ", ".join(parts) or "no claims or signals"


def signal_reason(name: str, x: Extraction, case: dict[str, Any]) -> str:
    got, want = getattr(x, name), case.get(name, SIGNALS[name])
    if name == "questions":
        extra, missed = set(got) - set(want), set(want) - set(got)
        label = f"{len(got)} observed, {len(want)} expected"
    else:
        extra, missed = got != "none", want != "none"
        label = f"observed {got}, expected {want}"
    # Repeating a supported question is neither direction, only a mismatch.
    directions = [w for w, on in ((ACCEPTED, extra), (REJECTED, missed)) if on]
    return f"{name}: signal mismatch, {label}" + "".join(f", {d}" for d in directions)


def explain(row: CaseOutcome, case: dict[str, Any]) -> list[str]:
    """Say what the scorer found, without the expected or observed field values."""
    if row.extraction is None:
        code = (row.invalid_output or "").replace("_", " ")
        return [f"invalid extraction ({code})"]
    x = row.extraction
    changes = {c.field: c for c in x.changes}
    reasons = [f"{f}: missing, {REJECTED}" for f in row.mismatch.get("missing", [])]
    extra = {*row.mismatch.get("unexpected", []), *row.unsupported} - SIGNALS.keys()
    for name in sorted(extra):
        label = "forbidden" if name in case["forbidden"] else "unexpected"
        reasons.append(f"{name}: {label} claim, {ACCEPTED}")
    reasons += [f"{f}: value mismatch" for f in row.mismatch.get("value", [])]
    for name in row.mismatch.get("operation", []):
        got, want = changes[cast("Any", name)].op, case["ops"][name]
        reasons.append(f"{name}: operation mismatch, observed {got}, expected {want}")
    for name in row.mismatch.get("classification", []):
        change = changes.get(cast("Any", name))
        got = (change and change.classification) or "none"
        want = case.get("classifications", {}).get(name, "none")
        reasons.append(
            f"{name}: classification mismatch, observed {got}, expected {want}"
        )
    reasons += [
        f"{f}: uncertainty mismatch, "
        + ("expected uncertain" if f in case["uncertain"] else "expected certain")
        for f in row.mismatch.get("uncertainty", [])
    ]
    reasons += [signal_reason(s, x, case) for s in row.mismatch.get("signal", [])]
    return reasons


def cell(side: Side, key: str) -> str:
    row = side.verified.get(key)
    if row is None:
        text = "unverified" if side.gap else "missing"
    elif row.extraction is None:
        text = explain(row, {})[0]
    else:
        text = f"{row.status}: {observed(row.extraction)}"
    return text + (" [resumed]" if key in side.resumed else "")


def pair_status(
    before: CaseOutcome | None, after: CaseOutcome | None, differ: bool
) -> PairStatus:
    if before is None or after is None:
        return "Incomplete"
    if differ:
        return "Incomparable"
    if before.status == "passed":
        return "Both passed" if after.status == "passed" else "Regression"
    return "Improved" if after.status == "passed" else "Both failed"


def shown(value: int | None) -> str:
    return "unavailable" if value is None else str(value)


def measured(sides: tuple[Side, Side], key: str) -> str:
    def values(side: Side):
        row = side.verified.get(key)
        if row is None:
            return (None,) * 4
        last = side.terminal(key)
        return row.elapsed_ms, last.call_ms, last.prompt_tokens, last.candidate_tokens

    names = ("elapsed ms", "call ms", "prompt", "candidate")
    pairs = zip(names, *(values(s) for s in sides), strict=True)
    return "; ".join(f"{n} {shown(a)} → {shown(b)}" for n, a, b in pairs)


def compare_rows(
    sides: tuple[Side, Side], ids: list[str], known: bool, differ: bool
) -> list[ComparisonRow]:
    by_id: dict[str, dict[str, Any]] = {}
    if known:
        from . import runner

        by_id = {case["id"]: case for case in runner.cases}
    rows = []
    for key in ids:
        reasons = []
        for side in sides:
            row = side.verified.get(key)
            found = explain(row, by_id[key]) if row else [side.missing_reason(key)]
            reasons += [f"{side.name} {reason}" for reason in found]
        rows.append(
            ComparisonRow(
                case_id=key,
                expectation=expectation(by_id.get(key)),
                baseline=cell(sides[0], key),
                replacement=cell(sides[1], key),
                status=pair_status(
                    sides[0].verified.get(key), sides[1].verified.get(key), differ
                ),
                difference_reasons=reasons,
                measurements=measured(sides, key),
            )
        )
    return rows


def version_notices(sides: tuple[Side, Side]) -> list[tuple[str, str, str]]:
    """Flag cases whose returned version differs from the baseline's usual one."""
    versions: Counter[str] = Counter()
    for side in sides:
        versions = Counter(
            a.returned_model_version
            for a in side.results.attempts
            if a.returned_model_version
        )
        if versions:
            break
    usual = versions.most_common(1)[0][0] if versions else None
    notices = []
    for side in sides:
        for key in side.ids:
            history = side.results.history(key)
            if any(a.returned_model_version not in (None, usual) for a in history):
                notices.append((side.name, key, "changed"))
            # Failed calls carry no version, so only a terminal attempt lacks one.
            if any(
                a.reason in TERMINAL and a.returned_model_version is None
                for a in history
            ):
                notices.append((side.name, key, "unavailable"))
    return notices


def operational_events(sides: tuple[Side, Side]) -> list[tuple[str, str, str, str]]:
    return [
        (
            side.name,
            a.case_id,
            a.reason,
            "recovered"
            if side.terminal(a.case_id).reason in TERMINAL
            else "outstanding",
        )
        for side in sides
        for a in side.results.attempts
        if a.reason not in TERMINAL
    ]


def usage_deltas(sides: tuple[Side, Side], comparable: list[str]) -> dict[str, Delta]:
    def values(side: Side, key: str):
        last = side.terminal(key)
        return {
            "Elapsed ms": side.verified[key].elapsed_ms,
            "Model call ms": last.call_ms,
            "Prompt tokens": last.prompt_tokens,
            "Candidate tokens": last.candidate_tokens,
        }

    names = ("Elapsed ms", "Model call ms", "Prompt tokens", "Candidate tokens")
    deltas = {name: Delta() for name in names}
    for key in comparable:
        before, after = (values(side, key) for side in sides)
        for name, delta in deltas.items():
            a, b = before[name], after[name]
            if a is not None and b is not None:
                delta.matched += 1
                delta.baseline += a
                delta.replacement += b
    return deltas


def read_checks(path: str | Path, sha: str | None) -> dict[str, Check]:
    try:
        saved = read_record(Path(path), CheckEvidence)
    except EvidenceError:
        raise EvidenceError("invalid checks evidence") from None
    entries = {c.name: c for c in saved.checks}
    if len(entries) != len(saved.checks):
        raise EvidenceError("repeated checks")
    if any(c.reason not in REASONS[c.status] for c in saved.checks):
        raise EvidenceError("contradictory checks")
    if saved.replacement_sha != sha:
        raise EvidenceError("checks do not match the replacement revision")
    return cast("dict[str, Check]", entries)


def supplied(check: Check | None) -> tuple[str, str, int | None, str | None]:
    if check is None:
        return "missing evidence", "not supplied", None, None
    status, reason = check.status, check.reason
    if status == "passed":
        if check.name in TESTS and not check.count:
            status, reason = "missing evidence", "empty"
        elif check.name not in TESTS and check.evidence is None:
            status, reason = "missing evidence", "unavailable"
    return status, reason, check.count, check.evidence


def live_targets(result: Report) -> list[tuple[str, str, str]]:
    """Judge the live targets from case records only, never from supplied flags."""
    gap = ("missing evidence", "evidence gaps")
    verified = ("passed", "verified")
    if result.replacement.failed:
        score = ("failed", "discrepancy")
    else:
        score = gap if result.replacement.missing else verified
    if result.gaps:
        full = gap
    else:
        full = ("failed", "material differences") if result.incomparable else verified
    if result.regressions:
        regressions = ("failed", "discrepancy")
    elif result.comparable < SIZE:
        regressions = gap if result.gaps else ("missing evidence", "incomparable")
    else:
        regressions = verified
    found = {
        "Baseline completeness": gap if result.baseline.missing else verified,
        "Replacement 25/25": score,
        "Full comparability": full,
        "Zero regressions": regressions,
    }
    if result.simulated:
        found = dict.fromkeys(found, ("missing evidence", "simulated copy"))
    return [(name, status, reason) for name, (status, reason) in found.items()]


def build(
    baseline_name: str,
    replacement_name: str,
    checks_path: str | Path | None = None,
    *,
    simulated: bool = False,
) -> Report:
    sides = load("baseline", baseline_name), load("replacement", replacement_name)
    check_identity(*sides)
    local = local_ids()
    ids = canonical_ids(*sides, local)
    for side in sides:
        verify(side, ids, local)
    differences = material_differences(*sides)
    rows = compare_rows(sides, ids, local is not None, bool(differences))
    comparable = [
        r.case_id for r in rows if r.status not in ("Incomplete", "Incomparable")
    ]
    result = Report(
        *sides,
        rows=rows,
        differences=differences,
        notices=version_notices(sides),
        events=operational_events(sides),
        deltas=usage_deltas(sides, comparable),
        simulated=simulated,
    )
    entries = (
        read_checks(checks_path, sides[1].conditions["git_sha"])
        if checks_path is not None
        else {}
    )
    for item in CHECKS:
        if item is None:
            result.checks += [(*v, None, None) for v in live_targets(result)]
        else:
            result.checks.append((item[1], *supplied(entries.get(item[0]))))
    return result


def table(head: tuple[str, ...], rows: list[tuple[object, ...]]) -> list[str]:
    lines = [head, ("---",) * len(head), *rows]
    return ["| " + " | ".join(str(c) for c in line) + " |" for line in lines] + [""]


def names(keys: list[str]) -> str:
    return ", ".join(keys) or "none"


def summary(result: Report) -> list[str]:
    lines = [
        "**Simulated** — modified copies of saved runs. Scores and timings are not"
        " live evidence."
        if result.simulated
        else "Built offline from saved runs.",
        "",
        f"Overall: **{result.overall}**. Comparable pairs: {result.comparable}/{SIZE}.",
        "",
        f"- Evidence gaps: {names(result.gaps)}",
        f"- Incomparable: {names(result.incomparable)}",
    ]
    if result.regressions is None:
        lines.append("- No regression claim: the run conditions differ materially.")
    elif result.regressions:
        lines.append(f"- Regressions: {names(result.regressions)}")
    elif not result.comparable:
        lines.append("- No regression claim: no pair has complete evidence.")
    elif result.gaps:
        lines.append(
            f"- Regressions: none among {result.comparable} comparable pairs."
            " The gaps prevent a verdict for the full suite."
        )
    else:
        lines.append("- Regressions: none across the full suite.")
    lines += [
        f"- Improved: {names(result.having('Improved'))}",
        f"- Blockers: {names(result.blockers)}",
        "",
        "The release owner decides acceptance. This report does not.",
        "",
    ]
    return lines + table(
        (
            "Run",
            "Completed",
            "Passed",
            "Failed",
            "Invalid",
            "Missing",
            "Retries",
            "Resumed",
        ),
        [
            (
                side.name.capitalize(),
                f"{side.completed}/{SIZE}",
                f"{side.passed}/{SIZE}",
                side.failed,
                side.invalid,
                side.missing,
                side.retries,
                names(side.resumed),
            )
            for side in result.sides
        ],
    )


def condition_lines(result: Report) -> list[str]:
    def known(side: Side, name: str):
        return side.conditions[name] or "unavailable"

    lines = ["## Conditions", ""]
    lines += table(
        ("Run", "Adapter", "Requested model", "Revision", "Dependency lock"),
        [
            (
                side.name.capitalize(),
                known(side, "adapter"),
                known(side, "requested_model_version"),
                known(side, "git_sha"),
                known(side, "lock_digest")[:12],
            )
            for side in result.sides
        ],
    )
    for side in result.sides:
        if side.gap:
            lines.append(f"- {side.name.capitalize()} not verifiable: {side.gap}.")
    if result.differences:
        changed = ", ".join(k.replace("_", " ") for k in result.differences)
        lines.append(
            f"- Material differences: {changed}. A changed result could come from"
            " these conditions, so pairs are incomparable."
        )
    options = [side.conditions["model_options"] for side in result.sides]
    if (
        None not in options
        and options[0] != options[1]
        and "model_options" not in result.differences
    ):
        lines.append(
            "- Equivalent options: the replacement states the text response modality,"
            " which is Gemini's default. The direct adapter disabled automatic function"
            " calling, which is inactive because no tools are sent."
        )
    lines += [
        (
            "- Expected transport differences: the direct adapter used a synchronous"
            " client kept between calls. The replacement uses an asynchronous client created"
            " for each call, so its call time includes client setup and a new connection."
        ),
        "",
    ]
    return lines


def case_lines(result: Report) -> list[str]:
    return [
        "## Cases",
        "",
        (
            "Wrong values are named by field only. Times and tokens read baseline →"
            " replacement, from the terminal attempt except elapsed time."
        ),
        "",
        *table(
            (
                "Case",
                "Expected",
                "Baseline",
                "Replacement",
                "Status",
                "Reasons",
                "Measurements",
            ),
            [
                (
                    r.case_id,
                    r.expectation,
                    r.baseline,
                    r.replacement,
                    r.status,
                    "; ".join(r.difference_reasons) or "none",
                    r.measurements,
                )
                for r in result.rows
            ],
        ),
    ]


def measurement_lines(result: Report) -> list[str]:
    rows = []
    for name, d in result.deltas.items():
        values = (
            (d.baseline, d.replacement, f"{d.replacement - d.baseline:+d}")
            if d.matched
            else ("unavailable",) * 3
        )
        rows.append((name, f"{d.matched}/{SIZE}", *values))
    return [
        "## Time and usage",
        "",
        (
            "Totals cover matched comparable pairs. Elapsed time adds each case's saved"
            " attempts, including completed pacing and retry waits. It excludes interrupted"
            " waits and downtime. Call time and tokens use the terminal attempt only. No"
            " speed or cost threshold applies."
        ),
        "",
        *table(("Metric", "Matched", "Baseline", "Replacement", "Change"), rows),
    ]


def event_lines(result: Report) -> list[str]:
    lines = ["## Operational events and versions", ""]
    counted = Counter(result.events)
    lines += [
        f"- {side} {key}: {reason.replace('_', ' ')} ×{n}, {state}"
        for (side, key, reason, state), n in counted.items()
    ] or ["- No operational failures."]
    lines += [
        f"- {side} {key}: returned model version {label}. Informational only."
        for side, key, label in result.notices
    ] or ["- Returned model versions: no change."]
    return [*lines, ""]


def attempt_lines(result: Report) -> list[str]:
    return [
        "## Attempts",
        "",
        *table(
            (
                "Run",
                "Case",
                "Attempt",
                "Session",
                "Result",
                "Call ms",
                "Elapsed ms",
                "Prompt",
                "Candidate",
            ),
            [
                (
                    side.name.capitalize(),
                    a.case_id,
                    a.sequence,
                    a.session,
                    a.reason.replace("_", " "),
                    a.call_ms,
                    a.elapsed_ms,
                    shown(a.prompt_tokens),
                    shown(a.candidate_tokens),
                )
                for side in result.sides
                for a in side.results.attempts
            ],
        ),
    ]


def check_lines(result: Report) -> list[str]:
    return [
        "## Checks and targets",
        "",
        (
            "Live targets come from the case records above. The other rows are supplied by"
            " the reviewer."
        ),
        "",
        *table(
            ("Check", "Status", "Reason", "Tests", "Evidence"),
            [
                (name, status, reason, "—" if n is None else n, evidence or "—")
                for name, status, reason, n, evidence in result.checks
            ],
        ),
    ]


def replay(result: Report):
    """Present the same sanitized outcomes as named Pydantic Evals cases."""
    from pydantic_evals import Case, Dataset
    from pydantic_evals.evaluators import (
        EvaluationReason,
        Evaluator,
        EvaluatorContext,
    )

    rows = {r.case_id: r for r in result.rows}

    class Saved(Evaluator[str, str, str]):
        def evaluate(self, ctx: EvaluatorContext[str, str, str]):
            row = rows[ctx.inputs]
            labels = {}
            for side in result.sides:
                outcome = side.verified.get(row.case_id)
                reasons = [
                    r.removeprefix(f"{side.name} ")
                    for r in row.difference_reasons
                    if r.startswith(f"{side.name} ")
                ]
                labels[side.name] = EvaluationReason(
                    value=outcome.status if outcome else "missing",
                    reason="; ".join(reasons) or None,
                )
            return labels

    dataset = Dataset[str, str, str](
        name="saved-comparison",
        cases=[
            Case(name=r.case_id, inputs=r.case_id, metadata=r.expectation)
            for r in result.rows
        ],
        evaluators=[Saved()],
    )
    return dataset.evaluate_sync(
        lambda key: rows[key].status, name="saved-comparison", progress=False
    )


def evals_lines(result: Report) -> list[str]:
    text = replay(result).render(
        width=160,
        include_metadata=True,
        include_output=True,
        include_durations=False,
        include_averages=False,
        include_reasons=True,
    )
    return [
        "## Pydantic Evals replay",
        "",
        "Saved outcomes only. No model was called, and replay timings are omitted.",
        "",
        "```text",
        *(line.rstrip() for line in text.splitlines()),
        "```",
        "",
    ]


def render(result: Report, *, evals: bool = False) -> str:
    lines = [
        "# Intake extraction comparison",
        "",
        *summary(result),
        *condition_lines(result),
        *case_lines(result),
        *measurement_lines(result),
        *event_lines(result),
        *check_lines(result),
        *attempt_lines(result),
        *(evals_lines(result) if evals else []),
    ]
    return "\n".join(lines).rstrip()


class Parser(argparse.ArgumentParser):
    def error(self, message: str):
        # The default message repeats the rejected argument.
        self.exit(2, "report: invalid arguments, see --help\n")


def main(argv: list[str] | None = None) -> int:
    parser = Parser(prog="evals.report", description=__doc__, allow_abbrev=False)
    parser.add_argument("--baseline", required=True, help="direct run ID")
    parser.add_argument("--replacement", required=True, help="Pydantic AI run ID")
    parser.add_argument("--checks", help="reviewer's checks JSON")
    parser.add_argument(
        "--evals", action="store_true", help="add the Pydantic Evals replay"
    )
    parser.add_argument(
        "--simulated", action="store_true", help="label modified copies"
    )
    args = parser.parse_args(argv)
    try:
        result = build(
            args.baseline, args.replacement, args.checks, simulated=args.simulated
        )
    except EvidenceError as exc:
        print(f"report: {exc}", file=sys.stderr)
        return 2
    print(render(result, evals=args.evals))
    return 0


if __name__ == "__main__":
    sys.exit(main())
