"""Each number of a result carries what it is: a count, an amount in a currency, a percentage, a change in percentage
points, or a plain number. The rules, as tests:

- the record is worked out once, from what the query does to the table's columns, and never from a name the query gives;
- the check on the words and the picture read that one record, so they cannot disagree: a count never gets a % or a
  currency, a temperature over 100 is not a percentage, a share is drawn as the percentage the words give;
- a change in percentage points is neither written nor drawn as a percent;
- the record is kept with the card: the same after a save and a load, with the table, another table or none, and a
  file saved before the record existed still opens and reads as it did.
The model step is a stand-in, so these tests need no key."""
import copy
import json
import os
import re
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import number_sources, quantity  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def says(text, unit="", seen=None):
    def reply(system, message, form, step="?"):
        if seen is not None:
            seen.append((step, message))
        return copy.deepcopy({"title": "T", "subtitle": "S", "text": text, "unit": unit})
    return reply


def table(documentation=None):
    frame = pd.DataFrame({"area": list("abcd"), "rate": ["0.2%", "0.6%", None, "0.4%"], "last": ["0.1%", "0.5%", "0.3%", "0.2%"],
                          "price": ["AED 10", "AED 20", "AED 30", "AED 40"], "fee": [1.0, 2.0, 3.0, 4.0],
                          "km": [1.0, 2.0, 3.0, 4.0], "hours": [2.0, 4.0, 6.0, 8.0], "temp": [21.0, 22.0, 23.0, 24.0]})
    return arrawi.Table(frame, name="t", documentation=documentation)


def ask(sql, text="Nothing to say.", unit="", documentation=None, **more):
    arrawi.use(model=says(text, unit))
    return table(documentation).ask("q?", sql=sql, **more)


def kinds(card):
    return [(entry["what"], entry["scale"]) for entry in quantity.record(card)]


def codes(card):
    return [code_of(check) for check in card.checks]


def drawn(card):
    return re.findall(r">([^<>]*\d[^<>]*)<", card.chart.body)


# ---- the record: what the query leaves in each column ----

WHAT = [
    ("COUNT(*)", ("count", None)),
    ("COUNT(rate)", ("count", None)),
    ("SUM(n) FROM (SELECT COUNT(*) AS n FROM t GROUP BY area)", ("count", None)),
    ("AVG(rate)", ("percentage", "points")),
    ("MAX(rate) / 100", ("percentage", "fraction")),
    ("AVG(rate) - AVG(last)", ("percentage points", "points")),
    ("AVG(rate - last)", ("percentage points", "points")),
    ("(AVG(rate) - AVG(last)) * 1.0", ("percentage points", "points")),
    ("(AVG(rate) - AVG(last)) / AVG(last) * 100", ("percentage", "points")),         # a change over its start: a percent again
    ("SUM(price)", ("amount", None)),
    ("AVG(price)", ("amount", None)),
    ("SUM(price) / COUNT(price)", ("amount", None)),
    ("COUNT(*) FILTER (WHERE km > 1) * 1.0 / COUNT(*)", ("percentage", "fraction")),  # like over like: a share
    ("COUNT(*) FILTER (WHERE km > 1) * 100.0 / COUNT(*)", ("percentage", "points")),
    ("SUM(km) FILTER (WHERE km > 1) / SUM(km)", ("percentage", "fraction")),
    ("SUM(km) / SUM(hours)", ("number", None)),                                       # km over hours is a speed
    ("AVG(temp) / 100", ("number", None)),                                            # a temperature over 100 is no share
    ("SUM(price * km)", ("number", None)),
    ("SUM(rate * km)", ("unread", None)),
]


@pytest.mark.parametrize("worked, expected", WHAT)
def test_what_a_number_is_comes_from_what_the_query_does(worked, expected):
    sql = f"SELECT {worked}" + ("" if " FROM " in worked else " FROM t")
    for name in ("value", "rate", "share", "count", "price_aed"):                   # never from the name it is given
        named = sql.replace(" FROM ", f" AS {name} FROM ", 1)
        assert kinds(ask(named)) == [expected], named


def test_a_table_column_taken_as_it_is_keeps_what_the_file_says():
    card = ask("SELECT area, rate AS r, price AS p, fee, temp FROM t ORDER BY area")
    assert kinds(card) == [(None, None), ("percentage", "points"), ("amount", None), ("number", None), ("number", None)]
    assert quantity.record(card)[2]["currency"] == "AED" and quantity.record(card)[2]["unit"] == "AED {}"
    assert card.kinds == {"r": "percentage", "p": "amount", "fee": "number", "temp": "number"}


def test_a_ratio_over_150_percent_is_a_plain_number():
    card = ask("SELECT COUNT(*) * 1.0 / COUNT(DISTINCT area > 'b') AS per_group FROM t")      # 4 rows over 2 groups: 2.0
    assert kinds(card) == [("number", None)]


