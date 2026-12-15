"""What the live run of 15 December showed, as rules:

- a share is a share however the query counts its part: SUM(CASE WHEN ... THEN 1 ELSE 0 END), SUM(IF(...)),
  COUNT(CASE WHEN ... THEN 1 END), AVG(CASE WHEN ... THEN 1 ELSE 0 END) and COUNT(*) FILTER (WHERE ...) over COUNT(*)
  all read the same: a right sentence passes, a wrong scale is caught, and the picture carries the % sign;
- a conditional total that is not a count of rows is not made a share by the same rule;
- a card always answers in its text: a reply with a title and no text is asked for again, and never given out;
- the model is told that a country column alone is enough for a map, and never to name a place from its coordinates.
The model step is a stand-in, so these tests need no key."""
import os
import re
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import prompts, quantity  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def table():
    return arrawi.Table(pd.DataFrame({"kind": ["a", "a", "b", "c", None], "n": [1, 2, 3, 4, 5], "store": list("xxyzz"),
                                      "rate": ["1%", "2%", None, "4%", "5%"]}), name="t")


def ask(sql, text):
    arrawi.use(model=lambda system, message, form, step="?": {"title": "T", "subtitle": "", "text": text, "unit": ""})
    return table().ask("q?", sql=sql)


def what(card):
    return [(entry["what"], entry["scale"]) for entry in quantity.record(card)]


def drawn(card):
    return re.findall(r">([^<>]*\d[^<>]*)<", card.chart.body)


# 2 of the 5 rows are kind a: 40%. Each query says so in its own way; (query, how the result holds it).
SHARES = [
    ("SELECT COUNT(*) FILTER (WHERE kind = 'a') * 100.0 / COUNT(*) AS share FROM t", "points"),
    ("SELECT 100.0 * SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) / COUNT(*) AS share FROM t", "points"),
    ("SELECT SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) * 1.0 / COUNT(*) AS share FROM t", "fraction"),
    ("SELECT SUM(CASE WHEN kind = 'a' THEN 1 END) * 100.0 / COUNT(*) AS share FROM t", "points"),
    ("SELECT 100.0 * COUNT(CASE WHEN kind = 'a' THEN 1 END) / COUNT(*) AS share FROM t", "points"),
    ("SELECT 100.0 * COUNT(CASE WHEN kind = 'a' THEN 'yes' END) / COUNT(*) AS share FROM t", "points"),
    ("SELECT 100.0 * SUM(IF(kind = 'a', 1, 0)) / COUNT(*) AS share FROM t", "points"),
    ("SELECT AVG(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) AS share FROM t", "fraction"),
    ("SELECT AVG(CASE WHEN kind = 'a' THEN 100.0 ELSE 0 END) AS share FROM t", "points"),
    ("SELECT ROUND(100.0 * SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) / COUNT(*), 1) AS share FROM t", "points"),
    ("SELECT 100.0 * SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) / COUNT(*) AS anything FROM t", "points"),
]


@pytest.mark.parametrize("sql, scale", SHARES)
def test_a_share_is_a_share_however_its_part_is_counted(sql, scale):
    right = ask(sql, "It is 40%.")
    assert what(right) == [("percentage", scale)]
    assert right.checks == []
    assert drawn(right)[0] == "40%"
    wrong = ask(sql, "It is 0.4%.")
    assert [code_of(line) for line in wrong.checks] == ["numbers"]
    assert "40%" in str(wrong.checks[0])                     # it says what the calculated value is


def test_several_branches_that_each_count_one_are_one_count():
    card = ask("SELECT 100.0 * SUM(CASE WHEN kind = 'a' THEN 1 WHEN kind = 'b' THEN 1 ELSE 0 END) / COUNT(*) AS share FROM t", "It is 60%.")
    assert what(card) == [("percentage", "points")] and card.checks == [] and drawn(card)[0] == "60%"


def test_a_count_written_with_a_condition_is_a_count():
    card = ask("SELECT SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) AS n_a FROM t", "There are 2.")
    assert what(card) == [("count", None)] and drawn(card)[0] == "2"


# None of these is a part of the rows over all of them, whatever the number comes out as.
NOT_SHARES = [
    "SELECT 100.0 * SUM(CASE WHEN kind = 'a' THEN n ELSE 0 END) / COUNT(*) AS x FROM t",            # a total of n, per row
    "SELECT SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) * 1.0 / COUNT(DISTINCT store) AS x FROM t",  # rows per store
    "SELECT AVG(CASE WHEN kind = 'a' THEN 1 END) AS x FROM t",                                       # always 1: the others add nothing
    "SELECT SUM(CASE WHEN kind = 'a' THEN 1 ELSE 2 END) * 1.0 / COUNT(*) AS x FROM t",               # the others add 2
    "SELECT SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) * 1.0 / SUM(CASE WHEN kind = 'b' THEN 1 ELSE 0 END) AS x FROM t",   # a against b
    "SELECT COUNT(*) * 1.0 / SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) AS x FROM t",               # the whole over its part
    "SELECT SUM(CASE WHEN kind = 'a' THEN 1 ELSE 0 END) * 1.0 / COUNT(rate) AS x FROM t",            # over the rows that have a rate
    "SELECT SUM(CASE kind WHEN 'a' THEN 1 ELSE 0 END) * 1.0 / COUNT(DISTINCT n) AS x FROM t",
]


@pytest.mark.parametrize("sql", NOT_SHARES)
def test_a_conditional_total_that_is_not_a_part_of_the_rows_is_no_share(sql):
    card = ask(sql, "Nothing to say.")
    assert all(kind != "percentage" for kind, _ in what(card))
    assert not any("%" in label for label in drawn(card))


def replies(*texts):
    left = list(texts)

    def model(system, message, form, step="?"):
        text = left.pop(0) if len(left) > 1 else left[0]
        return {"title": "A title", "subtitle": "", "text": text, "unit": ""}
    return model


def test_a_reply_with_no_text_is_asked_for_again():
    arrawi.use(model=replies("", "There are 5 rows."))
    card = table().ask("q?", sql="SELECT COUNT(*) AS n FROM t")
    assert card.status == "answered" and card.text == "There are 5 rows." and card.checks == []
    assert len(card.log) == 2 and "The text is empty" in card.log[1]["message"]


@pytest.mark.parametrize("nothing", ["", "   ", "**  **"])
def test_a_card_with_no_text_is_never_given_out(nothing):
    arrawi.use(model=replies(nothing))
    card = table().ask("q?", sql="SELECT COUNT(*) AS n FROM t")
    assert card.status != "answered"
    assert "no text" in card.reason and card.sql                       # said plainly, and the query is still on the card


def test_the_model_is_told_what_a_map_needs_and_not_to_guess_places():
    assert "A country column is\n  all it needs: no longitude and no latitude." in prompts.ANALYST
    assert "the columns that name or group the places" in prompts.ANALYST
    assert "Never work out the name of a place from its longitude and latitude." in prompts.WRITER
    assert "Never empty." in prompts.WRITER
