"""Faults found by a second outside review of 0.1.5, and the controls it came with. Every model reply is local."""
import pandas as pd
import pytest

import arrawi
from arrawi.charts.plan import ChartProblem


def writer(text, title="Result"):
    def reply(system, message, schema, step=None):
        assert step == "writer"
        return dict(title=title, subtitle="", text=text, unit="", highlight="")
    return reply


def narrator(*items, opening=""):
    def reply(system, message, schema, step=None):
        assert step == "narrator"
        return dict(title="", subtitle="", opening=opening, closing="", items=[dict(title=title, subtitle="", text=text) for title, text in items])
    return reply


def ask(data, sql, text="The figures vary.", *, docs=None, title="Result", question="Show the result.", chart="table"):
    with arrawi.Table(pd.DataFrame(data), name="d", documentation=docs) as table:
        card = table.ask(question, sql=sql, model=writer(text, title), chart_type=chart, stats=False)
    assert card.status == "answered", card.reason
    return card


# ---- what adds up, and what a map shows

RATES = dict(area=list("ABCD"), orders=[10, 20, 30, 40], visits=[100] * 4)


def test_other_never_adds_rates_that_went_through_a_filter():
    card = ask(RATES, """WITH a AS (SELECT area, SUM(orders) n, SUM(visits) m FROM d GROUP BY 1), b AS (SELECT area, n, m FROM a WHERE m > 0)
                         SELECT area, n / m AS rate FROM b""", chart="column")
    with pytest.raises(ChartProblem, match="other=True"):
        card.redraw(top=2, other=True)


def test_a_pie_of_averages():
    card = ask(dict(area=list("AAAB"), rent=[100, 100, 100, 300]), "SELECT area, AVG(rent) AS mean_rent FROM d GROUP BY area", chart="bar")
    with pytest.raises(ChartProblem, match="Use a bar chart"):
        card.redraw(chart_type="pie")
    asked = ask(dict(area=list("AAAB"), rent=[100, 100, 100, 300]), "SELECT area, AVG(rent) AS mean_rent FROM d GROUP BY area", chart="pie")
    assert asked.chart.plan.chart_type != "pie" and any("does not fit" in note for note in asked.chart.plan.notes)


@pytest.mark.parametrize("earlier", ["pie", "other"])
def test_a_chart_saved_before_it_was_refused_still_opens(tmp_path, monkeypatch, earlier):
    """An earlier Arrawi drew averages as a pie, and added them into "Other". The file opens, as bars, and says so."""
    from arrawi.charts import Chart, choose
    from arrawi.charts.views import bars
    card = ask(dict(area=list("ABCD"), rent=[100, 300, 200, 50]), "SELECT area, AVG(rent) AS mean_rent FROM d GROUP BY area", chart="bar")
    with monkeypatch.context() as before:
        before.setattr(choose, "not_parts", lambda *a: False)
        before.setattr(bars, "check_other_is_honest", lambda *a: None)
        old = card.redraw(chart_type="pie") if earlier == "pie" else card.redraw(top=2, other=True)
        old.save(tmp_path / "card.json")
        old.chart.save(tmp_path / "chart.json")
    loaded = arrawi.Card.load(tmp_path / "card.json")
    for chart in (loaded.chart, Chart.load(tmp_path / "chart.json"), loaded.redraw(decimals=1).chart):
        assert chart.plan.chart_type == "bar" and not chart.plan.other and (chart.plan.x, chart.plan.y) == ("mean_rent", "area")
    for chart in (loaded.chart, Chart.load(tmp_path / "chart.json")):
        assert any("earlier Arrawi" in note for note in chart.plan.notes)


def test_a_saved_pie_with_a_highlight_bars_cannot_take_still_opens(tmp_path, monkeypatch):
    from arrawi.charts import Chart, choose, draw
    frame = pd.DataFrame(dict(month=pd.date_range("2024-01-01", periods=5, freq="MS"), avg_rent=[1, 2, 3, 4, 5]))
    with monkeypatch.context() as before:
        before.setattr(choose, "not_parts", lambda *a: False)
        draw(frame, "pie", highlight="Jan 2024").save(tmp_path / "chart.json")
    assert Chart.load(tmp_path / "chart.json").plan.chart_type == "bar"


