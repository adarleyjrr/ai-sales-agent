import json
import os
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from ai_sales_agent.adapters.gemini import Gemini, GeminiUnavailable
from ai_sales_agent.models import Extraction
from ai_sales_agent.ports import InvalidExtraction
from evals import evidence, report
from evals.requests import EvaluationRequests
from evals.runner import cases, run, score

from .fakes import envelope, output
from .test_evaluation import Fixture, scripted

LAST = cases[-1]["id"]


@pytest.fixture
def manifest(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(evidence, "revision", lambda: "a" * 40)
    return evidence.manifest(
        "direct-test", Gemini("synthetic-key", "gemini-test"), None
    )


@pytest.fixture
def folder(manifest, tmp_path):
    return tmp_path / ".evals" / manifest.run_id


def collect(manifest, client, resume=False, **schedule):
    with evidence.capture(manifest, resume=resume) as capture:
        return run(
            EvaluationRequests(client, manifest.pacing.requests_per_minute, **schedule),
            capture,
        )


@pytest.mark.parametrize(
    "name", ["", ".", "..", "/tmp/a", "../foo", "a/b", "a b", "a\n", "x" * 100]
)
def test_unsafe_id(name, manifest):
    with pytest.raises(evidence.EvidenceError):
        evidence.manifest(name, Gemini("synthetic-key", "gemini-test"), None)


def test_exclusive_creation_and_writer(manifest, folder):
    with pytest.raises(evidence.EvidenceError), evidence.capture(manifest, resume=True):
        pytest.fail()
    with evidence.capture(manifest):
        original = (folder / "manifest.json").read_bytes()
        for resume in [False, True]:
            with (
                pytest.raises(evidence.EvidenceError),
                evidence.capture(manifest, resume=resume),
            ):
                pytest.fail()
    with pytest.raises(evidence.EvidenceError):
        collect(manifest, Fixture())
    assert (folder / "manifest.json").read_bytes() == original


def test_quota_resume_only_last(manifest, folder):
    first = collect(manifest, Fixture(**{LAST: GeminiUnavailable("daily_quota")}))
    assert not first.complete and len(first.outcomes) == first.passed == 24
    assert first.attempts[-1].reason == "daily_quota"
    client = Fixture()
    second = collect(manifest, client, resume=True)
    assert len(client.calls) == 1 and client.calls[0].text == cases[-1]["text"]
    assert second.outcomes[:-1] == first.outcomes and second.complete
    assert second.attempts[:-1] == first.attempts
    assert second.outcomes[-1].resumed and second.outcomes[-1].attempt_numbers == [1, 2]
    assert not any(o.resumed for o in second.outcomes[:-1])
    assert json.loads((folder / "results.json").read_text()) == second.model_dump(
        mode="json"
    )


def test_saved_failures_never_resume(manifest):
    result = collect(manifest, Fixture(uniforms=output(), aprons=InvalidExtraction()))
    assert result.complete and result.passed == 23
    client = Fixture()
    assert collect(manifest, client, resume=True) == result
    assert not client.calls


@pytest.mark.parametrize(
    "field,value",
    [
        ("requested_model_version", "gemini-other"),
        ("git_sha", "b" * 40),
        ("lock_digest", "1" * 64),
        ("prompt_digest", "2" * 64),
        ("suite_digest", "3" * 64),
        ("api", "v1"),
        ("limits", {"timeout_seconds": 20}),
        ("pacing", {"requests_per_minute": 2}),
    ],
)
def test_reject_changed_conditions_before_send(manifest, folder, field, value):
    collect(manifest, Fixture(uniforms=GeminiUnavailable("daily_quota")))
    original = (folder / "results.json").read_bytes()
    client = Fixture()
    changed = evidence.RunManifest.model_validate(
        manifest.model_dump() | {field: value}
    )
    with pytest.raises(evidence.EvidenceError, match=field):
        collect(changed, client, resume=True)
    assert not client.calls and (folder / "results.json").read_bytes() == original


@pytest.mark.parametrize(
    "edit",
    [
        lambda r: r["attempts"].pop(0),
        lambda r: r["outcomes"].pop(0),
        lambda r: r["outcomes"].append(r["outcomes"][0]),
        lambda r: r["attempts"].append(r["attempts"][0]),
        lambda r: r["outcomes"][0].update(case_id="foreign"),
        lambda r: r["attempts"][0].update(sequence=2),
        lambda r: r["outcomes"][0].update(elapsed_ms=99999),
        lambda r: r["outcomes"][0].update(extraction=output()),
        lambda r: r["outcomes"][0].update(invalid_output="validation"),
        lambda r: r["outcomes"][0]["extraction"]["changes"][1].pop("classification"),
        lambda r: r.update(passed=25),
    ],
)
def test_corrupt_history_cannot_resume(manifest, folder, edit):
    collect(manifest, Fixture(**{LAST: GeminiUnavailable("daily_quota")}))
    path = folder / "results.json"
    data = json.loads(path.read_text())
    edit(data)
    path.write_text(json.dumps(data))
    client = Fixture()
    with pytest.raises(evidence.EvidenceError, match="inconsistent"):
        collect(manifest, client, resume=True)
    assert not client.calls


@pytest.mark.parametrize("after", [False, True])
def test_interrupted_atomic_terminal_write(monkeypatch, manifest, folder, after):
    collect(manifest, Fixture(**{LAST: GeminiUnavailable("daily_quota")}))
    replace = evidence.os.replace

    def interrupt(src, dst):
        if after:
            replace(src, dst)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(evidence.os, "replace", interrupt)
        with pytest.raises(KeyboardInterrupt):
            collect(manifest, Fixture(**{LAST: output()}), resume=True)
    data = json.loads((folder / "results.json").read_text())
    assert len(data["attempts"]) == 25 + after and len(data["outcomes"]) == 24 + after
    client = Fixture()
    result = collect(manifest, client, resume=True)
    assert len(client.calls) == (0 if after else 1)
    assert result.complete and result.passed == (24 if after else 25)


@pytest.mark.parametrize("recover", [True, False])
def test_interrupted_wait_restarts_retries_and_excludes_downtime(manifest, recover):
    now = Mock(return_value=0.0)
    waits = []
    calls = []
    stop_after = 1 if recover else 3

    def sleep(delay):
        waits.append(delay)
        if len(calls) == stop_after:
            now.return_value += 0.5
            raise KeyboardInterrupt
        now.return_value += delay

    class Transient(Fixture):
        def extract(self, context, *, observation=None):
            if context.text != cases[-1]["text"]:
                return super().extract(context, observation=observation)
            calls.append(now())
            now.return_value += 2 if len(calls) <= stop_after else 3
            if len(calls) <= stop_after or not recover:
                raise GeminiUnavailable("quota")
            return super().extract(context, observation=observation)

    schedule: dict = {"clock": now, "sleep": sleep, "jitter": lambda: 0.25}
    client = Transient()
    with pytest.raises(KeyboardInterrupt):
        collect(manifest, client, **schedule)
    assert len(calls) == stop_after
    now.return_value += 86400
    waits.clear()
    result = collect(manifest, client, resume=True, **schedule)
    history = [a for a in result.attempts if a.case_id == LAST]
    if recover:
        assert result.complete and result.outcomes[-1].elapsed_ms == 5000
        assert [a.call_ms for a in history] == [2000, 3000]
    else:
        assert not result.complete and len(history) == 8
        assert [a.session for a in history] == [1] * 3 + [2] * 5
        assert waits[-4:] == [1.25, 2.25, 4.25, 8.25]
        assert [a.elapsed_ms for a in history] == [
            2000,
            3250,
            4250,
            3000,
            4250,
            5250,
            7250,
            11250,
        ]


def test_version_changes_do_not_reopen_completed_cases(manifest, folder):
    collect(manifest, Fixture(**{LAST: GeminiUnavailable("daily_quota")}))
    path = folder / "results.json"
    data = json.loads(path.read_text())
    data["attempts"][0]["returned_model_version"] = "gemini-original"
    data["attempts"][-1]["returned_model_version"] = "gemini-updated"
    path.write_text(json.dumps(data))
    client = Fixture()
    result = collect(manifest, client, resume=True)
    assert len(client.calls) == 1 and result.complete
    assert result.attempts[0].returned_model_version == "gemini-original"
    assert result.attempts[-2].returned_model_version == "gemini-updated"
    assert result.attempts[-1].returned_model_version is None


@pytest.mark.parametrize("failure", ["daily_quota", "discrepancy", None])
def test_live_entry_point(monkeypatch, manifest, tmp_path, capsys, failure):
    import httpx2

    from evals import test_live_extraction as live

    monkeypatch.setenv("GEMINI_API_KEY", "private-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    for key in ("EVAL_RUN_ID", "EVAL_RESUME", "EVAL_REQUESTS_PER_MINUTE"):
        monkeypatch.delenv(key, raising=False)
    sent = []

    async def send(self, request):
        case = cases[len(sent)]
        sent.append(case["id"])
        if failure == "daily_quota" and len(sent) == 25:
            return httpx2.Response(
                429, json={"error": {"code": 429, "message": "daily quota private"}}
            )
        raw = (
            output() if failure == "discrepancy" and len(sent) == 1 else scripted(case)
        )
        return httpx2.Response(200, json=envelope(raw))

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    if failure:
        with pytest.raises(pytest.fail.Exception):
            live.test_live()
    else:
        live.test_live()
    assert sent == manifest.ordered_ids
    (folder,) = list((tmp_path / ".evals").iterdir())
    stdout = capsys.readouterr().out
    assert (
        folder.name in stdout and "private" not in stdout and "uniformes" not in stdout
    )
    assert json.loads((folder / "manifest.json").read_text())["adapter"] == "pydantic"
    data = json.loads((folder / "results.json").read_text())
    assert len(data["outcomes"]) == (24 if failure == "daily_quota" else 25)

    def traced_cases():
        spans = json.loads((folder / "trace.json").read_text())["spans"]
        assert "uniformes" not in str(spans) and "private" not in str(spans)
        return [s["case_id"] for s in spans if s["stage"] == "case"]

    assert traced_cases() == manifest.ordered_ids
    resumed = [LAST] if failure == "daily_quota" else []
    monkeypatch.setenv("EVAL_RUN_ID", folder.name)
    monkeypatch.setenv("EVAL_RESUME", "1")
    if failure == "daily_quota":
        sent.pop()
        failure = None
    if failure:
        with pytest.raises(pytest.fail.Exception):
            live.test_live()
    else:
        live.test_live()
    assert sent == manifest.ordered_ids
    # A resumed session adds its spans to those already saved.
    assert traced_cases() == [*manifest.ordered_ids, *resumed]


def test_dirty_checkout_rejected(monkeypatch):
    def git(args, **kwargs):
        return " M evals/runner.py" if "status" in args else "a" * 40

    monkeypatch.setattr(evidence.subprocess, "check_output", git)
    with pytest.raises(evidence.EvidenceError, match="clean"):
        evidence.revision()


def test_manifest_cannot_coerce_changed_option(manifest, folder):
    collect(manifest, Fixture(uniforms=GeminiUnavailable("daily_quota")))
    path = folder / "manifest.json"
    data = json.loads(path.read_text())
    data["model_options"]["response_modalities"] = [1]
    path.write_text(json.dumps(data))
    client = Fixture()
    with pytest.raises(evidence.EvidenceError):
        collect(manifest, client, resume=True)
    assert not client.calls


DIRECT_OPTIONS = {
    "response_mime_type": "application/json",
    "automatic_function_calling": {"disable": True},
}


class Measured(Fixture):
    def extract(self, context, *, observation=None):
        completion = super().extract(context, observation=observation)
        assert observation is not None
        observation.returned_model_version = "gemini-test-001"
        return completion.model_copy(update={"input_tokens": 100, "output_tokens": 10})


@pytest.fixture(scope="module")
def originals(tmp_path_factory):
    """Two complete passing runs. Scenarios edit copies, never these files."""
    root = tmp_path_factory.mktemp("runs")
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(root)
        patch.setattr(evidence, "revision", lambda: "b" * 40)
        replacement = evidence.manifest(
            "new", Gemini("synthetic-key", "gemini-test"), None
        )
        baseline = replacement.model_copy(
            update={
                "run_id": "old",
                "adapter": "direct",
                "git_sha": "a" * 40,
                "model_options": DIRECT_OPTIONS,
            }
        )
        for conditions in (baseline, replacement):
            assert collect(conditions, Measured()).passed == 25
    files = {p: p.read_bytes() for p in root.rglob("*.json")}
    assert len(files) == 4
    yield root
    assert files == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


class Runs:
    def __init__(self, folder, capsys):
        self.folder = folder
        self.capsys = capsys

    def edit(self, run, name="results"):
        return Edit(self.folder / ".evals" / run / f"{name}.json")

    def build(self, checks=None):
        return report.build("old", "new", checks)

    def cli(self, *extra, baseline="old", replacement="new"):
        code = report.main(
            ["--baseline", baseline, "--replacement", replacement, *extra]
        )
        return code, *self.capsys.readouterr()

    def rejected(self, *words, **kwargs):
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        code, out, err = self.cli(**kwargs)
        assert code == 2 and not out
        assert all(word in err for word in words), err
        assert before == {
            p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()
        }
        return err


class Edit:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.data = json.loads(self.path.read_text())
        return self.data

    def __exit__(self, *_):
        self.path.write_text(json.dumps(self.data))


@pytest.fixture
def runs(originals, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "copy"
    shutil.copytree(originals, folder)
    monkeypatch.chdir(folder)
    return Runs(folder, capsys)


def drop(data, key, *parts):
    for part in parts or ("attempts", "outcomes"):
        data[part] = [r for r in data[part] if r["case_id"] != key]


def rescore(data, key, raw):
    """Replace an outcome consistently, as the original scorer would record it."""
    case = next(c for c in cases if c["id"] == key)
    outcome = next(o for o in data["outcomes"] if o["case_id"] == key)
    attempt = [a for a in data["attempts"] if a["case_id"] == key][-1]
    if raw is None:
        outcome.update(
            status="invalid_extraction",
            extraction=None,
            invalid_output="validation",
            mismatch={},
            unsupported=[],
        )
    else:
        extraction = Extraction.model_validate(raw)
        status, mismatch, unsupported = score(case, extraction)
        outcome.update(
            status=status,
            extraction=raw,
            mismatch=mismatch,
            unsupported=unsupported,
        )
    attempt["reason"] = outcome["status"]


def row(result, key):
    return next(r for r in result.rows if r.case_id == key)


def replaced(value, field="value"):
    raw = scripted(cases[0])
    raw["changes"][1][field] = value
    raw["changes"][1]["evidence"] = "cinquenta"
    return raw


def test_complete_runs_compare_every_case(runs):
    result = runs.build()
    assert [r.case_id for r in result.rows] == [c["id"] for c in cases]
    assert {r.status for r in result.rows} == {"Both passed"}
    assert result.overall == "Complete" and result.regressions == []
    assert result.comparable == 25 and not result.incomparable
    for side in (result.baseline, result.replacement):
        assert (side.completed, side.passed, side.failed, side.missing) == (
            25,
            25,
            0,
            0,
        )
    code, out, err = runs.cli()
    assert code == 0 and not err
    # Explicit text output is Gemini's default, so it is disclosed, not material.
    assert "response modality" in out.lower()
    # Generating a report never accepts the migration.
    assert "release owner" in out


def test_missing_case_is_a_gap_not_a_failure(runs):
    with runs.edit("old") as data:
        drop(data, "destination")
    result = runs.build()
    assert result.overall == "Incomplete" and result.regressions == []
    assert (result.baseline.completed, result.baseline.missing) == (24, 1)
    assert result.baseline.failed == 0 and result.replacement.passed == 25
    assert row(result, "destination").status == "Incomplete"
    assert result.comparable == 24
    out = runs.cli()[1]
    assert "24/25" in out and "25/25" in out and "no attempt recorded" in out


def test_gap_reports_the_last_operational_reason(runs):
    with runs.edit("old") as data:
        data["outcomes"].pop()
        data["attempts"][-1]["reason"] = "daily_quota"
    result = runs.build()
    reasons = " ".join(row(result, LAST).difference_reasons)
    assert result.baseline.missing == 1 and "daily quota" in reasons
    assert ("baseline", LAST, "daily_quota", "outstanding") in result.events


@pytest.mark.parametrize("part", ["attempts", "outcomes"])
@pytest.mark.parametrize("run", ["old", "new"])
@pytest.mark.parametrize("scorer", ["available", "unavailable"])
def test_half_a_terminal_record_is_rejected(runs, part, run, scorer):
    if scorer == "unavailable":
        with runs.edit(run, "manifest") as data:
            data["scorer_version"] = "0" * 64
    with runs.edit(run) as data:
        drop(data, "destination", part)
    runs.rejected("inconsistent", "destination")


@pytest.mark.parametrize(
    "raw, words",
    [
        (replaced(70), ["quantity: value mismatch"]),
        (None, ["invalid extraction", "validation"]),
    ],
)
def test_one_changed_result_is_one_explained_regression(runs, raw, words):
    with runs.edit("new") as data:
        rescore(data, "uniforms", raw)
    result = runs.build()
    assert result.overall == "Complete" and result.regressions == ["uniforms"]
    assert row(result, "uniforms").status == "Regression"
    assert (result.replacement.completed, result.replacement.failed) == (25, 1)
    assert result.replacement.invalid == (raw is None)
    out = runs.cli()[1]
    assert all(word in out for word in words)
    # Neither the expected nor the observed value is printed.
    line = next(x for x in out.splitlines() if x.startswith("| uniforms "))
    assert "70" not in line and "50" not in line and "uniformes" not in out


def test_gap_and_regression_are_both_visible(runs):
    with runs.edit("old") as data:
        drop(data, "destination")
    with runs.edit("new") as data:
        rescore(data, "uniforms", replaced(70))
    result = runs.build()
    assert result.overall == "Incomplete" and result.regressions == ["uniforms"]
    out = runs.cli()[1]
    # The gap comes first, and the regression is still named.
    assert out.index("destination") < out.index("uniforms")
    assert "Regressions: uniforms" in out


def test_other_pair_statuses_and_both_failures(runs):
    with runs.edit("old") as data:
        rescore(data, "uniforms", replaced(70))
        rescore(data, "aprons", output())
    with runs.edit("new") as data:
        rescore(data, "aprons", None)
    result = runs.build()
    assert row(result, "uniforms").status == "Improved"
    assert row(result, "aprons").status == "Both failed"
    assert result.regressions == [] and result.overall == "Complete"
    reasons = " ".join(row(result, "aprons").difference_reasons)
    assert "product: missing" in reasons and "invalid" in reasons


@pytest.mark.parametrize(
    "field, value",
    [
        ("requested_model_version", "gemini-other"),
        ("api", "v1"),
        ("prompt_digest", "1" * 64),
        ("prompt_version", "intake-11"),
        ("context_encoder_digest", "1" * 64),
        ("schema_digest", "1" * 64),
        ("limits", {"timeout_seconds": 20}),
        ("pacing", {"requests_per_minute": 3}),
        ("model_options", DIRECT_OPTIONS | {"response_modalities": ["IMAGE"]}),
        ("model_options", DIRECT_OPTIONS | {"automatic_function_calling": {}}),
    ],
)
def test_material_differences_prevent_regression_claims(runs, field, value):
    with runs.edit("old", "manifest") as data:
        data[field] = value
    with runs.edit("new") as data:
        rescore(data, "uniforms", replaced(70))
    result = runs.build()
    assert result.differences == [field]
    assert {r.status for r in result.rows} == {"Incomparable"}
    assert result.overall == "Incomparable" and result.regressions is None
    assert result.comparable == 0 and len(result.incomparable) == 25
    # Individual outcomes keep their own totals.
    assert (result.baseline.passed, result.replacement.passed) == (25, 24)
    out = runs.cli()[1]
    assert "No regression claim" in out and field.replace("_", " ") in out

    with runs.edit("old") as data:
        drop(data, "destination")
    result = runs.build()
    assert result.overall == "Incomplete" and result.regressions is None
    assert len(result.incomparable) == 24
    assert row(result, "destination").status == "Incomplete"


@pytest.mark.parametrize("run", ["old", "new"])
@pytest.mark.parametrize("version", ["gemini-test-002", None])
def test_returned_versions_only_add_notices(runs, run, version):
    with runs.edit("new") as data:
        rescore(data, "uniforms", replaced(70))
    clean = runs.build()
    assert not clean.notices
    with runs.edit(run) as data:
        data["attempts"][0]["returned_model_version"] = version
    result = runs.build()
    label = "unavailable" if version is None else "changed"
    side = "baseline" if run == "old" else "replacement"
    assert result.notices == [(side, "uniforms", label)]
    assert [r.status for r in result.rows] == [r.status for r in clean.rows]
    assert (result.overall, result.regressions, result.comparable) == (
        clean.overall,
        clean.regressions,
        clean.comparable,
    )


def test_identical_mismatches_render_distinct_signals(runs):
    rendered = []
    for raw in (output(answer="no", intent="reject_summary"), output()):
        with runs.edit("new") as data:
            rescore(data, "approve-summary", raw)
        cell = row(runs.build(), "approve-summary").replacement
        assert cell in runs.cli()[1]
        rendered.append(cell)
    assert "reject_summary" in rendered[0] and "reject_summary" not in rendered[1]
    assert rendered[0] != rendered[1]


def test_both_error_directions(runs):
    question = "O tecido dos uniformes é antialérgico?"
    for key, raw, words in [
        ("phone-withdrawal", output(), {"incorrect rejection"}),
        (
            "minimum-yes",
            output(answer="yes", intent="approve_summary"),
            {"incorrect acceptance"},
        ),
        (
            "approve-summary",
            output(answer="no", intent="reject_summary"),
            {"incorrect acceptance", "incorrect rejection"},
        ),
        ("product-question", output(), {"incorrect rejection"}),
        (
            "product-question",
            output(questions=[question], intent="request_person"),
            {"incorrect acceptance"},
        ),
    ]:
        with runs.edit("new") as data:
            rescore(data, key, raw)
        reasons = " ".join(row(runs.build(), key).difference_reasons)
        found = {
            w for w in ("incorrect acceptance", "incorrect rejection") if w in reasons
        }
        assert found == words, key
        assert question not in runs.cli()[1]


def retry(data, key, *failures, elapsed=1000):
    """Add recovered transient failures before a terminal attempt."""
    index = next(i for i, a in enumerate(data["attempts"]) if a["case_id"] == key)
    terminal = data["attempts"][index]
    history = [
        terminal
        | {
            "sequence": n,
            "reason": reason,
            "elapsed_ms": elapsed,
            "call_ms": elapsed,
            "prompt_tokens": 999,
            "candidate_tokens": 999,
        }
        for n, reason in enumerate(failures, 1)
    ]
    terminal["sequence"] = len(failures) + 1
    data["attempts"][index:index] = history
    outcome = next(o for o in data["outcomes"] if o["case_id"] == key)
    outcome["attempt_numbers"] = list(range(1, len(failures) + 2))
    outcome["elapsed_ms"] = terminal["elapsed_ms"] + elapsed * len(failures)


def test_usage_compares_terminal_attempts_per_counter(runs):
    keep = ["uniforms", "aprons"]
    for side in ("old", "new"):
        with runs.edit(side) as data:
            for key in [c["id"] for c in cases if c["id"] not in keep]:
                drop(data, key)
    with runs.edit("old") as data:
        retry(data, "uniforms", "overload", "quota")
        data["attempts"][2].update(prompt_tokens=100, candidate_tokens=0)
    with runs.edit("new") as data:
        data["attempts"][0].update(prompt_tokens=90, candidate_tokens=5)
        data["attempts"][1].update(prompt_tokens=None, candidate_tokens=7)
    result = runs.build()
    prompt, candidate = (
        result.deltas["Prompt tokens"],
        result.deltas["Candidate tokens"],
    )
    assert (prompt.matched, prompt.baseline, prompt.replacement) == (1, 100, 90)
    # A measured zero counts. Retried attempts do not.
    assert (candidate.matched, candidate.baseline, candidate.replacement) == (2, 10, 12)
    assert result.baseline.retries == 2 and result.replacement.retries == 0
    assert ("baseline", "uniforms", "overload", "recovered") in result.events
    with runs.edit("new") as data:
        for attempt in data["attempts"]:
            attempt["prompt_tokens"] = None
    out = runs.cli()[1]
    line = next(x for x in out.splitlines() if x.startswith("| Prompt tokens"))
    assert "0/25" in line and "unavailable" in line
    assert "999" not in line


def test_elapsed_and_call_time_are_separate(runs):
    with runs.edit("old") as data:
        retry(data, "uniforms", "overload", elapsed=3000)
        data["attempts"][1].update(call_ms=200, elapsed_ms=1200)
        data["outcomes"][0]["elapsed_ms"] = 4200
    result = runs.build()
    elapsed, call = result.deltas["Elapsed ms"], result.deltas["Model call ms"]
    assert elapsed.matched == call.matched == 25
    others = sum(o["elapsed_ms"] for o in runs_data(runs, "old")["outcomes"][1:])
    calls = sum(a["call_ms"] for a in runs_data(runs, "old")["attempts"][2:])
    assert elapsed.baseline == 4200 + others and call.baseline == 200 + calls
    out = runs.cli()[1]
    assert "interrupted waits" in out and "downtime" in out


def runs_data(runs, run):
    return json.loads((runs.folder / ".evals" / run / "results.json").read_text())


def test_resumed_cases_are_identified(runs):
    with runs.edit("old") as data:
        data["attempts"][-1]["session"] = 2
        data["outcomes"][-1]["resumed"] = True
    result = runs.build()
    assert result.baseline.resumed == [LAST] and not result.replacement.resumed
    assert "resumed" in row(result, LAST).baseline


def checks_file(runs, **changes):
    names = {
        "intake": 60,
        "offline": 400,
        "sequences": 1,
        "privacy": None,
        "trace": None,
        "measurements": None,
        "reproduction": None,
        "evals": None,
        "integration": 5,
    }
    data = {
        "replacement_sha": "b" * 40,
        "checks": [
            {
                "name": name,
                "status": "passed",
                "count": count,
                "reason": "verified",
                "evidence": ".evals/review.md",
            }
            for name, count in names.items()
        ],
    }
    for name, change_ in changes.items():
        (entry,) = [c for c in data["checks"] if c["name"] == name]
        entry.update(change_)
    path = runs.folder / "checks.json"
    path.write_text(json.dumps(data))
    return path


def verdicts(result):
    return {name: (status, reason) for name, status, reason, *_ in result.checks}


def test_checks_are_separate_from_live_targets(runs):
    result = runs.build()
    found = verdicts(result)
    assert found["Offline checks"] == ("missing evidence", "not supplied")
    live = [
        "Baseline completeness",
        "Replacement 25/25",
        "Full comparability",
        "Zero regressions",
    ]
    assert all(found[name][0] == "passed" for name in live)
    assert set(result.blockers) == set(found) - set(live)

    result = runs.build(checks_file(runs))
    assert all(status == "passed" for status, _ in verdicts(result).values())
    assert not result.blockers

    path = checks_file(
        runs,
        intake={"status": "failed", "reason": "assertion", "count": 3},
        offline={"count": 0},
        sequences={"status": "missing evidence", "reason": "skipped", "count": None},
        privacy={"evidence": None},
        integration={"status": "missing evidence", "reason": "blocked", "count": None},
    )
    found = verdicts(runs.build(path))
    assert found["Intake acceptance"] == ("failed", "assertion")
    assert found["Offline checks"] == ("missing evidence", "empty")
    assert found["Sequence invariants"] == ("missing evidence", "skipped")
    assert found["Privacy review"] == ("missing evidence", "unavailable")
    assert found["PostgreSQL integration"] == ("missing evidence", "blocked")
    code, out, _ = runs.cli("--checks", str(path))
    assert code == 0 and "Blockers" in out


def test_targets_follow_case_records(runs):
    with runs.edit("new") as data:
        rescore(data, "uniforms", None)
    found = verdicts(runs.build(checks_file(runs)))
    assert found["Replacement 25/25"][0] == found["Zero regressions"][0] == "failed"
    with runs.edit("new") as data:
        rescore(data, "uniforms", scripted(cases[0]))
        data["outcomes"][0]["invalid_output"] = None
        drop(data, LAST)
    found = verdicts(runs.build(checks_file(runs)))
    assert found["Replacement 25/25"][0] == "missing evidence"
    assert found["Zero regressions"][0] == "missing evidence"
    assert found["Baseline completeness"][0] == "passed"


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d.update(replacement_sha="a" * 40),
        lambda d: d["checks"].append(d["checks"][0]),
        lambda d: d["checks"][0].update(name="live"),
        lambda d: d["checks"][0].update(name="private label"),
        lambda d: d["checks"][0].update(reason="private reason"),
        lambda d: d["checks"][0].update(reason="skipped"),
        lambda d: d["checks"][0].update(status="failed"),
        lambda d: d["checks"][0].update(count="7"),
        lambda d: d["checks"][0].update(count=-1),
        lambda d: d["checks"][0].update(evidence="/private/path"),
        lambda d: d["checks"][0].update(evidence="../private"),
        lambda d: d["checks"][0].update(evidence="private | row"),
        lambda d: d["checks"][0].update(private="private"),
        lambda d: d.update(targets={"private": True}),
    ],
)
def test_contradictory_checks_are_rejected(runs, edit):
    path = checks_file(runs)
    with Edit(path) as data:
        edit(data)
    code, out, err = runs.cli("--checks", str(path))
    assert code == 2 and not out and "checks" in err and "private" not in err


@pytest.mark.parametrize("name", ["../old", "/tmp/private", "private name", "", "gone"])
def test_unsafe_or_absent_run_is_not_echoed(runs, name):
    err = runs.rejected(baseline=name)
    assert not name or name not in err


def test_reversed_or_repeated_runs_are_rejected(runs):
    runs.rejected("adapter", baseline="new", replacement="old")
    runs.rejected("adapter", replacement="old")
    with pytest.raises(SystemExit) as exc:
        report.main(["--private-option"])
    assert exc.value.code == 2 and "private" not in runs.capsys.readouterr().err


@pytest.mark.parametrize(
    "name, edit",
    [
        ("manifest", lambda d: d.update(run_id="private")),
        ("manifest", lambda d: d.update(git_sha="private")),
        ("manifest", lambda d: d.update(git_sha="a" * 40)),
        ("manifest", lambda d: d.update(private="private")),
        ("manifest", lambda d: d.update(requested_model_version="private model")),
        ("manifest", lambda d: d["ordered_ids"].reverse()),
        ("manifest", lambda d: d["ordered_ids"].pop()),
        ("manifest", lambda d: d["ordered_ids"].__setitem__(0, "private")),
        ("results", lambda d: d.update(passed=25)),
        ("results", lambda d: d["attempts"][0].update(reason="private")),
        ("results", lambda d: d["attempts"][0].update(case_id="private")),
        ("results", lambda d: d["attempts"][0].update(error="private")),
        ("results", lambda d: d["outcomes"][0].update(mismatch={"private": []})),
        ("results", lambda d: d["outcomes"][0].update(unsupported=["private"])),
        ("results", lambda d: d["outcomes"][0].update(invalid_output="private")),
        ("results", lambda d: d["outcomes"][0].update(extraction=None)),
        ("results", lambda d: d["attempts"].append("private")),
    ],
)
def test_untrusted_records_are_rejected_without_echo(runs, name, edit):
    with runs.edit("new", name) as data:
        edit(data)
    assert "private" not in runs.rejected("replacement")


@pytest.mark.parametrize("text", ['{"private": ', "[]", '"private"', '{"a":1,"a":2}'])
@pytest.mark.parametrize("name", ["manifest", "results"])
def test_malformed_files_are_rejected_without_echo(runs, name, text):
    (runs.folder / ".evals" / "new" / f"{name}.json").write_text(text)
    assert "private" not in runs.rejected("replacement")


def test_linked_evidence_is_rejected(runs, originals):
    path = runs.folder / ".evals" / "new"
    shutil.rmtree(path)
    path.symlink_to(originals / ".evals" / "new")
    runs.rejected("replacement")


@pytest.mark.parametrize(
    "field, reason",
    [
        *((name, "missing provenance") for name in evidence.RunManifest.model_fields),
        ("suite", "original suite unavailable"),
        ("scorer", "original scorer unavailable"),
    ],
)
def test_unavailable_evidence_is_a_gap_for_that_side(runs, field, reason):
    with runs.edit("old", "manifest") as data:
        if field == "suite":
            data["suite_digest"] = "1" * 64
        elif field == "scorer":
            data["scorer_version"] = "1" * 64
        else:
            del data[field]
    with runs.edit("new") as data:
        rescore(data, "uniforms", replaced(70))
    result = runs.build()
    assert result.overall == "Incomplete" and result.comparable == 0
    assert (result.baseline.completed, result.baseline.missing) == (0, 25)
    # The other side is still verified and keeps its own totals.
    assert (result.replacement.passed, result.replacement.failed) == (24, 1)
    assert not result.regressions
    assert {r.status for r in result.rows} == {"Incomplete"}
    code, out, _ = runs.cli()
    assert code == 0 and reason in out and "No regression claim" in out
    assert verdicts(result)["Zero regressions"][0] == "missing evidence"


def test_missing_results_file_is_a_gap(runs):
    (runs.folder / ".evals" / "old" / "results.json").unlink()
    result = runs.build()
    assert result.overall == "Incomplete" and result.baseline.missing == 25
    assert "results unavailable" in runs.cli()[1]


def test_saved_score_must_match_the_original_scorer(runs):
    with runs.edit("new") as data:
        outcome = next(o for o in data["outcomes"] if o["case_id"] == "approve-summary")
        outcome["extraction"] = output(answer="no", intent="reject_summary")
    runs.rejected("inconsistent score", "approve-summary")


def test_saved_extraction_must_be_supported_by_its_case(runs):
    with runs.edit("new") as data:
        change_ = data["outcomes"][0]["extraction"]["changes"][0]
        change_["evidence"] = "private evidence"
    assert "private" not in runs.rejected("inconsistent score", "uniforms")


def isolated(runs, tmp_path):
    """Run a fresh process from a source copy, so no fixture is cached."""
    source = tmp_path / "source"
    for name in ("src", "evals"):
        shutil.copytree(
            evidence.ROOT / name,
            source / name,
            ignore=shutil.ignore_patterns("__pycache__", "cases.json"),
        )
    shutil.copytree(runs.folder / ".evals", source / ".evals")
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "evals.report",
            "--baseline",
            "old",
            "--replacement",
            "new",
        ],
        cwd=source,
        env={"PYTHONPATH": "src", "PATH": os.environ["PATH"]},
        capture_output=True,
        text=True,
        check=False,
    )


