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
    ({"branch_ref": ["12345", "67890"], "sales": [900, 780]}, "The first branch is 12345.", "The first branch is about 12,300."),
    ({"season": ["summer 2025", "winter 2024"], "sales": [900, 780]}, "Sales were 900 in summer 2025.", "Sales were 900 in summer 2026."),
    ({"code": ["A-4410", "B-4490"], "sales": [900, 780]}, "Code 4410 sold 900.", "About 4,400 codes sold 900.")])
def test_the_digits_of_a_code_kept_as_text_are_a_name_said_as_it_is(frame, right, wrong):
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


# ---- found by the readers of this round

SALES = {"day": pd.to_datetime(["2019-03-01", "2019-06-01", "2019-09-01", "2019-12-01"]), "region": ["a", "b", "a", "b"], "units": [400, 600, 450, 548]}


@pytest.mark.parametrize("sql,text", [
    ("SELECT region, SUM(units) AS units FROM t GROUP BY region ORDER BY 1", "Region a sold 850 and b 1,148, for 1998 units overall."),
    ("SELECT SUM(units) AS total FROM t", "They account for 2000 units in total."),
    ("SELECT year(day) AS y, SUM(units) AS units FROM t GROUP BY 1", "Sales came to 1998, or about 2000 overall, in 2019."),
    ("SELECT day, units FROM t ORDER BY day", "After 2000 units, or 1998 to be exact, the year closed."),
    ("SELECT day, units FROM t ORDER BY day LIMIT 2", "The two rows brought in 1000 together.")])
def test_a_total_in_data_that_has_dates_is_still_a_total(sql, text):
    assert flagged(ask(SALES, sql, text)) == []


def test_a_total_beside_a_column_of_years_is_still_a_total():
    frame = {"year": [2017, 2018], "units": [1200, 800]}
    for sql in ("SELECT * FROM t", "SELECT * FROM t LIMIT 2", "WITH a AS (SELECT * FROM t) SELECT year, units FROM a"):
        assert flagged(ask(frame, sql, "The two years brought in 2000 together.")) == [], sql


@pytest.mark.parametrize("text", ["Between 2017 and 2020 units rose from 18 to 24.", "From 2017 to 2020 units rose from 18 to 24.",
                                  "Units were 21 and 24 in 2019 and 2020.", "By 2020 units had reached 24.", "Units reached 24, up from 2020.",
                                  "Units reached 24 (2020).", "ارتفعت الوحدات من 18 إلى 24 من 2017 إلى 2020."])
@pytest.mark.parametrize("sql", ["SELECT year, units FROM t ORDER BY year", "SELECT * FROM t ORDER BY year LIMIT 3",
                                 "WITH a AS (SELECT * FROM t) SELECT year, units FROM a ORDER BY year"])
def test_a_year_is_never_a_rounded_year_in_any_wording(text, sql):
    arabic = text[0] > "z"
    card = ask(YEARS, sql, text, answer_in="ar" if arabic else "en", title="النتائج" if arabic else "Results")
    assert "2020" in flagged(card), card.checks


def test_a_date_kept_as_text_is_a_date():
    frame = {"day": ["2019-01-05", "2019-08-09"], "units": [18, 24]}
    assert "2020" in flagged(ask(frame, "SELECT day, units FROM t", "In 2020, units reached 24."))
    assert flagged(ask(frame, "SELECT day, units FROM t", "In 2019, units reached 24.")) == []


ORDERS = {"customer_id": [101, 101, 205, 205, 309, 309], "region": list("ababab"), "amount": [10, 20, 30, 40, 50, 60]}


@pytest.mark.parametrize("sql", [
    "WITH totals AS (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) SELECT customer_id, total FROM totals ORDER BY total DESC LIMIT 2",
    "WITH totals AS (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) SELECT * FROM totals ORDER BY total DESC LIMIT 2",
    "SELECT customer_id, total FROM (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) AS s ORDER BY total DESC LIMIT 2",
    "SELECT a.customer_id, a.total FROM (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) AS a "
    "JOIN (SELECT customer_id, COUNT(*) AS n FROM t GROUP BY customer_id) AS b ON a.customer_id = b.customer_id ORDER BY a.total DESC LIMIT 2",
    "SELECT customer_id, SUM(amount) AS total FROM t GROUP BY ROLLUP(customer_id) HAVING customer_id IS NOT NULL ORDER BY total DESC LIMIT 2",
    "SELECT a.* FROM (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) AS a JOIN t AS b ON a.customer_id = b.customer_id AND b.region = 'a' "
    "ORDER BY total DESC LIMIT 2",
    "SELECT customer_id, total FROM (SELECT a.customer_id, a.total FROM (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) AS a "
    "JOIN t AS b ON a.customer_id = b.customer_id AND b.region = 'a') AS z ORDER BY total DESC LIMIT 2",
    "SELECT customer_id, total FROM (SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id) AS a "
    "JOIN (SELECT region, COUNT(*) AS n FROM t GROUP BY region) AS b ON b.region = 'a' ORDER BY total DESC LIMIT 2",
    "SELECT customer_id, SUM(amount) AS total FROM t GROUP BY customer_id ORDER BY total DESC LIMIT 2"])
