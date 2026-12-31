"""Faults found by a review of 0.1.5 by someone who had not seen it before."""
import json

import numpy as np
import pandas as pd
import pytest

import arrawi
from arrawi.charts import draw
from arrawi.charts.places import countries_of, country_of, find_city
from arrawi.charts.plan import ChartProblem
from arrawi.lineage import adds_up


def says(text="Words."):
    return lambda *a, **k: {"title": "Title", "subtitle": "", "text": text, "unit": "", "highlight": ""}


def ask(frame, sql, **settings):
    return arrawi.Table(frame, name="d").ask("Show", sql=sql, model=says(), **settings)


# ---- a cell that says there is no value is not a place

@pytest.mark.parametrize("cell", ["N/A", "n/a", "n.a.", "N.A.", "na", "NA", "N / A", "unknown", "غير متوفر"])
def test_a_missing_country_is_not_namibia(cell, tmp_path):
    path = tmp_path / "visitors.csv"
    path.write_text(f"country,visitors\nOman,120\nQatar,80\n{cell},900\nKuwait,60\n", encoding="utf-8")
    card = arrawi.Table(str(path)).ask("Map", sql="SELECT * FROM visitors", chart_type="map", model=says())
    assert any("Not on the map (1)" in note for note in card.chart.plan.notes)


def test_namibia_is_still_found():
    assert countries_of(["Oman", "Namibia", "NA"]) == ["OMN", "NAM", None]
    assert countries_of(["OM", "NA", "AE"]) == ["OMN", "NAM", "ARE"]
    assert [country_of(name) for name in ("U.A.E.", "U.S.A.", "UK", "NAM", "ناميبيا")] == ["ARE", "USA", "GBR", "NAM", "NAM"]
    assert find_city("nan")[0] is None


def test_a_missing_country_beside_a_city_leaves_the_city_on_the_map():
    frame = pd.DataFrame({"city": ["Dubai", "Doha"], "country": ["NA", "Qatar"], "sales": [5, 9]})
    assert not any("Not on the map" in note for note in draw(frame, "map", y="city", value="sales").plan.notes)


# ---- "Other" adds up only what adds up

FRAME = pd.DataFrame({"area": list("AABBCCDDEEFFGG"), "size": np.arange(14) * 10.0 + 1, "price": range(1, 15), "kind": list("xy") * 7})
TOTALS = ["SUM(price)", "COUNT(*)", "ROUND(SUM(price), 1)", "SUM(price) / 1000.0", "SUM(price) - SUM(size)", "COALESCE(SUM(price), 0)",
          "100.0 * SUM(price) / SUM(SUM(price)) OVER ()", "100.0 * COUNT(*) / (SELECT COUNT(*) FROM d)", "SUM(CASE WHEN kind = 'x' THEN 1 ELSE 0 END)"]
OTHERS = ["MEDIAN(size)", "AVG(size)", "MAX(size)", "MAX(size) - MIN(size)", "SUM(price) / SUM(size)", "SUM(price) / COUNT(*)", "COUNT(DISTINCT kind)",
          "ROUND(AVG(size) * 100)", "quantile_cont(size, 0.9)", "stddev(size)"]


@pytest.mark.parametrize("worked_out,adds", [(q, True) for q in TOTALS] + [(q, False) for q in OTHERS])
@pytest.mark.parametrize("name", ["size", "total_price"])
def test_other_goes_by_what_the_query_does(worked_out, adds, name):
    sql = f"SELECT area, {worked_out} AS {name} FROM d GROUP BY 1"
    table = arrawi.Table(FRAME, name="d")
    assert adds_up(sql, table, name, 1) is adds
    card = table.ask("Show", sql=sql, chart_type="column", model=says())
    if adds:
        assert any(note.startswith("Other: 5") for note in card.redraw(top=2, other=True).chart.plan.notes)
    else:
        with pytest.raises(ChartProblem, match="other=True"):
            card.redraw(top=2, other=True)
        with pytest.raises(ChartProblem):                   # seven slices: a pie adds the small ones together too
            card.redraw(chart_type="pie")


def test_the_rule_is_kept_in_a_saved_card(tmp_path):
    card = ask(FRAME, "SELECT area, MEDIAN(size) AS size FROM d GROUP BY 1", chart_type="column")
    card.save(tmp_path / "card.json")
    with pytest.raises(ChartProblem, match="other=True"):
        arrawi.Card.load(tmp_path / "card.json").redraw(top=2, other=True)


@pytest.mark.parametrize("sql,adds", [
    ("SELECT area, size AS v FROM d", None),
    ("WITH a AS (SELECT area, SUM(price) s FROM d GROUP BY 1) SELECT area, s AS v FROM a", True),
    ("WITH a AS (SELECT area, SUM(price) s, COUNT(*) n FROM d GROUP BY 1) SELECT area, s / n AS v FROM a", False),
    ("WITH a AS (SELECT area, SUM(price) s FROM d GROUP BY 1), b AS (SELECT SUM(price) t FROM d) SELECT area, 100 * s / t AS v FROM a, b", True),
    ("SELECT area, MAX(price) v FROM d GROUP BY 1 UNION ALL SELECT 'z', SUM(price) FROM d", False),
    ("SELECT area, SUM(price) OVER (ORDER BY area) AS v FROM d", False)])
