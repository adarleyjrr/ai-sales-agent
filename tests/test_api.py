import pytest
from fastapi.testclient import TestClient

from ai_sales_agent.api import Limits, create_app
from ai_sales_agent.ports import Unavailable

from .fakes import output


@pytest.fixture
def client(chat):

    chat.script.raw = output()
    return TestClient(
        create_app(chat.store, chat.script, "secret"),
        headers={"Authorization": "Bearer secret", "X-Customer-ID": "private"},
    )


def test_http(client, chat, caplog):
    path = f"/conversations/{chat.id}/messages"
    body = {"message_id": "a", "text": "sensitive"}

    def error(status, code, **kw):
        r = client.post(kw.pop("path", path), **kw)
        assert (r.status_code, r.json()) == (status, {"code": code})

    error(401, "unauthorized", headers={"Authorization": "bad"}, content="bad")
    auth = client.headers.pop("Authorization")
    error(401, "unauthorized", json=body)
    client.headers["Authorization"] = auth
    error(403, "forbidden", headers={"X-Customer-ID": " "}, json=body)
    error(422, "invalid_request", path="/conversations/bad/messages", json=body)
    for bad in [
        body | {"text": " "},
        body | {"owner": "bad"},
        body | {"message_id": 5},
        {},
    ]:
        error(422, "invalid_request", json=bad)
    assert not chat.script.calls
    chat.script.raw = Unavailable("sensitive")
    error(503, "unavailable", json=body)
    chat.script.raw = {}
    error(502, "invalid_extraction", json=body)
    chat.script.raw = output()
    data = client.post(path, json=body).json()
    assert set(data) == {"lead", "reply", "conversation_id", "status", "missing_fields"}
    assert data["lead"] == dict.fromkeys(
        [
            "name",
            "phone",
            "email",
            "city",
            "product",
            "intended_use",
            "deadline",
            "business_type",
            "delivery_destination",
        ]
    ) | {
        "quantity": dict.fromkeys(
            ["threshold", "estimate", "minimum_answer", "exact_count"]
        )
    }
    error(403, "forbidden", headers={"X-Customer-ID": "foreign"}, json=body)
    assert len(chat.script.calls) == 3
    for value in ["sensitive", "secret", "private", str(chat.id)]:
        assert value not in caplog.text
    assert "private" not in str(data)


@pytest.mark.parametrize(
    "name",
    [
        "GEMINI_TIMEOUT_SECONDS",
        "GEMINI_MAX_ATTEMPTS",
        "INTAKE_LOCK_TIMEOUT_SECONDS",
        "INTAKE_TIMEOUT_SECONDS",
    ],
)
@pytest.mark.parametrize("value", ["0", "-1", "1.5"])
def test_limits(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        Limits.load()
