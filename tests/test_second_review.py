"""Fixes from the second outside review of 14 December 2026. Each test is a rule that must hold however the same
thing is written: a query spelled another way, a saved file with its parts in another order, a card read back without
its table, a value with a quote mark in it. The model step is a stand-in, so these tests need no key."""
import copy
import json
import os
import pickle
import random
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import arrawi  # noqa: E402
from arrawi import kinds, model as settings_of  # noqa: E402
from arrawi.charts import Chart, draw  # noqa: E402
from arrawi.charts.plan import ChartProblem, Plan  # noqa: E402
from arrawi.checks import Check, code_of, currencies_in  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402
from arrawi.terms import read_terms  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def stand_in(analyst=None, writer=None):
    replies, seen = {"analyst": analyst, "writer": writer}, []

    def reply(system, message, form, step="?"):
        seen.append((step, message))
        answer = replies[step]
        return answer.pop(0) if isinstance(answer, list) else copy.deepcopy(answer)
    reply.seen = seen
    return reply


def plan(sql, task="n.total"):
    return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"], "sql": sql, "task": task, "chart": ""}


def words(text, unit=""):
    return {"title": "T", "subtitle": "S", "text": text, "unit": unit}


def checks_for(table, sql, text):
    arrawi.use(model=stand_in(writer=words(text)))
    return table.ask("q?", sql=sql).checks


# ---------------------------------------------------------------------------------------------------------------------
# What the model is told when a query fails and the ask was made with stats=False
@pytest.mark.parametrize("value", ["O'Brien SECRET", 'He said "SECRET"', "first line\nSECRET", "SECRET", "it's 'SECRET' twice", "؛ SECRET ‘’"])
def test_a_retry_never_carries_a_value_whatever_marks_the_value_holds(value):
    table = arrawi.Table(pd.DataFrame({"amount": ["10", value]}), name="data")
    model = stand_in([plan("SELECT AVG(CAST(amount AS DOUBLE)) AS average FROM data")] * 2, words("x"))
    arrawi.use(model=model)
    card = table.ask("average?", stats=False, documentation=False)
    assert len(model.seen) == 2
    assert not any(piece in message for _, message in model.seen for piece in ("SECRET", "Brien", "first line"))
    assert "amount" in model.seen[1][1] and "not shown" in model.seen[1][1]      # the model still learns which column
    assert value.split("\n")[0] in card.reason                                  # and the person reads the reason in full


def test_a_mistake_in_the_query_itself_is_still_told_in_full():
    table = arrawi.Table(pd.DataFrame({"amount": [1, 2]}), name="data")
    model = stand_in([plan("SELECT nothing_like_it FROM data"), plan("SELECT SUM(amount) AS total FROM data")], words("The total is 3."))
    arrawi.use(model=model)
    card = table.ask("total?", stats=False)
    assert card.status == "answered" and "nothing_like_it" in model.seen[1][1]   # no row was read: nothing to hide


# ---------------------------------------------------------------------------------------------------------------------
# A percentage means the same however the query is spelled, and with or without the table
SAME_VALUE = ["SELECT rate FROM rates", "SELECT rate * 1.0 AS rate FROM rates", "SELECT rate / 1.0 AS rate FROM rates",
              "SELECT rate + 0 AS anything FROM rates", "SELECT ROUND(rate, 2) AS r FROM rates",
              "WITH c AS (SELECT rate AS r FROM rates) SELECT r AS x FROM c",
              "SELECT x FROM (SELECT rate AS x FROM rates) AS inner_query", "SELECT rate / 100 AS fraction FROM rates"]


@pytest.mark.parametrize("sql", SAME_VALUE)
def test_a_column_written_with_a_percent_sign_is_never_multiplied_by_100_however_the_query_is_spelled(sql):
    table = arrawi.Table(pd.DataFrame({"rate": ["0.4%"]}), name="rates")
    assert [code_of(c) for c in checks_for(table, sql, "The rate was 40%.")] == ["numbers"]
    assert checks_for(table, sql, "The rate was 0.4%.") == []


def test_a_name_used_again_inside_the_query_does_not_carry_the_percent_sign_to_another_column():
    table = arrawi.Table(pd.DataFrame({"rate": ["0.4%", "0.6%"], "sold": [40, 30]}), name="rates")
    sql = "WITH c AS (SELECT sold AS rate FROM rates) SELECT SUM(rate) AS amount FROM c"   # "rate" here is the count sold
    assert [code_of(c) for c in checks_for(table, sql, "It came to 70%.")] == ["numbers"]
    assert checks_for(table, sql, "It came to 70.") == []


