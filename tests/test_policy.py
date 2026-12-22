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