def test_rows_taken_from_a_grouped_query_are_still_grouped(sql):
    card = ask(ORDERS, sql, "Together their ids come to 514, an average of 257.")
    assert card.told["key_columns"] == ["customer_id"] and set(flagged(card)) == {"514", "257"}, (card.result, card.told, card.checks)
    assert flagged(ask(ORDERS, sql, "Customer 309 leads with 110, ahead of customer 205 with 70.")) == []


@pytest.mark.parametrize("cell,right,wrong", [("1,204 units", "about 1,200 units", "about 1,300 units"), ("$1,204.50", "about $1,205", "about $1,250"),
                                              ("310.26", "310.3", "311.3"), ("pack of 12.5 kg", "13 kg", "14 kg"), ("1.5M", "1.5 million", "1.7 million"),
                                              ("1204 units", "about 1,200 units", "about 1,300 units"), ("1204", "1.2 thousand", "1.4 thousand")])
def test_an_amount_kept_as_text_is_a_number_like_any_other(cell, right, wrong):
    frame = {"item": ["first", "second"], "size": [cell, "none"]}
    assert flagged(ask(frame, "SELECT item, size FROM t", f"The first item is {right}.")) == []
    assert flagged(ask(frame, "SELECT item, size FROM t", f"The first item is {wrong}.")), wrong


def test_the_rows_shown_may_be_said_wherever_the_card_says_how_many_there_are():
    for title, text in (("10,000 rows shown", "There are 25,000 rows."), ("All 25,000 orders", "Shown are 10,000 rows.")):
        assert flagged(ask(ROWS, "SELECT grp, v FROM t", text, title=title)) == [], (title, text)


def test_the_writer_is_not_given_the_number_of_rows_kept():
    card = ask(ROWS, "SELECT grp, v FROM t", "All 25,000 rows have a value of 2.")
    message = next(record["message"] for record in card.log if record["step"] == "writer")
    assert "25,000" in message and "10,000" not in message and "10000" not in message, message[-900:]


def test_the_authors_check_knows_a_hidden_identifier_in_a_long_result_too():
    frame = {"shop": [i % 50 + 1100 for i in range(600)], "v": list(range(600))}
    for rows in (600, 25000):
        frame = {"shop": [i % 300 + 1100 for i in range(rows)], "v": [i % 7 for i in range(rows)]}
        _, card = writer_calls(frame, "SELECT shop, v FROM t", "The average shop is 1,249.5.", {"shop": {"dataType": "identifier"}})
        assert "1,249.5" in flagged(card), (rows, card.checks)
        _, card = writer_calls(frame, "SELECT shop, v FROM t", "The shops run from 1100 to 1399.", {"shop": {"dataType": "identifier"}})
        assert flagged(card) == [], (rows, card.checks)


@pytest.mark.parametrize("text", ["In 2020 the average was 673.", "في عام 2020 بلغ المتوسط 673.", "In 2020 sales were strong."])
@pytest.mark.parametrize("sql", ["SELECT year, units FROM t", "SELECT SUM(units) AS total FROM t", "SELECT AVG(units) AS average, SUM(units) AS total FROM t"])
def test_a_total_near_a_year_is_not_that_year(text, sql):
    arabic = text[0] > "z"
    card = ask({"year": [2017, 2018, 2019], "units": [673, 673, 673]}, sql, text, answer_in="ar" if arabic else "en", title="النتائج" if arabic else "Results")
    assert "2020" in flagged(card), card.checks