def test_a_saved_card_checks_the_same_words_the_same_way_without_its_table(tmp_path):
    table = arrawi.Table(pd.DataFrame({"rate": ["0.4%"], "price_aed": [5]}), name="rates")
    arrawi.use(model=stand_in(writer=words("The rate was 0.4%.")))
    card = table.ask("q?", sql="SELECT rate * 1.0 AS r, price_aed FROM rates")
    path = str(tmp_path / "card.json")
    card.save(path)
    alone, with_table = arrawi.Card.load(path), arrawi.Card.load(path, table=table)
    for text in ("The rate was 40%.", "The rate was 0.4%.", "The rate was 0.4.", "Five, or 5."):
        live = card.reword(text=text).checks
        assert alone.reword(text=text).checks == live == with_table.reword(text=text).checks, text
    assert alone.reword(text="The rate was 40%.").checks and not alone.reword(text="The rate was 0.4%.").checks
    saved = json.load(open(path, encoding="utf-8"))
    assert saved["percentages"] == {"points": ["r"], "columns": ["r"], "fractions": [], "unread": []} and saved["currencies"] == ["AED"]
    again = str(tmp_path / "again.json")                               # saved a second time, from the copy with no table
    alone.save(again)
    assert arrawi.Card.load(again).reword(text="The rate was 40%.").checks


# ---------------------------------------------------------------------------------------------------------------------
# A saved file reads the same however its parts are ordered or spaced
def test_a_saved_chart_loads_the_same_with_its_parts_in_any_order(tmp_path):
    chart = draw(pd.DataFrame({"generation": [1, 2, 3], "amount": [10, 20, 30]}), "bar", y="generation", x="amount")
    path = str(tmp_path / "chart.json")
    chart.save(path)
    saved = json.load(open(path, encoding="utf-8"))
    for name, text in (("sorted", json.dumps(saved, sort_keys=True)), ("spaced", json.dumps(saved, indent=7)),
                       ("backwards", json.dumps({k: saved[k] for k in reversed(list(saved))}))):
        other = str(tmp_path / f"{name}.json")
        open(other, "w", encoding="utf-8").write(text)
        loaded = Chart.load(other)
        assert loaded.plan.chart_type == "bar" and loaded.specification == chart.specification, name


def test_what_a_card_gives_as_plain_data_is_plain_data(tmp_path):
    table = arrawi.Table(pd.DataFrame({"k": ["a"], "n": [1]}), name="data")
    arrawi.use(model=stand_in(writer=words("a has 77.")))
    card = table.ask("q", sql="SELECT k, n FROM data")
    plain = card.to_dict()
    assert all(type(line) is str for line in plain["checks"]) and plain["check_codes"] == ["numbers"] and plain["check_items"] == [["77"]]
    assert copy.deepcopy(plain) == plain == pickle.loads(pickle.dumps(plain)) == json.loads(json.dumps(plain))
    line = Check("numbers", "Numbers not found: 77.", ["77"])           # and a check line itself survives a copy
    for copied in (copy.deepcopy(line), pickle.loads(pickle.dumps(line)), copy.copy(line)):
        assert (copied, copied.code, copied.items) == (line, "numbers", ["77"])
    card.save(str(tmp_path / "c.json"))
    loaded = arrawi.Card.load(str(tmp_path / "c.json"))
    assert (loaded.checks[0].code, loaded.checks[0].items) == ("numbers", ["77"])


BROKEN = [("data", ["unexpected"]), ("data", 7), ("size", 2), ("size", ["a", "b"]), ("words", 3), ("checks", "one line"),
          ("checks", [1, 2]), ("chart", {"chart_type": "nope"}), ("chart", {"chart_type": "bar", "x": 5, "top": "many"}),
          ("chart", [1]), ("changes", {"a": 1}), ("facts", [1])]


@pytest.mark.parametrize("part, value", BROKEN)
def test_a_saved_card_that_is_not_what_it_should_be_is_refused_in_plain_words(tmp_path, part, value):
    table = arrawi.Table(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), name="data")
    arrawi.use(model=stand_in(writer=words("a has 1.")))
    good = str(tmp_path / "good.json")
    table.ask("q", sql="SELECT k, n FROM data").save(good)
    saved = json.load(open(good, encoding="utf-8"))
    assert part in saved or part == "chart"
    saved[part] = value
    bad = str(tmp_path / "bad.json")
    json.dump(saved, open(bad, "w", encoding="utf-8"))
    with pytest.raises(ArrawiProblem, match="bad.json"):
        arrawi.Card.load(bad)