def test_a_pie_of_totals_still_works():
    card = ask(dict(area=list("AAAB"), rent=[100, 100, 100, 300]), "SELECT area, SUM(rent) AS total_rent FROM d GROUP BY area", chart="bar")
    rows = card.redraw(chart_type="pie").chart.specification["data"]["values"]
    assert sorted(r["share"] for r in rows) == pytest.approx([50, 50])


def test_a_map_of_cities_drawn_as_countries_says_so():
    card = ask(dict(city=["Deira", "Karama"], country=["UAE", "Qatar"], growth=[4, 5]), "SELECT city, country, growth FROM d",
               question="Map growth by city.", chart="map")
    notice = " ".join([card.review(), *map(str, card.chart.plan.notes)]).lower()
    assert card.chart.plan.chart_type == "map" and card.chart.plan.y == "country" and "not cities" in notice


def test_a_sparse_result_gets_a_whole_result_summary():
    refund = pd.Series(pd.NA, index=range(100_000), dtype="Float64")
    refund.iloc[2718] = 123
    card = ask(dict(row_id=range(len(refund)), refund=refund), "SELECT refund FROM d ORDER BY row_id", question="List refunds.")
    assert card.facts.get("result_cut") and card.facts["whole_result"]["refund"]["total"] == 123


# ---- the words and the result they describe

def test_an_unused_column_does_not_allow_its_currency():
    card = ask(dict(fee=[70], budget=[30]), "SELECT fee FROM d", "The fee is GBP 70.",
               docs={"fee": "Fee in AED", "budget": "Budget in GBP"}, question="What is the fee?")
    assert any(c.code == "currency" for c in card.checks)


@pytest.mark.parametrize("title", ["Fees reached AED 70", "Fees"])
@pytest.mark.parametrize("wrong", ["The price was GBP 70.", "The price in GBP was 70."])
def test_an_amount_keeps_its_currency_in_a_narrative(title, wrong):
    a = ask({"n": [70]}, "SELECT n FROM d", "The price was AED 70.", docs={"n": "Price in AED"})
    b = ask({"n": [30]}, "SELECT n FROM d", "The price was GBP 30.", docs={"n": "Price in GBP"})
    story = arrawi.Narrative(cards=[a, b], title=title)
    revised = story.reword(model=narrator(("Price", a.text), ("Price", b.text), opening=wrong))
    assert wrong not in revised.body or "GBP" in revised.review()


def test_a_second_translation_keeps_the_number_you_typed():
    card = ask(dict(area=["West", "East"], sales=[70, 30]), "SELECT * FROM d", "Sales reached 70.", chart="bar").reword(text="The West sold 70.")
    arabic = arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=narrator(("المبيعات", "باع الغرب 70.")))
    assert "70" in arabic.body
    try:
        english = arabic.reword(answer_in="en", model=narrator(("Sales", "The West sold 30.")))
    except arrawi.ArrawiProblem:
        return
    assert "The West sold 30." not in english.body or any(token in english.review() for token in ("30", "70", "number"))


def test_unchanged_words_do_not_clear_the_warning_about_the_chart():
    card = ask(dict(area=["North", "South"], revenue=[900, 100], sales=[5, 10]), "SELECT area, revenue, sales FROM d", "North took 900.",
               chart="bar", title="Revenue", question="Revenue by area?")
    changed = card.redraw(chart_type="bar", x="sales", y="area")
    assert changed.chart.plan.x == "sales" and changed.review()
    revised = arrawi.Narrative(cards=[changed]).reword(model=narrator((card.title, card.text)))
    current = revised.cards[0]
    assert current.text == card.text and any(c.code == "chart_measure" for c in current.checks)


def _ask_money(sql, text, **more):
    return ask(dict(fee=[70, 20], budget=[30, 45], area=["A", "B"], flats=[3, 4]), sql, text,
               docs={"fee": "Fee in AED", "budget": "Budget in GBP"}, question="What is it?", **more)


