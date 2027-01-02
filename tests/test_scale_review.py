"""An outside review of how numbers kept in thousands are read, 2 January 2027. The expected amounts come from the data made here,
not from Arrawi's own reading. The writer's replies are fixed: no model is called."""
from decimal import Decimal
from html import unescape
import re

import pandas as pd
import pytest

import arrawi

UNIT = "Revenue in thousands of AED"
BASE = 212_000 * 1_000


def ask(words, *, value=212_000, description=UNIT, subtitle="", data=None, docs=None, sql="SELECT revenue FROM d",
        question="What was the revenue?", lang="en", chart="table", unit="", title=None):
    messages = []

    def writer(system, message, form, step=None):
        assert step == "writer"
        messages.append(message)
        return dict(title=title or ("Revenue" if lang == "en" else "الإيرادات"), subtitle=subtitle, text=words, unit=unit, highlight="")

    frame = pd.DataFrame(data if data is not None else {"revenue": [value]})
    metadata = {"revenue": description} if docs is None else docs
    with arrawi.Table(frame, name="d", documentation=metadata) as t:
        card = t.ask(question, sql=sql, chart_type=chart, model=writer, stats=False, answer_in=lang)
    assert card.status == "answered", card.reason
    return card, messages


def visible(page):
    page = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", page, flags=re.I | re.S)
    return " ".join(unescape(re.sub("<[^>]+>", " ", page)).split())


def flagged(card):
    return any(getattr(c, "code", "") in {"numbers", "scale_unread", "currency"} for c in card.checks)


@pytest.mark.parametrize("value,description", [
    (212_000_000, "Revenue in AED"), (212_000, UNIT), (212, "Revenue in millions of AED"), (0.212, "Revenue in billions of AED"),
    (212_000, "Revenue in thousands of dirhams"), (212_000, "الإيرادات بآلاف الدراهم"), (212_000, "Revenue in thousands of UAE dirhams"),
])
def test_one_amount_across_storage_units_and_wordings(value, description):
    card, messages = ask("Revenue was AED 212 million.", value=value, description=description)
    assert card.result.iat[0, 0] == pytest.approx(value)
    assert card.chart.table.iat[0, 0] == pytest.approx(BASE), (card.checks, messages[0])
    assert "212000000" in messages[0] and not card.checks


@pytest.mark.parametrize("description", [UNIT, "Revenue in thousands of UAE dirhams"])
def test_wrong_amount_must_not_pass_or_survive_as_the_chart_value(description, tmp_path):
    wrong = "A made AED 212,000."
    c, messages = ask(wrong, data=dict(city=["A", "B"], revenue=[212000, 120000]), description=description, sql="SELECT * FROM d", chart="bar", unit="{} AED")
    out = tmp_path / "revenue.json"
    c.save(out)
    reopened = arrawi.Card.load(out)
    observed = (c.chart.table["revenue"].max(), reopened.chart.table["revenue"].max(), "212000000" in messages[0], c.text != wrong or flagged(c))
    assert observed == (BASE, BASE, True, True), (observed, c.checks)
    assert "212M" in c.chart.svg


@pytest.mark.parametrize("words,expected", [
    ("Revenue was 212,000 thousand AED.", "Revenue was 212 million AED."),
    ("Revenue was AED 212 million.", "Revenue was AED 212 million."),
    ("Revenue was AED 212,000,000.", "Revenue was AED 212,000,000."),
])
def test_equivalent_amounts_are_accepted(words, expected):
    c, _ = ask(words)
    assert c.text == expected and not c.checks


@pytest.mark.parametrize("sql", ["SELECT SUM(revenue) AS amount FROM d", "SELECT SUM(revenue) * 1000 AS amount FROM d",
                                 "SELECT SUM(revenue) / 1000 AS amount_millions FROM d"])
def test_conversion_happens_once(sql):
    c, _ = ask("Revenue was AED 212 million.", sql=sql)
    assert c.chart.table.iat[0, 0] == pytest.approx(BASE) and not c.checks


@pytest.mark.parametrize("rate", ["0.002", "0.001"])
def test_a_commission_is_a_business_rate(rate):
    expected = int(BASE * Decimal(rate))                     # the first factor turns thousands into AED, the second is the rate
    c, messages = ask(f"The commission is AED {expected:,}.", title="Commission", sql=f"SELECT SUM(revenue) * 1000 * {rate} AS commission FROM d",
                      question=f"What is a {Decimal(rate) * 100:.1f}% commission on total revenue in AED?")
    assert c.result.iat[0, 0] == pytest.approx(expected)
    assert c.chart.table.iat[0, 0] == pytest.approx(expected), (messages[0], c.checks)
    assert not c.checks


