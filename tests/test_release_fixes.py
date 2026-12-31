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


# ---- found by the check of the fixes themselves

def _says(*texts):
    """A model that writes these texts one after the other, and the messages it got."""
    asked = []

    def model(system, message, form, step=None):
        asked.append(message)
        item = {"title": "Result", "subtitle": "", "text": texts[min(len(asked), len(texts)) - 1]}
        item["title"] = "Result" if item["text"].isascii() else "نتيجة"
        return {"title": "", "subtitle": "", "opening": "", "closing": "", "items": [item]} if step == "narrator" else {**item, "unit": "", "highlight": ""}
    return model, asked


@pytest.mark.parametrize("how", ["card", "narrative"])
def test_an_old_card_with_hidden_documentation_keeps_it_hidden(how):
    from pathlib import Path
    card = arrawi.Card.load(Path(__file__).parent / "fixtures" / "card_saved_by_014_documentation_off.json")
    model, asked = _says("It was USD 70.", "It was 70.")
    arrawi.use(model=model)
    card.reword(max_words=30) if how == "card" else arrawi.Narrative(cards=[card]).reword()
    assert len(asked) == 2 and "USD" in asked[1].split("could not be used")[-1]
    assert "Fee in" not in asked[1] and "AED" not in asked[1].split("could not be used")[-1]


def test_the_note_about_left_out_documentation_stays_until_you_ask_again(tmp_path):
    from pathlib import Path
    with arrawi.Table(pd.DataFrame({"fee": [70]}), name="t", documentation={"fee": "The fee"}) as table:
        table.use(model=_says("It was 70.")[0])
        card = arrawi.Card.load(Path(__file__).parent / "fixtures" / "card_saved_by_014.json", table=table)
        for _ in range(3):
            card = card.requery(sql="SELECT fee FROM t")
            assert "documentation" in [code_of(line) for line in card.checks]
            card.save(tmp_path / "card.json")
            card = arrawi.Card.load(tmp_path / "card.json", table=table)


@pytest.mark.parametrize("typed,values,notes,arabic", [
    ("Fees were 70 pounds.", [70], "Price in GBP", "بلغت الرسوم 70 جنيها."),
    ("Fees were Dhs 70.", [70], "Price in AED", "بلغت الرسوم 70 درهما."),
    ("Profit was -26.", [-26], "Profit", "بلغت الخسارة 26."),
])
def test_a_correct_translation_of_your_words_is_taken(typed, values, notes, arabic):
    card = _card({"n": values}, f"It is {values[0]}.", {"n": notes}).reword(text=typed)
    model, asked = _says(arabic)
    assert arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=model).body == arabic and len(asked) == 1


@pytest.mark.parametrize("typed,values,notes,arabic", [
    ("Fees were USD 70.", [70], "Price in AED", "بلغت الرسوم 70 درهما."),
    ("Fees were 70.", [70], "Price in AED", "بلغت الرسوم 70 دولارا."),
    ("Profit was 26.", [26], "Profit", "بلغ الربح -26."),
    ("Profit was -26, against 30.", [-26, 30], "Profit", "بلغ الربح 26، أقل من 30."),
    ("Fees were 70 rupees.", [70], "Price in AED", "بلغت الرسوم 70 درهما."),
    ("There were 70 flats.", [70], "Price in AED", "كان هناك 70 درهما."),
])
def test_a_wrong_translation_of_your_words_is_refused(typed, values, notes, arabic):
    card = _card({"n": values}, f"It is {values[0]}.", {"n": notes}).reword(text=typed)
    with pytest.raises(arrawi.ArrawiProblem):
        arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=_says(arabic)[0])


def test_a_currency_on_a_card_with_hidden_documentation_can_be_translated():
    with arrawi.Table(pd.DataFrame({"z": [70, 30]}), name="t", documentation={"z": "Price in AED"}) as table:
        card = table.ask("Price?", sql="SELECT z FROM t", documentation=False, model=_says("It cost AED 70.")[0])
    assert "درهم" in arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=_says("كلف 70 درهم.")[0]).body


def test_a_reword_keeps_what_was_said_about_the_chart():
    frame = pd.DataFrame({"product": ["Bread", "Milk"], "sales": [5, 9]})
    model = _says("Milk sold 9.")[0]
    with arrawi.Table(frame, name="t") as table:
        card = table.ask("Sales?", sql="SELECT product, sales FROM t", chart_type="map", model=model)
    assert card.chart.plan.notes
    for after in (card.reword(text="Milk sold 9 of them."), arrawi.Narrative(cards=[card]).reword(model=model).cards[0]):
        assert after.chart.plan.notes == card.chart.plan.notes


def test_a_year_no_card_ever_held_is_not_asked_about_when_cards_change():
    first, years = _card({"n": [70]}, "It is 70."), _card({"year": [2024, 2025], "n": [5, 9]}, "It was 9 in 2025.")
    story = arrawi.Narrative(cards=[arrawi.TextCard("In 2026 they grew."), first], title="Flats in Dubai, 2026")
    assert not story.edit(cards=[story.cards[0], years]).review()