def test_a_saved_chart_plan_is_checked_part_by_part():
    good = draw(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), "bar").plan.to_dict()
    assert Plan.from_dict(good).chart_type == "bar"
    for part, value in (("chart_type", "nope"), ("x", 5), ("notes", "one"), ("size", 3), ("top", "many")):
        with pytest.raises(ChartProblem):
            Plan.from_dict({**good, part: value})
    with pytest.raises(ChartProblem):
        Plan.from_dict(["not", "a", "plan"])


# ---------------------------------------------------------------------------------------------------------------------
# Settings: a refused change changes nothing
def test_a_refused_setting_leaves_every_setting_as_it_was():
    def mine(system, message, form, step=None):
        return {}
    for first in ({"model": "first-model"}, {"model": mine}):
        arrawi.use(**first)
        before = dict(settings_of.settings())
        for bad in ({"model": "second-model", "provider": "not-a-provider"}, {"model": 5}, {"model": "second-model", "key": 7}):
            with pytest.raises(ArrawiProblem):
                arrawi.use(**bad)
            assert settings_of.settings() == before, bad


# ---------------------------------------------------------------------------------------------------------------------
# A result column is what the query made it from, not what its name happens to be
def chart_and_kinds(table, sql):
    arrawi.use(model=stand_in(writer=words("x")))
    card = table.ask("q", sql=sql)
    return card.chart.plan.chart_type, kinds.of_result(card)


def test_a_name_borrowed_inside_the_query_does_not_bring_another_columns_kind():
    table = arrawi.Table(pd.DataFrame({"area": ["A", "B", "C"], "customer_id": [1001, 1002, 1003], "sales": [10.5, 20.5, 30.5]}))
    direct = chart_and_kinds(table, "SELECT area, sales FROM data")
    for sql in ("WITH c AS (SELECT area, sales AS customer_id FROM data) SELECT area, customer_id AS sales FROM c",
                "SELECT area, customer_id FROM (SELECT area, sales AS customer_id FROM data) AS q",
                "WITH c AS (SELECT area, sales AS customer_id FROM data), d AS (SELECT area, customer_id AS n FROM c) SELECT area, n FROM d"):
        drawn, found = chart_and_kinds(table, sql)
        assert drawn == direct[0] and "identifier" not in found.values(), sql
    drawn, found = chart_and_kinds(table, "WITH c AS (SELECT area, customer_id AS ref FROM data) SELECT ref AS code, area FROM c")
    assert found["code"] == "identifier"                              # and the real one is followed all the way through


def test_a_kind_follows_its_column_under_any_way_of_renaming_it():
    years = arrawi.Table(pd.DataFrame({"sale_year": [2020, 2021, 2022], "sales": [10.5, 20.5, 30.5]}))
    for sql in ("SELECT sale_year AS period, sales FROM data", "SELECT sale_year period, sales FROM data",
                'SELECT "sale_year" AS "period", sales FROM data', "SELECT d.sale_year AS period, d.sales FROM data AS d"):
        assert chart_and_kinds(years, sql)[1]["period"] == "year", sql
    odd = arrawi.Table(pd.DataFrame({"sale-year": [2020, 2021, 2022], "sales": [10.5, 20.5, 30.5]}))
    assert chart_and_kinds(odd, 'SELECT "sale-year" AS period, sales FROM data')[1]["period"] == "year"
    documented = arrawi.Table(pd.DataFrame({"reference": [1111, 2222, 3333], "sales": [10.5, 20.5, 30.5]}),
                              documentation={"reference": {"dataType": "identifier"}})
    plain = chart_and_kinds(documented, "SELECT reference, sales FROM data")
    renamed = chart_and_kinds(documented, "SELECT reference AS label, sales FROM data")
    assert plain[0] == renamed[0] == "bar"                               # a name, not a number to measure, under either name


# ---------------------------------------------------------------------------------------------------------------------
# Arabic money words in the forms they are written in
def codes(text):
    return set().union(*currencies_in(text).values()) if currencies_in(text) else set()


