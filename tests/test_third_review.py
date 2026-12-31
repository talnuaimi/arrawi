"""Fixes from the third outside review of 14 December 2026 (of commit aec227f). Each test is a rule:
what a percentage is after the query has worked on it follows from the operation, however it is written;
a saved result keeps its own meaning until a new query replaces it; every dot of a map is inside the picture;
and a saved file with an empty or missing part is read or refused in plain words."""
import copy
import json
import os
import random
import re
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import lineage, number_sources  # noqa: E402
from arrawi.charts import Chart, draw  # noqa: E402
from arrawi.charts.plan import ChartProblem, Plan  # noqa: E402
from arrawi.checks import code_of  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def words(text):
    return {"title": "T", "subtitle": "S", "text": text, "unit": ""}


def says(text):
    def reply(system, message, form, step="?"):
        return copy.deepcopy(words(text))
    return reply


def flagged(table, sql, text):
    arrawi.use(model=says(text))
    return [code_of(c) for c in table.ask("q?", sql=sql).checks]


def rates():
    return arrawi.Table(pd.DataFrame({"north_rate": ["40%"], "south_rate": ["80%"], "rate": ["0.4%"], "weight": [3], "sold": [7]}), name="rates")


# ---------------------------------------------------------------------------------------------------------------------
# What a percentage is after the query has worked on it
ONE_HUNDREDTH = ["rate / 100", "rate * 0.01", "0.01 * rate", "(rate) / (10 * 10)", "rate / 100.0", "1e-2 * rate",
                 "CAST(rate AS DOUBLE) / 100", "ROUND(0.01 * rate, 6)", "rate / 10 / 10"]


@pytest.mark.parametrize("worked", ONE_HUNDREDTH)
def test_a_percentage_divided_by_100_is_a_fraction_however_the_division_is_written(worked):
    sql = f"SELECT {worked} AS value FROM rates"
    assert flagged(rates(), sql, "The rate was 0.4%.") == []
    assert flagged(rates(), sql, "The rate was 0.004%.") == ["numbers"]          # 0.004 is the fraction, not a percentage
    assert flagged(rates(), sql, "The rate was 40%.") == ["numbers"]


@pytest.mark.parametrize("worked", ["north_rate / south_rate", "(north_rate) / south_rate * 1", "AVG(north_rate) / AVG(south_rate)",
                                    "CAST(north_rate AS DOUBLE) / NULLIF(south_rate, 0)"])
def test_one_rate_divided_by_another_is_a_fraction(worked):
    sql = f"SELECT {worked} AS relative FROM rates"
    assert flagged(rates(), sql, "The North rate was 50% of the South rate.") == []
    assert flagged(rates(), sql, "The North rate was 0.5% of the South rate.") == ["numbers"]
    assert flagged(rates(), sql, "The North rate was 0.5 of the South rate.") == []     # as a plain number it is what the result says


def test_the_same_number_stays_what_the_file_says_it_is():
    for worked, right, wrong in (("rate * 1.0", "0.4%", "40%"), ("1.0 * rate", "0.4%", "40%"), ("AVG(rate)", "0.4%", "40%"),
                                 ("SUM(rate * weight) / SUM(weight)", "0.4%", "40%"), ("(north_rate + south_rate) / 2", "60%", "0.6%"),
                                 ("100 - north_rate", "60%", "0.6%"),
                                 ("north_rate / south_rate * 100", "50%", "0.5%")):
        sql = f"SELECT {worked} AS value FROM rates"
        assert flagged(rates(), sql, f"It was {right}.") == [], worked
        assert flagged(rates(), sql, f"It was {wrong}.") == ["numbers"], worked
    assert flagged(rates(), "SELECT AVG(rate) FROM rates", "It was 40%.") == ["numbers"]       # a column the query gave no name
    sql = "SELECT south_rate - north_rate AS value FROM rates"          # one rate taken from another: 40 points, not 40%
    assert flagged(rates(), sql, "It was 40 percentage points.") == []
    assert flagged(rates(), sql, "It was 40%.") == ["percentage_points"]
    assert flagged(rates(), sql, "It was 0.4%.") == ["numbers"]


