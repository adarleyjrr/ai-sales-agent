import pytest

from ai_sales_agent.models import Context, Prompt, validate_result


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
        result(minimum=None),
        result(count() | {"id": "m1"}),
        result() | {"questions": ["invented"]},
        result() | {"answer": True},
    ],
)
def test_invalid(raw):
    with pytest.raises(ValueError):
        validate_result(Context(text="restaurante 15 pelo menos 20"), raw)


@pytest.mark.parametrize("value", ["strasse@example.org", "Straße@example.org"])
def test_text_value_must_match_verbatim(value):
    email = "straße@example.org"
    raw = result({"field": "email", "op": "set", "value": value, "evidence": email})
    with pytest.raises(ValueError, match="fact"):
        validate_result(Context(text=email), raw)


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


def test_model_interprets_number_words_and_final_corrections():
    for text, value, span in [
        ("cento e vinte", 120, "cento e vinte"),
        ("Uns 15, corrigindo, exatamente 15", 15, "15"),
    ]:
        assert (
            validate_result(Context(text=text), result(count(value, span=span)))
            .changes[0]
            .op
            == "exact"
        )


@pytest.mark.parametrize(
    "bad",
    [
        count() | {"classification": "uniform"},
        {
            "field": "product",
            "op": "set",
            "value": "x",
            "evidence": "x",
            "classification": "restaurant",
        },
    ],
)
def test_classification_scope(bad):
    with pytest.raises(ValueError):
        validate_result(Context(text="x 15"), result(bad))


MINIMUM = Prompt(kind="minimum", text="Pelo menos 20?", threshold=20)


@pytest.mark.parametrize("answer", ["yes", "no"])
@pytest.mark.parametrize(
    "change, conflicts",
    [
        (count(None, "clear", "quantidade"), {"yes", "no"}),
        (count(None, "ambiguous", "quantidade"), set()),
        (count(15, "estimate"), set()),
        (count(15), {"yes"}),
        (count(20, span="20"), {"no"}),
    ],
)
def test_quantity_beside_minimum_answer(change, conflicts, answer):
    ctx = Context(text="quantidade 15 20", prompt=MINIMUM)
    raw = result(change) | {"answer": answer}
    if answer in conflicts:
        with pytest.raises(ValueError, match="conflict"):
            validate_result(ctx, raw)
    else:
        assert validate_result(ctx, raw).answer == answer

    for unrelated in (
        Prompt(kind="review", text="Correto?"),
        Prompt(kind="minimum", text="Pelo menos 30?", threshold=30),
    ):
        valid = validate_result(Context(text=ctx.text, prompt=unrelated), raw)
        assert valid.changes[0].op == change["op"]