def test_an_arabic_money_word_is_known_in_every_ending_the_word_list_gives():
    from arrawi import words as lists
    assert lists.MONEY_ENDINGS                                           # the endings live in words.yaml, not in the code
    marks = ["", "ً", "ٍ", "ٌ"]                           # with or without the small marks above and below
    for ending in [""] + list(lists.MONEY_ENDINGS):
        for mark in marks:
            assert codes(f"120 دولار{mark}{ending}") == codes("120 دولار") == {"USD"}, (ending, mark)
            assert codes(f"120 درهم{mark}{ending}") == codes("120 درهم") >= {"AED"}, (ending, mark)
    assert codes("120 دولارا") == codes("USD 120") and codes("120 درهما") >= codes("AED 120")
    assert codes("هذا دوري جديد") == set()                          # a word that only begins the same is not money


def test_your_own_price_cannot_come_back_in_arabic_in_another_currency_however_it_is_spelled():
    for spelled in ("120 دولارا", "120 دولارًا", "120 دولار"):
        table = arrawi.Table(pd.DataFrame({"k": ["a"], "price_aed": [120]}), name="data")
        arrawi.use(model=stand_in(writer=[words("It costs AED 120.")] + [words(f"السعر {spelled}.")] * 3))
        card = table.ask("q?", sql="SELECT k, price_aed FROM data")
        arabic = card.reword(answer_in="ar")
        assert "currency" in [code_of(c) for c in arabic.checks] or arabic.text == card.text, spelled


# ---------------------------------------------------------------------------------------------------------------------
# Terms given as a table with empty cells
def test_terms_with_empty_cells_are_read_whatever_the_empty_cell_is():
    for empty in (None, float("nan"), pd.NA, ""):
        frame = pd.DataFrame({"english": ["off-plan", "flat"], "arabic": ["على الخارطة", "شقة"], "wrong": ["الخريطة", empty], "note": [empty, "homes"]})
        terms = arrawi.Table(pd.DataFrame({"a": [1]}), terms=frame).terms
        assert [t["english"] for t in terms] == ["off-plan", "flat"] and not terms[1]["wrong"] and terms[0]["wrong"]
    assert read_terms(pd.DataFrame({"English": ["flat"], "Arabic": ["شقة"]}))[0]["arabic"] == "شقة"       # headings in any case
    with pytest.raises(ArrawiProblem):
        read_terms([{"english": "flat", "arabic": "شقة", "wrong": 5}])
    with pytest.raises(ArrawiProblem):
        read_terms(pd.DataFrame({"english": ["flat"], "arabic": [float("nan")]}))            # the Arabic is not optional


# ---------------------------------------------------------------------------------------------------------------------
# Maps
def _inside(chart, longitudes=None):
    """Every dot is drawn, whole, inside the picture: read from the drawing itself, as a browser would draw it."""
    import re
    drawing = chart.svg
    width, height = map(float, re.search(r'<clipPath[^>]*><rect x="0" y="0" width="([\d.]+)" height="([\d.]+)"', drawing).groups())
    dots = re.findall(r'aria-roledescription="circle" transform="translate\(([-\d.e]+),([-\d.e]+)\)" d="M([\d.]+),', drawing)
    assert dots and (longitudes is None or len(dots) == len(longitudes))
    return all(float(r) <= float(x) <= width - float(r) and float(r) <= float(y) <= height - float(r) for x, y, r in dots)


def test_dots_are_inside_the_picture_wherever_on_the_globe_they_are():
    for longitudes in ([-179.0, 179.0], [170.0, -170.0, 175.0], [54.0, 56.0], [-10.0, 10.0], [179.5, -179.5, 178.0]):
        chart = draw(pd.DataFrame({"longitude": longitudes, "latitude": [1.0 + i for i in range(len(longitudes))]}), "map")
        fitted = [x for x, _ in chart.specification["projection"]["fit"]["geometry"]["coordinates"]]
        middle = -chart.specification["projection"]["rotate"][0]
        assert _inside(chart, longitudes) and max(abs((x - middle + 180) % 360 - 180) for x in fitted) < 20, longitudes   # close in, not the long way round
        middle = -chart.specification["projection"]["rotate"][0]
        assert all(abs((lon - middle + 180) % 360 - 180) < 20 for lon in longitudes), longitudes   # and the map faces them
    choose = random.Random(7)
    for _ in range(40):                                                  # any cluster, centred anywhere
        centre = choose.uniform(-180, 180)
        longitudes = [((centre + choose.uniform(-25, 25) + 180) % 360) - 180 for _ in range(6)]
        chart = draw(pd.DataFrame({"longitude": longitudes, "latitude": [choose.uniform(-50, 50) for _ in longitudes]}), "map")
        assert _inside(chart, longitudes), longitudes
    world = draw(pd.DataFrame({"longitude": [-170.0, -60.0, 20.0, 100.0, 170.0], "latitude": [0.0, 10.0, 20.0, 30.0, 40.0]}), "map")
    assert world.specification["projection"]["type"] == "equalEarth" and "fit" not in world.specification["projection"]   # the whole world
    assert _inside(world)


