import json
from unittest.mock import Mock

import httpx2
import pytest
from google.genai.errors import APIError

from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.models import Context
from ai_sales_agent.ports import Unavailable
from evals.requests import EvaluationRequests, requests_per_minute
from evals.runner import cases, run

from .test_gemini import response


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

    def generate(**kwargs):
        starts.append(clock())
        if len(starts) <= 4:
            raise APIError(503, {"error": {"message": "private"}})
        return response()

    sdk = Mock()
    sdk.models.generate_content.side_effect = generate
    requests = EvaluationRequests(Gemini(sdk, "test"), rpm, clock, sleep, lambda: 0.25)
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
    sdk = Mock()
    sdk.models.generate_content.side_effect = APIError(
        code, {"error": {"message": "private"}}
    )
    requests = EvaluationRequests(Gemini(sdk, "test"), None, sleep=lambda _: None)
    with pytest.raises(Unavailable) as exc:
        requests.extract(Context(text="oi"))
    assert str(exc.value) == reason
    assert sdk.models.generate_content.call_count == count


def test_daily_quota():
    sdk = Mock()
    sdk.models.generate_content.side_effect = APIError(
        429,
        {
            "error": {
                "message": "private",
                "details": [
                    {
                        "violations": [
                            {
                                "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
                            }
                        ]
                    }
                ],
            }
        },
    )
    report = run(EvaluationRequests(Gemini(sdk, "test"), 12))
    assert sdk.models.generate_content.call_count == 1
    assert not report.complete
    assert report.attempts[0].reason == "daily_quota"
    assert "private" not in report.model_dump_json()


def test_slow_attempt_counts_toward_spacing():
    clock = Mock(return_value=0.0)
    sdk = Mock()

    def generate(**kwargs):
        clock.return_value += 6
        return response()

    sdk.models.generate_content.side_effect = generate
    sleep = Mock()
    requests = EvaluationRequests(Gemini(sdk, "test"), 12, clock, sleep)
    for _ in range(2):
        requests.extract(Context(text="oi"))
    sleep.assert_not_called()
    assert requests.starts == [0, 6]


def test_single_attempt_required():
    with pytest.raises(ValueError, match="single-attempt"):
        EvaluationRequests(Gemini(Mock(), "test", attempts=2), 12)


def test_scheduled_transport(monkeypatch, caplog):
    from .test_evaluation import scripted

    now = Mock(return_value=0.0)
    starts = []
    replies = iter([503, 429, 200, *([504] * 5), 200, 200, 429])

    def advance(seconds):
        now.return_value += seconds

    def send(self, request):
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
            body = response(json.dumps(scripted(cases[0]))).model_dump(
                mode="json", exclude_none=True, by_alias=True
            )
            body.update(
                modelVersion="gemini-test-001",
                usageMetadata={"promptTokenCount": 23, "candidatesTokenCount": 0},
            )
        else:
            body = response("private invalid text").model_dump(
                mode="json", exclude_none=True, by_alias=True
            )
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

    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", send)
    client = Gemini.live("private-key", "gemini-test", 10, 1)
    requests = EvaluationRequests(client, 12, now, advance, lambda: 0.25)
    with client.client:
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