@pytest.mark.parametrize("sql,text,flagged", [
    ("SELECT fee FROM d", "The fee is AED 70.", False), ("SELECT SUM(fee) AS x FROM d", "It is AED 90.", False), ("SELECT SUM(fee) AS x FROM d", "It is GBP 90.", True),
    ("SELECT MAX(x) AS y FROM (SELECT fee AS x FROM d) AS t", "The highest is AED 70.", False), ("SELECT * FROM d", "A pays AED 70 of GBP 30.", False),
    ("SELECT * FROM d", "A pays GBP 70.", True), ("SELECT area, fee, budget FROM d", "The budget in GBP was 70.", True),
    ("SELECT fee, budget FROM d", "Together the budgets are GBP 75.", False), ("SELECT COUNT(*) AS n FROM d WHERE fee > 50", "One area pays over AED 50.", False),
    ("SELECT area, flats FROM d", "A has 3 flats, GBP 3 each.", True), ("SELECT area, fee, budget FROM d", "Against its budget in GBP, A charges 70 in fees.", False),
    ("SELECT area, fee, budget FROM d", "A's fee (70) is over twice its GBP budget.", False), ("SELECT * FROM d WHERE budget > 20", "Both have budgets over GBP 20.", False),
    ("SELECT a, b FROM d AS t(a, b, c, e)", "A pays AED 70.", False), ("SELECT fee FROM d WHERE (fee > 50)", "The fee is GBP 70.", True),
    ("WITH t AS MATERIALIZED (SELECT fee FROM d) SELECT fee FROM t", "The fee is GBP 70.", True), ("SELECT area, fee, budget FROM d WHERE fee >= 70", "A's fee is GBP 70.", True),
    ("SELECT area, fee, budget FROM d", "Budgets are in GBP and the fee is 70.", False), ("SELECT area, fee, budget FROM d", "A's fee of 70 exceeds GBP budgets.", False),
    ("SELECT fee, budget FROM d", "In 2026 the fee in AED reached 70.", False)])
def test_a_currency_goes_with_the_columns_of_the_query(sql, text, flagged):
    card = _ask_money(sql, text)
    assert any(c.code == "currency" for c in card.checks) is flagged, card.checks


def test_a_currency_said_of_the_whole_table():
    for docs in ({"(table)": "One row is one sale. All amounts are in AED"}, {"currency": "Always AED"}):
        card = ask(dict(price=[70, 20], currency=["x", "x"]), "SELECT SUM(price) AS total FROM d", "The total is AED 90.", docs=docs)
        assert not card.checks


def test_the_currency_column_of_another_amount_does_not_count():
    card = ask(dict(fee=[70], budget=[30], budget_currency=["y"]), "SELECT fee FROM d", "The fee is GBP 70.", docs={"fee": "Fee in AED", "budget_currency": "Always GBP"})
    assert any(c.code == "currency" for c in card.checks)


def test_a_title_number_without_a_currency():
    a = ask({"n": [70]}, "SELECT n FROM d", "The price was AED 70.", docs={"n": "Price in AED"})
    b = ask({"n": [30]}, "SELECT n FROM d", "The price was GBP 30.", docs={"n": "Price in GBP"})
    def opening(title, text):
        return arrawi.Narrative(cards=[a, b], title=title).reword(model=narrator(("Price", a.text), ("Price", b.text), opening=text)).body
    assert "AED 500" in opening("A target of 500", "The target was AED 500.")
    assert "GBP 70" not in opening("Fees reached 70", "Fees reached GBP 70.")


def test_a_new_title_does_not_free_the_number_you_typed():
    card = ask(dict(area=["West", "East"], sales=[70, 30]), "SELECT * FROM d", "Sales reached 70.", chart="bar").reword(text="The West sold 70.")
    arabic = arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=narrator(("المبيعات", "باع الغرب 70."))).cards[0].reword(title="عنواني")
    with pytest.raises(arrawi.ArrawiProblem):
        arrawi.Narrative(cards=[arabic]).reword(answer_in="en", model=narrator(("My title", "The West sold 30.")))


def test_your_words_can_be_smoothed_after_a_translation():
    card = ask(dict(area=["West", "East"], sales=[70, 30]), "SELECT * FROM d", "Sales reached 70.", chart="bar").reword(text="The West sold 70.")
    arabic = arrawi.Narrative(cards=[card]).reword(answer_in="ar", model=narrator(("المبيعات", "باع الغرب 70.")))
    assert "حقق" in arabic.reword(prompt="shorter", model=narrator(("المبيعات", "حقق الغرب 70."))).body


