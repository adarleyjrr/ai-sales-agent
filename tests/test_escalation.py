import pytest

from ai_sales_agent.policy import QualificationPolicy

from .fakes import change, facts


@pytest.mark.parametrize("paused", [True, False])
def test_direct(chat, paused):
    chat.send(*facts[:3], change("quantity", 19 if paused else 20))
    if paused:
        chat.send(answer="no")
    a = chat.send(
        facts[3], intent="request_person", mid="help", questions=["Tem azul?"]
    )
    assert (
        a.status == "sales_requested" and a.reply is None and chat.send(mid="help") == a
    )
    (req,) = chat.records.requests
    assert (
        req.reason == "direct_request"
        and "00123" in req.partial_summary
        and req.saved_questions
    )
    assert not chat.state.lead.pending_review


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_limit(chat, limit):
    chat.policy = QualificationPolicy(max_clarification_attempts=limit)
    for _ in range(3):
        chat.send()
    assert not chat.state.failed_attempts
    a = chat.send(change("city", None, "ambiguous", "A ou B"))
    for _ in range(limit):
        assert "cidade" in a.reply
        a = chat.send()
    assert not a.reply and chat.records.requests[0].reason == "clarification_limit"
    assert chat.state.failed_attempts == {"city": limit}


def test_counters(chat):
    chat.send(change("city", None, "ambiguous", "A ou B"))
    chat.send()
    chat.send(
        change("city", None, "clear", "retire cidade"),
        change("name", None, "ambiguous", "A ou B"),
    )
    chat.send()
    assert chat.state.failed_attempts == {"name": 1}
    chat.send(facts[0], change("email", None, "ambiguous", "email?"))
    for _ in range(3):
        chat.send()
    assert not chat.records.requests and not chat.state.failed_attempts


@pytest.mark.parametrize("initial_limit,active_limit", [(2, 2), (2, 3), (3, 2)])
def test_quantity_clarification_uses_current_limit(chat, initial_limit, active_limit):
    chat.policy.max_clarification_attempts = initial_limit
    chat.send(*facts, change("quantity", 20))
    question = chat.policy.templates.minimum.format(minimum=20)
    assert (
        chat.send(change("quantity", None, "ambiguous", "15 ou 25")).reply == question
    )
    assert not chat.state.failed_attempts

    for attempt in range(1, active_limit):
        result = chat.send(text="Ainda não sei")
        assert chat.state.failed_attempts == {"quantity": attempt}
        assert result.reply == question
        assert not chat.records.requests
        if attempt == 1:
            chat.policy.max_clarification_attempts = active_limit

    result = chat.send(text="Ainda não sei", mid="limit")
    assert chat.state.failed_attempts == {"quantity": active_limit}
    assert result.lead.quantity.exact_count is None
    assert result.status == "sales_requested" and result.reply is None
    assert chat.state.pending_question is None
    assert chat.send(mid="limit") == result
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit"
    assert request.flagged_fields == ["quantity"]
    assert request.message_id == "limit"


def test_sales_summary_preserves_literal_question_mark(chat):
    email = "pedidos?loja@example.org"
    lead = chat.send(*facts, change("email", email), change("quantity", 25)).lead
    result = chat.send(intent="request_person")
    (request,) = chat.records.requests
    assert lead.email == result.lead.email == email
    assert email in request.partial_summary


@pytest.mark.parametrize("action", ["disputed", "resolve", "withdraw"])
def test_optional_dispute_flagged_only_while_unresolved(chat, action):
    chat.send(*facts, change("deadline", "segunda"), change("quantity", 25))
    review = chat.send(change("deadline", None, "ambiguous", "terça ou quinta"))
    assert review.status == "awaiting_confirmation" and not review.missing_fields
    assert not chat.records.requests
    if action == "resolve":
        chat.send(change("deadline", "sexta"))
    elif action == "withdraw":
        chat.send(change("deadline", None, "clear", "sem prazo"))
    result = chat.send(intent="request_person")
    assert result.reply is None and not result.missing_fields
    (request,) = chat.records.requests
    assert request.flagged_fields == (["deadline"] if action == "disputed" else [])
    assert all(
        day not in request.partial_summary for day in ["segunda", "terça", "quinta"]
    )
    assert ("sexta" in request.partial_summary) == (action == "resolve")


