"""What an independent review and a bug bash of the 15 December round found, as rules:

- a count reads the same through an outer query however it is written (CASE, FILTER, COUNT of a CASE); the growth of a
  count and one group's count over the total stay percentages; a spread of shares and a count added to itself do not;
- the writer is asked at most three times, and a card is never given out in the wrong language or with no text,
  whichever of the two came first;
- your own words complete a card whose model words failed;
- a narrative checks new words about a change in percentage points as the card itself does, and writes the unit
  in the narrative's language;
- a % the model proposes never goes on a change in percentage points;
- every line of card.checks carries a code.
The model step is a stand-in, so these tests need no key."""
import os
import re
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import quantity  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def says(text, unit="", title="T"):
    return lambda system, message, form, step="?": {"title": title, "subtitle": "", "text": text, "unit": unit}


def stores():
    return arrawi.Table(pd.DataFrame({"store": list("aabbcccc"), "kind": list("xyxyxxxy"), "n": range(8)}), name="t")


def what(card):
    return [(entry["what"], entry["scale"]) for entry in quantity.record(card)][-1]


def drawn(card):
    return re.findall(r">([^<>]*\d[^<>]*)<", card.chart.body)


# One row for each store: how many of its rows are kind x (written two ways), how many rows it has, and its share.
GROUPS = ("WITH g AS (SELECT store, {part} AS xs, COUNT(*) AS n, AVG(CASE WHEN kind = 'x' THEN 1 ELSE 0 END) AS s "
          "FROM t GROUP BY 1) ")
PARTS = ["SUM(CASE WHEN kind = 'x' THEN 1 ELSE 0 END)", "COUNT(*) FILTER (WHERE kind = 'x')", "COUNT(CASE WHEN kind = 'x' THEN 1 END)"]
OUTER = [
    "SELECT SUM(xs) * 1.0 / SUM(n) AS r FROM g", "SELECT SUM(xs) * 100.0 / SUM(n) AS r FROM g", "SELECT MAX(xs) * 100.0 / SUM(n) AS r FROM g",
    "SELECT SUM(xs) FILTER (WHERE store = 'c') * 1.0 / SUM(n) AS r FROM g", "SELECT store, xs * 1.0 / n AS r FROM g ORDER BY 1",
    "SELECT store, xs * 100.0 / MAX(xs) OVER () AS r FROM g ORDER BY 1", "SELECT store, xs * 1.0 / SUM(xs) OVER () AS r FROM g ORDER BY 1",
    "SELECT SUM(xs) AS r FROM g", "SELECT MAX(xs) AS r FROM g", "SELECT STDDEV(xs) AS r FROM g", "SELECT SUM(n) * 1.0 / SUM(xs) AS r FROM g",
    "SELECT store, xs - LAG(xs) OVER (ORDER BY store) AS r FROM g ORDER BY 1",
    "SELECT store, (xs - LAG(xs) OVER (ORDER BY store)) * 100.0 / LAG(xs) OVER (ORDER BY store) AS r FROM g ORDER BY 1",
]


@pytest.mark.parametrize("sql", OUTER)
def test_a_count_reads_the_same_through_an_outer_query_however_it_is_written(sql):
    arrawi.use(model=says("Nothing to say."))
    cards = [stores().ask("q?", sql=GROUPS.format(part=part) + sql) for part in PARTS]
    assert what(cards[0]) == what(cards[1]) == what(cards[2])
    assert drawn(cards[0]) == drawn(cards[1]) == drawn(cards[2])


def years():
    return arrawi.Table(pd.DataFrame({"yr": [2023] * 6 + [2024] * 2, "store": list("aabbccab"), "kind": list("xyxyxxxy")}), name="t")


# The rows fell from 6 to 2: by 66.7%. Each query says so in its own way.
GROWTH = [
    "SELECT yr, (COUNT(*) - LAG(COUNT(*)) OVER (ORDER BY yr)) * 100.0 / LAG(COUNT(*)) OVER (ORDER BY yr) AS growth FROM t GROUP BY 1 ORDER BY 1",
    "WITH y AS (SELECT yr, COUNT(*) AS c FROM t GROUP BY 1) SELECT yr, (c - LAG(c) OVER (ORDER BY yr)) * 100.0 / LAG(c) OVER (ORDER BY yr) AS growth FROM y ORDER BY 1",
    "WITH y AS (SELECT yr, COUNT(*) AS c FROM t GROUP BY 1) SELECT (SUM(c) FILTER (WHERE yr = 2024) - SUM(c) FILTER (WHERE yr = 2023)) * 100.0 "
    "/ SUM(c) FILTER (WHERE yr = 2023) AS growth FROM y",
]


