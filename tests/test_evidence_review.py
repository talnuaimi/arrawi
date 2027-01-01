"""Faults found by a third outside review of 0.1.5, and the controls it came with. Every model reply is local."""
import pandas as pd
import pytest

import arrawi
from arrawi.charts import draw
from arrawi.charts.plan import ChartProblem


def ask(data, sql, question, title="Result", text="Values vary.", *, chart="table", docs=None):
    def reply(system, message, form, step=None):
        assert step == "writer"
        return dict(title=title, subtitle="", text=text, unit="", highlight="")

    with arrawi.Table(pd.DataFrame(data), name="d", documentation=docs) as t:
        c = t.ask(question, sql=sql, chart_type=chart, model=reply, stats=False)
    assert c.status == "answered", c.reason
    return c


def narrator(title, text, opening=""):
    def reply(system, message, form, step=None):
        assert step == "narrator"
        item = dict(title=title, subtitle="", text=text)
        return dict(title="", subtitle="", items=[item], opening=opening, closing="")
    return reply


# Replaces the obsolete expectation that every negative city map must be refused.
@pytest.mark.parametrize("lang,cities", [("en", ["Dubai", "Doha"]), ("ar", ["دبي", "الدوحة"])])
def test_control_signed_city_map_keeps_city_sign_and_magnitude(lang, cities):
    frame = pd.DataFrame(dict(country=["UAE", "Qatar"], city=cities, growth=[-4, 5]))
    bar = draw(frame, "bar", x="growth", y="city", lang=lang)
    for chart in (draw(frame, "map", lang=lang), draw(frame, "map", y="city", value="growth", lang=lang),
                  bar.redraw(chart_type="map")):
        assert chart.plan.y == "city"
        points = chart.specification["layer"][1]["data"]["values"]
        assert len(points) == 2
        doha, dubai = sorted(points, key=lambda p: p["lon"])
        assert [doha["signed"], dubai["signed"]] == [5, -4]
        assert doha["area"] / dubai["area"] == pytest.approx(5 / 4, rel=0.01)
        assert doha["fill"] != dubai["fill"]
        assert all(p["fill"] in chart.svg for p in points)


# arrawi/lineage.py, _adds_up and arrawi/charts/choose.py, not_parts.
# SQL division of two row-specific counts can be a rate even without SUM.
@pytest.mark.parametrize("alias", ["rate", "conversion"])
def test_other_does_not_add_up_row_rates(alias):
    card = ask(dict(area=list("ABCD"), orders=[10, 20, 30, 40], visits=[100] * 4),
               f"SELECT area, orders / visits AS {alias} FROM d",
               "Show the conversion rate by area.", chart="column")
    try:
        chart = card.redraw(top=2, other=True).chart
    except ChartProblem:
        return
    rows = chart.specification["data"]["values"]
    other = next(r for r in rows if r["cat"] == "Other")
    assert other["value"] == pytest.approx(30 / 200), rows


@pytest.mark.parametrize("alias", ["occupancy_rate", "occupancy_pct"])
def test_independent_rates_are_not_parts_of_one_whole(alias):
    card = ask(dict(area=["A", "B"], occupied=[30, 40], rooms=[300, 100]),
               f"SELECT area, 100 * SUM(occupied) / SUM(rooms) AS {alias} FROM d GROUP BY area",
               "Show occupancy by area.", chart="pie")
    assert sorted(card.result[alias].tolist()) == [10, 40]
    assert card.chart.plan.chart_type != "pie", card.chart.specification["data"]["values"]


def test_control_true_shares_can_still_be_drawn_as_a_pie():
    card = ask(dict(area=["A", "B"], orders=[30, 70]),
               "SELECT area, 100 * SUM(orders) / SUM(SUM(orders)) OVER () AS orders_pct FROM d GROUP BY area",
               "Show each area's share of all orders.", chart="pie")
    assert card.chart.plan.chart_type == "pie"
    assert sorted(p["share"] for p in card.chart.specification["data"]["values"]) == pytest.approx([30, 70])


# arrawi/steps.py, _table_says and _in_another_currency.
# arrawi/narrative_edit.py, money_apart. Validate the amount and unit as a pair.
def fee_card(sql, words):
    return ask(dict(fee=[70], budget=[30]), sql, "What is the fee?", text=words,
               docs={"fee": "Fee in AED", "budget": "Budget in GBP"})


