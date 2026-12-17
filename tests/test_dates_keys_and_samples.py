"""More rules for the numbers of a text, each stated over a list of cases:

- in data that has time in it, a number said as a date is a year and is never a rounded one, whether or not the years
  the rows cover could be worked out (a LIMIT, SELECT *, WITH); in data with no time in it a total may still be 2000;
- a date is a date in the usual ways of saying one, in both languages, and a quantity stays a quantity;
- the query's own GROUP BY makes an identifier a key, also with another column; a GROUP BY elsewhere says nothing;
- the writer is given nothing of an identifier that the check then refuses;
- the rows kept of a longer result are not a count of the data;
- a number inside a text value, and a very large identifier, are said digit for digit;
- what the model is asked to write again never depends on documentation it was not sent, and the author's check
  and the notes use everything the table knows.
The model step is a stand-in, so these tests need no key."""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import number_sources  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def ask(frame, sql, text, documentation=None, title="Results", answer_in="en", **more):
    def model(system, message, form, step=None):
        return {"title": title, "subtitle": "", "text": text, "unit": ""}
    table = arrawi.Table(pd.DataFrame(frame), name="t", documentation=documentation)
    card = table.ask("What happened?", sql=sql, chart_type="table", answer_in=answer_in, model=model, **more)
    assert card.status == "answered", (card.status, card.reason)
    return card


def flagged(card):
    return [str(item) for check in card.checks if code_of(check) == "numbers" for item in check.items]


def note(card, written):
    return next(found for found in number_sources.sources(card) if found["written"] == written)


YEARS = {"year": [2017, 2018, 2019], "units": [18, 21, 24]}
AVERAGE = "SELECT AVG(units) AS average FROM t"


# ---- a year is never a rounded year

@pytest.mark.parametrize("sql", ["SELECT year, units FROM t ORDER BY year DESC LIMIT 1", "SELECT * FROM t ORDER BY year DESC LIMIT 1",
                                 "WITH a AS (SELECT * FROM t) SELECT year, units FROM a", "SELECT year, units FROM t",
                                 "SELECT year, units FROM (SELECT * FROM t) AS s WHERE year = 2019",
                                 "SELECT a.year, a.units FROM t AS a JOIN t AS b ON a.year = b.year WHERE a.year > 2018",
                                 "SELECT year, SUM(units) AS units FROM t GROUP BY year HAVING SUM(units) > 22"])
@pytest.mark.parametrize("text", ["In 2020, sales reached 24.", "Sales reached 24 during 2020.", "بلغت المبيعات 24 في عام 2020."])
def test_a_year_the_result_does_not_hold_is_never_a_year_near_it(sql, text):
    card = ask(YEARS, sql, text, answer_in="ar" if text[0] > "z" else "en", title="النتائج" if text[0] > "z" else "Results")
    assert "2020" in flagged(card), (card.result, card.told, card.checks)


@pytest.mark.parametrize("sql", ["SELECT year, units FROM t ORDER BY year DESC LIMIT 1", "WITH a AS (SELECT * FROM t) SELECT year, units FROM a WHERE year = 2019"])
def test_the_year_the_result_holds_is_still_said(sql):
    assert flagged(ask(YEARS, sql, "In 2019, sales reached 24.")) == []


def test_a_year_of_a_date_column_is_never_a_year_near_it():
    frame = {"day": pd.to_datetime(["2019-03-01", "2019-06-01"]), "units": [18, 24]}
    for sql in ("SELECT day, units FROM t", "SELECT day, units FROM t ORDER BY day DESC LIMIT 1", "SELECT MAX(units) AS most FROM t"):
        assert "2020" in flagged(ask(frame, sql, "In 2020, sales reached 24.")), sql
        assert flagged(ask(frame, sql, "In 2019, sales reached 24.")) == [], sql


@pytest.mark.parametrize("text", ["The two groups brought in 2000 together.", "The two groups brought in about 2000 in all."])
def test_data_with_no_time_in_it_keeps_its_totals(text):
    assert flagged(ask({"g": ["a", "b"], "v": [1200, 800]}, "SELECT g, v FROM t", text)) == []


# ---- a date is a date in the usual ways of saying one

@pytest.mark.parametrize("phrase", ["حتى", "وحتى", "حتى نهاية", "فى", "للعام", "فِي", "في أواخر", "في الربع الأول من", "في النصف الثاني من", "خلال الربع الأخير من"])
def test_arabic_ways_of_saying_a_date(phrase):
    card = ask(YEARS, AVERAGE, f"بلغ المتوسط 21 {phrase} 2019.", answer_in="ar", title="النتائج")
    assert flagged(card) == [], card.checks


@pytest.mark.parametrize("phrase", ["in late", "since late", "in the first quarter of", "in the second half of", "during the last quarter of", "in early", "in Q1", "in mid"])
def test_english_ways_of_saying_a_date(phrase):
    card = ask(YEARS, AVERAGE, f"The average was 21 {phrase} 2018.")
    assert flagged(card) == [], card.checks