def test_absent_fixture_still_lists_every_case(runs, tmp_path):
    done = isolated(runs, tmp_path)
    assert done.returncode == 0, done.stderr
    listed = [
        line.split("|")[1].strip()
        for line in done.stdout.splitlines()
        if line.startswith("| ") and "| Incomplete |" in line
    ]
    assert listed == [c["id"] for c in cases]
    assert "**Incomplete**" in done.stdout
    assert done.stdout.count("expectation unavailable") == 25
    assert done.stdout.count("0/25") >= 2 and "No regression claim" in done.stdout
    assert "original suite unavailable" in done.stdout


def test_absent_fixture_rejects_conflicting_lists(runs, tmp_path):
    with runs.edit("new", "manifest") as data:
        data["ordered_ids"][0] = "private"
    with runs.edit("new") as data:
        for part in ("attempts", "outcomes"):
            data[part][0]["case_id"] = "private"
    done = isolated(runs, tmp_path)
    assert done.returncode == 2 and not done.stdout
    assert "case IDs" in done.stderr and "private" not in done.stderr
    assert "Traceback" not in done.stderr


def test_report_contains_no_case_content(runs):
    with runs.edit("new") as data:
        for case in cases:
            rescore(data, case["id"], output() if case["expected"] else None)
    for flags in ([], ["--evals"], ["--simulated"]):
        code, out, err = runs.cli(*flags)
        assert code == 0 and not err
        for case in cases:
            for text in [case["text"], *case.get("questions", [])]:
                # "Sim" and "Campinas" would also be found inside other words.
                assert len(text) < 9 or text not in out
        for value in ("uniformes", "Campinas", "Santos", "André", "00123", "cozinha"):
            assert value not in out


