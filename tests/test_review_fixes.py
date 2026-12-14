"""Fixes from the outside code review of 14 December 2026. Each test is one general rule, not one case:
what the model may be told on a retry, what may be written as a percentage, money in every text the model writes,
whole numbers of any length, saved charts read back the same, and a few chart and query details.
The model step is a stand-in that returns a filled-in form, so these tests need no key."""
import copy
import decimal
import json
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import guard, number_sources  # noqa: E402
from arrawi.charts import Chart, draw  # noqa: E402
from arrawi.charts.plan import ChartProblem  # noqa: E402
from arrawi.checks import code_of, quantities, unsourced_numbers  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def stand_in(analyst=None, writer=None, narrator=None):
    """A model that gives back the replies it was handed, step by step, and keeps what it was sent."""
    replies, seen = {"analyst": analyst, "writer": writer, "narrator": narrator}, []

    def reply(system, message, form, step="?"):
        seen.append((step, message))
        answer = replies[step]
        return answer.pop(0) if isinstance(answer, list) else copy.deepcopy(answer)
    reply.seen = seen
    return reply


def plan(sql, task="cn.rank"):
    return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"], "sql": sql, "task": task, "chart": ""}


def words(text, unit="", title="T"):
    return {"title": title, "subtitle": "S", "text": text, "unit": unit}


def told(text, frame, sql, **settings):
    """The checks on a card whose words are `text`, written from `sql` over `frame`."""
    table = arrawi.Table(frame, name="data")
    arrawi.use(model=stand_in(writer=words(text)))
    return table.ask("q?", sql=sql, **settings).checks


def narrative(frame, sql, text, before=()):
    table = arrawi.Table(frame, name="data")
    arrawi.use(model=stand_in(plan(sql), words(text)))
    card = table.ask("q?")
    return card, arrawi.Narrative(title="Story", cards=list(before) + [card], file=None)


def narrated(items, title="", opening=""):
    return {"title": title, "subtitle": "", "opening": opening, "closing": "", "items": [{"title": t, "subtitle": "S" if t else "", "text": x} for t, x in items]}


# ---------------------------------------------------------------------------------------------------------------------
# What the model is told when it is asked again
def test_with_stats_off_a_retry_never_carries_a_cell_of_the_table():
    table = arrawi.Table(pd.DataFrame({"amount": ["10", "A-PRIVATE-VALUE"]}), name="data")
    model = stand_in([plan("SELECT AVG(CAST(amount AS DOUBLE)) AS average FROM data", "n.total")] * 2, words("x"))
    arrawi.use(model=model)
    card = table.ask("average?", stats=False, documentation=False)
    assert len(model.seen) == 2 and not any("A-PRIVATE-VALUE" in message for _, message in model.seen)
    assert "A-PRIVATE-VALUE" in card.reason                 # the person still reads the reason in full
    assert "(a value in the data)" in model.seen[1][1] and "amount" in model.seen[1][1]


def test_the_reason_a_query_failed_keeps_what_the_model_wrote_itself():
    table = arrawi.Table(pd.DataFrame({"area": ["a"], "n": [1]}), name="data")
    problem = "Conversion Error: Could not convert string 'Marina' to INT32 in column \"area\" near 'x9', row 4521"
    assert guard.without_cells(problem, "SELECT CAST(area AS INT) FROM data WHERE area <> 'x9'", table) == \
        "Conversion Error: Could not convert string (a value in the data) to INT32 in column \"area\" near 'x9', row (a value in the data)"


def test_with_documentation_off_a_retry_names_no_currency_only_the_documentation_gives():
    table = arrawi.Table(pd.DataFrame({"price": [120.0]}), name="data", documentation={"price": "Price in EUR"})
    model = stand_in(writer=[words("The price is USD 120."), words("The price is 120.")])
    arrawi.use(model=model)
    card = table.ask("price?", sql="SELECT price FROM data", documentation=False)
    assert card.checks == [] and not any("EUR" in message for _, message in model.seen)
    assert "Currency not in the data: USD. Leave the currency out." in model.seen[1][1]
    model = stand_in(writer=[words("The price is USD 120."), words("The price is EUR 120.")])
    arrawi.use(model=model)
    table.ask("price?", sql="SELECT price FROM data")       # with the documentation sent, the currency is said
    assert "The data says EUR." in model.seen[1][1]