@pytest.mark.parametrize("text", ["The line ran late 2019 times.", "A quarter of 2018 units were sold.", "Half of 2018 units were sold.",
                                  "The first of 2018 units was sold.", "وصل ربع من 2018 وحدة.", "The store sold 2018 units."])
def test_a_quantity_that_looks_like_a_year_is_still_a_quantity(text):
    arabic = text[0] > "z"
    card = ask(YEARS, AVERAGE, text, answer_in="ar" if arabic else "en", title="النتائج" if arabic else "Results")
    assert any(year in flagged(card) for year in ("2018", "2019")), card.checks


# ---- the query's own GROUP BY, and no other

REGIONS = {"region": ["a", "b", "c"], "number": [10, 25, 10]}


@pytest.mark.parametrize("sql", ["SELECT region, number FROM t WHERE region <> 'c' ORDER BY region",
                                 "SELECT region, number FROM t WHERE region IN (SELECT region FROM t WHERE region <> 'c' GROUP BY region) ORDER BY region",
                                 "SELECT region, number FROM t WHERE EXISTS (SELECT 1 FROM t AS u GROUP BY u.number) AND region <> 'c' ORDER BY region",
                                 "WITH g AS (SELECT region FROM t GROUP BY region) SELECT region, number FROM t WHERE region <> 'c' ORDER BY region"])
def test_a_group_by_somewhere_else_makes_no_key(sql):
    card = ask(REGIONS, sql, "The two regions have 35 in total.")
    assert flagged(card) == [] and card.told["key_columns"] == [], (card.told, card.checks)


CUSTOMERS = {"customer_id": [100, 100, 300, 300], "region": ["A", "B", "A", "B"], "v": [7] * 4}


@pytest.mark.parametrize("sql", ["SELECT customer_id, region, SUM(v) AS revenue FROM t GROUP BY customer_id, region ORDER BY 1, 2",
                                 "SELECT customer_id, region, SUM(v) AS revenue FROM t GROUP BY 1, 2 ORDER BY 1, 2",
                                 "SELECT customer_id AS who, region, SUM(v) AS revenue FROM t GROUP BY who, region ORDER BY 1, 2",
                                 "SELECT customer_id, region, SUM(v) AS revenue FROM t GROUP BY ALL ORDER BY 1, 2",
                                 "SELECT region, customer_id, SUM(v) AS revenue FROM t GROUP BY region, customer_id ORDER BY 2, 1"])
@pytest.mark.parametrize("text", ["Revenue rose by 200%.", "The customers add up to 800.", "The gap between customers is 200."])
def test_an_identifier_the_query_groups_by_is_a_key_also_beside_another_column(sql, text):
    card = ask(CUSTOMERS, sql, text)
    assert flagged(card), (card.result, card.told["key_columns"], card.checks)
    assert flagged(ask(CUSTOMERS, sql, "Customer 100 brought in 7 in region A.")) == []


@pytest.mark.parametrize("count", ["COUNT(*)", "COUNT(id)", "COUNT(1)"])
def test_two_columns_given_one_name_are_told_apart_whatever_else_is_counted(count):
    sql = f"SELECT SUM(sales) AS choice, id AS choice, {count} AS n FROM t GROUP BY id ORDER BY id"
    card = ask({"id": [120, 340], "sales": [900, 780]}, sql, "Revenue was 460.")
    assert "460" in flagged(card), (card.result, card.told, card.checks)


# ---- a long result: what the writer is given, and what its rows count

def long_ids():
    ids = list(range(100000, 125000))
    ids[-2], ids[1] = 125123, 99001
    return {"id": ids, "units": [7] * 25000, "seq": list(range(1, 25001))}


def test_the_writer_is_given_nothing_of_an_identifier_that_the_check_refuses():
    card = ask(long_ids(), "SELECT id, units FROM t ORDER BY seq", "The highest order identifier was 125123 and the lowest 99001.")
    message = next(record["message"] for record in card.log if record["step"] == "writer")
    line = next(line for line in message.splitlines() if line.startswith("- id:"))
    assert "125123" in line.replace(",", "") and "99001" in line.replace(",", "")
    assert "average" not in line and "median" not in line and "total" not in line, line
    assert flagged(card) == [], card.checks


@pytest.mark.parametrize("text", ["Branch 117334 sold 7.", "The identifiers average 112,500.", "The highest order identifier was about 125,000."])
def test_an_identifier_of_a_long_result_is_still_said_exactly(text):
    card = ask(long_ids(), "SELECT id, units FROM t WHERE seq % 2 = 0 OR seq > 24990", text)
    assert flagged(card), card.checks


ROWS = {"grp": ["A"] * 25000, "v": [2] * 25000}


@pytest.mark.parametrize("text", ["The report covers 10,000 records in total.", "There are 10,000 rows.", "All 10,000 rows have a value of 2."])
def test_the_rows_kept_of_a_longer_result_are_not_a_count_of_the_data(text):
    card = ask(ROWS, "SELECT grp, v FROM t", text)
    assert card.facts["rows_before_cut"] == 25000 and "10,000" in flagged(card), card.checks


