"""Every form (JSON schema) Arrawi can send to a model is checked against the service's rules for structured answers.

There is no key in the tests, so nothing is sent: arrawi/forms.py holds the service's rules, and model.call() runs them
before every step. These tests build each form with awkward column names and check that the rules hold.
"""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import arrawi  # noqa: E402
from arrawi.charts import draw  # noqa: E402
from arrawi.charts.prompt import form as redraw_form  # noqa: E402
from arrawi.forms import form_problems  # noqa: E402
from arrawi.model import call  # noqa: E402
from arrawi.prompts import analyst_form, documenter_form, task_ids, writer_form  # noqa: E402
from arrawi.steps import _analyst_reply  # noqa: E402

AWKWARD = ["n.total", "Total Sales (AED)", "سعر_المتر", "", "it's", 'say "hi"', "a,b", "  spaced  ", "x" * 200, "1e5", "true", "null"]


def test_the_form_that_failed_live_is_caught():
    """0.1.1 sent the analyst's task as a list of values under two types; the service refused it."""
    old = {"type": "object", "properties": {"task": {"type": ["string", "null"], "enum": ["n.total", None]}},
           "required": ["task"], "additionalProperties": False}
    assert any("two types" in p for p in form_problems(old))


@pytest.mark.parametrize("bad, words", [
    ({"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}, "additionalProperties"),
    ({"type": "object", "properties": {"a": {"type": "string"}}, "required": [], "additionalProperties": False}, "optional"),
    ({"type": "object", "properties": {"a": {"type": "string", "enum": [1, 2]}}, "required": ["a"], "additionalProperties": False}, "not of type"),
    ({"type": "object", "properties": {"a": {"type": "string", "enum": ["x", "x"]}}, "required": ["a"], "additionalProperties": False}, "twice"),
    ({"type": "object", "properties": {"a": {"type": "integer", "minimum": 0}}, "required": ["a"], "additionalProperties": False}, "minimum"),
    ({"type": "object", "properties": {"a": {"type": "array", "items": {"type": "string"}, "minItems": 2}}, "required": ["a"],
      "additionalProperties": False}, "minItems"),
])
def test_the_checker_finds_each_kind_of_problem(bad, words):
    assert any(words in p for p in form_problems(bad))


def test_analyst_and_writer_forms_follow_the_rules():
    assert form_problems(analyst_form()) == [] and form_problems(writer_form()) == []
    assert "" in analyst_form()["properties"]["task"]["enum"] and set(task_ids()) <= set(analyst_form()["properties"]["task"]["enum"])


def test_no_form_has_a_field_of_two_types():
    def kinds(node):
        if isinstance(node, dict):
            yield node.get("type")
            for value in node.values():
                yield from kinds(value)
        elif isinstance(node, list):
            for value in node:
                yield from kinds(value)
    frame = pd.DataFrame({"area": ["A", "B"], "sales": [1, 2]})
    for form in (analyst_form(), writer_form(), documenter_form(["a", "b"]), redraw_form(draw(frame, "bar"))):
        assert not any(isinstance(k, list) for k in kinds(form))


def test_documentation_form_takes_awkward_column_names():
    columns = AWKWARD + [3, 4.5, "n.total"]          # numbers as names, and a name twice
    form = documenter_form(columns)
    assert form_problems(form) == []
    assert form["properties"]["columns"]["items"]["properties"]["column_name"]["enum"][:3] == ["n.total", "Total Sales (AED)", "سعر_المتر"]


@pytest.mark.parametrize("chart_type", ["bar", "line", "scatter", "table", "number"])
def test_redraw_form_takes_awkward_column_names(chart_type):
    frame = pd.DataFrame({"n.total": [3.0, 5.0, 2.0], "سعر المتر": [1.0, 2.0, 4.0], "Total Sales (AED)": [10, 20, 30],
                          "when": pd.to_datetime(["2026-01-01", "2026-02-01", "2026-03-01"]), "name's": ["a", "b", "c"]})
    try:
        chart = draw(frame, chart_type)
    except Exception:                                   # a chart that does not fit these columns is not this test's business
        pytest.skip(f"{chart_type} does not fit")
    assert form_problems(redraw_form(chart)) == []


def test_redraw_form_with_number_column_names():
    frame = pd.DataFrame({2024: [1, 2], 2025: [3, 4], "area": ["A", "B"]})
    assert form_problems(redraw_form(draw(frame, "bar"))) == []


def test_a_bad_form_never_reaches_the_model():
    sent = []
    bad = {"type": "object", "properties": {"task": {"type": ["string", "null"], "enum": ["n.total", None]}},
           "required": ["task"], "additionalProperties": False}
    with pytest.raises(arrawi.ArrawiProblem, match="would refuse"):
        call("analyst", "system", "message", bad, function=lambda s, m, f: sent.append(f) or {})
    assert sent == []


def test_empty_text_in_a_form_means_nothing():
    reply = _analyst_reply({"possible": False, "reason": "No buyer nationality.", "missing_columns": ["nationality"],
                            "nearest_columns": [], "outline": [], "sql": "", "task": ""})
    assert reply["sql"] is None and reply["task"] is None
    reply = _analyst_reply({"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"],
                            "sql": "SELECT 1", "task": "n.total"})
    assert reply["sql"] == "SELECT 1" and reply["task"] == "n.total"


SQL = "SELECT area, COUNT(*) AS n FROM sales GROUP BY area ORDER BY n DESC"


def _model(fail_words=False, fail_analyst=False, calls=None):
    def model(system, message, form, step=None):
        if calls is not None:
            calls.append(step)
        if step == "analyst":
            if fail_analyst:
                raise arrawi.ArrawiProblem("the key in ANTHROPIC_API_KEY was not accepted")
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["Sales by area"],
                    "sql": SQL, "task": "CN.Rank"}           # a capital letter changed, as the service may do
        if step == "writer":
            if fail_words:
                raise arrawi.ArrawiProblem("the model did not accept the request")
            return {"title": "Sales by area", "subtitle": "Number of sales", "text": "Areas ranked by sales.", "highlight": "", "unit": ""}
        raise AssertionError(step)
    return model