# ---------------------------------------------------------------------------------------------------------------------
# What may be written as a percentage
def test_a_column_written_with_a_percent_sign_is_never_multiplied_by_100():
    rates = pd.DataFrame({"k": ["a", "b"], "interest": ["0.4%", "1.2%"]})
    assert told("The rate was 0.4%.", rates, "SELECT k, interest FROM data") == []
    assert told("The rate was 40%.", rates, "SELECT k, interest FROM data") == ["Numbers not found in the result: 40%."]
    assert told("The average was 0.8%.", rates, "SELECT AVG(interest) AS value FROM data") == []
    assert told("The average was 80%.", rates, "SELECT AVG(interest) AS value FROM data") == ["Numbers not found in the result: 80%."]
    assert told("Together 1.6%.", rates, "SELECT k, interest FROM data") == []
    assert told("Together 160%.", rates, "SELECT k, interest FROM data") == ["Numbers not found in the result: 160%."]
    one = pd.DataFrame({"interest": ["0.4%"]})              # one row: 0.4 is not "0.4 of the 1 row", so not 40% either
    assert told("The rate was 40%.", one, "SELECT interest FROM data") == ["Numbers not found in the result: 40%."]


def test_a_share_kept_as_a_fraction_may_still_be_written_as_a_percentage():
    shares = pd.DataFrame({"k": ["a", "b"], "share": [0.45, 0.55], "n": [9, 11]})
    assert told("a has 45%.", shares, "SELECT k, share FROM data") == []
    assert told("a has 45%.", shares, "SELECT k, n * 100.0 / SUM(n) OVER () AS p FROM data") == []
    assert told("a has 45%.", shares, "SELECT k, 100 * n / 20 AS p FROM data") == []


def test_only_multiplying_by_100_makes_a_percentage_adding_100_does_not():
    frame = pd.DataFrame({"temperature": [21.0]})
    assert told("It was 121%.", frame, "SELECT temperature + 100 AS adjusted FROM data") == ["Numbers not found in the result: 121%."]
    assert told("It was 121.", frame, "SELECT temperature + 100 AS adjusted FROM data") == []


def test_a_percentage_said_before_cannot_come_back_as_a_plain_number():
    frame = pd.DataFrame({"area": ["North", "South"], "sales": [2, 3]})
    card, story = narrative(frame, "SELECT area, sales FROM data", "North had 40% of sales.")
    assert card.checks == []
    arrawi.use(model=stand_in(narrator=narrated([("T", "North sold 40 units.")])))
    new = story.reword(file=None)
    assert "North had 40% of sales." in new.text and "40 units" not in new.text
    assert "kept its own words" in new.changes[-1]["checks"][0] and "40" in new.changes[-1]["checks"][0]
    arrawi.use(model=stand_in(narrator=narrated([("T", "North took 40% of all sales.")])))
    assert "North took 40% of all sales." in story.reword(file=None).text


def test_a_number_s_label_follows_the_same_percentage_rule_as_the_check():
    table = arrawi.Table(pd.DataFrame({"city": ["A", "B"], "temperature": [40.0, 42.5], "sales": [40, 60]}), name="data")
    arrawi.use(model=stand_in(writer=words("City A had 40% of sales.")))
    card = table.ask("q?", sql="SELECT city, temperature, sales FROM data")
    label = number_sources.sources(card)[0]
    assert card.checks == [] and "temperature" not in label["say"]
    assert "sales" in label["say"] and label["cells"] == [(0, 2)]


# ---------------------------------------------------------------------------------------------------------------------
# Money in every text the model writes
def test_the_unit_on_a_chart_names_only_a_currency_the_data_names():
    table = arrawi.Table(pd.DataFrame({"k": ["a", "b"], "price_aed": [120, 130]}), name="data")
    arrawi.use(model=stand_in(writer=words("The price is AED 120.", unit="USD {}")))
    card = table.ask("q?", sql="SELECT k, price_aed FROM data")
    assert card.unit is None and card.chart.plan.unit is None
    assert card.checks == ["Currency not in the data: USD. The data says AED."]
    arrawi.use(model=stand_in(writer=words("The price is AED 120.", unit="AED {}")))
    card = table.ask("q?", sql="SELECT k, price_aed FROM data")
    assert card.unit == "AED {}" and card.checks == []


