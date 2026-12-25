import pytest

from ai_sales_agent.policy import Templates

from .fakes import change, facts


def test_andre(chat):
    a = chat.send(
        *facts[:2],
        facts[2] | {"classification": "uniform"},
        change("business_type", "restaurante") | {"classification": "restaurant"},
        change("quantity", 50),
        text="Oi, sou o André, tenho um restaurante em Campinas e preciso de 50 uniformes",
    )
    assert a.lead.name == "André"
    assert a.lead.business_type == "restaurante"
    assert a.lead.city == "Campinas"
    assert a.lead.product == "uniformes"
    assert a.lead.quantity.exact_count == 50
    assert a.lead.intended_use is None and a.missing_fields == ["phone"]
    assert a.reply == chat.policy.templates.use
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


def test_withdrawn_phone_precedes_optional_use(chat):
    initial = chat.send(
        *facts[:2],
        facts[2] | {"classification": "uniform"},
        facts[3],
        change("business_type", "restaurante") | {"classification": "restaurant"},
        change("quantity", 50),
    )
    assert (
        initial.status == "awaiting_confirmation" and initial.lead.intended_use is None
    )
    assert not chat.state.asked_use
    withdrawn = chat.send(change("phone", None, "clear", "retire meu telefone"))
    assert withdrawn.lead == initial.lead.model_copy(update={"phone": None})
    assert withdrawn.missing_fields == ["phone"]
    assert withdrawn.reply == chat.policy.templates.collect.format(field="telefone")
    assert chat.state.pending_question.field == "phone"
    after_withdrawal = chat.state.lead
    assert after_withdrawal.pending_review is None
    stale = chat.send(answer="yes")
    assert stale.status == "collecting" and stale.reply == withdrawn.reply
    restored = chat.send(facts[3])
    assert restored.status == "awaiting_confirmation" and restored.lead == initial.lead
    fresh = chat.state.lead.pending_review
    assert fresh.presenting_turn == 4
    assert chat.send(answer="yes").status == "confirmed"
    assert chat.state.lead.confirmed_review.snapshot == fresh


def test_rejection(chat):
    chat.send(change("deadline", "em maio"), change("quantity", 60), *reversed(facts))
    assert "corrigir" in chat.send(answer="no").reply
    assert chat.send(answer="yes").status == "awaiting_confirmation"
    assert "maio" in chat.send(change("city", "Santos"), answer="yes").reply
    assert chat.state.lead.pending_review.presenting_turn == 4
    assert chat.send(intent="approve_summary", text="confirmo").status == "confirmed"


def test_classification_lifetime(chat):
    business = change("business_type", "bistrô") | {"classification": "restaurant"}
    uniform = change("product", "fardas") | {"classification": "uniform"}
    chat.send(business)
    chat.send(
        change("business_type", "loja de restaurante") | {"classification": "other"}
    )
    assert "cozinha" not in chat.send(uniform).reply
    assert "cozinha" in chat.send(business).reply
    assert "cozinha" not in chat.send().reply


def test_negative_classification(chat):
    r = chat.send(
        change("business_type", "restaurante") | {"classification": "other"},
        facts[2] | {"classification": "uniform"},
    )
    assert "cozinha" not in r.reply


@pytest.mark.parametrize("already_rejected", [True, False])
def test_interrupted_correction(chat, already_rejected):
    chat.send(*facts, change("quantity", 20))
    if already_rejected:
        chat.send(answer="no")
    assert (
        chat.send(
            questions=["Qual tecido?"], answer="none" if already_rejected else "no"
        ).status
        == "product_choice"
    )
    assert "corrigir" in chat.send(intent="continue_intake").reply
    assert chat.send(answer="yes").status == "awaiting_confirmation"
    assert chat.send(answer="yes").status == "confirmed"


@pytest.mark.parametrize("rejection", [{"answer": "no"}, {"intent": "reject_summary"}])
def test_rejection_after_policy_change(chat, rejection):
    chat.send(*facts, change("quantity", 20))
    chat.policy.max_clarification_attempts = 3
    rejected = chat.send(**rejection)
    assert rejected.status == "collecting"
    assert rejected.reply == chat.policy.templates.correction
    assert chat.state.lead.pending_review is None
    assert chat.state.pending_question.kind == "correction"

    assert chat.send(answer="yes").status == "awaiting_confirmation"
    fresh = chat.state.lead.pending_review
    assert fresh is not None
    assert fresh.presenting_turn == 3 and fresh.policy_version == chat.policy.version
    assert chat.send(answer="yes").status == "confirmed"
    assert chat.state.lead.confirmed_review.snapshot == fresh


def test_policy_change_blocks_stale_approval(chat):
    chat.send(*facts, change("quantity", 20))
    chat.policy.max_clarification_attempts = 3
    assert chat.send(answer="yes").status == "awaiting_confirmation"
    assert chat.state.lead.pending_review.presenting_turn == 2
    assert chat.send(intent="approve_summary").status == "confirmed"


