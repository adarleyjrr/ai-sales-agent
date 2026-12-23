import pytest

from ai_sales_agent.policy import OFFERS, QualificationPolicy


def test_defaults():
    p = QualificationPolicy()
    assert p.required_fields == ["name", "phone", "city", "product"]
    assert set(p.optional_fields) == {
        "deadline",
        "email",
        "intended_use",
        "business_type",
        "delivery_destination",
    }
    assert (
        p.minimum_quantity,
        p.max_clarification_attempts,
        p.require_exact_quantity,
    ) == (20, 2, False)
    assert p.below_minimum_action in OFFERS
    assert (
        p.version
        == QualificationPolicy().version
        != QualificationPolicy(minimum_quantity=30).version
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"required_fields": ["city", "city"]},
        {"required_fields": ["quantity"]},
        {"required_fields": ["x"]},
        {"minimum_quantity": 0},
        {"max_clarification_attempts": -1},
        {"require_exact_quantity": 1},
        {"below_minimum_action": "unimplemented"},
        {"extra": True},
    ],
)
def test_invalid(kwargs):
    with pytest.raises(ValueError):
        QualificationPolicy(**kwargs)


def test_wording(chat):
    original = chat.policy.version
    chat.policy = QualificationPolicy.model_validate(
        {"templates": {"name": "Como se chama?"}}
    )
    assert chat.policy.version != original
    assert chat.send().reply == "Como se chama?"


@pytest.mark.parametrize(
    "templates",
    [
        {"minimum": "Quantas?"},
        {"name": "Nome? Cidade?"},
        {"review": "{summary.__class__}?"},
        {"offer_sales": "{other}?"},
    ],
)
def test_bad_templates(templates):
    with pytest.raises(ValueError):
        QualificationPolicy.model_validate({"templates": templates})


def test_template_labels_and_review_refresh(chat):
    from .fakes import change, facts

    chat.send(*facts, change("quantity", 20))
    chat.policy = QualificationPolicy.model_validate(
        {
            "templates": {
                "label_phone": "contato",
                "review": "Confira {summary} Tudo certo?",
            }
        }
    )
    r = chat.send(answer="yes")
    assert r.status == "awaiting_confirmation" and "contato: 00123" in r.reply
    assert r.reply.endswith("Tudo certo?")