def test_documentation_can_say_a_column_is_a_percentage_and_its_values_say_the_scale():
    big = arrawi.Table(pd.DataFrame({"a": list("xyz"), "done": [45.0, 60.0, 80.0], "part": [0.45, 0.6, 0.8]}), name="d",
                       documentation={"done": {"description": "Percent of work done"}, "part": {"description": "Percent of the part"}})
    arrawi.use(model=says("Nothing."))
    card = big.ask("q?", sql="SELECT AVG(done) AS a, AVG(part) AS b FROM d")
    assert kinds(card) == [("percentage", "points"), ("percentage", "either")]      # 45 can only be 45%; 0.45 may be either


# ---- the check and the picture go by the same record ----

def test_a_count_never_gets_a_percent_sign_or_a_currency_from_the_model():
    for unit in ("{}%", "AED {}", "{} درهم"):
        card = ask("SELECT COUNT(*) AS n FROM t", "There are 4 rows.", unit)
        assert card.chart.plan.unit is None and drawn(card)[0] == "4", unit


def test_a_speed_and_a_temperature_are_not_percentages_in_the_words_or_the_picture():
    for sql, text in (("SELECT SUM(km) / SUM(hours) AS rate FROM t", "The rate is 50%."),
                      ("SELECT AVG(temp) / 100 AS share FROM t", "The share is 22.5%.")):
        card = ask(sql, text, "{}%")
        assert codes(card) == ["numbers"], sql
        assert card.chart.plan.unit is None and "%" not in "".join(drawn(card)), sql


@pytest.mark.parametrize("unit", ["", "{}%", "AED {}"])
def test_a_share_is_drawn_as_the_percentage_the_words_give(unit):
    for worked in ("COUNT(*) FILTER (WHERE km > 1) * 1.0 / COUNT(*)", "COUNT(*) FILTER (WHERE km > 1) * 100.0 / COUNT(*)"):
        card = ask(f"SELECT {worked} AS part FROM t", "75% of the rows are over 1 km.", unit)
        assert codes(card) == [] and drawn(card)[0] == "75%", (worked, unit)
        wrong = ask(f"SELECT {worked} AS part FROM t", "0.75% of the rows are over 1 km.", unit)
        assert codes(wrong) == ["numbers"], (worked, unit)


def test_an_amount_is_drawn_with_the_currency_its_file_writes():
    for unit in ("", "{}%", "USD {}"):
        card = ask("SELECT SUM(price) AS total FROM t", "The total is AED 100.", unit)
        assert card.chart.plan.unit == "AED {}" and drawn(card)[0] == "AED 100", unit


def test_a_table_writes_each_column_with_its_own_unit():
    card = ask("SELECT area, COUNT(*) AS n, AVG(rate) AS average_rate, SUM(price) AS total FROM t GROUP BY area ORDER BY area",
               "Area a has 1 row.", "{}%")
    shown = card.redraw(chart_type="table")
    assert shown.chart.plan.unit is None                                         # no one unit for a count, a rate and an amount
    cells = drawn(shown)
    assert "0.20%" in cells and "AED 10" in cells and "1" in cells
    assert "1%" not in cells and "AED 1" not in cells                            # the count has neither
    again = arrawi.Card.load(_saved(shown))
    assert drawn(again) == cells


def test_a_unit_you_set_yourself_stays():
    card = ask("SELECT COUNT(*) AS n FROM t", "There are 4 rows.").redraw(unit="{} rows")
    assert card.chart.plan.unit == "{} rows"


# ---- a change in percentage points ----

def test_a_change_in_points_is_not_written_as_a_percent():
    sql = "SELECT AVG(rate) - AVG(last) AS change FROM t"                        # 0.4 - 0.275 = 0.125 points
    assert codes(ask(sql, "The rate rose by 0.125 percentage points.")) == []
    assert codes(ask(sql, "The rate rose by 0.125 points.")) == []
    assert codes(ask(sql, "The rate rose by 0.125% points.")) == []
    card = ask(sql, "The rate rose by 0.125%.")
    assert codes(card) == ["percentage_points"]
    assert str(card.checks[0]) == ("Review 0.125%: 'change' is one percentage taken from another, so it is 0.125 percentage points, "
                                   "not 0.125%.")
    assert number_sources.not_checked(card) == []                                # the number is right; only its unit is not
    assert "0.125%" in card.review()
    assert codes(ask(sql, "The rate rose by 12.5%.")) == ["numbers"]


def test_a_change_in_points_is_drawn_in_points_in_both_languages():
    sql = "SELECT AVG(rate) - AVG(last) AS change FROM t"
    card = ask(sql, "The rate rose by 0.125 percentage points.", "{}%")
    assert card.chart.plan.unit == "{} pp" and drawn(card)[0].endswith("pp")
    arabic = ask(sql, "ارتفع المعدل 0.125 نقطة مئوية.", "{}%", answer_in="ar")
    assert codes(arabic) == [] and arabic.chart.plan.unit == "{} نقطة مئوية"