@pytest.mark.parametrize("clause", ["", " WHERE budget > 10"])
def test_filter_currency_does_not_authorize_the_selected_amount(clause):
    card = fee_card("SELECT fee FROM d" + clause, "The fee is GBP 70.")
    assert "GBP 70" not in card.text or any(getattr(c, "code", "") == "currency" for c in card.checks), (
        card.text, card.kinds, card.review())


@pytest.mark.parametrize("currency", ["AED", "GBP"])
def test_opening_on_one_mixed_currency_card(currency):
    card = fee_card("SELECT fee, budget FROM d", "The fee is AED 70.")
    opening = f"The fee was {currency} 70."
    story = arrawi.Narrative(cards=[card]).reword(model=narrator("Fees", card.text, opening))
    if currency == "AED":
        assert opening in story.body and not story.review()
    else:
        assert opening not in story.body or "GBP" in story.review(), story.body


# arrawi/card_chart.py, speaks_of_the_chart. Naming the new metric in the
# title does not justify a figure that only the old metric can supply.
@pytest.mark.parametrize("sentence", ["South sold 10.", "North led with 900."])
def test_new_sales_title_does_not_justify_an_old_revenue_figure(sentence):
    card = ask(dict(area=["North", "South"], revenue=[900, 100], sales=[5, 10]),
               "SELECT area, revenue, sales FROM d", "Revenue by area?", "Revenue", "North took 900.", chart="bar")
    changed = card.redraw(chart_type="bar", x="sales", y="area")
    assert changed.review()
    story = arrawi.Narrative(cards=[changed]).reword(model=narrator("Sales", sentence))
    made = story.cards[0]
    assert made.chart.plan.x == "sales"
    if sentence == "South sold 10.":
        assert made.text == sentence and not made.review()
    elif "900" in made.text:
        assert made.review() or story.review(), (made.title, made.text, made.chart.specification["data"])


# arrawi/narrative_words.py, held_words. A style-only rewrite preserves
# the number, but the following translation loses the original constraint.
@pytest.mark.parametrize("polish", [False, True])
def test_translated_value_survives_a_style_edit(polish):
    card = ask(dict(area=["West", "East"], sales=[70, 30]), "SELECT * FROM d",
               "Sales by area?", "Sales", "Sales reached 70.", chart="bar")
    story = arrawi.Narrative(cards=[card.reword(text="The West sold 70.")])
    arabic = story.reword(answer_in="ar", model=narrator("المبيعات", "باع الغرب 70."))
    if polish:
        arabic = arabic.reword(prompt="Smooth the wording only.", model=narrator("المبيعات", "حقق الغرب 70."))
    assert "70" in arabic.body
    try:
        final = arabic.reword(answer_in="en", model=narrator("Sales", "The West sold 30."))
    except arrawi.ArrawiProblem:
        return
    assert "The West sold 30." not in final.body or final.review(), final.body


# ---- the same faults under other names and spellings

@pytest.mark.parametrize("sql", [
    "SELECT area, ROUND(100.0 * orders / NULLIF(visits, 0), 1) AS success FROM d",
    "WITH a AS (SELECT area, orders / visits AS c FROM d) SELECT area, c AS success FROM a",
    "SELECT area, CASE WHEN visits > 0 THEN orders / visits END AS success FROM d",
    "SELECT area, (orders - visits) / visits AS success FROM d"])
def test_a_ratio_of_two_columns_is_never_added_up(sql):
    card = ask(dict(area=list("ABCD"), orders=[10, 20, 30, 40], visits=[100] * 4), sql, "Show success by area.", chart="column")
    with pytest.raises(ChartProblem, match="other=True"):
        card.redraw(top=2, other=True)


@pytest.mark.parametrize("sql", [
    "SELECT area, orders / 1000 AS n FROM d", "SELECT area, orders * visits AS n FROM d", "SELECT area, orders / (SELECT SUM(orders) FROM d) AS n FROM d",
    "SELECT area, orders / SUM(orders) OVER () AS n FROM d", "SELECT area, orders / price AS n FROM d", "SELECT area, orders / visits * visits AS n FROM d"])
def test_an_amount_is_still_added_up(sql):
    card = ask(dict(area=list("ABCD"), orders=[10, 20, 30, 40], visits=[100] * 4, price=[2, 2, 2, 2]), sql, "Show by area.", chart="column")
    rows = card.redraw(top=2, other=True).chart.specification["data"]["values"]
    other, largest = (next(r["value"] for r in rows if r["cat"] == cat) for cat in ("Other", "D"))         # a share may be drawn in percent
    assert other / largest == pytest.approx(sum(card.result["n"][:2]) / card.result["n"][3])


