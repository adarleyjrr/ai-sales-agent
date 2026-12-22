from .fakes import change, facts


def test_andre(chat):
    a = chat.send(
        *facts[:3],
        change("business_type", "restaurante"),
        change("quantity", 50),
        text="Oi, sou o André, tenho um restaurante em Campinas e preciso de 50 uniformes",
    )
    assert (
        a.lead.intended_use is None
        and "cozinha" in a.reply
        and a.missing_fields == ["phone"]
    )
    b = chat.send(
        change("intended_use", "cozinha"),
        change("quantity", 60),
        text="Pra cozinha. Na verdade, vou precisar de 60",
    )
    assert (
        b.lead.city == "Campinas"
        and b.lead.quantity.exact_count == 60
        and "telefone" in b.reply
    )
    c = chat.send(facts[3])
    assert "60" in c.reply and "50" not in c.reply and "cozinha" in c.reply
    d = chat.send(change("phone", None, "clear", "retire meu telefone"))
    assert (
        d.lead.phone is None
        and d.lead.name == "André"
        and d.missing_fields == ["phone"]
    )
    assert chat.send(answer="yes").status == "collecting"
    assert chat.send(facts[3]).status == "awaiting_confirmation"
    assert chat.send(answer="yes").status == "confirmed"
    review = chat.state.lead.confirmed_review
    assert review.approving_message_id == "7"
    e = chat.send(text="Agora quero 70")
    assert e.reply is None and e.lead.quantity.exact_count == 60
    assert (
        chat.records.messages[-1].text.endswith("70")
        and chat.state.lead.confirmed_review == review
    )
    assert len(chat.script.calls) == 7 and len(chat.script.calls[-1].recent) == 4
    assert "owner" not in chat.script.calls[-1].model_dump_json()


def test_rejection(chat):
    chat.send(change("deadline", "em maio"), change("quantity", 60), *reversed(facts))
    assert "corrigir" in chat.send(answer="no").reply
    assert chat.send(answer="yes").status == "awaiting_confirmation"
    assert "maio" in chat.send(change("city", "Santos"), answer="yes").reply
    assert chat.state.lead.pending_review.presenting_turn == 4
    assert chat.send(intent="approve_summary", text="confirmo").status == "confirmed"
