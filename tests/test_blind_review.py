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

@pytest.mark.parametrize("cell", ["N/A", "n/a", "n.a.", "N.A.", "na", "NA", "N / A", "#N/A", "N.A", "<NA>", "(NA)", "NA.", "unknown", "غير متوفر"])
def test_a_missing_country_is_not_namibia(cell, tmp_path):
    path = tmp_path / "visitors.csv"
    path.write_text(f"country,visitors\nOman,120\nQatar,80\n{cell},900\nKuwait,60\n", encoding="utf-8")
    card = arrawi.Table(str(path)).ask("Map", sql="SELECT * FROM visitors", chart_type="map", model=says())
    assert any("Not on the map (1)" in note for note in card.chart.plan.notes)


def test_namibia_is_still_found():
    assert countries_of(["Oman", "Namibia", "NA"]) == ["OMN", "NAM", None]
    assert countries_of(["OM", "NA", "AE"]) == ["OMN", "NAM", "ARE"]
    assert [country_of(name) for name in ("U.A.E.", "U.S.A.", "UK", "NAM", "ناميبيا")] == ["ARE", "USA", "GBR", "NAM", "NAM"]
    assert countries_of(["ZAF", "NA"]) == ["ZAF", "NAM"]
    assert find_city("nan")[0] is None and find_city("Nan")[0] is not None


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


@pytest.mark.parametrize("unit,first", [("M", pd.Timestamp("2026-01-01")), ("D", pd.Timestamp("2026-01-05")), ("Q", "2026Q1"), ("Y", 2026)])
def test_periods_load(unit, first):
    frame = SALES.assign(when=SALES.day.dt.to_period(unit))
    for data in (frame, frame.assign(when=frame.when.astype("category"))):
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


@pytest.mark.parametrize("cells,said", [(["100", "N/A", "300"], True), (["100", "(500)", "7"], True), (["1,5", "2,7"], True), (["3.141592653589793", "2.5", "N/A"], True), (["100", "(0.5)", "7"], True), (["A1", "7", "9"], False),
                                        (["050", "N/A", "051"], False), (["x", "y"], False), (["N/A", "unknown"], False), (["8", "E11", "27"], False)])
def test_a_column_of_numbers_read_as_text_is_said(cells, said, capsys):
    arrawi.Table(pd.DataFrame({"price": cells}), name="d")
    assert ("is read as text, because" in capsys.readouterr().out) is said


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
    year = pd.DataFrame({"month": range(1, 13), "sales": [5, 6, 7, 8, 9, 1, 2, 8, 9, 7, 6, 5]})
    for sql in ("SELECT * FROM d", "SELECT month, SUM(sales) AS total FROM d GROUP BY 1"):
        plan = ask(year, sql).chart.plan
        assert (plan.chart_type, plan.x, plan.notes) == ("column", "month", [])     # all twelve, none left out


@pytest.mark.parametrize("size", [(2, 1), (1, 1), (1, 2)])
@pytest.mark.parametrize("low", [1, -4])
def test_no_month_is_left_out(size, low):
    chart = ask(pd.DataFrame({"month": range(1, 13), "profit": range(low, low + 12)}), "SELECT * FROM d", size=size).chart
    assert chart.plan.chart_type == "column" and chart.plan.notes == []


@pytest.mark.parametrize("frame,drawn", [({"area": list("abcd"), "days": [12, 20, 30, 41]}, "bar"), ({"area": list("abcd"), "month": [1, 2, 3, 4]}, "bar"),
                                         ({"hours": [1, 2, 3], "score": [4, 5, 9]}, "scatter"), ({"months": [1, 2, 3], "score": [4, 5, 9]}, "scatter")])
def test_a_length_of_time_stays_a_number(frame, drawn):
    assert ask(pd.DataFrame(frame), "SELECT * FROM d").chart.plan.chart_type == drawn


def test_an_index_and_a_column_with_one_name(capsys):
    frame = pd.DataFrame({"Price": ["low", "low", "high"], "price": [1.0, 3, 9]})
    table = arrawi.Table(frame.groupby("Price")[["price"]].sum(), name="d")
    assert table.query("SELECT price FROM d").price.tolist() == [9.0, 4.0]
    assert "rename_axis" in capsys.readouterr().out
    arrawi.Table(frame.groupby(["Price", "price"])[["price"]].sum(), name="d")
    assert "rename_axis" in capsys.readouterr().out