@pytest.mark.parametrize("text", ["The report covers 25,000 records in total.", "10,000 of the 25,000 rows are shown here.", "All 25,000 rows have a value of 2."])
def test_the_whole_count_is_said_and_the_rows_shown_only_beside_it(text):
    assert flagged(ask(ROWS, "SELECT grp, v FROM t", text)) == []


def test_a_short_result_still_counts_its_own_rows():
    assert flagged(ask({"g": list("abcdefghijklmnopqrstuvwx"), "v": range(24)}, "SELECT g, v FROM t", "The 24 groups are listed.")) == []


# ---- digit for digit

@pytest.mark.parametrize("written,wrong", [(2 ** 53, False), (2 ** 53 + 1, True), (2 ** 53 + 2, True), (2 ** 53 - 1, True)])
@pytest.mark.parametrize("sql", ["SELECT id, sales FROM t", "SELECT id, SUM(sales) AS sales FROM t GROUP BY id"])
def test_a_very_large_identifier_is_compared_as_a_whole_number(written, wrong, sql):
    card = ask({"id": [2 ** 53], "sales": [90]}, sql, f"Branch {written} sold 90.")
    assert (str(written) in flagged(card)) == wrong, (card.result, card.checks, card.text)


@pytest.mark.parametrize("frame,right,wrong", [
    ({"id": ["12345", "67890"], "sales": [900, 780]}, "The first branch code is 12345.", "The first branch code is 12,300."),
    ({"road": ["Route 66", "Route 101"], "sales": [900, 780]}, "Route 66 sold 900.", "About 70 roads sold 900."),
    ({"season": ["summer 2025", "winter 2024"], "sales": [900, 780]}, "Sales were 900 in summer 2025.", "Sales were 900 in summer 2026."),
    ({"code": ["A-4410", "B-4490"], "sales": [900, 780]}, "Code 4410 sold 900.", "About 4,400 codes sold 900.")])
def test_a_number_inside_a_text_value_is_a_name_said_as_it_is(frame, right, wrong):
    sql = "SELECT * FROM t"
    assert flagged(ask(frame, sql, right)) == []
    assert flagged(ask(frame, sql, wrong)), wrong


# ---- documentation the model was not sent

def writer_calls(frame, sql, text, documentation, **switches):
    seen = []

    def model(system, message, form, step=None):
        seen.append(message)
        return {"title": "Results", "subtitle": "", "text": text, "unit": ""}
    table = arrawi.Table(pd.DataFrame(frame), name="t", documentation=documentation)
    card = table.ask("What happened?", sql=sql, chart_type="table", answer_in="en", model=model, documentation=False, **switches)
    return seen, card


@pytest.mark.parametrize("frame,sql,text,documentation", [
    ({"z": [2017, 2018], "sales": [100, 300]}, "SELECT AVG(sales) AS a FROM t", "In 2017 the average was 200.", {"z": {"dataType": "year"}}),
    ({"z": [2017, 2018], "sales": [100, 300]}, "SELECT z, sales FROM t", "In 2020 sales were 300.", {"z": {"dataType": "year"}}),
    ({"shop": [120, 340, 560], "v": [1, 2, 3]}, "SELECT shop, v FROM t", "Shops total 1,020.", {"shop": {"dataType": "identifier"}}),
    ({"shop": [120, 340, 560], "v": [1, 2, 3]}, "SELECT shop, v FROM t", "Shop 120 has 1.", {"shop": {"dataType": "identifier"}})])
@pytest.mark.parametrize("stats", [True, False])
def test_what_the_model_is_asked_never_depends_on_documentation_it_was_not_sent(frame, sql, text, documentation, stats):
    plain, _ = writer_calls(frame, sql, text, None, stats=stats)
    hidden, _ = writer_calls(frame, sql, text, documentation, stats=stats)
    assert plain == hidden, (len(plain), len(hidden))


def test_the_author_and_the_notes_still_use_everything_the_table_knows():
    _, card = writer_calls({"shop": [120, 340, 560], "v": [1, 2, 3]}, "SELECT shop, v FROM t", "Shops total 1,020.", {"shop": {"dataType": "identifier"}})
    assert "1,020" in flagged(card), (card.told, card.checks)
    assert note(card, "1,020")["kind"] == "not_checked"
    _, card = writer_calls({"z": [2017, 2018], "sales": [100, 300]}, "SELECT AVG(sales) AS a FROM t", "In 2017 the average was 200.", {"z": {"dataType": "year"}})
    assert flagged(card) == [], card.checks


def test_a_saved_card_keeps_both_readings(tmp_path):
    _, card = writer_calls({"shop": [120, 340, 560], "v": [1, 2, 3]}, "SELECT shop, v FROM t", "Shops total 1,020.", {"shop": {"dataType": "identifier"}})
    card.save(str(tmp_path / "card.json"))
    again = arrawi.Card.load(str(tmp_path / "card.json"))
    assert again.told.get("sent") == card.told.get("sent") and again.told["key_columns"] == ["shop"]
    assert "1,020" in flagged(again.reword(text="Shops total 1,020."))