def _fills(chart):
    return {f["properties"]["id"]: f["properties"]["fill"] for f in chart.specification["layer"][0]["data"]["values"]
            if f["properties"].get("value") is not None}


def test_the_key_of_a_shaded_map_shows_the_colours_the_countries_have():
    same = draw(pd.DataFrame({"country": ["United Arab Emirates", "Oman"], "count": [10, 10]}), "map", value="count")
    assert len(same.key) == 1 and same.key[0][0] == "10" and set(_fills(same).values()) == {same.key[0][1]}
    spread = draw(pd.DataFrame({"country": ["United Arab Emirates", "Oman", "Qatar"], "count": [10, 20, 30]}), "map", value="count")
    fills = _fills(spread)
    assert [label for label, _, _ in spread.key] == ["10", "30"]
    assert spread.key[0][1] == fills["ARE"] and spread.key[1][1] == fills["QAT"] and len(set(fills.values())) == 3
    one = draw(pd.DataFrame({"country": ["United Arab Emirates", "Oman"], "count": [10, 20]}), "map", value="count",
               style={"heatmap_colours": ["#123456"]})                   # a palette of one colour is drawn, not an error
    assert set(_fills(one).values()) == {"#123456"} and [colour for _, colour, _ in one.key] == ["#123456"]


def test_a_country_with_no_number_is_said_and_not_shaded():
    frame = pd.DataFrame({"country": ["United Arab Emirates", "Oman", "Saudi Arabia"], "count": [10.0, None, 20.0]})
    chart = draw(frame, "map", value="count")
    assert any("No number" in note and "Oman" in note for note in chart.plan.notes) and "OMN" not in _fills(chart)
    arabic = draw(frame, "map", value="count", lang="ar")
    assert any("Oman" in note or "عُمان" in note or "عمان" in note for note in arabic.plan.notes)


def test_a_map_draws_no_more_dots_than_the_style_allows():
    frame = pd.DataFrame({"longitude": [54 + i * 0.01 for i in range(60)], "latitude": [24 + i * 0.01 for i in range(60)]})
    for most in (5, 20, 60, 100):
        chart = draw(frame, "map", style={"most_points": most})
        dots = len(chart.specification["layer"][1]["data"]["values"])
        assert dots == min(most, 60) and any(f"{dots:,} of 60" in note for note in chart.plan.notes) == (most < 60), most


# ---------------------------------------------------------------------------------------------------------------------
# What is shipped
def test_every_file_the_tests_read_is_in_the_source_archive():
    """The archive is built from MANIFEST.in. Every folder the tests read from outside tests/ must be named there."""
    import fnmatch
    import re
    lines = [line.split() for line in open(os.path.join(ROOT, "MANIFEST.in"), encoding="utf-8") if line.strip()]

    def shipped(path):
        folder, name = os.path.split(path)
        for line in lines:
            if line[0] == "include" and any(fnmatch.fnmatch(path, pattern) for pattern in line[1:]):
                return True
            if line[0] == "recursive-include" and (folder + "/").startswith(line[1].rstrip("/") + "/") and any(fnmatch.fnmatch(name, p) for p in line[2:]):
                return True
        return False
    read = set()
    for name in sorted(os.listdir(HERE)):
        if name.endswith(".py"):
            text = open(os.path.join(HERE, name), encoding="utf-8").read()
            for parts in re.findall(r'os\.path\.join\(\s*(?:os\.path\.dirname\(HERE\)|ROOT)\s*,\s*((?:"[^"]+"\s*,?\s*)+)\)', text):
                read.add("/".join(re.findall(r'"([^"]+)"', parts)))
    files = [path for path in read if os.path.isfile(os.path.join(ROOT, path)) and path != "MANIFEST.in"]
    assert "examples/terms/property_terms.yaml" in files
    assert [path for path in files if not shipped(path)] == []
