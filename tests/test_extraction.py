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


@pytest.mark.parametrize("op", ["ambiguous", "clear"])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_quantity_conflicts_with_minimum_evidence(op, answer):
    change = count(None, op, "quantidade")
    prompt = Prompt(kind="minimum", text="Pelo menos 20?", threshold=20)
    ctx = Context(text="quantidade 20", prompt=prompt)
    explicit = {"threshold": 20, "answer": answer == "yes", "evidence": "20"}
    for evidence in ({"answer": answer}, {"minimum": explicit}):
        with pytest.raises(ValueError, match="conflict"):
            validate_result(ctx, result(change) | evidence)

    for unrelated in (
        Prompt(kind="review", text="Correto?"),
        Prompt(kind="minimum", text="Pelo menos 30?", threshold=30),
    ):
        valid = validate_result(
            Context(text=ctx.text, prompt=unrelated),
            result(change) | {"answer": answer},
        )
        assert valid.changes[0].op == op
