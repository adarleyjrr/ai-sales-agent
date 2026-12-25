import pytest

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


def test_accept_after_correction_below_minimum(chat):
    assert chat.send(*facts, change("quantity", 20)).status == "awaiting_confirmation"
    assert chat.state.lead.pending_review is not None
    offer = chat.send(change("quantity", 19))
    assert offer.status == "sales_offer" and "20" in offer.reply
    assert chat.state.lead.pending_review is None and not chat.records.requests
    accepted = chat.send(answer="yes", mid="accept")
    assert accepted.status == "sales_requested" and accepted.reply is None
    assert chat.send(mid="accept") == accepted and len(chat.script.calls) == 3
    assert chat.state.lead.confirmed_review is None
    (request,) = chat.records.requests
    assert request.reason == "below_minimum_accepted" and request.message_id == "accept"
    assert (
        "19 peças" in request.partial_summary
        and "20 peças" not in request.partial_summary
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


@pytest.mark.parametrize("accept", [True, False])
def test_offer_with_question(chat, accept):
    chat.send(change("quantity", 19))
    r = chat.send(answer="yes" if accept else "no", questions=["Tem azul?"])
    assert r.reply is None and chat.send(mid="2") == r
    assert len(chat.records.requests) == int(accept)
    assert chat.state.saved_questions[0].span == "Tem azul?"
    if accept:
        assert chat.records.requests[0].saved_questions == chat.state.saved_questions
    else:
        assert r.status == "below_minimum_paused"


@pytest.mark.parametrize("direct", [True, False])
def test_pause_policy_refresh(chat, direct):
    chat.send(*facts, change("quantity", 19))
    chat.send(answer="no")
    chat.policy = QualificationPolicy(minimum_quantity=30)
    assert chat.send(questions=["Tem azul?"]).reply is None
    assert (
        chat.state.status == "below_minimum_paused"
        and len(chat.state.saved_questions) == 1
    )
    if direct:
        assert chat.send(intent="request_person").status == "sales_requested"
    else:
        assert chat.send(change("quantity", 30)).status == "awaiting_confirmation"


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_offer_answer_with_revised_below_minimum_count(chat, answer):
    chat.send(*facts, change("quantity", 19))
    result = chat.send(change("quantity", 18), answer=answer, mid="revised")
    assert result.reply is None and result.lead.quantity.exact_count == 18
    assert chat.send(mid="revised") == result and len(chat.script.calls) == 2
    if answer == "yes":
        assert result.status == "sales_requested"
        (request,) = chat.records.requests
        assert request.reason == "below_minimum_accepted"
        assert (
            "18 peças" in request.partial_summary
            and "19 peças" not in request.partial_summary
        )
    else:
        assert result.status == "below_minimum_paused" and not chat.records.requests


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_offer_answer_expires_when_threshold_changes(chat, answer):
    chat.send(*facts, change("quantity", 19))
    chat.policy.minimum_quantity = 30
    result = chat.send(answer=answer)
    assert result.status == "sales_offer" and "30" in result.reply
    assert not chat.records.requests


@pytest.mark.parametrize(
    "changes, answer, minimum, reason",
    [
        ([], "yes", 20, "below_minimum_accepted"),
        ([change("quantity", 18)], "yes", 20, "below_minimum_accepted"),
        ([], "none", 20, "direct_request"),
        ([], "no", 20, "direct_request"),
        ([], "yes", 30, "direct_request"),
        ([change("quantity", 20)], "yes", 20, "direct_request"),
    ],
)
def test_offer_reply_that_requests_person(chat, changes, answer, minimum, reason):
    assert chat.send(*facts, change("quantity", 19)).status == "sales_offer"
    chat.policy.minimum_quantity = minimum
    result = chat.send(*changes, answer=answer, intent="request_person", mid="help")
    assert result.status == "sales_requested" and result.reply is None
    calls = len(chat.script.calls)
    assert chat.send(mid="help") == result and len(chat.script.calls) == calls
    (request,) = chat.records.requests
    assert request.reason == reason and request.message_id == "help"
    assert not chat.state.lead.pending_review and not chat.state.lead.confirmed_review


@pytest.mark.parametrize("minimum", [20, 30])
def test_restated_count_keeps_declined_offer_silent(chat, minimum):
    chat.send(*facts, change("quantity", 19))
    chat.send(answer="no")
    chat.policy = QualificationPolicy(minimum_quantity=minimum)
    result = chat.send(change("quantity", 19), text="São 19 mesmo")
    assert result.status == "below_minimum_paused" and result.reply is None
    assert not chat.records.requests
    assert chat.send(change("quantity", 18)).status == "sales_offer"
    assert chat.send(answer="no").status == "below_minimum_paused"
    assert chat.send(change("quantity", 30)).status == "awaiting_confirmation"


def test_revision_to_minimum_resumes_declined_offer(chat):
    chat.send(*facts, change("quantity", 19))
    chat.send(answer="no")
    chat.send(change("quantity", 19))
    assert chat.send(change("quantity", 20)).status == "awaiting_confirmation"


def test_unclear_quantity_after_minimum_change_resumes_declined_offer(chat):
    chat.send(*facts)
    chat.send(answer="no")
    assert chat.send(answer="no").status == "below_minimum_paused"
    chat.policy = QualificationPolicy(minimum_quantity=30)
    result = chat.send(change("quantity", None, "ambiguous", "15 ou 25"))
    assert result.status == "collecting" and "30" in result.reply