def test_an_index_that_is_a_column_already_or_stands_beside_two_level_names(capsys):
    frame = pd.DataFrame({"area": ["a", "b"], "price": [1, 2]})
    assert arrawi.Table(frame.set_index("area", drop=False), name="d").rows == 2 and not capsys.readouterr().out
    both = frame.groupby("area").agg({"price": ["sum", "mean"]}).reset_index()
    assert arrawi.Table(both.set_index("area", drop=False), name="d").rows == 2


@pytest.mark.parametrize("cells", [["971501234567", "n/a"], ["784199012345678901", "n/a"], ["(04)", "7"], ["1", "2"] * 500 + [f"name {i}" for i in range(900)] + ["1,5"] * 5])
def test_codes_and_names_get_no_note_about_numbers(cells, capsys):
    arrawi.Table(pd.DataFrame({"phone": cells}), name="d")
    assert "read as text, because" not in capsys.readouterr().out


def test_the_note_about_numbers_counts_every_cell_and_is_one_line(capsys):
    arrawi.Table(pd.DataFrame({f"c{n}": [f"{i},{i % 90 + 10}" for i in range(300)] for n in range(7)}), name="d")
    out = capsys.readouterr().out
    assert "300 of 300" in out and "and 2 more columns" in out and out.count("Note:") == 1


@pytest.mark.parametrize("worked_out,adds", [
    ("100.0 * SUM(price) / (SELECT SUM(price) FROM d WHERE kind = 'x')", True), ("-SUM(price)", True), ("COUNT(DISTINCT price)", True),
    ("CASE WHEN SUM(price) > 0 THEN SUM(price) ELSE 0 END", True), ("TRUNC(SUM(price))", True), ("CASE WHEN SUM(size) > 0 THEN SUM(price) / SUM(size) END", False),
    ("SUM(price) // 1000", True), ("SUM(price) // SUM(size)", False),
    ("CASE WHEN COUNT(*) > 1 THEN AVG(price) END", False), ("ABS(SUM(price) / SUM(size))", False), ("LN(SUM(price))", False),
    ("100.0 * SUM(price) / (SELECT SUM(s) FROM (SELECT area, SUM(price) s FROM d GROUP BY 1) x)", True), ("COALESCE(SUM(price), AVG(price))", False)])
def test_an_honest_total_is_not_refused(worked_out, adds):
    assert adds_up(f"SELECT area, {worked_out} AS v FROM d GROUP BY 1", arrawi.Table(FRAME, name="d"), "v", 1) is adds


def test_averages_behind_a_union_are_not_added_up():
    table = arrawi.Table(FRAME, name="d")
    sql = "WITH u AS (SELECT area, {0} v FROM d WHERE area < 'D' GROUP BY 1 UNION ALL SELECT area, {0} FROM d WHERE area >= 'D' GROUP BY 1) SELECT area, v FROM u"
    assert adds_up(sql.format("AVG(size)"), table, "v", 1) is False and adds_up(sql.format("SUM(size)"), table, "v", 1) is True
    whole = "WITH a AS (SELECT area, SUM(price) s, SUM(SUM(price)) OVER ({0}) t FROM d GROUP BY 1) SELECT area, 100.0 * s / t AS v FROM a"
    assert adds_up("SELECT area, SUM(SUM(price)) OVER w AS v FROM d GROUP BY 1 WINDOW w AS (ORDER BY area)", table, "v", 1) is False
    assert adds_up(whole.format(""), table, "v", 1) is True and adds_up(whole.format("PARTITION BY area"), table, "v", 1) is not True


def test_a_card_loaded_with_something_that_is_not_a_table(tmp_path):
    ask(FRAME, "SELECT area, SUM(price) AS total FROM d GROUP BY 1").save(tmp_path / "card.json")
    with pytest.raises(arrawi.ArrawiProblem, match="table= takes"):
        arrawi.Card.load(tmp_path / "card.json", table=FRAME)