@pytest.mark.parametrize("sql", GROWTH)
def test_the_growth_of_a_count_is_a_percentage_and_a_right_sentence_passes(sql):
    arrawi.use(model=says("Rows fell by 66.7% in 2024.", "{}%"))
    card = years().ask("q?", sql=sql)
    assert what(card)[0] == "percentage" and card.checks == []
    assert any(label.replace("−", "-") == "-66.7%" for label in drawn(card))


def test_one_groups_count_over_the_total_or_the_top_group_is_a_percentage():
    for sql, text, shown in (
            ("SELECT MAX(c) * 100.0 / SUM(c) AS top_share FROM (SELECT store, COUNT(*) AS c FROM t GROUP BY 1)", "The biggest store has 50% of the rows.", "50%"),
            ("WITH a AS (SELECT store, kind, COUNT(*) AS c FROM t GROUP BY 1, 2) SELECT store, MAX(c) FILTER (WHERE kind = 'x') * 100.0 / SUM(c) AS share "
             "FROM a GROUP BY 1 ORDER BY 1", "In store c, 75% of the rows are kind x.", "75%"),
            ("SELECT store, COUNT(*) * 100.0 / MAX(COUNT(*)) OVER () AS rel FROM t GROUP BY 1 ORDER BY 1", "Store a has 50% of the top store's rows.", "50%")):
        arrawi.use(model=says(text, "{}%"))
        card = stores().ask("q?", sql=sql)
        assert what(card)[0] == "percentage" and card.checks == [] and shown in drawn(card)


@pytest.mark.parametrize("spread", ["STDDEV(s)", "VAR_POP(s)", "CORR(s, n)", "APPROX_COUNT_DISTINCT(s)"])
def test_a_spread_or_a_count_of_shares_is_not_a_percentage(spread):
    arrawi.use(model=says("Nothing to say."))
    card = stores().ask("q?", sql=GROUPS.format(part=PARTS[0]) + f"SELECT {spread} AS r FROM g")
    assert what(card)[0] != "percentage" and not any("%" in label for label in drawn(card))


def test_a_count_added_to_itself_in_one_query_is_no_share():
    arrawi.use(model=says("Nothing to say."))
    for part in PARTS:
        card = stores().ask("q?", sql=f"SELECT ({part} + {part}) * 1.0 / COUNT(*) AS r FROM t")
        assert what(card)[0] != "percentage" and "%" not in drawn(card)[0]


def test_the_usual_ways_of_writing_a_share_of_groups_still_hold():
    arrawi.use(model=says("Nothing to say."))
    for sql, first in (("SELECT store, COUNT(*) * 1.0 / SUM(COUNT(*)) OVER () AS share FROM t GROUP BY 1 ORDER BY 1", "25%"),
                       ("SELECT store, 100.0 * SUM(n) / SUM(SUM(n)) OVER () AS share FROM t GROUP BY 1 ORDER BY 1", "3.6%")):
        card = stores().ask("q?", sql=sql)
        assert what(card)[0] == "percentage" and first in drawn(card)


ARABIC, GOOD = "عدد الصفوف هو 8 صفوف في هذا الجدول.", "There are 8 rows."


def replying(*texts):
    left, calls = list(texts), []

    def model(system, message, form, step="?"):
        calls.append(message)
        return {"title": "Eight rows", "subtitle": "", "text": left.pop(0) if left else texts[-1], "unit": ""}
    return model, calls


@pytest.mark.parametrize("texts, answered", [
    (("", GOOD), True), (("", "", GOOD), True), ((ARABIC, ARABIC, GOOD), True), ((ARABIC, "", GOOD), True),
    (("", "", ARABIC), False), ((ARABIC, ARABIC, ""), False), ((ARABIC, "", ARABIC), False), (("", ARABIC, ""), False),
    (("", "", ""), False), ((ARABIC, ARABIC, ARABIC), False)])