def test_an_opening_with_a_currency_the_data_does_not_name_is_left_out():
    frame = pd.DataFrame({"k": ["a", "b"], "price_aed": [120, 130]})
    card, story = narrative(frame, "SELECT k, price_aed FROM data", "The price is AED 120.")
    arrawi.use(model=stand_in(narrator=narrated([("T", "The price is AED 120.")], opening="The price was USD 120.")))
    new = story.reword(file=None)
    assert "USD" not in new.text and "The opening was left out" in new.changes[-1]["checks"][0]
    arrawi.use(model=stand_in(narrator=narrated([("T", "The price is AED 120.")], opening="Prices are in AED.")))
    assert "Prices are in AED." in story.reword(file=None).text


def test_your_own_words_keep_their_currency_when_put_into_another_language():
    frame = pd.DataFrame({"k": ["a", "b"], "price_aed": [120, 130]})
    own = arrawi.TextCard("We paid AED 120 in fees.")
    card, story = narrative(frame, "SELECT k, price_aed FROM data", "The price is AED 120.", before=[own])
    arrawi.use(model=stand_in(narrator=narrated([("", "دفعنا 120 دولارًا رسومًا."), ("ع", "السعر 120 درهمًا.")], title="القصة")))
    with pytest.raises(ArrawiProblem, match="currency changed"):
        story.reword(answer_in="ar", file=None)
    arrawi.use(model=stand_in(narrator=narrated([("", "دفعنا 120 درهمًا رسومًا."), ("ع", "السعر 120 درهمًا.")], title="القصة")))
    assert "دفعنا 120 درهمًا رسومًا." in story.reword(answer_in="ar", file=None).text


def test_your_own_words_left_in_the_old_language_are_not_called_translated():
    frame = pd.DataFrame({"k": ["a", "b"], "n": [120, 130]})
    own = arrawi.TextCard("We excluded incomplete entries.")
    card, story = narrative(frame, "SELECT k, n FROM data", "a has 120.", before=[own])
    for left in ("We excluded incomplete entries.", ""):
        arrawi.use(model=stand_in(narrator=narrated([("", left), ("ع", "لدى a 120.")], title="القصة")))
        with pytest.raises(ArrawiProblem, match="must be given in"):
            story.reword(answer_in="ar", file=None)
    arrawi.use(model=stand_in(narrator=narrated([("", "استبعدنا السجلات الناقصة."), ("ع", "لدى a 120.")], title="القصة")))
    assert "استبعدنا السجلات الناقصة." in story.reword(answer_in="ar", file=None).text


# ---------------------------------------------------------------------------------------------------------------------
# Whole numbers of any length
@pytest.mark.parametrize("number", [123456789012345, 1000000000000001, 9007199254740991, 9007199254740993, 18446744073709551557])
def test_a_long_whole_number_in_the_result_is_found_and_its_neighbour_is_not(number):
    result = pd.DataFrame({"v": pd.Series([number], dtype=object if number >= 2 ** 63 else "int64")})
    assert unsourced_numbers(f"The value is {number:,}.", result) == []
    assert unsourced_numbers(f"The value is {number + 2:,}.", result) == [f"{number + 2:,}"]


def test_a_number_too_large_to_be_a_number_is_not_found():
    assert unsourced_numbers("It was 1e309.", pd.DataFrame({"v": [123]})) == ["1e309"]


def test_two_long_numbers_that_differ_in_the_last_digit_are_different_quantities():
    assert quantities("Account 1234567890123") != quantities("Account 1234567890124")
    assert quantities("2.1 million and 45%") == quantities("45% و 2.1 مليون") == quantities("45% and 2,100,000")


def test_a_number_card_writes_a_long_whole_number_with_every_digit():
    chart = draw(pd.DataFrame({"v": [9007199254740993]}), "number", compact=False)
    assert "9,007,199,254,740,993" in chart.html()