def test_wrong_commission_is_not_accepted():
    wrong = "The commission is AED 212 million."
    c, _ = ask(wrong, title="Commission", question="What is a 0.1% commission on total revenue?", sql="SELECT SUM(revenue) * 1000 * 0.001 AS commission FROM d")
    assert c.text != wrong or flagged(c), (c.result, c.chart.table, c.checks)


@pytest.mark.parametrize("factor", ["1.1", "(1 + growth)"])
def test_growth_has_the_same_unit_whether_literal_or_from_a_column(factor):
    card, messages = ask("Revenue was AED 233.2 million.", data=dict(revenue=[212000], growth=[0.1]), docs={"revenue": UNIT, "growth": "Percentage stored as a fraction"},
                         sql=f"SELECT revenue * {factor} AS new_revenue FROM d", question="What is revenue after growth?")
    assert card.result.iat[0, 0] == pytest.approx(233_200)
    assert card.chart.table.iat[0, 0] == pytest.approx(233_200_000), (messages[0], card.checks)
    assert not card.checks


@pytest.mark.parametrize("include_tickets", [False, True])
def test_a_ticket_count_cannot_validate_a_currency_amount(include_tickets):
    wrong = "Revenue was AED 212,000."
    fields = "revenue, tickets" if include_tickets else "revenue"
    c, _ = ask(wrong, data=dict(revenue=[212000], tickets=[212000]), docs={"revenue": UNIT, "tickets": "Number of tickets"}, sql=f"SELECT {fields} FROM d")
    assert c.chart.table["revenue"].iloc[0] == BASE
    assert c.text != wrong or flagged(c), (c.text, c.chart.table, c.checks)


@pytest.mark.parametrize("subtitle", ["", UNIT])
def test_explicit_scale_in_sentence_is_not_applied_twice(subtitle):
    wrong = "Revenue was 212 thousand."
    card, _ = ask(wrong, subtitle=subtitle)
    assert card.text != wrong or flagged(card), (card.subtitle, card.text, card.checks)


def test_standalone_narrative_does_not_drop_the_only_scale(tmp_path):
    c, _ = ask("Revenue was 212,000.", subtitle=UNIT)
    story = arrawi.Narrative(cards=[c])
    out = tmp_path / "reader.html"
    story.save(out)
    reader = visible(out.read_text(encoding="utf-8"))
    if "Revenue was 212,000." in reader:
        assert "thousand" in reader.lower() or "212 million" in reader.lower() or story.review(), reader


@pytest.mark.parametrize("word", ["ألف", "الف"])
def test_arabic_alef_spelling_does_not_change_numeric_validation(word):
    wrong = f"بلغت الإيرادات ٢١٢٬٠٠٠ {word} درهم."              # 212 stored thousands are AED 212,000, not 212 million
    c, _ = ask(wrong, value=212, lang="ar")
    assert flagged(c) or "٢١٢ ألف درهم" in c.text or "212 ألف درهم" in c.text, (c.text, c.checks)


@pytest.mark.parametrize("divisor,unit", [(1, "AED"), (1000, "thousands of AED"), (10**6, "millions of AED"), (10**9, "billions of AED")])
def test_scale_invariance_across_a_range_of_amounts(divisor, unit):
    amounts = [0, -1_450_000, 999_000, 1_000_000, 212_400_000, 3_125_000_000]
    c, _ = ask("Revenue varies.", data={"revenue": [v / divisor for v in amounts]}, description=f"Revenue in {unit}", sql="SELECT revenue FROM d ORDER BY revenue")
    assert c.chart.table["revenue"].tolist() == pytest.approx(sorted(amounts), rel=1e-12, abs=0.001)


def test_mixed_table_never_attaches_currency_to_a_count(tmp_path):
    card, _ = ask("A made AED 212 million.", data=dict(city=["A", "B"], revenue=[212000, 120000], flats=[52, 45]),
                  docs={"revenue": UNIT, "flats": "Number of flats sold"}, sql="SELECT city, revenue, flats FROM d ORDER BY revenue DESC",
                  unit="{} thousand AED", chart="bar")
    table = card.redraw(chart_type="table").chart
    out = tmp_path / "table.html"
    table.save(out)
    page = re.sub(r"[\u2066-\u2069]", "", visible(out.read_text(encoding="utf-8")))
    assert table.table["revenue"].max() == BASE
    assert not re.search(r"\b(?:52|45)\s*AED\b", page), page[:400]