def test_what_the_operations_do_not_settle_is_left_unsettled_and_not_guessed():
    class Shape:
        name, columns = "rates", ["north_rate", "south_rate", "rate", "weight", "sold"]
    signed = {"north_rate", "south_rate", "rate"}

    def read(worked):
        return lineage.reading(f"SELECT {worked} AS v FROM rates", Shape, "v", signed, 0)
    for worked in ("rate * sold", "rate * rate", "sqrt(rate)", "rate * 100", "rate / 7", "rate + sold",
                   "CASE WHEN sold > 1 THEN rate ELSE sold END"):
        assert read(worked) == lineage.UNRESOLVED, worked
    assert read("COUNT(rate)") == lineage.PLAIN                          # how many rows have a rate: a count, no percentage in it
    assert read("sold / weight") == lineage.PLAIN and read("rate") == lineage.POINTS and read("0.01 * rate") == lineage.FRACTION
    # in a card: no % reading is allowed for such a column, in either direction, and the plain number still passes
    sql = "SELECT rate * sold AS expected FROM rates"                    # 0.4 * 7 = 2.8
    unread = ["percent_unread"]                                            # the format of that column is what needs a look
    assert flagged(rates(), sql, "It came to 2.8%.") == unread and flagged(rates(), sql, "It came to 280%.") == unread
    assert flagged(rates(), sql, "It came to 99%.") == ["numbers"]          # a number that is not that cell is simply not matched
    assert flagged(rates(), sql, "It came to 2.8.") == []


def test_the_label_of_a_fraction_points_at_its_cell_only_for_the_right_percentage():
    arrawi.use(model=says("The North rate was 50% of the South rate."))
    card = rates().ask("q?", sql="SELECT north_rate / south_rate AS relative FROM rates")
    assert [mark["cells"] for mark in number_sources.sources(card) if mark["written"].startswith("50")] == [[(0, 0)]]


# ---------------------------------------------------------------------------------------------------------------------
# A saved result keeps its own meaning until a new query replaces it
def test_a_saved_card_is_checked_as_its_own_data_was_whatever_table_it_is_given(tmp_path):
    old = arrawi.Table(pd.DataFrame({"rate": ["0.4%"], "price_aed": [5]}), name="rates")
    arrawi.use(model=says("The rate was 0.4% and the price AED 5."))
    path = str(tmp_path / "card.json")
    old.ask("q?", sql="SELECT rate, price_aed FROM rates").save(path)
    new = arrawi.Table(pd.DataFrame({"rate": [0.4], "price_usd": [5]}), name="rates",
                       documentation={"rate": "A fraction from 0 to 1", "price_usd": "Price in USD"})
    alone, other, same = arrawi.Card.load(path), arrawi.Card.load(path, table=new), arrawi.Card.load(path, table=old)
    for text in ("The rate was 40%.", "The rate was 0.4%.", "The rate was 0.4."):
        assert alone.reword(text=text).checks == other.reword(text=text).checks == same.reword(text=text).checks, text
    assert other.reword(text="The rate was 40%.").checks and not other.reword(text="The rate was 0.4%.").checks
    assert other.percentages == alone.percentages and other.currencies == alone.currencies == ["AED"]
    from arrawi.steps import money_problems
    for card in (alone, other, same):                                    # the saved result's currency, not the new table's
        assert [code_of(c) for c in money_problems(["It cost USD 5."], card)] == ["currency"]
        assert money_problems(["It cost AED 5."], card) == []
    again = str(tmp_path / "again.json")                                 # saved again with the new table attached: still its own
    other.save(again)
    assert json.load(open(again, encoding="utf-8"))["percentages"] == json.load(open(path, encoding="utf-8"))["percentages"]


def test_a_new_query_brings_the_new_tables_meaning_with_its_new_result(tmp_path):
    old = arrawi.Table(pd.DataFrame({"rate": ["0.4%"], "price_aed": [5]}), name="rates")
    arrawi.use(model=says("The rate was 0.4%."))
    path = str(tmp_path / "card.json")
    old.ask("q?", sql="SELECT rate, price_aed FROM rates").save(path)
    new = arrawi.Table(pd.DataFrame({"rate": [0.4], "price_usd": [5]}), name="rates")
    arrawi.use(model=says("The rate was 40% and the price USD 5."))
    fresh = arrawi.Card.load(path, table=new).requery(sql="SELECT rate, price_usd FROM rates")
    assert fresh.percentages is None and fresh.currencies == ["USD"]        # result and meaning change together
    assert not [c for c in fresh.checks if code_of(c) in ("numbers", "currency")]
    assert fresh.to_dict()["percentages"]["points"] == [] and fresh.to_dict()["currencies"] == ["USD"]


