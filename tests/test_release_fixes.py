"""The faults found before 0.1.5 was released, beyond the examples they were reported with."""
import itertools

import pandas as pd
import pytest

import arrawi
from arrawi.charts import draw
from arrawi.charts.carry import measures
from arrawi.charts.plan import ChartProblem
from arrawi.checks import code_of

# ---- documentation=False: the same requests, whether the documentation is hidden or was never there

VALUES = {"fraction": [0.34, 0.12], "price": [70.0, 30.0], "year": [2024, 2025]}
NOTES = [{"z": "Percentage stored as a fraction"}, {"z": "Price in AED"}, {"z": {"description": "The rate", "dataType": "percentage"}},
         {"z": {"description": "An identifier", "dataType": "identifier"}}, {"z": "Price in GBP", "(table)": "Each row is one sale"}]
TEXTS = ["It cost AED 70.", "The result is 34%.", "It gained 0.22 percentage points.", "It cost USD 34.", "It reached 99.", "It was 2,024."]


def requests(values, notes, text, sent):
    """Every message a model gets over an ask, a requery and a narrative's reword."""
    seen = []

    def model(system, message, form, step=None):
        seen.append((step, system, message))
        if step == "analyst":
            return dict(possible=True, sql="SELECT MAX(z) AS z FROM t", chart="", task="", outline=[], reason="", nearest_columns=[], missing_columns=[])
        words = {"title": "Result", "subtitle": "", "text": text}
        if step == "narrator":
            return {"title": "", "subtitle": "", "opening": text, "closing": "", "items": [words, words]}
        return {**words, "unit": "", "highlight": ""}

    with arrawi.Table(pd.DataFrame({"z": values}), name="t", documentation=notes) as table:
        card = table.ask("How much?", sql="SELECT z FROM t", documentation=sent, stats=False, chart_type="table", model=model)
        again = card.requery(prompt="only the largest")
        arrawi.Narrative(cards=[card, again]).reword(model=model)
    return seen


@pytest.mark.parametrize("values", VALUES.values(), ids=VALUES)
@pytest.mark.parametrize("notes", NOTES, ids=["fraction", "aed", "percentage", "identifier", "gbp"])
def test_hidden_documentation_changes_no_request(values, notes):
    for text in TEXTS:
        assert requests(values, notes, text, False) == requests(values, None, text, False)


def test_an_old_card_says_that_its_documentation_was_left_out():
    from pathlib import Path
    with arrawi.Table(pd.DataFrame({"fee": [70]}), name="t", documentation={"fee": "The fee"}) as table:
        old = arrawi.Card.load(Path(__file__).parent / "fixtures" / "card_saved_by_014.json", table=table)
        table.use(model=lambda system, message, form, step=None: {"title": "Fees", "subtitle": "", "text": "It was 70.", "unit": "", "highlight": ""})
        assert "documentation" in [code_of(line) for line in old.requery(sql="SELECT fee FROM t").checks]


# ---- totals of a long result go by the place of a column

@pytest.mark.parametrize("names", [("price", "PRICE"), ("price", "price"), ('a"b', 'A"B')])
def test_totals_of_columns_with_one_name(names):
    n = 10_001
    first, second = ('"' + name.replace('"', '""') + '"' for name in names)
    with arrawi.Table(pd.DataFrame({"x": [90] * n, "y": [10] * n}), name="t") as table:
        card = table.ask("Both?", sql=f"SELECT x AS {first}, y AS {second} FROM t", chart_type="table",
                         model=lambda *a, **k: {"title": "Both", "subtitle": "", "text": "They differ.", "unit": "", "highlight": ""})
    assert [entry["total"] for entry in card.facts["whole_result"].values()] == [90 * n, 10 * n]


# ---- a redraw draws the number you name, whichever chart it came from and wherever you name it

TYPES = ["map", "column", "bar", "pie", "line", "heatmap", "number", "scatter", "bubble", "histogram", "dot", "deviation", "area", "interval"]
STARTS = {"bar": lambda names: dict(x="sales", y=names), "column": lambda names: dict(x=names, y="sales"), "pie": lambda names: dict(x=names, y="sales"),
          "map": lambda names: dict(y=names, value="sales"), "table": lambda names: {}, "scatter": lambda names: dict(x="sales", y="revenue")}
PLACES = {"city": ["Dubai", "Doha"], "country": ["UAE", "Qatar"], "area": ["North", "South"]}