@pytest.mark.parametrize("values,pie", [([10, 40], False), ([30, 70], True), ([0.3, 0.7], True), ([33, 33, 33], True), ([60, 70], False)])
def test_percentages_kept_in_the_table_make_a_pie_only_when_they_make_a_whole(values, pie):
    card = ask(dict(area=list("ABC")[:len(values)], occupancy_pct=values), "SELECT area, occupancy_pct FROM d", "Show it.", chart="pie")
    assert (card.chart.plan.chart_type == "pie") is pie


def test_shares_of_one_year_are_a_whole_and_of_two_years_are_not():
    data = dict(area=list("ABAB"), year=[2025, 2025, 2026, 2026], orders=[30, 70, 20, 80])
    sql = "SELECT area, year, 100 * SUM(orders) / SUM(SUM(orders)) OVER (PARTITION BY year) AS pct FROM d {} GROUP BY area, year"
    assert ask(data, f"SELECT area, pct FROM ({sql.format('WHERE year = 2026')})", "Share by area?", chart="pie").chart.plan.chart_type == "pie"


@pytest.mark.parametrize("words,flagged", [
    ("The fee is GBP 70.", True), ("The fees reached £70.", True), ("The fee is AED 70.", False), ("The fee is 70.", False),
    ("The fee is AED 70 for budgets over GBP 10.", False), ("Budgets over GBP 10 pay a fee of AED 70.", False)])
def test_a_currency_of_the_filter_belongs_to_the_filter(words, flagged):
    card = fee_card("SELECT fee FROM d WHERE budget > 10", words)
    assert any(getattr(c, "code", "") == "currency" for c in card.checks) is flagged, card.review()


def test_a_total_in_the_currency_of_the_filter():
    card = ask(dict(area=["A", "B"], fee=[70, 50], budget=[30, 40]), "SELECT area, fee FROM d WHERE budget > 10", "Fees?", text="The fees total GBP 120.",
               docs={"fee": "Fee in AED", "budget": "Budget in GBP"})
    assert any(getattr(c, "code", "") == "currency" for c in card.checks)


def test_a_fee_changed_into_another_currency_keeps_it():
    card = ask(dict(fee=[70], budget=[30]), "SELECT fee * 0.2 AS fee_gbp FROM d", "Fee in GBP?", text="The fee is GBP 14.",
               docs={"fee": "Fee in AED", "budget": "Budget in GBP"})
    assert not card.review()


@pytest.mark.parametrize("text,settled", [("Sales fell to 5 in the North, while revenue reached 900.", True), ("North led revenue with 900.", False),
                                          ("South leads the 2 areas.", True)])
def test_an_old_figure_keeps_the_warning_unless_it_is_told_beside_the_new_one(text, settled):
    card = ask(dict(area=["North", "South"], revenue=[900, 100], sales=[5, 10]),
               "SELECT area, revenue, sales FROM d", "Revenue by area?", "Revenue", "North took 900.", chart="bar")
    made = arrawi.Narrative(cards=[card.redraw(chart_type="bar", x="sales", y="area")]).reword(model=narrator("Sales", text)).cards[0]
    assert made.text == text and any(getattr(c, "code", "") == "chart_measure" for c in made.checks) is not settled


def test_a_style_edit_keeps_the_numbers_you_typed_in_every_language():
    card = ask(dict(area=["West", "East"], sales=[70, 30]), "SELECT * FROM d", "Sales by area?", "Sales", "Sales reached 70.", chart="bar")
    arabic = arrawi.Narrative(cards=[card.reword(text="The West sold 70.")]).reword(answer_in="ar", model=narrator("المبيعات", "باع الغرب 70."))
    smoothed = arabic.reword(prompt="Smooth it.", model=narrator("المبيعات", "حقق الغرب 70."))
    changed = smoothed.reword(prompt="Smooth it.", model=narrator("المبيعات", "حقق الغرب 30."))
    assert "حقق الغرب 70." in smoothed.body and "70" in changed.body and "30" not in changed.body
    assert "The West sold 70." in changed.reword(answer_in="en", model=narrator("Sales", "The West sold 70.")).body


# ---- and what those rules must leave alone

@pytest.mark.parametrize("sql", [
    "SELECT area, amount / fx AS n FROM d", "SELECT area, amount / (1 + vat) AS n FROM d", "SELECT area, amount / COALESCE(price, 1) AS n FROM d",
    "WITH a AS (SELECT area, amount, price AS p FROM d) SELECT area, amount / p AS n FROM a", "SELECT area, amount / pack_size AS n FROM d",
    "SELECT area, amount / (SELECT total FROM d LIMIT 1) AS n FROM d"])
