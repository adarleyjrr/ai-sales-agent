from ai_sales_agent.policy import QualificationPolicy

from .fakes import change, facts


def test_unknown(chat):
    assert (
        chat.send(*facts).reply
        == "Nosso pedido mínimo é de 20 peças. Você sabe se vai precisar de pelo menos essa quantidade?"
    )
    a = chat.send(answer="yes")
    assert a.status == "awaiting_confirmation" and a.lead.quantity.exact_count is None


def test_exact(chat):
    chat.policy = QualificationPolicy(minimum_quantity=30, require_exact_quantity=True)
    assert "30" in chat.send(*facts).reply
    assert "exata" in chat.send(answer="yes").reply
    assert chat.send(change("quantity", 30)).status == "awaiting_confirmation"


def test_negative(chat):
    chat.send(*facts)
    assert chat.send(answer="no").status == "sales_offer"
    assert chat.send().reply is None
    r = chat.send(answer="yes")
    assert r.status == "sales_requested" and r.reply is None and chat.send(mid="4") == r
    assert (
        len(chat.records.requests) == 1
        and chat.send().reply is None
        and len(chat.script.calls) == 4
    )


def test_decline(chat):
    chat.send(*facts, change("quantity", 20))
    assert "20" in chat.send(change("quantity", 19)).reply
    assert chat.send(answer="no").status == "below_minimum_paused"
    assert not chat.send().reply and not chat.records.requests
    assert chat.send(change("quantity", 20)).status == "awaiting_confirmation"
    assert chat.send(change("quantity", 19)).status == "sales_offer"
    assert (
        chat.send(change("quantity", 20), answer="yes").status
        == "awaiting_confirmation"
    )
