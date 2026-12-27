import json
from unittest.mock import Mock

import pytest
from google.genai.errors import APIError

from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.models import Context
from ai_sales_agent.ports import Unavailable
from evals.requests import EvaluationRequests, requests_per_minute
from evals.runner import run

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
    report = run(EvaluationRequests(Gemini(sdk, "test"), 12), "test", "v1")
    assert sdk.models.generate_content.call_count == 1
    assert not report["complete"]
    assert report["cases"][0]["error"] == "daily_quota"
    assert "private" not in json.dumps(report)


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