# ---------------------------------------------------------------------------------------------------------------------
# Every dot of a map is inside the picture
def dots(chart):
    drawing = chart.svg
    width, height = map(float, re.search(r'<clipPath[^>]*><rect x="0" y="0" width="([\d.]+)" height="([\d.]+)"', drawing).groups())
    found = re.findall(r'aria-roledescription="circle" transform="translate\(([-\d.e]+),([-\d.e]+)\)" d="M([\d.]+),', drawing)
    return [(float(r) <= float(x) <= width - float(r) and float(r) <= float(y) <= height - float(r)) for x, y, r in found]


def test_every_dot_is_drawn_whole_inside_the_map_wherever_its_places_are():
    named = [([-57.5, 57.5], [90.0, 65.0]), ([-179.0, 179.0], [1.0, 2.0]), ([10.0, 20.0, 30.0], [80.0, 85.0, 89.0]),
             ([-60.0, 60.0], [-90.0, -70.0]), ([54.0, 56.0], [24.0, 25.0]), ([0.0, 100.0], [76.0, 20.0]), ([170.0, -170.0], [88.0, 60.0])]
    choose = random.Random(11)
    for _ in range(25):                                                  # any handful of places, anywhere, of any spread
        centre, spread, tall = choose.uniform(-180, 180), choose.uniform(0.5, 65), choose.uniform(0.5, 40)
        low = choose.uniform(-90, 90 - tall)
        count = choose.randint(2, 6)
        named.append(([((centre + choose.uniform(-spread, spread) + 180) % 360) - 180 for _ in range(count)],
                      [low + choose.uniform(0, tall) for _ in range(count)]))
    for longitudes, latitudes in named:
        frame = pd.DataFrame({"longitude": longitudes, "latitude": latitudes, "people": range(1, len(longitudes) + 1)})
        for chart in (draw(frame[["longitude", "latitude"]], "map"), draw(frame, "map", value="people")):    # plain dots, and sized ones
            inside = dots(chart)
            assert len(inside) == len(longitudes) and all(inside), (longitudes, latitudes)


# ---------------------------------------------------------------------------------------------------------------------
# A saved file with an empty or missing part
def saved_card(tmp_path):
    table = arrawi.Table(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), name="data")
    arrawi.use(model=says("a has 1."))
    path = str(tmp_path / "good.json")
    card = table.ask("q", sql="SELECT k, n FROM data")
    card.save(path)
    return card, json.load(open(path, encoding="utf-8"))


def test_an_empty_part_of_a_saved_card_is_read_as_a_missing_part(tmp_path):
    from arrawi.card import SAVED_PARTS
    card, saved = saved_card(tmp_path)
    for part in sorted(SAVED_PARTS):                                     # every part the file can hold, one at a time
        for changed in ({**saved, part: None}, {k: v for k, v in saved.items() if k != part}):
            path = str(tmp_path / "changed.json")
            json.dump(changed, open(path, "w", encoding="utf-8"))
            if part == "question":
                with pytest.raises(ArrawiProblem, match="changed.json"):
                    arrawi.Card.load(path)
                continue
            loaded = arrawi.Card.load(path)                              # read, with the part's usual value, never a raw error
            assert loaded.size == (card.size if part != "size" else (2, 1)) and isinstance(loaded.checks, list)
            loaded.to_dict()
            if loaded.result is not None:
                loaded.reword(text="a has 1.")


def test_a_saved_chart_says_which_chart_it_is_or_is_refused(tmp_path):
    chart = draw(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), "bar")
    good = chart.plan.to_dict()
    for broken in ({k: v for k, v in good.items() if k != "chart_type"}, {**good, "chart_type": None}, {}, {"chart_type": 5}):
        with pytest.raises(ChartProblem, match="chart"):
            Plan.from_dict(broken)
    for part in good:                                                    # any other part may be empty: it takes its usual value
        if part != "chart_type":
            assert Plan.from_dict({**good, part: None}).chart_type == "bar"
    path = str(tmp_path / "chart.json")
    chart.save(path)
    saved = json.load(open(path, encoding="utf-8"))
    for part in saved:
        for changed in ({**saved, part: None}, {k: v for k, v in saved.items() if k != part}):
            other = str(tmp_path / "other.json")
            json.dump(changed, open(other, "w", encoding="utf-8"))
            try:
                assert Chart.load(other).plan.chart_type == "bar"
            except ChartProblem:
                assert part in ("plan", "table", "arrawi_chart")         # the parts a chart cannot be drawn without
    open(str(tmp_path / "not.json"), "w").write("{ not json")
    with pytest.raises(ChartProblem):
        Chart.load(str(tmp_path / "not.json"))
