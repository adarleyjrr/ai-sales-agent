import pytest

from .fakes import change, facts

question = "Qual o preço?"
choice = "Ainda não tenho essa informação. Quer terminar o cadastro e levar essa dúvida para a equipe de vendas ou prefere falar com alguém agora?"


@pytest.mark.parametrize("complete", [False, True])
@pytest.mark.parametrize("help_now", [False, True])
def test_choice(chat, complete, help_now):
    if complete:
        chat.send(*facts[:3], change("quantity", 20))
    a = chat.send(facts[3], questions=[question, "Tem azul?"])
    assert a.reply == choice and a.lead.phone == "00123"
    assert chat.send().status == "product_choice"
    b = chat.send(intent="request_person" if help_now else "continue_intake")
    if help_now:
        req = chat.records.requests[0]
        assert (
            b.reply is None
            and len(req.saved_questions) == 2
            and req.reason == "product_help"
            and "00123" in req.partial_summary
        )
    else:
        assert b.status == ("awaiting_confirmation" if complete else "collecting")


def test_pause(chat):
    chat.send(*facts, change("quantity", 19))
    chat.send(answer="no")
    assert (
        chat.send(questions=[question]).reply is None
        and len(chat.state.saved_questions) == 1
    )
    assert chat.send(change("quantity", 20)).status == "awaiting_confirmation"


def test_interrupt(chat):
    a = chat.send(change("city", None, "ambiguous", "A ou B"))
    assert chat.send(questions=[question]).reply == choice
    assert not chat.state.failed_attempts
    assert chat.state.interrupted_question.kind == "clarify"
    assert (
        chat.send(intent="continue_intake").reply == a.reply
        and not chat.state.failed_attempts
    )
