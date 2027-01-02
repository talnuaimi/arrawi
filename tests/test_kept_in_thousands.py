"""A column kept in thousands, millions or billions: every place that shows its numbers shows them in full, once."""
import re

import pandas as pd
import pytest

import arrawi
from arrawi import quantity, scale, steps
from arrawi.terms import mixed_words

CITIES = ["Dubai", "Sharjah", "Ajman", "Fujairah"]
BY_CITY = "SELECT city, SUM(flats) AS flats, SUM(revenue) AS revenue FROM sales GROUP BY city ORDER BY revenue DESC"
REVENUE = "SELECT city, SUM(revenue) AS revenue FROM sales GROUP BY city ORDER BY revenue DESC"


def model(text="Sharjah leads.", unit="{} thousand AED", sql=REVENUE, title="Sharjah leads", subtitle="By city", sent=None, task="cn.rank"):
    def reply(system, message, form, step=None):
        if sent is not None:
            sent.append(message)
        if "sql" in form["properties"]:
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": [], "sql": sql, "task": task, "chart": ""}
        return {"title": title, "subtitle": subtitle, "text": text, "unit": unit}
    return reply


@pytest.fixture
def table():
    return arrawi.Table(pd.DataFrame({"city": CITIES, "flats": [219, 177, 156, 93], "revenue": [197100, 212400, 210600, 167400]}), name="sales",
                        documentation={"flats": "Number of flats sold", "revenue": "Total paid, in thousands of AED"})


def ask(table, **said):
    options = {k: said.pop(k) for k in ("documentation", "answer_in") if k in said}
    arrawi.use(model=model(**said))
    return table.ask("Which city had the highest revenue?", **options)


def numbers_line(card):
    return [str(line) for line in card.checks if steps.code_of(line) == "numbers"]


@pytest.mark.parametrize("about, size", [
    ("Total paid, in thousands of AED", 1e3), ("Revenue (AED thousands)", 1e3), ("AED '000", 1e3), ("Price in AED million", 1e6), ("Amount, $m", 1e6),
    ("GDP, USD bn", 1e9), ("Population in thousands", 1e3), ("unit: thousands", 1e3), ("إجمالي المدفوع بآلاف الدراهم", 1e3), ("المبلغ (ألف درهم)", 1e3),
    ("الإيرادات بالمليون درهم", 1e6), ("Revenue in AED", 1.0), ("Number of flats sold", None), ("Projects worth millions of dirhams", None),
    ("Sales above one million dirhams", None), ("Cost per thousand visitors", None), ("مشاريع بقيمة مليون درهم", None), ("Fee, 5 million AED at most", None),
    ("In thousands of AED before 2020, in millions of AED after", None)])
def test_what_a_description_says(about, size):
    assert scale.said(about) == size


@pytest.mark.parametrize("name, size", [("revenue_millions", 1e6), ("GDP (bn USD)", 1e9), ("revenue_mn_aed", 1e6), ("deaths_per_thousand", None),
                                        ("homes_over_million", None), ("million_visitors", None), ("homes_above_1_million", None), ("revenue", None)])
def test_what_a_name_says(name, size):
    assert scale.named(name) == size


@pytest.mark.parametrize("text", ["Sharjah made 212,400 thousand AED.", "Sharjah made AED 212.4 million.", "Sharjah made 212,400,000 AED."])
def test_the_true_forms_pass(table, text):
    card = ask(table, text=text)
    assert numbers_line(card) == [] and "212,400 thousand" not in card.text


@pytest.mark.parametrize("text", ["Sharjah made 212,400 AED.", "Sharjah made AED 212,400.", "Sharjah made AED 212.4 thousand.", "Sharjah made 212.4 billion AED."])
def test_a_thousand_times_wrong_is_said(table, text):
    assert numbers_line(ask(table, text=text))


def test_the_line_gives_the_right_number(table):
    assert numbers_line(ask(table, text="Sharjah made 212,400 AED.")) == ["Text says 212,400; the calculated value is 212,400,000 (revenue)."]


def test_the_scale_may_be_said_once_for_all(table):
    assert numbers_line(ask(table, text="Sharjah made 212,400.", subtitle="Revenue, in thousands of AED")) == []