# ---------------------------------------------------------------------------------------------------------------------
# What lies around those cases.
@pytest.mark.parametrize("name, scale", [("commission", None), ("revenue_millions", 1e6)])
def test_a_thousandth_of_thousands_is_a_rate_or_millions_as_the_name_says(name, scale):
    card, _ = ask("x.", sql=f"SELECT SUM(revenue) * 0.001 AS {name} FROM d")
    assert arrawi.quantity.record(card)[0]["times"] == scale and flagged(card) == (scale is None)


def test_a_total_turned_into_aed_and_back_needs_a_name_that_says_so():
    sql = "WITH t AS (SELECT SUM(revenue) * 1000 AS total FROM d) SELECT total / 1000 AS {} FROM t"
    assert flagged(ask("x.", sql=sql.format("part"))[0]) and not flagged(ask("x.", sql=sql.format("total_thousands"))[0])


@pytest.mark.parametrize("about, warned", [
    ("Revenue (multiply by 1000)", True), ("Revenue 2026, '000 AED and millions of USD", True),
    ("Price of homes above one million dirhams", False), ("Price in AED, not in thousands", False), ("Price of homes over 1,000 square feet", False),
    ("Price in AED", False)])
def test_a_scale_that_is_mentioned_and_not_read_is_said(about, warned):
    card, _ = ask("x.", description=about)
    assert card.chart.table.iat[0, 0] == 212_000
    assert any("could not tell" in line for line in card.checks) == warned


def test_a_percentage_column_beside_an_amount_does_not_lose_the_scale():
    card, _ = ask("x.", data={"revenue": [212000], "growth": [10]}, docs={"revenue": UNIT, "growth": "Growth, in percent"},
                  sql="SELECT revenue * (1 + growth / 100.0) AS v FROM d")
    assert card.chart.table.iat[0, 0] == pytest.approx(233_200_000)


def test_an_amount_for_each_ticket_is_no_count():
    card, _ = ask("Each ticket brought AED 2,000.", data={"revenue": [212000], "tickets": [106000], "gates": [2000]},
                  docs={"revenue": UNIT, "tickets": "Number of tickets", "gates": "Number of gates"}, sql="SELECT revenue, tickets, gates FROM d")
    assert not card.checks


def test_five_digits_and_more_are_reworded_without_a_comma_too():
    assert ask("Revenue was 212000 thousand AED.")[0].text == "Revenue was 212 million AED."
    assert arrawi.steps.one_scale("2018 million") == "2018 million"


@pytest.mark.parametrize("limit, question, warned", [
    ("revenue > 200000000", "Which rows are over AED 200 million?", True), ("revenue > 200000", "Which rows are over AED 200 million?", False),
    ("revenue * 1000 > 200000000", "Which rows are over AED 200 million?", False), ("year > 2018", "What was the revenue after 2018?", False)])
def test_a_limit_written_in_full_for_a_column_in_thousands_is_said(limit, question, warned):
    card, _ = ask("x.", data={"revenue": [212000, 100], "year": [2020, 2017]}, docs={"revenue": UNIT, "year": "Year"}, question=question,
                  sql=f"SELECT COUNT(*) AS n FROM d WHERE {limit}")
    lines = [str(line) for line in card.checks if line.code == "scale_unread"]
    assert bool(lines) == warned and (not warned or "should be 200,000" in lines[0])


# What an independent check of these fixes found, each kept here.

AMOUNTS = dict(data=dict(city=["A", "B", "C"], revenue=[212000, 150000, 300500], cost=[100000, 90000, 1000], tickets=[212000, 500, 700]),
               docs={"revenue": UNIT, "cost": "Cost, in thousands of AED", "tickets": "Number of tickets"})


def codes(card):
    return {line.code for line in card.checks} & {"numbers", "scale_unread", "currency"}


@pytest.mark.parametrize("heading, shown", [
    ("Revenue in thousands of AED", "Revenue in AED"), ("Revenue in 2026, in thousands of AED", "Revenue in 2026, in AED"),
    ("Revenue, AED millions", "Revenue, AED"), ("الإيرادات بآلاف الدراهم", "الإيرادات بالدراهم"),
    *[(said, said) for said in ("Sales passed over two billion dirhams", "More than a billion dirhams", "Projects worth billions of dirhams", "Thousands of dirhams lost")]])
def test_only_a_heading_that_gives_the_unit_is_rewritten(heading, shown):
    from arrawi import scale
    assert scale.in_base_words(heading) == shown