def test_an_exact_decimal_that_loses_digits_says_so():
    table = arrawi.Table(pd.DataFrame({"v": [decimal.Decimal("9007199254740993.25")], "w": [decimal.Decimal("12.50")]}), name="data")
    result, warnings, facts = guard.run("SELECT v, w FROM data", table)
    assert [w for w in warnings if "rounded" in w] == ["v holds numbers with more digits than Arrawi keeps (about 15), so their last digits are rounded."]


# ---------------------------------------------------------------------------------------------------------------------
# Saved files
def test_a_language_that_is_not_one_arrawi_writes_never_reaches_a_page(tmp_path):
    marked = "en'><script>x</script><div lang='"
    chart = draw(pd.DataFrame({"a": ["x", "y"], "n": [1, 2]}))
    chart.save(str(tmp_path / "chart.json"))
    saved = json.load(open(tmp_path / "chart.json", encoding="utf-8"))
    saved["plan"]["lang"] = marked
    json.dump(saved, open(tmp_path / "changed.json", "w", encoding="utf-8"))
    with pytest.raises(ChartProblem, match="not a language"):
        Chart.load(str(tmp_path / "changed.json"))
    with pytest.raises(ArrawiProblem, match="not a language"):
        arrawi.TextCard("hi", lang=marked)
    assert arrawi.TextCard("hi", lang="Arabic").lang == "ar"
    table = arrawi.Table(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), name="data")
    arrawi.use(model=stand_in(writer=words("a has 1.")))
    table.ask("q?", sql="SELECT k, n FROM data").save(str(tmp_path / "card.json"))
    saved = json.load(open(tmp_path / "card.json", encoding="utf-8"))
    saved["answer_in"] = marked
    json.dump(saved, open(tmp_path / "card2.json", "w", encoding="utf-8"))
    with pytest.raises(ArrawiProblem, match="language"):
        arrawi.Card.load(str(tmp_path / "card2.json"))


def test_a_saved_chart_is_read_back_as_the_chart_it_was(tmp_path):
    codes = pd.DataFrame({"generation": [1, 2, 3], "population": [10, 20, 30]})
    chart = draw(codes, "bar", y="generation", x="population")
    chart.save(str(tmp_path / "chart.json"))
    loaded = Chart.load(str(tmp_path / "chart.json"))
    assert loaded.plan.chart_type == "bar" and loaded.kinds == chart.kinds
    table = arrawi.Table(codes, name="data")
    for sql, task in (("SELECT generation, population FROM data", "cn.rank"), ("SELECT generation AS period, population FROM data ORDER BY 1", "nt.change")):
        arrawi.use(model=stand_in(plan(sql, task), words("Generation 3 has 30.")))
        card = table.ask("q?")
        card.save(str(tmp_path / "card.json"))
        loaded = arrawi.Card.load(str(tmp_path / "card.json"))
        assert loaded.chart.plan.chart_type == card.chart.plan.chart_type and loaded.chart.kinds == card.chart.kinds
    saved = json.load(open(tmp_path / "chart.json", encoding="utf-8"))          # a file from before the kinds were saved still opens
    del saved["kinds"]
    saved["plan"]["chart_type"], saved["plan"]["x"], saved["plan"]["y"] = "scatter", "generation", "population"
    json.dump(saved, open(tmp_path / "old.json", "w", encoding="utf-8"))
    assert Chart.load(str(tmp_path / "old.json")).plan.chart_type == "scatter"


# ---------------------------------------------------------------------------------------------------------------------
# Charts
def test_every_pie_label_sits_on_its_own_slice():
    chart = draw(pd.DataFrame({"k": list("abcde"), "v": [5, 5, 5, 6, 79]}), "pie", sort=False, labels=True)
    arcs, labels = chart.specification["layer"]
    assert "transform" not in labels                         # no slice is taken out of the labels' layer, so the angles agree
    assert labels["encoding"]["theta"] == arcs["encoding"]["theta"] and labels["encoding"]["order"] == arcs["encoding"]["order"]
    shown = {row["cat"]: row["label_shown"] for row in chart.specification["data"]["values"]}
    assert shown["e"] == "79%" and shown["d"] == "6%" and shown["a"] == ""