def test_missing_and_disputed_fields_flagged_once(chat):
    chat.send(*facts[:3], change("quantity", 25))
    chat.send(
        change("city", None, "ambiguous", "A ou B"),
        change("deadline", None, "ambiguous", "terça ou quinta"),
        intent="request_person",
    )
    (request,) = chat.records.requests
    assert request.flagged_fields == ["phone", "city", "deadline"]


def test_clarification_limit_precedes_new_offer(chat):
    chat.send(*facts, change("quantity", 25))
    original = chat.send(change("city", None, "ambiguous", "A ou B"))
    assert "cidade" in original.reply and chat.send().reply == original.reply
    assert chat.state.failed_attempts == {"city": 1}
    result = chat.send(change("quantity", 19), mid="second")
    assert result.status == "sales_requested" and result.reply is None
    assert chat.state.failed_attempts == {"city": 2}
    assert chat.send(mid="second") == result
    later = chat.send(change("quantity", 20))
    assert later.reply is None and later.lead.quantity.exact_count == 19
    assert chat.state.pending_question is None and len(chat.script.calls) == 4
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit"
    assert request.flagged_fields == ["city", "quantity"]


def test_offer_suspends_city_clarification(chat):
    chat.send(change("city", None, "ambiguous", "A ou B"))
    assert chat.send(change("quantity", 19)).status == "sales_offer"
    assert chat.state.failed_attempts == {"city": 1}
    assert chat.send().reply is None
    assert chat.send(answer="no").status == "below_minimum_paused"
    assert "cidade" in chat.send(change("quantity", 20)).reply
    assert chat.state.failed_attempts == {"city": 1}
    assert chat.send().status == "sales_requested"


def test_ambiguous_city_answer_with_question_reaches_limit(chat):
    city = change("city", None, "ambiguous", "Campinas ou Santos")
    prompt = chat.send(facts[0], facts[2], facts[3], change("quantity", 25), city)
    assert "cidade" in prompt.reply and chat.send(city).reply == prompt.reply
    assert chat.state.failed_attempts == {"city": 1}

    question = "Tem azul?"
    result = chat.send(city, questions=[question], mid="limit")
    assert result.status == "sales_requested" and result.reply is None
    assert chat.state.failed_attempts == {"city": 2}
    assert chat.state.pending_question is None
    assert chat.send(mid="limit") == result
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit" and request.flagged_fields == [
        "city"
    ]
    (saved,) = request.saved_questions
    assert (saved.message_id, saved.span) == ("limit", question)


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_unresolving_answer_with_question_reaches_limit(chat, answer):
    city = change("city", None, "ambiguous", "Campinas ou Santos")
    prompt = chat.send(facts[0], facts[2], facts[3], change("quantity", 25), city)
    assert chat.send().reply == prompt.reply
    assert chat.state.failed_attempts == {"city": 1}

    question = "Tem azul?"
    result = chat.send(answer=answer, questions=[question], mid="limit")
    assert result.status == "sales_requested" and result.reply is None
    assert chat.state.failed_attempts == {"city": 2}
    assert chat.state.pending_question is None
    calls = len(chat.script.calls)
    assert chat.send(mid="limit") == result and len(chat.script.calls) == calls
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit"
    assert request.flagged_fields == ["city"]
    (saved,) = request.saved_questions
    assert (saved.message_id, saved.span) == ("limit", question)