@pytest.mark.parametrize("described", ["Monthly service fee in AED", "Average ticket price in AED", "Annual budget in AED", "Salary in AED"])
def test_money_that_is_no_count_is_not_called_one(described):
    card, _ = ask("A pays AED 5,000.", data=dict(city=["A", "B"], fee=[5000, 6000], sales=[10, 20]), docs={"fee": described, "sales": "Number of sales"}, sql="SELECT * FROM d")
    assert not codes(card)


@pytest.mark.parametrize("worked_out, unit", [
    ("SUM(revenue - cost) AS v", "AED {}"), ("SUM(revenue) / SUM(tickets) AS v", "AED {}"), ("SUM(revenue) * 1.05 AS v", "AED {}"),
    ("SUM(cost) / SUM(revenue) AS v", None), ("SUM(tickets) AS v", None), ("SUM(revenue) / 3.6725 AS v_usd", None)])
def test_a_worked_out_amount_keeps_its_currency_and_a_share_or_a_count_gets_none(worked_out, unit):
    from arrawi.card_chart import column_units
    card, _ = ask("Here they are.", **AMOUNTS, sql=f"SELECT city, {worked_out} FROM d GROUP BY city", unit="AED {}")
    assert column_units(card, "en").get(card.result.columns[1]) == unit


@pytest.mark.parametrize("worked_out, said", [
    ("SUM(revenue) * 5 / 1000 AS service_fee", True), ("SUM(revenue) * 1 / 1000 AS levy", True), ("SUM(revenue) / 1000 AS commission", True),
    ("SUM(revenue) / 1000 AS revenue_millions", False), ("SUM(revenue) * 0.005 AS service_fee", False)])
def test_a_division_by_a_thousand_is_a_unit_only_when_its_name_says_so(worked_out, said):
    card, _ = ask("Here they are.", **AMOUNTS, sql=f"SELECT city, {worked_out} FROM d GROUP BY city")
    assert ("scale_unread" in codes(card)) == said


@pytest.mark.parametrize("sql, words, found", [
    ("WITH c AS (SELECT city, revenue * 1000 AS revenue FROM d) SELECT city, revenue FROM c WHERE revenue > 200000000", "A made AED 212 million.", set()),
    ("SELECT city, SUM(revenue) AS total FROM d GROUP BY city HAVING total < 200000000", "All of them.", {"scale_unread"}),
    ("SELECT city, revenue FROM d WHERE revenue * 1000 > 200000000", "Cities above AED 200 billion.", {"numbers"}),
    ("SELECT COUNT(*) AS n FROM d WHERE revenue > 200000", "2 cities made more than AED 200,000.", {"numbers"}),
    ("SELECT COUNT(*) AS n FROM d WHERE revenue > 200000", "2 cities made more than AED 200 million.", set())])
def test_a_limit_in_the_query_is_read_in_the_scale_of_its_column(sql, words, found):
    card, _ = ask(words, **AMOUNTS, sql=sql, question="Which cities are on the other side of AED 200 million?")
    assert codes(card) == found


@pytest.mark.parametrize("described", [
    "Price of the home, in AED. Some homes cost tens of millions", "Ticket price in AED; the park has millions of visitors", "Price in AED, no thousands",
    "ثمن البيت بالدرهم، وبعض البيوت بالملايين", "Chance, 1 in 1,000", "Sizes: 250, 500, 1000"])
def test_a_description_that_only_mentions_a_large_number_starts_no_line(described):
    card, _ = ask("Here it is.", value=2000, description=described)
    assert "scale_unread" not in codes(card)


def test_a_count_said_as_money_is_still_found_on_a_card_opened_from_a_file(tmp_path):
    card, _ = ask("Here they are.", **AMOUNTS, sql="SELECT revenue, tickets FROM d LIMIT 1")
    card.save(tmp_path / "c.json")
    opened = arrawi.Card.load(tmp_path / "c.json")
    assert "numbers" in codes(opened.reword(text="Revenue was AED 212,000."))


def test_an_amount_turned_into_another_currency_is_said_in_that_one():
    sql = "SELECT SUM(revenue) / 3.6725 AS revenue_usd FROM d"
    right, _ = ask("Revenue was USD 180.4 million.", **AMOUNTS, sql=sql)
    wrong, _ = ask("Revenue was AED 180.4 million.", **AMOUNTS, sql=sql)
    assert "currency" in codes(wrong) and "numbers" not in codes(right)