def test_simulated_copies_are_labelled_and_claim_no_target(runs):
    out = runs.cli("--simulated")[1]
    assert "Simulated" in out.splitlines()[2]
    result = report.build("old", "new", None, simulated=True)
    found = verdicts(result)
    assert found["Replacement 25/25"] == ("missing evidence", "simulated copy")
    assert found["Zero regressions"] == ("missing evidence", "simulated copy")


def test_evals_replay_names_cases_reasons_and_gaps(runs, monkeypatch):
    def offline(*_):
        raise AssertionError("network access")

    monkeypatch.setattr("socket.socket.connect", offline)
    with runs.edit("old") as data:
        drop(data, "destination")
    with runs.edit("new") as data:
        rescore(data, "uniforms", replaced(70))
        rescore(data, "aprons", None)
    result = runs.build()
    replays = [report.replay(result) for _ in range(2)]
    found = [
        {
            c.name: {k: (v.value, v.reason) for k, v in c.labels.items()}
            for c in replay.cases
        }
        for replay in replays
    ]
    assert found[0] == found[1] and list(found[0]) == [c["id"] for c in cases]
    assert not any(replay.failures for replay in replays)
    labels = found[0]
    assert labels["uniforms"]["replacement"] == (
        "discrepancy",
        "quantity: value mismatch",
    )
    assert labels["aprons"]["replacement"] == (
        "invalid_extraction",
        "invalid extraction (validation)",
    )
    # A gap has its own label. It is neither a pass nor a failure.
    assert labels["destination"] == {
        "baseline": ("missing", "no attempt recorded"),
        "replacement": ("passed", None),
    }
    # The replay adds a section and leaves the report itself unchanged.
    plain, full = runs.cli()[1], runs.cli("--evals")[1]
    assert full.startswith(plain.rstrip()) and "Duration" not in full


def test_checks_need_a_known_replacement_revision(runs):
    path = checks_file(runs)
    with runs.edit("new", "manifest") as data:
        del data["git_sha"]
    code, out, err = runs.cli("--checks", str(path))
    assert code == 2 and not out and "checks" in err


def test_unmatched_checks_file_is_not_echoed(runs):
    code, out, err = runs.cli("--checks", "/private/checks-file")
    assert code == 2 and not out and "private" not in err


def test_absent_fixture_needs_both_lists(runs, tmp_path):
    with runs.edit("new", "manifest") as data:
        del data["ordered_ids"]
    done = isolated(runs, tmp_path)
    assert done.returncode == 2 and not done.stdout
    assert "case IDs" in done.stderr and "Traceback" not in done.stderr