def test_never_a_card_in_the_wrong_language_or_with_no_text_and_never_more_than_three_tries(texts, answered):
    model, calls = replying(*texts)
    arrawi.use(model=model)
    card = stores().ask("How many rows?", sql="SELECT COUNT(*) AS rows FROM t")
    assert len(calls) <= 3
    assert (card.status == "answered") is answered
    if answered:
        assert card.text == GOOD and not [c for c in card.checks if code_of(c) in ("language", "empty")]
    else:
        assert card.reason and card.sql and card.result is not None        # said plainly; the query and its result stay


def test_your_own_words_complete_a_card_whose_words_failed():
    arrawi.use(model=says("", title="Stores"))
    failed = stores().ask("q?", sql="SELECT store, COUNT(*) AS rows FROM t GROUP BY 1 ORDER BY 1")
    assert failed.status != "answered" and failed.chart is None
    card = failed.reword(text="Store c has 4 rows, the others 2 each.")
    assert card.status == "answered" and not card.reason and card.checks == []
    assert card.chart is not None and "4" in drawn(card)
    assert card.redraw(chart_type="bar").chart.plan.chart_type == "bar"
    assert failed.reword(title="Only a title").status != "answered"          # a title alone does not answer
    assert failed.reword(subtitle="Only a subtitle").status != "answered"
    wrong = failed.reword(text="Store c has 40 rows.")                       # still checked, as any words of yours
    assert [code_of(c) for c in wrong.checks] == ["numbers"]


def rates():
    return arrawi.Table(pd.DataFrame({"area": list("aabb"), "rate": ["0.2%", "0.6%", "0.4%", "0.4%"],
                                      "last": ["0.1%", "0.5%", "0.3%", "0.3%"]}), name="t")


def narrator(texts):
    """A stand-in for the model that writes a narrative's items: texts is {item number: new text, or (new title, new text)}."""
    def model(system, message, form, step="?"):
        items = []
        for number, part in enumerate(re.split(r"^Item \d+: ", message, flags=re.M)[1:], start=1):
            now = re.search(r"^Words now: title: (.*?) \| subtitle: (.*?) \| text: (.*)$", part, flags=re.M)
            new = texts.get(number, now.group(3))
            title, text = new if isinstance(new, tuple) else (now.group(1), new)
            items.append({"title": title, "subtitle": "" if isinstance(new, tuple) else now.group(2), "text": text})
        title = re.search(r"^Narrative title: (.*)$", message, flags=re.M).group(1)
        return {"title": texts.get("title", title), "subtitle": "", "opening": "", "items": items, "closing": ""}
    return model


def two_cards():
    arrawi.use(model=says("The average rate is 0.4%.", title="The rate"))
    level = rates().ask("q1?", sql="SELECT AVG(rate) AS r FROM t")
    arrawi.use(model=says("The rate rose by 0.1 percentage points.", title="The change"))
    change = rates().ask("q2?", sql="SELECT AVG(rate) - AVG(last) AS change FROM t")
    assert level.checks == [] and change.checks == []
    return level, change


def test_a_narrative_checks_a_change_in_points_as_the_card_does():
    level, change = two_cards()
    story = arrawi.Narrative(title="Rates", cards=[level, change], file=None)
    arrawi.use(model=narrator({2: "The rate rose by 0.1%."}))
    new = story.reword()
    assert new.cards[1].text == "The rate rose by 0.1 percentage points."     # it kept its own words
    assert any("0.1 percentage points, not 0.1%" in str(line) for line in new.changes[-1]["checks"])
    arrawi.use(model=narrator({2: "Compared with last year, the rate rose by 0.1 percentage points."}))
    assert story.reword().cards[1].text.startswith("Compared with last year")


def test_a_narrative_put_into_arabic_writes_the_points_unit_in_arabic():
    level, change = two_cards()
    story = arrawi.Narrative(title="Rates", cards=[level, change], file=None)
    arrawi.use(model=narrator({"title": "المعدلات", 1: ("المعدل", "بلغ متوسط المعدل 0.4%."), 2: ("التغير", "ارتفع المعدل بمقدار 0.1 نقطة مئوية.")}))
    new = story.reword(answer_in="ar")
    points = new.cards[1].chart
    assert "pp" not in points.plan.unit and "نقطة مئوية" in points.plan.unit
    assert any("نقطة مئوية" in label for label in drawn(new.cards[1]))
    assert new.cards[0].chart.plan.unit == "{}%"