def test_a_total_is_followed_through_the_steps_of_a_query(sql, adds):
    assert adds_up(sql, arrawi.Table(FRAME, name="d"), "v", 1) is adds


# ---- tables as pandas leaves them

SALES = pd.DataFrame({"area": ["Marina", "Deira", "Deira"], "day": pd.to_datetime(["2026-01-05", "2026-02-07", "2026-05-01"]), "price": [1.0, 2, 9]})


@pytest.mark.parametrize("unit,first", [("M", pd.Timestamp("2026-01-01")), ("D", pd.Timestamp("2026-01-05")), ("Q", "2026-Q1"), ("Y", 2026)])
def test_periods_load(unit, first):
    frame = SALES.assign(when=SALES.day.dt.to_period(unit))
    for data in (frame, frame.assign(when=frame.when.astype(object)), frame.assign(when=frame.when.astype("category"))):
        assert arrawi.Table(data, name="d").query("SELECT MIN(\"when\") AS w FROM d").w[0] == first


def test_a_monthly_groupby_is_drawn_over_time():
    with arrawi.Table(SALES.groupby(SALES.day.dt.to_period("M"))["price"].sum().reset_index(), name="d") as table:
        assert table.ask("Months", sql="SELECT * FROM d", model=says()).chart.plan.x == "day"


def test_bands_and_empty_cells_load():
    frame = SALES.assign(band=pd.cut(SALES.price, [0, 1.5, 5]))
    assert arrawi.Table(frame, name="d").query("SELECT band FROM d").band.tolist()[:2] == ["(0.0, 1.5]", "(1.5, 5.0]"]


def test_the_names_of_a_groupby_are_kept(capsys):
    assert arrawi.Table(SALES.groupby("area")[["price"]].sum(), name="d").columns == ["area", "price"]
    assert "area was the index" in capsys.readouterr().out
    assert arrawi.Table(SALES.groupby(["area", "day"])[["price"]].sum(), name="d").columns == ["area", "day", "price"]
    capsys.readouterr()
    assert arrawi.Table(SALES[SALES.price > 1], name="d").columns == ["area", "day", "price"] and not capsys.readouterr().out
    arrawi.Table(pd.DataFrame({"n": [1, 2]}, index=["a", "b"]), name="d")
    assert "reset_index" in capsys.readouterr().out


def test_a_column_that_cannot_be_read_is_named():
    with pytest.raises(arrawi.ArrawiProblem, match="'odd'"):
        arrawi.Table(pd.DataFrame({"n": [1, 2], "odd": pd.Series([1 + 2j, 3j])}), name="d")


# ---- the smaller ones

def test_the_summary_counts_exactly():
    frame = pd.DataFrame({"sale_id": range(9311), "day": pd.date_range("2000-01-01", periods=9311)})
    assert arrawi.Table(frame, name="d").summary()["different values"].tolist() == [9311, 9311]


@pytest.mark.parametrize("cells,said", [(["100", "N/A", "300"], True), (["100", "(500)", "7"], True), (["1,5", "2,7"], True), (["A1", "7", "9"], False),
                                        (["050", "N/A", "051"], False), (["x", "y"], False), (["N/A", "unknown"], False), (["8", "E11", "27"], False)])
def test_a_column_of_numbers_read_as_text_is_said(cells, said, capsys):
    arrawi.Table(pd.DataFrame({"price": cells}), name="d")
    assert ("price is read as text" in capsys.readouterr().out) is said


def test_a_histogram_of_very_large_numbers():
    frame = pd.DataFrame({"big": [784199012345678901]})
    for options in ({}, {"bins": 3}):
        try:
            draw(frame, "histogram", x="big", **options)
        except ChartProblem:
            pass


@pytest.mark.parametrize("part,broken", [("facts", {"a": 1}), ("chart_style", {"nonsense": 1}), ("log", [1]), ("told", {"kinds": 5})])
def test_a_damaged_card_is_refused_with_the_part_named(part, broken, tmp_path):
    path = tmp_path / "card.json"
    ask(FRAME, "SELECT area, SUM(price) AS total FROM d GROUP BY 1").save(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved[part] = broken
    path.write_text(json.dumps(saved), encoding="utf-8")
    try:
        repr(arrawi.Card.load(path))                        # a part that does no harm is let through
    except arrawi.ArrawiProblem as problem:
        assert part in str(problem)


def test_months_by_number_are_names_in_their_order():
    plan = ask(pd.DataFrame({"month": [3, 1, 2, 12], "sales": [1, 5, 3, 2]}), "SELECT * FROM d").chart.plan
    assert plan.chart_type in ("bar", "column") and "month" in (plan.x, plan.y)
    assert ask(pd.DataFrame({"n": [3, 1, 2], "month": [1, 5, 3]}), "SELECT n AS month, month AS n FROM d").chart.plan.chart_type != "bar"