@pytest.mark.parametrize("chart_type", ["bar", "pie"])
def test_a_row_of_the_data_named_other_stays_apart_from_the_rest_added_up(chart_type):
    frame = pd.DataFrame({"k": ["Other", "A", "B", "C", "D", "E", "F"], "v": [100, 80, 40, 30, 20, 10, 5]})
    chart = draw(frame, chart_type, top=2, other=True)
    rows = chart.specification.get("data", {}).get("values") or chart.specification["layer"][0]["data"]["values"]
    names = [row["cat"] for row in rows]
    assert len(names) == len(set(names)) == 3 and "Other" in names and "All the rest" in names
    assert {row["cat"]: row["value"] for row in rows}["All the rest"] == 105
    plain = draw(frame[frame["k"] != "Other"], chart_type, top=2, other=True)
    rows = plain.specification.get("data", {}).get("values") or plain.specification["layer"][0]["data"]["values"]
    assert "Other" in [row["cat"] for row in rows]           # with no such row in the data, the rest is still called Other


# ---------------------------------------------------------------------------------------------------------------------
# Queries and tables
def test_a_value_compared_with_a_name_the_query_made_is_not_checked_against_the_table():
    table = arrawi.Table(pd.DataFrame({"area": ["North", "South"], "sales": [1, 2]}), name="data")
    result, warnings, facts = guard.run("WITH u AS (SELECT UPPER(area) AS area, sales FROM data) SELECT area, sales FROM u WHERE area = 'NORTH'", table)
    assert len(result) == 1 and warnings == []
    result, warnings, facts = guard.run("SELECT area, sales FROM data WHERE area = 'NORTH'", table)      # the table's own column still is
    assert len(result) == 0 and "Did you mean 'North'?" in warnings[0]


def test_a_column_of_lists_does_not_stop_an_ask():
    table = arrawi.Table(pd.DataFrame({"tags": [["alpha", "beta"], ["gamma"]], "n": [1, 2]}), name="data")
    assert table.values_of("tags") is None
    arrawi.use(model=stand_in(writer=words("There are 2 rows.")))
    assert table.ask("How many rows?", sql="SELECT COUNT(*) AS n FROM data").checks == []


# ---------------------------------------------------------------------------------------------------------------------
# Long results, and check lines found by their codes
def test_the_words_of_a_long_result_use_figures_from_every_row():
    frame = pd.DataFrame({"id": range(20000), "grp": ["A", "B"] * 10000, "m": [0, 100] * 10000})
    table = arrawi.Table(frame, name="data")
    model = stand_in(writer=words("The 20,000 rows add up to 1,000,000, 50 on average."))
    arrawi.use(model=model)
    card = table.ask("q?", sql="SELECT id, grp, m FROM data ORDER BY id")
    assert 9999 <= len(card.result) <= 10000 and set(card.result["grp"]) == {"A", "B"}
    assert not [c for c in card.checks if code_of(c) == "numbers"]
    assert "total 1000000" in model.seen[0][1] and "never by adding up the rows you see" in model.seen[0][1]


def test_a_check_line_is_found_by_its_code_not_by_its_wording(tmp_path, monkeypatch):
    from arrawi import checks, steps
    monkeypatch.setattr(checks, "NOT_FOUND", "Not in the result: ")
    monkeypatch.setattr(steps, "NOT_FOUND", "Not in the result: ")
    table = arrawi.Table(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), name="data")
    arrawi.use(model=stand_in(writer=words("a has 77.")))
    card = table.ask("q?", sql="SELECT k, n FROM data")
    assert card.checks == ["Not in the result: 77."] and code_of(card.checks[0]) == "numbers"
    assert number_sources.not_checked(card) == ["77"]                    # the marks still know it, whatever the words
    card.save(str(tmp_path / "card.json"))
    loaded = arrawi.Card.load(str(tmp_path / "card.json"))
    assert code_of(loaded.checks[0]) == "numbers"
    assert loaded.reword(text="a has 1.").checks == []                   # and a reword still clears it
    old = json.load(open(tmp_path / "card.json", encoding="utf-8"))     # a card saved before codes: by how the line begins
    del old["check_codes"]
    old["checks"] = ["Numbers not found in the result: 77."]
    json.dump(old, open(tmp_path / "old.json", "w", encoding="utf-8"))
    assert code_of(arrawi.Card.load(str(tmp_path / "old.json")).checks[0]) == "numbers"
