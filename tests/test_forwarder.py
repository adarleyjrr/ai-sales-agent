from unittest.mock import Mock


def test_forwarder():
    assignments = {"order": "customer"}
    sessions = {"valid": "customer", "foreign": "other"}
    http = Mock(return_value="reply")
    delivered = set()

    def forward(session, id, mid, takeover=False):
        owner = sessions.get(session)
        if not owner or assignments.get(id) != owner:
            return
        reply = http(id, owner, mid)
        if not takeover and (id, mid) not in delivered:
            delivered.add((id, mid))
            return reply

    for attempt in range(2):
        assert not forward("bad", "order", "m")
        assert not forward("foreign", "order", "m")
        assert http.call_count == attempt
        assert forward("valid", "order", "m") == ("reply" if not attempt else None)
    assert not forward("valid", "order", "queued", True)
    assert len(delivered) == 1