def test_a_number_card_draws_the_number_you_name():
    one = pd.DataFrame({"sales": [5], "revenue": [900]})
    number = draw(one, "number", value="sales")
    assert [number.redraw(**o).plan.value for o in (dict(x="revenue"), dict(y="revenue"), dict(y=["revenue"]))] == ["revenue"] * 3
    assert draw(one, "number", y="revenue").plan.value == "revenue"
    for refused in (lambda: number.redraw(y="revenue", value="sales"), lambda: number.redraw(x="sales", y="revenue"),
                    lambda: draw(one, "number", y="revenue", value="sales")):
        with pytest.raises(ChartProblem):
            refused()


def test_a_map_of_places_takes_the_number_you_name():
    frame = pd.DataFrame({"city": ["Dubai", "Doha"], "longitude": [55.3, 51.5], "latitude": [25.2, 25.3], "sales": [5, 10], "revenue": [900, 100]})
    dots = draw(frame, "map", x="longitude", y="latitude", value="sales").redraw(x="revenue").plan
    assert (dots.x, dots.y, dots.value) == ("longitude", "latitude", "revenue")
    assert draw(frame, "bar", x="sales", y="city").redraw(chart_type="map", x="revenue").plan.value == "revenue"
    assert draw(frame, "map", x="revenue").plan.value == "revenue"


@pytest.mark.parametrize("new", [t for t in TYPES if t not in ("line", "area")])
def test_a_list_of_columns_is_refused_in_a_sentence(new):
    frame = pd.DataFrame({"city": ["Dubai", "Doha"], "sales": [5, 10], "revenue": [900, 100]})
    with pytest.raises(ChartProblem):
        draw(frame, "bar", x="sales", y="city").redraw(chart_type=new, y=["sales", "revenue"])


def test_wrong_documentation_does_not_stop_an_answer():
    assert _card({"g": [0.32, 0.1]}, "It is 0.32.", {"g": {"description": "A year", "dataType": "year"}}).status == "answered"


@pytest.mark.parametrize("notes,own,arabic", [("Price in SAR", "Fees were 70 riyals.", "بلغت الرسوم OMR 70."), ("Price in AED", "Fees were 70 dirhams.", "بلغت الرسوم MAD 70.")])
def test_a_translation_does_not_move_money_to_another_country(notes, own, arabic):
    with pytest.raises(arrawi.ArrawiProblem):
        arrawi.Narrative(cards=[_card({"n": [70]}, own, {"n": notes})]).reword(answer_in="ar", model=_says(arabic)[0])


def test_an_agency_is_not_a_currency():
    assert not _card({"agency": ["DHS", "FBI"], "staff": [70, 30]}, "DHS has 70 staff.").checks


def test_a_number_card_named_by_an_axis_can_be_changed():
    one = pd.DataFrame({"sales": [5], "revenue": [900]})
    number = draw(one, "number", x="revenue")
    assert number.redraw(value="sales").plan.value == number.redraw(y="sales").plan.value == "sales"


def test_a_saved_card_whose_plan_names_axes_it_never_had_still_loads(tmp_path):
    import json
    for values, chart_type, axes in (({"sales": [5], "revenue": [900]}, "number", {"x": "sales", "y": "revenue"}),
                                     ({"area": ["a", "b"], "sales": [5, 9], "revenue": [1, 2]}, "table", {"y": ["sales", "revenue"]})):
        card = _card(values, "It is 5.").redraw(chart_type=chart_type)
        path = tmp_path / f"{chart_type}.json"
        card.save(path)
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["chart"].update(axes)                         # as 0.1.4 wrote them
        path.write_text(json.dumps(saved), encoding="utf-8")
        assert arrawi.Card.load(path).chart.plan.chart_type == chart_type
    assert draw(pd.DataFrame({"a": ["x", "y"], "n": [1, 2], "m": [3, 4]}), "table", y=["n", "m"]).plan.chart_type == "table"


def test_a_map_never_uses_half_a_place():
    frame = pd.DataFrame({"city": ["Dubai", "Doha"], "longitude": [55.3, 51.5], "latitude": [25.2, 25.3], "sales": [5, 10], "revenue": [900, 100]})
    dots = draw(frame, "map", x="longitude", y="latitude", value="sales")
    for options in (dict(x="latitude", y="revenue"), dict(x="revenue", y="longitude"), dict(y="revenue")):
        plan = dots.redraw(**options).plan
        assert (plan.x, plan.y, plan.value) == ("longitude", "latitude", "revenue")
    with pytest.raises(ChartProblem, match="one number"):
        dots.redraw(x="revenue", y="sales")
    own = frame.rename(columns={"longitude": "px", "latitude": "py"})
    plan = draw(own, "map", x="px", y="py", value="sales").redraw(x="revenue").plan
    assert (plan.x, plan.y, plan.value) == ("px", "py", "revenue")