@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("names", PLACES)
def test_the_number_you_name_is_drawn_or_refused(start, names):
    frame = pd.DataFrame({names: PLACES[names], "sales": [5, 10], "revenue": [900, 100]})
    if (start, names) == ("map", "area"):
        return                                              # an area is not a place a map finds
    before, drawn = draw(frame, start, **STARTS[start](names)), 0
    for new, named, role, beside in itertools.product(TYPES, ("sales", "revenue"), ("x", "y", "value"), (False, True)):
        options = {role: named, **({{"x": "y", "y": "x", "value": "y"}[role]: names} if beside else {})}
        try:
            chart = before.redraw(chart_type=new, **options)
        except ChartProblem:
            continue
        drawn += 1
        assert named in measures(chart.plan, chart.kinds), (new, options)
    assert drawn >= 20


@pytest.mark.parametrize("names", ["city", "country"])
def test_a_map_takes_another_number_and_refuses_two(names):
    frame = pd.DataFrame({names: PLACES[names], "sales": [5, 10], "revenue": [900, 100]})
    places = draw(frame, "map", y=names, value="sales")
    for options in (dict(x="revenue"), dict(x="revenue", y=names), dict(value="revenue")):
        assert places.redraw(**options).plan.value == "revenue"
    bars = draw(frame, "bar", x="sales", y=names)
    for refused in (lambda: places.redraw(x="revenue", value="sales"), lambda: draw(frame, "map", x="revenue", y=names, value="sales"),
                    lambda: bars.redraw(chart_type="map", x="revenue", y=names, value="sales")):
        with pytest.raises(ChartProblem, match="one number"):
            refused()


def test_a_histogram_says_where_its_column_goes():
    frame = pd.DataFrame({"area": list("abcd"), "sales": [5, 9, 2, 4], "revenue": [900, 100, 700, 300]})
    with pytest.raises(ChartProblem, match="x="):
        draw(frame, "bar", x="sales", y="area").redraw(chart_type="histogram", y="revenue")


def test_the_card_remembers_its_measure_in_a_file(tmp_path):
    frame = pd.DataFrame({"area": ["North", "South"], "revenue": [900, 100], "sales": [5, 10]})
    with arrawi.Table(frame, name="t") as table:
        card = table.ask("Revenue?", sql="SELECT area, revenue, sales FROM t", chart_type="bar",
                         model=lambda *a, **k: {"title": "Revenue", "subtitle": "", "text": "North took 900.", "unit": "", "highlight": ""})
    said = lambda c: [line for line in c.checks if code_of(line) == "chart_measure"]
    path = tmp_path / "card.json"
    card.redraw(chart_type="table").save(path)
    loaded = arrawi.Card.load(path)
    assert not said(loaded) and not said(loaded.redraw(chart_type="bar", x="revenue", y="area"))
    other = loaded.redraw(chart_type="bar", x="sales", y="area")
    assert said(other) and not said(other.reword(text="South sold 10."))


def test_a_card_without_an_answer_is_saved_and_loaded(tmp_path):
    with arrawi.Table(pd.DataFrame({"n": [1]}), name="t") as table:
        card = table.ask("Why?", model=lambda *a, **k: {"possible": False, "reason": "No column says why."})
    path = tmp_path / "card.json"
    card.save(path)
    assert arrawi.Card.load(path).status == card.status


# ---- translation and editing

def _card(frame, text, documentation=None):
    with arrawi.Table(pd.DataFrame(frame), name="t", documentation=documentation) as table:
        return table.ask("What?", sql="SELECT * FROM t", model=lambda *a, **k: {"title": "Title", "subtitle": "", "text": text, "unit": "", "highlight": ""})


def test_a_sentence_you_typed_is_looked_at_again_when_its_card_goes():
    first, other = _card({"n": [70]}, "It is 70."), _card({"n": [38]}, "It is 38.")
    story = arrawi.Narrative(cards=[first, other]).edit(cards=["Sales were 70.", first, other])
    assert not story.review()
    assert "70" in story.edit(cards=[story.cards[0], other]).review()


def test_a_translation_is_asked_for_once_more_when_a_typed_number_changes():
    asked = []

    def model(system, message, form, step=None):
        asked.append(message)
        return {"title": "", "subtitle": "", "opening": "", "closing": "",
                "items": [{"title": "المبيعات", "subtitle": "", "text": f"باع الغرب {30 if len(asked) == 1 else 70}."}]}
    card = _card({"area": ["West", "East"], "sales": [70, 30]}, "Sales reached 70.").reword(text="The West sold 70.")
    assert "70" in arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=model).body and len(asked) == 2
