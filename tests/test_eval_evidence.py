import json
from unittest.mock import Mock

import pytest

from ai_sales_agent.adapters.gemini import Gemini, GeminiUnavailable
from ai_sales_agent.ports import InvalidExtraction
from evals import evidence
from evals.requests import EvaluationRequests
from evals.runner import cases, run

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