def test_a_large_number_is_written_in_one_scale():
    assert steps.one_scale("212,400 thousand AED") == "212.4 million AED" and steps.one_scale("212,400 ألف درهم") == "212.4 مليون درهم"
    assert steps.one_scale("900 thousand") == "900 thousand" and steps.one_scale("2,500 Million") == "2.5 Billion"


def test_the_writer_is_sent_the_numbers_in_full(table):
    sent = []
    arrawi.use(model=model(sent=sent))
    card = table.ask("Revenue by city")
    assert "Sharjah,212400000" in sent[-1] and "212400\n" not in sent[-1]
    assert card.result["revenue"].max() == 212400                               # the result itself is the query's own


def test_nothing_of_the_documentation_is_sent_when_it_is_off(table):
    sent = []
    arrawi.use(model=model(sent=sent, text="Sharjah made 212,400."))
    card = table.ask("Revenue by city", documentation=False)
    assert all("212400000" not in message and "thousand" not in message for message in sent)
    assert numbers_line(card)                                                     # the author is still told


@pytest.mark.parametrize("kind", ["bar", "column", "dot", "line", "histogram", "map", "pie", "deviation"])
def test_every_chart_shows_the_number_in_full(table, kind):
    chart = ask(table).redraw(chart_type=kind).chart
    words = " ".join(re.findall(r">([^<>]+)</text>", chart.svg) + chart.plan.notes)
    assert chart.plan.unit == "{} AED" and "thousand" not in words and not re.search(r"\dK", words)


def test_number_card_and_table(table):
    card = ask(table, sql="SELECT SUM(revenue) AS revenue FROM sales", task="n.total")
    assert card.chart.plan.chart_type == "number" and card.chart.table["revenue"][0] == 787500000 and card.chart.plan.unit == "{} AED"
    assert "788M AED" in re.sub("[\u2066-\u2069]", "", card._repr_html_())
    assert ask(table).redraw(chart_type="table").chart.table["revenue"].max() == 212400000


def test_the_result_under_the_words(table):
    html = ask(table, text="Sharjah made 212.4 million AED.")._repr_html_()
    assert "212,400,000" in html and "is kept in thousands in the data: 212,400 there is 212,400,000 here" in html


@pytest.mark.parametrize("sql, times", [
    ("SELECT city, SUM(revenue) * 1000 AS revenue FROM sales GROUP BY city", 1), ("SELECT city, SUM(revenue) / 1000.0 AS revenue_millions FROM sales GROUP BY city", 1e6),
    ("SELECT city, SUM(revenue) / SUM(flats) AS price FROM sales GROUP BY city", 1e3), ("SELECT city, AVG(revenue) AS r FROM sales GROUP BY city", 1e3),
    ("WITH a AS (SELECT city, SUM(revenue) AS r FROM sales GROUP BY city) SELECT city, MAX(r) AS m FROM a GROUP BY city", 1e3),
    ("SELECT city, SUM(CASE WHEN flats > 100 THEN revenue ELSE 0 END) AS big FROM sales GROUP BY city", 1e3),
    ("SELECT city, SUM(revenue) * 100.0 / (SELECT SUM(revenue) FROM sales) AS share FROM sales GROUP BY city", None),
    ("SELECT city, SUM(flats) AS flats FROM sales GROUP BY city", None), ("SELECT city, COUNT(*) AS revenue FROM sales GROUP BY city", None),
    ("SELECT city, revenue AS r FROM sales UNION ALL SELECT city, flats FROM sales", None), ("SELECT * FROM sales", 1e3)])
def test_what_the_query_does_to_the_scale(table, sql, times):
    found = quantity.record(ask(table, sql=sql))[-1]["times"]
    assert found == times or times is None and found in (None, 1)


def test_an_amount_already_in_full_never_gets_a_thousand(table):
    chart = ask(table, sql="SELECT city, SUM(revenue) * 1000 AS revenue FROM sales GROUP BY city").chart
    assert chart.plan.unit == "{} AED" and chart.table["revenue"].max() == 212400000


