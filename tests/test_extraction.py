import pytest

from ai_sales_agent.models import Context, validate_result


def result(*changes, **extra):
    return dict(
        changes=list(changes), answer="none", intent="none", questions=[], **extra
    )


def count(value: object = 15, op="exact", span="15"):
    return {"field": "quantity", "op": op, "value": value, "evidence": span}


@pytest.mark.parametrize(
    "raw",
    [
        result(reply="ok"),
        result(status="confirmed"),
        result(tool="resume"),
        result(count(), count()),
        result(count("15")),
        result(count(True)),
        result(count(-1)),
        result(count(50)),
        result(count(span="invented")),
        result(
            {
                "field": "intended_use",
                "op": "set",
                "value": "cozinha",
                "evidence": "restaurante",
            }
        ),
        result(
            count(),
            minimum={"threshold": 20, "answer": True, "evidence": "pelo menos 20"},
        ),
        result(count(), minimum={"threshold": 30, "answer": False, "evidence": "15"}),
        result(count() | {"id": "m1"}),
        result() | {"questions": ["invented"]},
        result() | {"answer": True},
    ],
)
def test_invalid(raw):
    with pytest.raises(ValueError):
        validate_result(Context(text="restaurante 15 pelo menos 20"), raw)


def test_correction_and_alternatives():
    for text, change in [
        ("Não são 50, são 15", count()),
        ("15 ou 25", count(None, "ambiguous", "15 ou 25")),
        ("cinquenta uniformes", count(50, span="cinquenta")),
    ]:
        assert (
            validate_result(Context(text=text), result(change)).changes[0].value
            == change["value"]
        )


@pytest.mark.parametrize(
    "text", ["Uns 15 aventais", "Talvez sejam 15 ou 25", "cerca de 15"]
)
def test_no_false_precision(text):
    with pytest.raises(ValueError):
        validate_result(Context(text=text), result(count()))