@pytest.mark.parametrize(
    "changes, answer, attempts",
    [
        ([], "none", {"city": 1}),
        ([change("city", "Santos")], "yes", {}),
        ([change("city", None, "clear", "retire cidade")], "no", {}),
    ],
)
def test_question_without_failed_clarification_offers_choice(
    chat, changes, answer, attempts
):
    chat.send(*facts, change("quantity", 25))
    chat.send(change("city", None, "ambiguous", "Campinas ou Santos"))
    chat.send()
    assert chat.state.failed_attempts == {"city": 1}
    result = chat.send(*changes, answer=answer, questions=["Tem azul?"])
    assert result.status == "product_choice"
    assert chat.state.failed_attempts == attempts
    assert not chat.records.requests


UNCLEAR = {
    "unknown": [],
    "estimate": [change("quantity", 30, "estimate", "uns 30")],
    "ambiguous": [change("quantity", None, "ambiguous", "até 20")],
}


@pytest.mark.parametrize("first", UNCLEAR)
@pytest.mark.parametrize("second", UNCLEAR)
def test_unclear_minimum_replies_reach_limit(chat, first, second):
    question = chat.send(*facts).reply
    result = chat.send(*UNCLEAR[first], text="não sei uns 30 até 20")
    assert result.reply == question and chat.state.failed_attempts == {"quantity": 1}

    result = chat.send(*UNCLEAR[second], text="não sei uns 30 até 20", mid="limit")
    assert result.status == "sales_requested" and result.reply is None
    calls = len(chat.script.calls)
    assert chat.send(mid="limit") == result and len(chat.script.calls) == calls
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit"
    assert request.flagged_fields == ["quantity"] and request.message_id == "limit"
    assert not chat.state.lead.confirmed_review


def test_product_question_alone_is_not_a_failed_minimum_reply(chat):
    question = chat.send(*facts).reply
    chat.send(text="não sei")
    result = chat.send(questions=["Tem azul?"])
    assert result.status == "product_choice" and not chat.records.requests
    assert chat.state.failed_attempts == {"quantity": 1}
    assert chat.send(intent="continue_intake").reply == question
    assert chat.state.failed_attempts == {"quantity": 1}
    assert chat.send(text="não sei").status == "sales_requested"


def test_unclear_minimum_reply_with_question_counts(chat):
    chat.send(*facts)
    chat.send(text="não sei")
    result = chat.send(*UNCLEAR["ambiguous"], questions=["Tem azul?"])
    assert result.status == "sales_requested" and result.reply is None
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit"
    assert [q.span for q in request.saved_questions] == ["Tem azul?"]


@pytest.mark.parametrize(
    "changes, answer, status",
    [
        ([change("quantity", 20)], "none", "awaiting_confirmation"),
        ([change("quantity", 19)], "none", "sales_offer"),
        ([], "yes", "awaiting_confirmation"),
        ([], "no", "sales_offer"),
        (UNCLEAR["ambiguous"], "yes", "awaiting_confirmation"),
        ([change("quantity", None, "clear", "retire")], "none", "collecting"),
    ],
)
def test_resolved_minimum_reply_restarts_count(chat, changes, answer, status):
    question = chat.send(*facts).reply
    chat.send(text="não sei")
    assert chat.state.failed_attempts == {"quantity": 1}
    assert chat.send(*changes, answer=answer).status == status
    assert not chat.state.failed_attempts
    if status == "sales_offer":
        chat.send(answer="no")
    if status != "collecting":
        assert chat.send(*UNCLEAR["ambiguous"]).reply == question
        assert not chat.state.failed_attempts
    assert chat.send(text="não sei").reply == question
    assert chat.state.failed_attempts == {"quantity": 1}
    assert not chat.records.requests


def test_answer_to_superseded_minimum_is_not_a_failure(chat):
    chat.send(*facts)
    chat.send(text="não sei")
    chat.policy = QualificationPolicy(minimum_quantity=30)
    assert "30" in chat.send(answer="yes").reply
    assert not chat.state.failed_attempts and not chat.records.requests