def test_the_note_about_countries_stays_after_another_change():
    card = ask(dict(city=["Deira", "Karama"], country=["UAE", "Qatar"], growth=[-4, 5]), "SELECT city, country, growth FROM d", chart="map")
    assert any("not cities" in note for note in card.redraw(decimals=1).chart.plan.notes)
    assert not any("not cities" in note for note in card.redraw(y="country").chart.plan.notes)


def test_a_year_in_a_title_and_its_own_amount_may_be_repeated():
    a = ask({"n": [70]}, "SELECT n FROM d", "The price was AED 70.", docs={"n": "Price in AED"})
    story = arrawi.Narrative(cards=[a], title="Against a target of AED 500", subtitle="August 2026")
    opening = "In August 2026 the target was AED 500."
    assert opening in story.reword(model=narrator(("Price", a.text), opening=opening)).body
    assert "GBP 500" not in story.reword(model=narrator(("Price", a.text), opening="The target was GBP 500.")).body


@pytest.mark.parametrize("words,settled", [("North took 900 in revenue.", False), ("South leads on sales with 10.", True), ("North is ahead.", False), ("North took 900, ahead of 1 other.", False), ("The 2 areas sold 15 together.", True),
                                           ("South leads on sales, though North has the revenue.", True)])
def test_new_words_clear_the_warning_only_when_they_tell_of_the_chart(words, settled):
    card = ask(dict(area=["North", "South"], revenue=[900, 100], sales=[5, 10]), "SELECT area, revenue, sales FROM d", "North took 900.", chart="bar", title="Revenue")
    changed = card.redraw(chart_type="bar", x="sales", y="area")
    title = "Sales" if settled else "Areas"
    asked = []
    def reply(system, message, schema, step=None):
        asked.append(message)
        return dict(title=title, subtitle="", text=words, unit="", highlight="", opening="", closing="", items=[dict(title=title, subtitle="", text=words)])
    story = arrawi.Narrative(cards=[changed]).reword(model=reply).cards[0]
    changed.own_settings = {**(changed.own_settings or {}), "model": reply}
    for made in (story, changed.reword(max_words=30)):
        assert any(c.code == "chart_measure" for c in made.checks) is not settled
    assert all("chart now shows sales" in message for message in asked)


@pytest.mark.parametrize("sql,drawn", [("WITH a AS (SELECT area, SUM(orders) n FROM d GROUP BY 1), t AS (SELECT SUM(visits) m FROM d) SELECT area, n / m AS rate FROM a, t", True),
                                       ("WITH a AS (SELECT area, SUM(orders) n, SUM(SUM(visits)) OVER () m FROM d GROUP BY 1), b AS (SELECT * FROM a WHERE n > 0) SELECT area, n / m AS rate FROM b", True),
                                       ("WITH a AS (SELECT area, SUM(orders) n, SUM(visits) m FROM d GROUP BY 1) SELECT area, n / m AS rate FROM (SELECT * FROM a ORDER BY m) AS b", False)])
def test_a_share_of_one_whole_is_still_added_up(sql, drawn):
    card = ask(RATES, sql, chart="column")
    if drawn:
        assert any(note.startswith("Other: 2") for note in card.redraw(top=2, other=True).chart.plan.notes)
    else:
        with pytest.raises(ChartProblem):
            card.redraw(top=2, other=True)


# ---- the same question with and without documentation: only the documentation differs

def test_a_definition_and_a_list_of_values_change_only_their_own_text():
    frame = pd.DataFrame(dict(branch_id=[110, 210], year=[2008, 2009], city=["Sharjah", "Dubai"], sales=[100, 200], growth_rate=[0.32, 0.26]))
    definition, values = "Total sales revenue", "Values: Sharjah, Dubai"
    messages = []
    for condition in ("S", "D", "E", "DE"):
        docs = {}
        if "D" in condition:
            docs["sales"] = definition
        if "E" in condition:
            docs["city"] = values

        def stop(system, message, schema, step=None):
            assert step == "analyst"
            assert (definition in message) == ("D" in condition) and (values in message) == ("E" in condition)
            messages.append((system, message.replace(": " + definition, "").replace(": " + values, ""), schema))
            return {"possible": False, "reason": "Stop after recording the prompt."}

        with arrawi.Table(frame, name="d", documentation=docs) as table:
            table.ask("Which city sold more?", model=stop, stats=False, documentation=bool(docs))
    assert len(messages) == 4 and all(m == messages[0] for m in messages)