def test_the_arabic_review_lines_say_the_same_as_the_english():
    sql = "SELECT AVG(rate) - AVG(last) AS change FROM t"
    card = ask(sql, "ارتفع المعدل بنسبة 0.125%.", answer_in="ar")
    assert codes(card) == ["percentage_points"]
    line = number_sources.review_lines(card)[0]
    assert "نقطة مئوية" in line and "0.125%" in line and "change" in line
    scale = ask("SELECT AVG(rate) AS average_rate FROM t", "بلغ المعدل 40%.", answer_in="ar")
    line = number_sources.review_lines(scale)[0]
    assert "النص يذكر" in line and "40%" in line and "0.4%" in line and "average_rate" in line


# ---- the writer is told, from the data only ----

def test_the_writer_is_told_what_the_numbers_are():
    seen = []
    arrawi.use(model=says("Nothing.", seen=seen))
    table().ask("q?", sql="SELECT COUNT(*) AS n, AVG(rate) AS r, AVG(rate) - AVG(last) AS change, SUM(price) AS total, AVG(temp) AS t2 FROM t")
    message = [m for step, m in seen if step == "writer"][-1]
    line = [part for part in message.splitlines() if "What the result's numbers are" in part][0]
    assert "n: a count" in line and "r: a percentage" in line and "change: a change in percentage points" in line
    assert "total: an amount in AED" in line and "t2" not in line.split("What the result's numbers are")[1]


def test_what_only_the_documentation_says_is_not_sent_when_documentation_is_off():
    documentation = {"fee": {"description": "Fee in US dollars (USD)"}}
    for sent, expected in ((True, False), (False, False)):                        # a kind known from documentation is never in the line
        seen = []
        arrawi.use(model=says("Nothing.", seen=seen))
        card = table(documentation).ask("q?", sql="SELECT SUM(fee) AS fees FROM t", documentation=sent)
        assert quantity.record(card)[0]["what"] == "amount" and quantity.record(card)[0]["by"] == "documentation"
        message = [m for step, m in seen if step == "writer"][-1]
        assert ("USD" in message.split("What the result's numbers are")[-1] if "What the result's numbers are" in message else False) is expected


# ---- kept with the card ----

def _saved(card, name="kinds_card.json"):
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), name)
    card.save(path)
    return path


SQL = "SELECT area, COUNT(*) AS n, AVG(rate) AS r, AVG(rate) - AVG(last) AS change, SUM(price) AS total FROM t GROUP BY area ORDER BY area"


def test_the_record_is_the_same_after_a_save_and_a_load_whatever_table_is_given():
    card = ask(SQL, "Area a has 1 row.")
    before, path = quantity.record(card), _saved(card)
    other = arrawi.Table(pd.DataFrame({"area": ["z"], "rate": [5.0], "last": [1.0], "price": [1.0]}), name="t")
    closed = table()
    closed.close()
    for given in (None, table(), other, closed):
        again = arrawi.Card.load(path, table=given) if given is not None else arrawi.Card.load(path)
        assert quantity.record(again) == before
        assert again.kinds == card.kinds == {"n": "count", "r": "percentage", "change": "percentage points", "total": "amount"}
        assert again.reword(text="Area a has 1 row at 0.2%.").checks == card.reword(text="Area a has 1 row at 0.2%.").checks


def test_a_new_query_makes_a_new_record():
    card = ask(SQL, "Area a has 1 row.")
    arrawi.use(model=says("There are 4 rows."))
    again = card.requery(sql="SELECT COUNT(*) AS n FROM t")
    assert kinds(again) == [("count", None)] and len(kinds(card)) == 5


def test_a_file_saved_before_the_record_existed_reads_as_it_did():
    card = ask("SELECT area, AVG(rate) AS r, MAX(rate) / 100 AS f, SUM(rate * km) AS u, COUNT(*) AS n FROM t GROUP BY area ORDER BY area",
               "Area a is at 0.2%.")
    path = _saved(card)
    saved = json.load(open(path, encoding="utf-8"))
    del saved["told"]["numbers"]                                                 # as the copies before this round wrote it
    older = path.replace(".json", "_older.json")
    json.dump(saved, open(older, "w", encoding="utf-8"))
    oldest = path.replace(".json", "_oldest.json")
    del saved["told"]                                                            # and as the ones before that did
    json.dump(saved, open(oldest, "w", encoding="utf-8"))
    for file in (older, oldest):
        again = arrawi.Card.load(file)
        assert kinds(again) == [(None, None), ("percentage", "points"), ("percentage", "fraction"), ("unread", None), ("number", None)], file
        assert again.reword(text="Area a is at 0.2%.").checks == [] and codes(again.reword(text="Area a is at 37%.")) == ["numbers"]
        assert again.chart is not None and again.html()