@pytest.mark.parametrize("unit", ["{}%", "", "{} pp"])
def test_a_percent_sign_from_the_model_never_goes_on_a_change_in_points(unit):
    table = arrawi.Table(pd.DataFrame({"group": list("abc"), "unemployment_rate": [0.2, 0.5, 1.5]}), name="t")   # a rate known by its name only
    arrawi.use(model=says("The gap is 1.3 percentage points.", unit))
    card = table.ask("q?", sql="SELECT MAX(unemployment_rate) - MIN(unemployment_rate) AS gap FROM t")
    assert what(card)[0] == "percentage points" and card.checks == []
    assert "%" not in (card.chart.plan.unit or "") and not any("%" in label for label in drawn(card))


def test_every_line_of_a_cards_checks_carries_a_code(tmp_path):
    arrawi.use(model=says("Nothing to say."))
    card = stores().ask("q?", sql="SELECT COUNT(*) AS rows FROM t", chart_type="map")       # a chart that cannot fit
    assert card.checks and all(isinstance(line.code, str) and line.code for line in card.checks)
    assert "chart" in [line.code for line in card.checks]
    path = str(tmp_path / "card.json")
    card.save(path)
    other = arrawi.Table(pd.DataFrame({"store": list("ab"), "kind": list("xy"), "n": [1, 2]}), name="t")
    again = arrawi.Card.load(path, other).requery(sql="SELECT COUNT(*) AS rows FROM t")
    assert "data" in [line.code for line in again.checks]
    assert all(isinstance(line.code, str) and line.code for line in arrawi.Card.load(path).checks)
    folder = os.path.join(HERE, "fixtures", "older_cards")
    for name in sorted(os.listdir(folder)):
        assert all(isinstance(line.code, str) and line.code for line in arrawi.Card.load(os.path.join(folder, name)).checks)


def test_one_rate_over_itself_is_read_on_one_scale_whatever_the_columns_scale():
    # A rate known by its name only (0.2 may be 0.2% or 20%). One group's rate over another's is 7.5 either way: 750%.
    table = arrawi.Table(pd.DataFrame({"gender": ["f", "f", "m", "m"], "unemployment_rate": [1.4, 1.6, 0.2, 0.2]}), name="t")
    sql = "SELECT AVG(unemployment_rate) FILTER (WHERE gender = 'f') / AVG(unemployment_rate) FILTER (WHERE gender = 'm') AS ratio FROM t"
    arrawi.use(model=says("The female rate is 750% of the male rate.", "{}%"))
    right = table.ask("q?", sql=sql)
    assert right.checks == [] and drawn(right)[0] == "750%"
    arrawi.use(model=says("The female rate is 7.5% of the male rate.", "{}%"))
    wrong = table.ask("q?", sql=sql)
    assert [code_of(c) for c in wrong.checks] == ["numbers"] and drawn(wrong)[0] == "750%"
    arrawi.use(model=says("The average rate is 0.85%."))                    # the rate itself still reads on either scale (your choice)
    assert table.ask("q?", sql="SELECT AVG(unemployment_rate) AS r FROM t").checks == []


def test_a_title_alone_never_turns_a_card_in_the_wrong_language_into_an_answer():
    model, _ = replying(ARABIC, ARABIC, ARABIC)
    arrawi.use(model=model)
    failed = stores().ask("How many rows?", sql="SELECT COUNT(*) AS rows FROM t")
    assert failed.status != "answered"
    assert failed.reword(title="Rows").status != "answered"
    done = failed.reword(text="There are 8 rows.")
    assert done.status == "answered" and done.text == "There are 8 rows." and done.checks == []


def test_one_line_given_as_the_checks_is_one_line():
    arrawi.use(model=says("There are 8 rows."))
    card = stores().ask("q?", sql="SELECT COUNT(*) AS rows FROM t")
    card.checks = "Looked at by hand."
    assert [str(line) for line in card.checks] == ["Looked at by hand."] and card.checks[0].code == "note"
