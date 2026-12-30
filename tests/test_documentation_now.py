"""A correction uses the documentation the table has now, and the switches are only on or off."""
import json

import numpy as np
import pandas as pd
import pytest

import arrawi
from arrawi.model import ArrawiProblem

MEANS = "the fee before the municipal rebate"


@pytest.fixture
def asked():
    messages = []

    def model(system, message, form, step=None):
        messages.append((step, system + message))
        if step == "analyst":
            return {"status": "answer", "can_answer": True, "sql": "SELECT area, fee FROM t ORDER BY fee DESC", "outline": ["a"], "task": "", "reason": "",
                    "missing_columns": [], "nearest_columns": [], "chart_type": "", "unit": "", "highlight": ""}
        return {"title": "b is highest", "subtitle": "Fee by area", "text": "b has 9.", "unit": "", "highlight": ""}
    arrawi.use(model=model)
    return messages


def table():
    return arrawi.Table(pd.DataFrame({"area": ["a", "b"], "fee": [5, 9]}), name="t")


def sent(messages):
    return any(MEANS in text for _, text in messages)


@pytest.mark.parametrize("correction", [{"prompt": "by area"}, {"sql": "SELECT area, fee FROM t"}])
def test_documentation_given_later_reaches_the_correction(asked, correction):
    data = table()
    card = data.ask("Which area pays most?")
    assert not sent(asked)
    data.document({"fee": MEANS})
    asked.clear()
    again = card.requery(**correction)
    assert sent(asked) and again.context["documentation"] is True
    assert card.context["documentation"] is False                              # the earlier card stays as it was


@pytest.mark.parametrize("off", [False, np.False_, np.array([False])[0], pd.Series([False])[0]])
def test_switched_off_stays_off(asked, off):
    data = table()
    data.document({"fee": MEANS})
    card = data.ask("Which area pays most?", documentation=off)
    card.requery(prompt="by area").requery(sql="SELECT area, fee FROM t")
    assert not sent(asked)


def test_switched_off_before_there_was_any_stays_off(asked):
    data = table()
    card = data.ask("Which area pays most?", documentation=False)
    data.document({"fee": MEANS})
    card.requery(prompt="by area")
    assert not sent(asked)


@pytest.mark.parametrize("name", ["documentation", "stats"])
@pytest.mark.parametrize("value", ["False", "false", "no", "", "True", 0, 1, None, pd.NA])
def test_anything_but_true_or_false_is_refused_before_a_model_is_called(asked, name, value):
    with pytest.raises(ArrawiProblem, match=f"{name}= takes True or False"):
        table().ask("Which area pays most?", **{name: value})
    assert not asked


@pytest.mark.parametrize("then,expected", [("none", True), ("given", False)])
def test_a_card_saved_before_this_was_kept(asked, tmp_path, then, expected):
    data = table()
    card = data.ask("Which area pays most?", documentation=False)
    path = tmp_path / "card.json"
    card.save(str(path))
    saved = json.loads(path.read_text(encoding="utf-8"))
    del saved["context"]["documentation_asked"]
    saved["data"]["documentation"] = then
    path.write_text(json.dumps(saved), encoding="utf-8")
    data.document({"fee": MEANS})
    asked.clear()
    arrawi.Card.load(str(path), table=data).requery(prompt="by area")
    assert sent(asked) is expected


def test_a_second_documentation_replaces_the_first():
    data = table()
    data.document({"fee": MEANS})
    data.document({"area": "a part of the city"})
    assert "fee" not in data.documentation and "replaces" in type(data).document.__doc__