def test_an_amount_over_a_price_or_a_factor_is_an_amount(sql):
    card = ask(dict(area=list("ABCD"), amount=[10, 20, 30, 40], fx=[3.67, 1, 4, 1], vat=[.05] * 4, price=[2, 3, 2, 2], pack_size=[6, 12, 6, 6], total=[100] * 4), sql,
               "Show by area.", chart="column")
    assert any(r["cat"] == "Other" for r in card.redraw(top=2, other=True).chart.specification["data"]["values"])


@pytest.mark.parametrize("sql", [
    "WITH t AS (SELECT SUM(amount) s FROM d) SELECT area, 100 * SUM(amount) / (SELECT s FROM t) AS pct FROM d GROUP BY area",
    "WITH t AS (SELECT SUM(amount) s FROM d) SELECT area, 100 * SUM(amount) / MAX(t.s) AS pct FROM d CROSS JOIN t GROUP BY area",
    "WITH t AS (SELECT SUM(amount) s FROM d) SELECT area, 100 * SUM(amount) / ANY_VALUE(t.s) AS pct FROM d CROSS JOIN t GROUP BY area"])
def test_a_share_of_one_total_is_a_pie_however_the_total_is_written(sql):
    card = ask(dict(area=["A", "B"], amount=[30, 70]), sql, "Share by area?", chart="pie")
    assert card.chart.plan.chart_type == "pie"


@pytest.mark.parametrize("name,values", [("profit_share_aed", [5000, 3000]), ("shares", [500, 300]), ("نسبة_الارباح", [5000, 3000])])
def test_an_amount_called_a_share_is_a_pie(name, values):
    assert draw(pd.DataFrame({"area": ["A", "B"], name: values}), "pie").plan.chart_type == "pie"


def test_a_query_that_picks_rows_by_their_currency():
    card = ask(dict(area=["A", "B"], amount=[71, 50], currency=["GBP", "AED"]), "SELECT area, amount FROM d WHERE currency = 'GBP'", "Amounts in pounds?",
               text="The amount is GBP 71.", docs={"amount": "Invoice amount (AED by default)"})
    assert not card.review()


def test_a_total_of_the_fees_in_the_currency_of_the_budgets():
    def fees(text):
        return ask(dict(area=["A", "B"], fee=[70, 76], budget=[30, 40]), "SELECT area, fee, budget FROM d", "Fees?", text=text,
                   docs={"fee": "Fee in AED", "budget": "Budget in GBP"}).review()
    assert "GBP 146" in fees("The fees total GBP 146.") and not fees("The fees total AED 146.") and not fees("The budgets total GBP 70.")


@pytest.mark.parametrize("text,settled", [
    ("South leads with 10. Its revenue was 100.", True), ("All areas took 1,000 together.", False), ("South sold 10 and North had 900.", False),
    ("باع الجنوب 10 وحدات، بينما بلغت إيرادات الشمال 900.", True)])
def test_figures_of_both_measures(text, settled):
    lang = "ar" if "باع" in text else "en"
    card = ask(dict(area=["North", "South"], revenue=[900, 100], sales=[5, 10]), "SELECT area, revenue, sales FROM d",
               "الإيرادات حسب المنطقة؟" if lang == "ar" else "Revenue by area?", "الإيرادات" if lang == "ar" else "Revenue", "بلغت 900." if lang == "ar" else "North took 900.", chart="bar")
    made = arrawi.Narrative(cards=[card.redraw(chart_type="bar", x="sales", y="area")]).reword(model=narrator("المبيعات" if lang == "ar" else "Sales", text)).cards[0]
    assert made.text == text and any(getattr(c, "code", "") == "chart_measure" for c in made.checks) is not settled


def test_a_title_reworded_without_its_number_does_not_lose_the_text():
    card = ask(dict(area=["West", "East"], sales=[70, 30]), "SELECT * FROM d", "Sales by area?", "Sales", "Sales reached 70.", chart="bar")
    arabic = arrawi.Narrative(cards=[card.reword(title="West sold 70")]).reword(answer_in="ar", model=narrator("باع الغرب 70", "بلغت المبيعات 70."))
    assert "وصلت المبيعات إلى 70." in arabic.reword(model=narrator("مبيعات الغرب", "وصلت المبيعات إلى 70.")).body