@pytest.mark.parametrize("cell", [2040, 1960, 2012, 2019.4])
def test_a_cell_near_a_year_is_not_that_year(cell):
    said = {2040: 2000, 1960: 2000, 2012: 2010, 2019.4: 2019}[cell]
    card = ask({"year": [2001, 2002, 2003], "units": [cell, 5, 7]}, "SELECT year, units FROM t", f"In {said} units were high.")
    assert str(said) in flagged(card), card.checks


LABELS = {"region": ["a", "b"], "units": [1204, 310]}


@pytest.mark.parametrize("sql", ["SELECT region, CAST(units AS VARCHAR) AS units FROM t", "SELECT region || ' (' || units || ')' AS label FROM t",
                                 "SELECT region, units || ' units' AS sold FROM t", "SELECT string_agg(region || ': ' || units, '; ') AS all_of_them FROM t"])
def test_a_number_the_query_writes_into_a_label_is_still_a_number(sql):
    assert flagged(ask(LABELS, sql, "Region a sold about 1,200.")) == []
    assert flagged(ask(LABELS, sql, "Region a sold about 1,300.")) == ["1,300"]


def test_a_long_identifier_kept_as_text_is_said_digit_for_digit():
    frame = {"id": ["12345678901234567890", "123456789012345678901234"], "sales": [900, 780]}
    assert flagged(ask(frame, "SELECT id, sales FROM t", "Account 12345678901234567890 sold 900 and 123456789012345678901234 sold 780.")) == []
    assert flagged(ask(frame, "SELECT id, sales FROM t", "Account 12345678901234567891 sold 900.")) == ["12345678901234567891"]


NUMBERS = {"number": [120, 130, 120, 150, 170, 130], "code": [1, 1, 2, 2, 3, 3], "sales": [5, 6, 7, 8, 9, 10]}


@pytest.mark.parametrize("sql", [
    "WITH g AS (SELECT number, COUNT(*) AS c FROM t GROUP BY number) SELECT t.number, t.sales FROM t JOIN g ON t.number = g.number",
    "SELECT t.number, t.sales FROM t JOIN (SELECT code AS number, COUNT(*) AS c FROM t GROUP BY code) AS q ON t.code = q.number",
    "SELECT b.number, b.sales FROM (SELECT number FROM t GROUP BY number) AS a JOIN t AS b ON a.number = b.number",
    "SELECT a.number, b.sales FROM (SELECT number FROM t GROUP BY number) AS a JOIN t AS b ON a.number = b.number",
    "WITH plain AS (SELECT number, sales FROM t), g AS (SELECT code FROM t GROUP BY code) SELECT plain.number, plain.sales FROM plain JOIN g ON TRUE WHERE g.code = 1"])
def test_a_column_that_repeats_after_a_join_with_a_grouped_query_is_no_key(sql):
    card = ask(NUMBERS, sql, "The numbers add up to 820.")
    assert card.told["key_columns"] == [] and flagged(card) == [], (card.result, card.told, card.checks)


def test_a_query_that_reuses_a_name_is_read_without_going_round():
    from arrawi import lineage
    table = arrawi.Table(pd.DataFrame(NUMBERS), name="t")
    for sql in ("WITH t AS (SELECT number, sales FROM t) SELECT number, sales FROM t", "WITH a AS (SELECT * FROM b), b AS (SELECT * FROM a) SELECT * FROM a",
                "WITH t AS (SELECT number FROM t GROUP BY number) SELECT number FROM t"):
        lineage.role(sql, table, "number")                                    # it comes back
    sql = "WITH a AS (SELECT number, sales FROM t), b AS (SELECT * FROM a), c AS (SELECT * FROM b) SELECT number, sales FROM c"
    assert lineage.role(sql, table, "number").grouped is False and lineage.role(sql, table, "number").source == "number"
    assert flagged(ask(NUMBERS, sql, "The numbers add up to 820.")) == []


def test_a_result_too_long_to_count_gives_the_writer_no_count_of_the_rows_kept(monkeypatch):
    monkeypatch.setattr("arrawi.guard._whole_result", lambda *_: None)      # as when there is no time left to work it out
    card = ask({"units": [2] * 25000}, "SELECT units FROM t", "There are 10,000 rows.")
    message = next(record["message"] for record in card.log if record["step"] == "writer")
    assert card.facts.get("result_cut") and not card.facts.get("whole_result")
    assert "10,000" not in message and "10000" not in message and "9,940" not in message and "25,000 rows or more" in message, message[-1200:]
    assert "10,000" in flagged(card), card.checks