def test_saved_and_opened_again(table, tmp_path):
    card = ask(table, text="Sharjah made 212.4 million AED.")
    card.save(tmp_path / "card.json")
    again = arrawi.Card.load(tmp_path / "card.json")
    assert again.chart.plan.unit == "{} AED" and again.chart.table["revenue"].max() == 212400000 and again.result["revenue"].max() == 212400


def test_a_card_saved_before_this_keeps_its_own_reading(table, tmp_path):
    import json
    card = ask(table)
    card.save(tmp_path / "card.json")
    saved = json.loads((tmp_path / "card.json").read_text(encoding="utf-8"))
    for entry in saved["told"]["numbers"]:
        entry.pop("times", None)
    (tmp_path / "card.json").write_text(json.dumps(saved), encoding="utf-8")
    assert arrawi.Card.load(tmp_path / "card.json").chart.table["revenue"].max() == 212400


def test_an_edit_by_hand(table):
    card = ask(table, text="Sharjah made 212.4 million AED.")
    assert numbers_line(card.reword(text="Sharjah made AED 212.4 million.")) == []
    assert numbers_line(card.reword(text="Sharjah made AED 212,400."))


# The chart shows the number the answer is about ----------------------------------------------------------------------
def test_flats_are_never_labelled_as_money(table):
    card = ask(table, sql=BY_CITY)
    assert (card.chart.plan.chart_type, card.chart.plan.x, card.chart.plan.unit) == ("bar", "revenue", "{} AED")
    flats = card.redraw(x="flats")
    assert flats.chart.plan.x == "flats" and flats.chart.plan.unit is None
    assert flats.redraw(x="revenue").chart.plan.unit == "{} AED"


def test_without_an_order_the_money_is_found_by_its_currency(table):
    card = ask(table, sql="SELECT city, SUM(flats) AS flats, SUM(revenue) AS revenue FROM sales GROUP BY city")
    assert card.chart.plan.x == "revenue"


@pytest.mark.parametrize("sql, column", [("SELECT city, a, b FROM t ORDER BY b DESC", "b"), ("SELECT city, a, b FROM t ORDER BY 3", "b"),
                                         ("SELECT city, SUM(x) AS a, SUM(y) AS b FROM t GROUP BY city ORDER BY SUM(y)", "b"), ("SELECT city, a, b FROM t", None)])
def test_the_column_a_query_orders_by(sql, column):
    from arrawi.lineage import ordered_by
    assert ordered_by(sql, ["city", "a", "b"]) == column


@pytest.mark.parametrize("role", ["x", "y", "value"])
def test_a_map_says_when_a_column_is_not_there(table, role):
    card = ask(table).redraw(chart_type="map")
    with pytest.raises(arrawi.ArrawiProblem, match="'flats' is not a column of this result"):
        card.redraw(**{role: "flats"})


# Names in Arabic -----------------------------------------------------------------------------------------------------
def test_places_are_named_in_arabic(table):
    card = ask(table, text="تصدرت Sharjah المدن، تلتها Dubai، ثم وصلت لSharjah زيارات.", title="الأولى Sharjah", subtitle="حسب المدينة", unit="", answer_in="ar")
    assert card.text == "تصدرت الشارقة المدن، تلتها دبي، ثم وصلت للشارقة زيارات." and card.title == "الأولى الشارقة"


def test_a_word_in_two_alphabets_is_said(table):
    assert mixed_words("الفujيرة والGDP وSharjah بـ API") == ["الفujيرة"]
    card = ask(table, text="تراجعت الفujيرة إلى المركز الأخير.", title="الأولى", subtitle="حسب المدينة", unit="", answer_in="ar")
    assert any(steps.code_of(line) == "wording" for line in card.checks)


def test_a_title_that_is_a_name_does_not_stop_a_translation(table):
    card = ask(table, text="Sharjah leads.")
    def translate(system, message, form, step=None):
        return {"title": "Arrawi", "subtitle": "", "opening": "", "closing": "", "items": [{"title": "تتصدر الشارقة", "subtitle": "حسب المدينة", "text": "تتصدر الشارقة المدن."}]}
    story = arrawi.Narrative(title="Arrawi", cards=[card])
    arrawi.use(model=translate)
    assert story.reword(answer_in="ar").title == "Arrawi"
