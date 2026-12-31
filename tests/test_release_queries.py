"""The query and writer steps: what hidden documentation may change (nothing), quotes in a query, totals of a long result."""

import pandas as pd
import pytest
from sqlglot.errors import TokenError

import arrawi


def writer(text):
    def respond(system, message, form, step=None):
        assert step == "writer"
        return {"title": "Result", "subtitle": "", "text": text, "unit": "", "highlight": ""}

    return respond


def test_definition_changes_only_the_field_it_describes():
    """A sales definition must not enable inferred labels for unrelated fields."""
    frame = pd.DataFrame({
        "branch_id": [110, 210], "year": [2008, 2009], "city": ["Sharjah", "Dubai"],
        "sales": [100, 200], "growth_rate": [0.32, 0.26],
    })
    definition = "Total sales revenue"

    def stop_after_prompt(system, message, form, step=None):
        assert step == "analyst"
        return {"possible": False, "reason": "Stop after recording the prompt."}

    with arrawi.Table(frame, name="t", documentation={"sales": definition}) as table:
        def prompt(use_docs):
            card = table.ask("Which city sold more?", model=stop_after_prompt,
                             stats=False, documentation=use_docs)
            return card.log[0]["message"]

        baseline, defined = prompt(False), prompt(True)
    assert definition not in baseline and definition in defined
    assert defined.replace(": " + definition, "") == baseline


@pytest.mark.parametrize("values,sql,definition,text", [
    ([0.123, 0.126], "SELECT MAX(z) - MIN(z) AS d FROM t",
     "Percentage stored as a fraction", "It gained 0.003 percentage points."),
    ([0.34], "SELECT z FROM t", "Percentage stored as a fraction", "The result is 34%."),
    ([0.34], "SELECT z FROM t", "Price in AED", "It cost AED 0.34."),
], ids=["percentage-point-feedback", "percentage-retry", "currency-retry"])
def test_hidden_definition_does_not_change_writer_calls(values, sql, definition, text):
    """Local reviews may use hidden documentation. Writer retries must not depend on it."""
    def prompts(docs):
        with arrawi.Table(pd.DataFrame({"z": values}), name="t", documentation=docs) as table:
            card = table.ask("What happened?", sql=sql, chart_type="table", model=writer(text),
                             documentation=False, stats=False)
        assert card.status == "answered", card.reason
        return [entry["message"] for entry in card.log if entry["step"] == "writer"]

    absent, hidden = prompts(None), prompts({"z": definition})
    assert absent[0] == hidden[0]
    assert hidden == absent


def test_old_card_keeps_its_currency_until_a_new_query():
    """Changing the source's definition should affect fresh results only."""
    with arrawi.Table(pd.DataFrame({"fee": [70]}), name="t",
                      documentation={"fee": "Cost in AED"}) as table:
        card = table.ask("Cost?", sql="SELECT fee FROM t", chart_type="table",
                         model=writer("Cost was AED 70."))

        def currency_warnings(text):
            return [c.code for c in card.reword(text=text).checks if c.code == "currency"]

        def snapshot():
            return {
                "saved currencies": card.to_dict()["currencies"],
                "AED warnings": currency_warnings("Cost was AED 70."),
                "GBP warnings": currency_warnings("Cost was GBP 70."),
            }

        before = snapshot()
        assert before == {"saved currencies": ["AED"], "AED warnings": [], "GBP warnings": ["currency"]}
        table.document({"fee": "Cost in GBP"})
        assert card.requery(sql=card.sql).to_dict()["currencies"] == ["GBP"]
        assert snapshot() == before


def test_unescaped_apostrophe_allows_the_analyst_to_retry():
    """An ordinary quoting error must go through the same retry path as invalid SQL."""
    calls = []

    def retry(system, message, form, step=None):
        calls.append(step)
        if step == "analyst":
            name = "O'Brien" if calls.count("analyst") == 1 else "O''Brien"
            return {"possible": True, "outline": ["Sum sales for the named area."],
                    "sql": f"SELECT SUM(sales) AS total FROM t WHERE area='{name}'",
                    "task": "", "chart": "", "reason": "", "missing_columns": [], "nearest_columns": []}
        return writer("Sales were 5.")(system, message, form, step=step)

    frame = pd.DataFrame({"area": ["O'Brien", "Other"], "sales": [5, 10]})
    with arrawi.Table(frame, name="t") as table:
        try:
            card = table.ask("Sales for O'Brien?", model=retry, chart_type="table")
        except TokenError as exc:
            pytest.fail(f"SQL tokenization escaped the retry handler after {calls}: {exc}")
    assert calls == ["analyst", "analyst", "writer"]
    assert card.status == "answered" and card.result.iloc[0, 0] == 5


def test_case_only_aliases_do_not_duplicate_the_first_total():
    """An ambiguous alias pair must never result in an invented second total."""
    n = 10_001
    frame = pd.DataFrame({"x": [90] * n, "y": [10] * n})
    with arrawi.Table(frame, name="t") as table:
        card = table.ask("Show both prices.", sql="SELECT x AS price, y AS PRICE FROM t",
                         chart_type="table", model=writer("The two prices differ."))
    assert card.status == "answered", card.reason
    assert card.facts["result_cut"]
    summary = card.facts.get("whole_result")
    if summary is None:
        # The same explicit fallback used for two identical names is acceptable.
        assert any("not those of the whole result" in str(w) for w in card.checks)
    else:
        assert [entry["total"] for entry in summary.values()] == [90 * n, 10 * n]