@pytest.fixture
def sales_table():
    from simulated_sales import sales
    yield arrawi.Table(sales(), name="sales")
    arrawi.use(model="claude-haiku-5-5")


def test_a_failed_later_step_gives_back_the_card_with_its_query(sales_table, tmp_path):
    arrawi.use(model=_model(fail_words=True))
    card = sales_table.ask("Which areas sold the most?")
    assert card.status == "failed" and card.failed_step == "words" and card.sql == SQL and card.result is not None
    assert card.task == "cn.rank" and card.query_by == "model"
    assert "The query ran" in card.reason and "requery(sql=card.sql)" in card.reason
    assert SQL in card._repr_html_() and SQL in str(card)
    arrawi.use(model=_model())
    again = card.requery(sql=card.sql)                       # try again, with the same query
    assert again.status == "answered" and again.query_by == "you" and again.failed_step is None and again.chart is not None
    card.save(str(tmp_path / "failed.json"))
    loaded = arrawi.Card.load(str(tmp_path / "failed.json"), table=sales_table)
    assert loaded.failed_step == "words" and loaded.query_by == "model"


def test_a_failure_before_any_query_is_still_an_error(sales_table):
    arrawi.use(model=_model(fail_analyst=True))
    with pytest.raises(arrawi.ArrawiProblem, match="not accepted"):
        sales_table.ask("Which areas sold the most?")


def test_ask_with_your_own_sql(sales_table):
    calls = []
    arrawi.use(model=_model(calls=calls))
    card = sales_table.ask("Which areas sold the most?", sql=SQL)
    assert calls == ["writer"] and card.status == "answered" and card.query_by == "you"
    assert card.question == "Which areas sold the most?" and card.sql == SQL and card.outline == [] and card.chart is not None
    assert "analyst" not in card.context.get("sent", {})
    bad = sales_table.ask("Which areas?", sql="SELECT nothing_here FROM sales")
    assert bad.status == "failed" and bad.sql == "SELECT nothing_here FROM sales"
    with pytest.raises(arrawi.ArrawiProblem, match="sql= is empty"):
        sales_table.ask("Which areas?", sql="  ")


@pytest.mark.parametrize("question", ["SELECT area, COUNT(*) FROM sales GROUP BY 1", "  select * from sales",
                                      "WITH t AS (SELECT 1) SELECT * FROM t"])
def test_sql_typed_as_the_question_points_to_sql(sales_table, question):
    with pytest.raises(arrawi.ArrawiProblem, match="sql="):
        sales_table.ask(question)


def test_a_question_that_starts_with_select_in_words_is_fine(sales_table):
    from arrawi.card import _looks_like_sql
    assert not _looks_like_sql("Select the best area for a family") and not _looks_like_sql("with which area did sales grow?")
