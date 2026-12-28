import json
from unittest.mock import Mock

import httpx2
import pytest

from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.models import Context
from ai_sales_agent.ports import Unavailable
from evals.requests import EvaluationRequests, requests_per_minute
from evals.runner import cases, run

from .fakes import Wire, envelope, output
from .test_evaluation import scripted


def error(code, message="private", **details):
    return code, {"error": {"code": code, "message": message, **details}}


def client(wire, **kwargs):
    return Gemini("synthetic-key", "gemini-test", transport=wire, **kwargs)


def test_rate(monkeypatch):
    key = "EVAL_REQUESTS_PER_MINUTE"
    monkeypatch.delenv(key, raising=False)
    assert requests_per_minute() is None
    monkeypatch.setenv(key, "12")
    assert requests_per_minute() == 12
    for value in ("", "0", "-2", "1.5"):
        monkeypatch.setenv(key, value)
        with pytest.raises(ValueError, match=key):
            requests_per_minute()


@pytest.mark.parametrize(
    "rpm,expected",
    [(12, [0, 5, 10, 15, 23.25, 28.25]), (None, [0, 1.25, 3.5, 7.75, 16, 16])],
)
def test_pacing(rpm, expected):
    clock = Mock(return_value=0.0)

    def sleep(delay):
        clock.return_value += delay

    starts = []

    def generate(request):
        starts.append(clock())
        return error(503) if len(starts) <= 4 else envelope()

    requests = EvaluationRequests(
        client(Wire(generate)), rpm, clock, sleep, lambda: 0.25
    )
    for _ in range(2):
        requests.extract(Context(text="oi"))
    assert starts == expected


@pytest.mark.parametrize(
    "code,reason,count",
    [
        (503, "overload", 5),
        (429, "quota", 5),
        (504, "timeout", 5),
        (400, "unavailable", 1),
    ],
)
def test_attempt_limit(code, reason, count):
    wire = Wire(error(code))
    requests = EvaluationRequests(client(wire), None, sleep=lambda _: None)
    with pytest.raises(Unavailable) as exc:
        requests.extract(Context(text="oi"))
    assert str(exc.value) == reason
    assert len(wire.requests) == count


def test_daily_quota():
    quota = {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}
    wire = Wire(error(429, details=[{"violations": [quota]}]))
    report = run(EvaluationRequests(client(wire), 12))
    assert len(wire.requests) == 1
    assert not report.complete
    assert report.attempts[0].reason == "daily_quota"
    assert "private" not in report.model_dump_json()


def test_slow_attempt_counts_toward_spacing():
    clock = Mock(return_value=0.0)

    def generate(request):
        clock.return_value += 6
        return envelope()

    sleep = Mock()
    requests = EvaluationRequests(client(Wire(generate)), 12, clock, sleep)
    for _ in range(2):
        requests.extract(Context(text="oi"))
    sleep.assert_not_called()
    assert requests.starts == [0, 6]


def test_single_attempt_required():
    with pytest.raises(ValueError, match="single-attempt"):
        EvaluationRequests(client(Wire(), attempts=2), 12)


def test_live_factory_selects_the_only_adapter(monkeypatch):
    from ai_sales_agent.adapters import gemini
    from evals.test_live_extraction import live_client

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setenv("GEMINI_MAX_ATTEMPTS", "4")
    selected = live_client()
    assert type(selected) is Gemini and gemini.ADAPTER == "pydantic"
    assert selected.attempts == 1
    selected.transport = wire = Wire(error(503), envelope(output()))
    requests = EvaluationRequests(selected, None, sleep=lambda _: None)
    assert requests.extract(Context(text="oi")).raw == output()
    # The service's own allowance never multiplies a scheduled attempt.
    assert len(wire.requests) == len(requests.starts) == 2


def test_scheduled_transport(monkeypatch, caplog):
    now = Mock(return_value=0.0)
    starts = []
    replies = iter([503, 429, 200, *([504] * 5), 200, 200, 429])

    def advance(seconds):
        now.return_value += seconds

    async def send(self, request):
        starts.append(now())
        advance(0.5)
        code = next(replies)
        if code != 200:
            message = "private provider error"
            if len(starts) == 11:
                message += " daily quota"
            return httpx2.Response(
                code, json={"error": {"code": code, "message": message}}
            )
        if len(starts) == 3:
            body = envelope(scripted(cases[0]))
            body.update(
                modelVersion="gemini-test-001",
                usageMetadata={"promptTokenCount": 23, "candidatesTokenCount": 0},
            )
        else:
            body = envelope("private invalid text")
            if len(starts) == 9:
                body["candidates"][0].update(
                    finishReason="CONTINUATION", continuationToken="YWJj"
                )
            else:
                body.update(
                    modelVersion="private version\n",
                    usageMetadata={"promptTokenCount": 7},
                )
        body.update(responseId="private raw response")
        return httpx2.Response(code, json=body)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    live = Gemini.live("private-key", "gemini-test", 10, 1)
    requests = EvaluationRequests(live, 12, now, advance, lambda: 0.25)
    result = run(requests)
    assert (
        starts
        == requests.starts
        == [0, 5, 10, 15, 20, 25, 30, 38.75, 43.75, 48.75, 53.75]
    )
    assert [a.reason for a in result.attempts] == [
        "overload",
        "quota",
        "passed",
        *(["timeout"] * 5),
        "invalid_extraction",
        "invalid_extraction",
        "daily_quota",
    ]
    assert all(a.call_ms == 500 for a in result.attempts)
    assert (
        result.attempts[1].elapsed_ms == 5000 and result.outcomes[0].elapsed_ms == 10500
    )
    success = result.attempts[2]
    assert (
        success.prompt_tokens,
        success.candidate_tokens,
        success.returned_model_version,
    ) == (23, 0, "gemini-test-001")
    assert result.attempts[8].prompt_tokens is None
    assert result.attempts[9].returned_model_version is None
    assert (result.attempts[9].prompt_tokens, result.attempts[9].candidate_tokens) == (
        7,
        None,
    )
    assert not result.complete and result.passed == 1 and len(result.outcomes) == 3
    assert "private" not in caplog.text + result.model_dump_json()
    assert "uniformes" not in caplog.text + json.dumps(result.summary())
    assert "uniformes" in result.model_dump_json()