def test_interrupted_correction_uses_current_wording_but_replays_original(chat):
    chat.send(*facts, change("quantity", 20))
    original = chat.send(answer="no", mid="reject")
    assert original.reply == chat.policy.templates.correction
    assert chat.send(questions=["Tem azul?"]).status == "product_choice"

    chat.policy.templates = Templates(correction="Qual informação deseja alterar?")
    resumed = chat.send(intent="continue_intake", mid="continue")
    assert resumed.status == "collecting"
    assert resumed.reply == chat.policy.templates.correction
    assert chat.state.pending_question.kind == "correction"
    assert chat.state.pending_question.text == resumed.reply
    assert chat.state.interrupted_question is None
    assert chat.send(mid="reject") == original
    assert chat.send(mid="continue") == resumed
    assert chat.state.pending_question.text == resumed.reply
    assert chat.send(answer="yes").status == "awaiting_confirmation"


def test_rejection_after_minimum_change_allows_correction_before_offer(chat):
    chat.send(*facts, change("quantity", 20))
    chat.policy.minimum_quantity = 30
    rejected = chat.send(answer="no")
    assert rejected.reply == chat.policy.templates.correction
    assert chat.state.lead.pending_review is None
    assert chat.send(change("quantity", 30)).status == "awaiting_confirmation"


def test_literal_question_mark_survives_review_and_confirmation(chat):
    email = "pedidos?loja@example.org"
    review = chat.send(*facts, change("email", email), change("quantity", 25))
    assert review.lead.email == email
    pending = chat.state.lead.pending_review
    assert email in pending.summary_text
    assert review.reply == chat.policy.templates.review.format(
        summary=pending.summary_text
    )
    confirmed = chat.send(answer="yes")
    assert confirmed.status == "confirmed" and confirmed.lead.email == email
    assert chat.state.lead.confirmed_review.snapshot == pending


@pytest.mark.parametrize("action", ["approve", "resolve", "withdraw"])
def test_uncertain_deadline_review(chat, action):
    chat.send(*facts, change("quantity", 25), change("deadline", "segunda"))
    if action == "resolve":
        chat.policy.templates = Templates(uncertain="{field} em aberto")
    review = chat.send(
        change("deadline", None, "ambiguous", "terça ou quinta"), answer="yes"
    )
    assert review.status == "awaiting_confirmation" and review.lead.deadline is None
    pending = chat.state.lead.pending_review
    assert pending.presenting_turn == 2
    assert (
        "prazo em aberto" if action == "resolve" else "prazo a confirmar"
    ) in pending.summary_text
    assert pending.summary_text in review.reply
    assert all(day not in review.reply for day in ["segunda", "terça", "quinta"])
    if action != "approve":
        update = (
            change("deadline", "sexta")
            if action == "resolve"
            else change("deadline", None, "clear", "sem prazo")
        )
        fresh = chat.send(update, answer="yes")
        assert fresh.status == "awaiting_confirmation"
        assert "em aberto" not in fresh.reply and "a confirmar" not in fresh.reply
        assert (
            ("prazo: sexta" in fresh.reply)
            if action == "resolve"
            else ("prazo" not in fresh.reply)
        )
        pending = chat.state.lead.pending_review
    assert chat.send(answer="yes").status == "confirmed"
    assert chat.state.lead.confirmed_review.snapshot == pending


RESTATED = [facts[2], change("quantity", 50)]


def test_approval_restating_details_confirms(chat):
    chat.send(*facts, change("quantity", 50))
    pending = chat.state.lead.pending_review
    result = chat.send(
        *RESTATED,
        answer="yes",
        intent="approve_summary",
        text="Sim, 50 uniformes mesmo",
        mid="approve",
    )
    assert result.status == "confirmed"
    review = chat.state.lead.confirmed_review
    assert review.snapshot == pending and review.approving_message_id == "approve"


@pytest.mark.parametrize(
    "changed",
    [
        change("quantity", 60),
        change("quantity", 50, "estimate"),
        change("product", "camisetas"),
        change("phone", None, "ambiguous", "00123 ou 00456"),
        change("deadline", "em maio"),
    ],
)
def test_approval_with_different_detail_needs_fresh_review(chat, changed):
    chat.send(*facts, change("quantity", 50))
    kept = [c for c in RESTATED if c["field"] != changed["field"]]
    result = chat.send(*kept, changed, answer="yes", intent="approve_summary")
    assert result.status in ("awaiting_confirmation", "collecting")
    assert not chat.state.lead.confirmed_review


@pytest.mark.parametrize("city", ["Campinas", "Santos"])
def test_restating_disputed_value_resolves_it(chat, city):
    chat.send(*facts, change("quantity", 50))
    chat.send(change("city", None, "ambiguous", "Campinas ou Santos"))
    result = chat.send(change("city", city), answer="yes")
    assert result.status == "awaiting_confirmation" and result.lead.city == city
    assert not chat.state.unresolved_fields
    assert chat.state.lead.pending_review.presenting_turn == 3


def test_rejection_restating_details_asks_for_correction(chat):
    chat.send(*facts, change("quantity", 50))
    result = chat.send(*RESTATED, answer="no", intent="reject_summary")
    assert result.reply == chat.policy.templates.correction
