"""Tests that what goes in comes out the same: numbers, identifiers, saved cards, the data a card names,
and the figures a chart writes. Each test is a mistake that was found and fixed.

They use small made-up tables and a stand-in function instead of a model, so they need no key and no network.
"""
import json
import os
import re
import sys
import time

import numpy as np
import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import arrawi  # noqa: E402
from arrawi import guard, picture  # noqa: E402
from arrawi.charts import Chart, ChartProblem, draw  # noqa: E402
from arrawi.charts import prompt as chart_prompt  # noqa: E402
from arrawi.checks import numbers_in, unsourced_numbers  # noqa: E402

AB = pd.DataFrame({"area": ["A", "B"], "sales": [120, 40]})


class StandIn:
    """A stand-in for the model: it gives the query and the words it was made with, and keeps what it was sent."""
    name = "stand-in replies"

    def __init__(self, sql, text="Words.", title="Title"):
        self.sql, self.text, self.title, self.sent = sql, text, title, []

    def __call__(self, system, message, schema, step=None):
        self.sent.append((step, message))
        if step == "analyst":
            sql = self.sql(len([s for s, _ in self.sent if s == "analyst"])) if callable(self.sql) else self.sql
            return {"possible": True, "outline": ["plan"], "sql": sql, "task": None}
        return {"title": self.title, "subtitle": "", "text": self.text, "highlight": None, "unit": None}

    def writer_message(self):
        return [m for s, m in self.sent if s == "writer"][0]


@pytest.fixture(autouse=True)
def default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def ask(frame, sql, question="A question?", text="Words.", **table_settings):
    model = StandIn(sql, text)
    arrawi.use(model=model)
    table = arrawi.Table(frame, **table_settings)
    return table, table.ask(question), model


def spec_titles(spec):
    """(panel name, the line under it) for every small chart in a specification."""
    found = []

    def walk(part):
        if isinstance(part, dict):
            title = part.get("title")
            if isinstance(title, dict) and "subtitle" in title:
                found.append((title["text"], title["subtitle"]))
            for value in part.values():
                walk(value)
        elif isinstance(part, list):
            for value in part:
                walk(value)
    walk(spec)
    return found


def bar_order(chart):
    """The order of the bars, as the picture is told to draw them."""
    return chart.specification["layer"][0]["encoding"]["y"]["sort"]


# ----------------------------------------------------------------------------------------------------------------------
# The number check
# ----------------------------------------------------------------------------------------------------------------------
def test_a_number_guessed_in_the_question_is_not_a_fact():
    _, card, _ = ask(pd.DataFrame({"revenue": [100, 20]}), "SELECT SUM(revenue) AS revenue FROM data",
                     question="Is total revenue 999?", text="Yes, revenue is 999.")
    assert card.checks == ["Review 999: this value could not be matched to the result."]


def test_a_number_the_question_and_the_query_both_use_may_be_repeated():
    frame = pd.DataFrame({"area": list("ABCDEFGHIJKL"), "price": [3_000_000 + n for n in range(12)]})
    _, card, _ = ask(frame, "SELECT COUNT(*) AS flats FROM data WHERE price > 2500000",
                     question="How many flats cost more than 2,500,000?", text="12 flats cost more than 2,500,000.")
    assert card.checks == []


def test_the_sign_of_a_number_is_checked():
    assert unsourced_numbers("A sold -120 units.", AB) == ["-120"]
    change = pd.DataFrame({"area": ["A"], "change": [-120]})
    assert unsourced_numbers("A changed by -120.", change) == []
    assert unsourced_numbers("A fell by 120.", change) == []                       # the size of a fall is written without the sign


def test_a_count_is_not_a_percentage():
    assert unsourced_numbers("A has a 120% share.", AB) == ["120%"]
    assert unsourced_numbers("A has 75% of sales.", AB) == []                       # 120 of 160: a share that follows from the result
    shares = pd.DataFrame({"area": ["A", "B"], "share_of_sales": [75, 25]})
    assert unsourced_numbers("A has 75%.", shares) == []                            # a column that says it is a share
    rates = pd.DataFrame({"area": ["A", "B"], "x": [41.5, 12.25]})
    assert unsourced_numbers("A is at 41.5%.", rates) == ["41.5%"]                  # small numbers alone do not make a percentage
    assert unsourced_numbers("A is at 41.5%.", rates, percent_columns={1}) == []    # the card says the query worked this column out as one


def test_small_numbers_must_come_from_somewhere():
    assert unsourced_numbers("A sold 7 units.", AB) == ["7"]
    assert unsourced_numbers("The 2 areas differ.", AB) == []                       # a count of the result's rows
    assert unsourced_numbers("The top 5 are shown.", AB, counts=[5.0]) == []         # asked for in the question and the query
    assert unsourced_numbers("Sales were 0.", AB) == ["0"]


def test_numbers_written_with_an_exponent_are_read():
    assert [value for _, value, _, _ in numbers_in("about 1e9 units and 2.5E3 more")] == [1e9, 2500.0]
    assert unsourced_numbers("A sold 1e9 units.", AB) == ["1e9"]
    assert unsourced_numbers("A sold 1.2e2 units.", AB) == []


def test_zero_does_not_stand_for_a_small_number():
    _, card, model = ask(pd.DataFrame({"rate": [0.00042, 0.00084]}), "SELECT MIN(rate) AS rate FROM data", text="The rate is 0.")
    assert "rate\n0.00042\n" in model.writer_message()                              # the writer is sent the number in full
    assert card.checks == ["Review 0: this value could not be matched to the result."]
    assert unsourced_numbers("The rate is 0.0004.", card.result) == []


def test_the_summary_keeps_small_numbers():
    table = arrawi.Table(pd.DataFrame({"rate": [0.00042, 0.00063, 0.00084]}))
    assert "min 0.00042, median 0.00063, max 0.00084" in table.describe()


def test_long_descriptions_reach_the_writer_in_full():
    frame = pd.DataFrame({"area": ["A", "B"], "sales": [1, 2]})
    _, _, model = ask(frame, "SELECT area, sales FROM data", documentation={"area": "x" * 5000})
    assert "x" * 5000 in model.writer_message()


# ----------------------------------------------------------------------------------------------------------------------
# Reading the data
# ----------------------------------------------------------------------------------------------------------------------
def test_long_identifiers_stay_exact(capsys):
    frame = pd.DataFrame({"customer_id": ["٩٠٠٧١٩٩٢٥٤٧٤٠٩٩٢", "٩٠٠٧١٩٩٢٥٤٧٤٠٩٩٣"], "with_commas": ["9,007,199,254,740,992", "9,007,199,254,740,993"],
                          "amount": ["1,200", "3,400"]})
    table = arrawi.Table(frame)
    assert table.kind("customer_id") == "text" and table.kind("with_commas") == "text" and table.kind("amount") == "number"
    assert "kept as text" in capsys.readouterr().out
    counts = table.query("SELECT COUNT(DISTINCT customer_id) AS a, COUNT(DISTINCT with_commas) AS b FROM data")
    assert [int(counts["a"][0]), int(counts["b"][0])] == [2, 2]


def test_a_column_documented_as_an_identifier_is_not_read_as_a_number():
    frame = pd.DataFrame({"code": ["1,200", "3,400"], "amount": ["1,200", "3,400"], "share": ["45%", "55%"]})
    table = arrawi.Table(frame, documentation=pd.DataFrame({"column_name": ["code", "share"], "dataType": ["identifier", "text"]}))
    assert table.kind("code") == "text" and table.kind("share") == "text" and table.kind("amount") == "number"


def test_the_fingerprint_knows_names_and_order():
    marks = [arrawi.Table(pd.DataFrame(data)).fingerprint for data in
             ({"revenue": [10, 20]}, {"headcount": [10, 20]}, {"revenue": [20, 10]}, {"revenue": [10, 20]})]
    assert len(set(marks[:3])) == 3 and marks[0] == marks[3]


# ----------------------------------------------------------------------------------------------------------------------
# Saving and loading
# ----------------------------------------------------------------------------------------------------------------------
def test_a_saved_card_keeps_numbers_and_times_in_full(tmp_path):
    frame = pd.DataFrame({"name": ["a", "b"], "tiny": [1.234e-11, 5.678e-11], "whole": [9007199254740993, 5],
                          "at": pd.to_datetime(["2025-01-01 00:00:00.000001", "2025-01-01 00:00:00.000002"]), "yes": [True, False]})
    _, card, _ = ask(frame, "SELECT name, tiny, whole, \"at\", yes FROM data")
    loaded = arrawi.Card.load(card.save(str(tmp_path / "card.json")))
    assert loaded.result["tiny"].tolist() == [1.234e-11, 5.678e-11]
    assert loaded.result["whole"].tolist() == [9007199254740993, 5]
    assert loaded.result["at"].tolist() == card.result["at"].tolist() and loaded.result["at"].nunique() == 2
    assert loaded.result["yes"].tolist() == [True, False]
    assert [str(t) for t in loaded.result.dtypes] == [str(t) for t in card.result.dtypes]
    assert json.load(open(tmp_path / "card.json", encoding="utf-8"))["arrawi_card"] == arrawi.card.SAVED_FORM


def test_a_card_saved_the_old_way_still_loads(tmp_path):
    _, card, _ = ask(AB, "SELECT area, sales FROM data")
    saved = card.to_dict()
    saved["arrawi_card"] = 1
    saved["result"] = {"columns": ["area", "sales"], "data": [["A", 120], ["B", 40]]}
    path = tmp_path / "old.json"
    path.write_text(json.dumps(saved, default=str), encoding="utf-8")
    loaded = arrawi.Card.load(str(path))
    assert loaded.result["sales"].tolist() == [120, 40] and loaded.chart is not None


def test_a_card_from_a_newer_arrawi_is_refused_in_a_sentence(tmp_path):
    _, card, _ = ask(AB, "SELECT area, sales FROM data")
    saved = {**card.to_dict(), "arrawi_card": 99}
    path = tmp_path / "new.json"
    path.write_text(json.dumps(saved, default=str), encoding="utf-8")
    with pytest.raises(arrawi.ArrawiProblem, match="newer Arrawi"):
        arrawi.Card.load(str(path))


def test_a_saved_card_keeps_the_order_of_ordered_categories(tmp_path):
    frame = pd.DataFrame({"level": ["High", "Low", "Medium"], "n": [7, 5, 9]})
    documentation = {"level": {"description": "How much.", "order": ["Low", "Medium", "High"]}}
    _, card, _ = ask(frame, "SELECT level, n FROM data", documentation=documentation)
    assert bar_order(card.chart) == ["Low", "Medium", "High"]
    loaded = arrawi.Card.load(card.save(str(tmp_path / "card.json")))               # no table given: the order comes from the file
    assert bar_order(loaded.chart) == ["Low", "Medium", "High"]


def test_a_saved_chart_keeps_lengths_of_time_and_order(tmp_path):
    frame = pd.DataFrame({"level": ["High", "Low", "Medium"], "took": pd.to_timedelta([3, 1, 2], unit="D"), "n": [7.5, 5.25, 1e-12]})
    chart = draw(frame, "bar", x="n", y="level", documentation={"level": {"order": ["Low", "Medium", "High"]}})
    loaded = Chart.load(chart.save(str(tmp_path / "chart.json")))
    assert str(loaded.table["took"].dtype).startswith("timedelta") and loaded.table["took"].tolist() == frame["took"].tolist()
    assert loaded.table["n"].tolist() == [7.5, 5.25, 1e-12]
    assert bar_order(chart) == ["Low", "Medium", "High"] and bar_order(loaded) == ["Low", "Medium", "High"]


# ----------------------------------------------------------------------------------------------------------------------
# Requery
# ----------------------------------------------------------------------------------------------------------------------
def test_requery_names_the_data_it_read(tmp_path, capsys):
    first = arrawi.Table(pd.DataFrame({"amount": [1, 2]}), source="FIRST DATASET")
    arrawi.use(model=StandIn("SELECT SUM(amount) AS total FROM data"))
    card = first.ask("What is the total?")
    path = card.save(str(tmp_path / "card.json"))
    second = arrawi.Table(pd.DataFrame({"amount": [90, 10]}), source="SECOND DATASET")
    loaded = arrawi.Card.load(path, table=second)
    assert "other data" in capsys.readouterr().out
    assert loaded.data["named_source"] == "FIRST DATASET"                           # the loaded card still shows the first data
    again = loaded.requery(sql="SELECT SUM(amount) AS total FROM data")
    assert int(again.result["total"][0]) == 100
    assert again.data["named_source"] == "SECOND DATASET" and again.data["fingerprint"] == second.fingerprint
    assert any("not the data the earlier card was made from" in check for check in again.checks)
    assert again.changes[-1]["data_before"]["named_source"] == "FIRST DATASET"
    same = card.requery(sql="SELECT SUM(amount) AS total FROM data")                # the same table: nothing to say
    assert same.data["fingerprint"] == first.fingerprint and not any("not the data" in check for check in same.checks)


def test_your_own_query_does_not_keep_the_old_plan():
    table, card, model = ask(AB, "SELECT area, sales FROM data")
    assert card.outline == ["plan"]
    again = card.requery(sql="SELECT SUM(sales) AS total FROM data")
    assert again.outline == [] and again.task is None
    assert "- plan" not in [m for s, m in model.sent if s == "writer"][-1]


# ----------------------------------------------------------------------------------------------------------------------
# The guards
# ----------------------------------------------------------------------------------------------------------------------
def test_leaving_out_a_value_the_column_does_not_have_is_not_no_rows():
    table = arrawi.Table(pd.DataFrame({"kind": ["Flat", "Villa", "Flat"], "n": [1, 2, 3]}))
    for sql in ("SELECT * FROM data WHERE kind <> 'Boat'", "SELECT * FROM data WHERE kind NOT IN ('Boat')",
                "SELECT * FROM data WHERE NOT (kind = 'Boat')"):
        result, warnings, _ = guard.run(sql, table)
        assert len(result) == 3 and len(warnings) == 1
        assert "leaving it out changes nothing among the rows that have a" in warnings[0] and "matches no rows" not in warnings[0]
    for sql in ("SELECT * FROM data WHERE kind = 'Boat'", "SELECT * FROM data WHERE kind IN ('Boat')",
                "SELECT * FROM data WHERE NOT (kind <> 'Boat')"):
        assert "matches no rows" in guard.run(sql, table)[1][0]


def test_a_misspelt_value_in_a_not_filter_does_not_cost_a_second_query():
    frame = pd.DataFrame({"kind": ["Flat", "Villa", "Flat"], "n": [1, 2, 3]})
    _, card, model = ask(frame, "SELECT SUM(n) AS n FROM data WHERE kind <> 'Boat'")
    assert len([s for s, _ in model.sent if s == "analyst"]) == 1 and card.status == "answered"


def test_the_time_limit_covers_the_count_of_rows_used():
    table = arrawi.Table(pd.DataFrame({"n": range(1000)}))
    assert guard.rows_used("SELECT * FROM data WHERE n < 10", table) == 10
    assert guard.rows_used("SELECT * FROM data WHERE n < 10", table, seconds=0) is None       # no time left: the count is skipped
    slow = ("SELECT COUNT(*) AS n FROM data a CROSS JOIN data b CROSS JOIN data c CROSS JOIN data d "
            "WHERE hash(a.n + b.n * 3 + c.n * 5 + d.n * 7) % 1000003 = 11")
    started = time.monotonic()
    with pytest.raises(guard.QueryProblem, match="longer than"):
        guard.run(slow, table, seconds=0.2)
    assert time.monotonic() - started < 5


def test_long_names_are_cut_in_a_redraw_prompt():
    chart = draw(pd.DataFrame({"name": ["x" * 10000, "b"], "n": [1, 2]}), "bar")
    assert len(chart_prompt.describe(chart)) < 1500


# ----------------------------------------------------------------------------------------------------------------------
# Charts: what is drawn and what is said
# ----------------------------------------------------------------------------------------------------------------------
def big_panel():
    count = 3000
    frame = pd.DataFrame({"x": np.arange(count, dtype=float), "y": [0.0] * (count - 1) + [3_000_000.0], "p": ["A"] * count})
    return pd.concat([frame, pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0], "p": ["B"] * 3})], ignore_index=True)


def test_panel_averages_come_from_every_row_not_the_drawn_sample():
    chart = draw(big_panel(), "scatter", x="x", y="y", panels="p", panel_notes=True, size=(3, 2))
    assert any("A random" in note for note in chart.notes)                          # a sample is drawn
    assert dict(spec_titles(chart.specification)) == {"A": "Average 1,000", "B": "Average 2"}
    small = draw(big_panel(), "scatter", x="x", y="y", panels="p", panel_notes=True, size=(3, 2), style={"most_points": 200})
    assert dict(spec_titles(small.specification)) == {"A": "Average 1,000", "B": "Average 2"}


def test_highlighted_points_and_small_groups_survive_the_sample():
    count = 3000
    frame = pd.DataFrame({"x": np.arange(count, dtype=float), "y": np.arange(count, dtype=float) % 17, "g": ["Common"] * (count - 1) + ["Rare"]})
    chart = draw(frame, "scatter", x="x", y="y", breakdown="g", highlight="Rare")
    rows = chart.specification["data"]["values"]
    assert len(rows) <= 1001 and sum(row["group"] == "Rare" for row in rows) == 1
    plain = draw(frame, "scatter", x="x", y="y", breakdown="g")
    assert sum(row["group"] == "Rare" for row in plain.specification["data"]["values"]) == 1
    named = frame.assign(name=[f"p{n}" for n in range(count)])
    chart = draw(named, "scatter", x="x", y="y", point_labels="name", highlight="p1234")
    assert any(row["name"] == "p1234" and row["marked"] for row in chart.specification["data"]["values"])


def test_the_trend_line_is_fitted_on_every_row():
    count = 3000
    x = np.arange(1, count + 1, dtype=float)
    frame = pd.DataFrame({"x": x, "y": 2 * x + 5})
    frame.loc[count - 1, "y"] = 1_000_000.0                                         # one far point the sample may or may not draw
    slope, start = np.polyfit(frame["x"], frame["y"], 1)
    for most in (1000, 100):
        chart = draw(frame, "scatter", x="x", y="y", trend=True, style={"most_points": most})
        line = [layer for layer in chart.specification["layer"] if layer.get("mark", {}).get("type") == "line"][0]
        assert "transform" not in line
        ends = line["data"]["values"]
        assert ends[0]["y"] == pytest.approx(start + slope * 1) and ends[1]["y"] == pytest.approx(start + slope * count)


def test_a_log_trend_line_is_fitted_on_the_log_values_and_says_so():
    x = np.arange(1, 501, dtype=float)
    chart = draw(pd.DataFrame({"x": x, "y": x ** 2}), "scatter", x="x", y="y", log=True, trend=True)
    line = [layer for layer in chart.specification["layer"] if layer.get("mark", {}).get("type") == "line"][0]
    ends = line["data"]["values"]
    assert ends[0]["y"] == pytest.approx(1.0) and ends[1]["y"] == pytest.approx(250000.0)   # y = x squared, a straight line on log axes
    assert any("log values" in note for note in chart.notes)


def area_paths(svg):
    return re.findall(r'<path[^>]*aria-roledescription="area mark"[^>]*d="([^"]+)"', svg)


def test_an_area_chart_leaves_a_gap_for_a_missing_period():
    frame = pd.DataFrame({"month": pd.to_datetime(["2025-01-01", "2025-03-01", "2025-04-01", "2025-05-01"]), "n": [20.0, 40.0, 30.0, 35.0]})
    chart = draw(frame, "area", x="month", y="n")
    assert "Gaps in the line are periods with no value." in chart.notes
    paths = area_paths(chart.svg)
    assert len(paths) == 2                                                          # January alone, then March to May: no bridge over February
    assert len([l for l in chart.specification["layer"] if l.get("mark", {}).get("type") == "point"]) == 1    # January gets a dot
    whole = draw(frame.assign(month=pd.to_datetime(["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01"])), "area", x="month", y="n")
    assert len(area_paths(whole.svg)) == 1


def test_a_stacked_area_says_how_it_draws_missing_periods():
    frame = pd.DataFrame({"month": pd.to_datetime(["2025-01-01", "2025-03-01", "2025-01-01", "2025-02-01", "2025-03-01"]),
                          "kind": ["a", "a", "b", "b", "b"], "n": [20.0, 40.0, 5.0, 6.0, 7.0]})
    chart = draw(frame, "area", x="month", y="n", breakdown="kind")
    assert chart.notes == ["Periods with no value are drawn as zero, because the areas are stacked."]
    rows = chart.specification["data"]["values"]
    assert [row["value"] for row in rows if row["group"] == "a"] == [20.0, 0.0, 40.0]
    arabic = draw(frame, "area", x="month", y="n", breakdown="kind", lang="ar")
    assert any("صفرًا" in note for note in arabic.notes)


def test_a_percent_area_needs_groups():
    frame = pd.DataFrame({"year": pd.to_datetime(["2023-01-01", "2024-01-01"]), "n": [20.0, 40.0]})
    with pytest.raises(ChartProblem, match="needs groups"):
        draw(frame, "area", x="year", y="n", percent=True)
    both = pd.DataFrame({"year": pd.to_datetime(["2023-01-01", "2024-01-01"] * 2), "kind": ["a", "a", "b", "b"], "n": [20.0, 40.0, 60.0, 10.0]})
    chart = draw(both, "area", x="year", y="n", breakdown="kind", percent=True)
    assert re.findall(r">([^<>]*%)<", chart.svg) == ["100%"]


def table_cells(chart):
    return [cells[0] for cells in chart.content["rows"]]


def test_a_table_is_sorted_before_it_is_cut():
    frame = pd.DataFrame({"name": ["A", "B", "C", "D"], "score": [1, 50, 20, None], "day": pd.to_datetime(["2025-03-01", "2025-01-01", "2025-02-01", "2025-04-01"])})
    assert table_cells(draw(frame, "table")) == ["A", "B", "C", "D"]
    assert table_cells(draw(frame, "table", sort="score")) == ["B", "C", "A", "D"]             # numbers: largest first, empty last
    assert table_cells(draw(frame, "table", sort="score", ascending=True)) == ["A", "C", "B", "D"]
    assert table_cells(draw(frame, "table", sort="score", top=2)) == ["B", "C"]
    assert table_cells(draw(frame, "table", sort="name", ascending=False)) == ["D", "C", "B", "A"]
    assert table_cells(draw(frame, "table", sort="day")) == ["B", "C", "A", "D"]
    assert table_cells(draw(frame, "table", sort=["C", "A"])) == ["C", "A", "B", "D"]
    assert "<bdi>B</bdi>" in draw(frame, "table", sort="score", top=1).body and "<bdi>A</bdi>" not in draw(frame, "table", sort="score", top=1).body
    with pytest.raises(ChartProblem, match="not a column of this table"):
        draw(frame, "table", sort="points")
    with pytest.raises(ChartProblem, match="needs sort="):
        draw(frame, "table", ascending=True)


def test_pictures_of_number_table_and_date_range_cards_show_their_content(tmp_path):
    frame = pd.DataFrame({"area": ["Marina", "Downtown"], "sales": [12000, 345], "day": pd.to_datetime(["2025-01-05", "2025-02-07"])})
    _, number, _ = ask(frame, "SELECT SUM(sales) AS total_sales FROM data")
    assert number.chart.plan.chart_type == "number" and ">12,345<" in picture.card_svg(number)
    _, rows, _ = ask(frame, "SELECT area, sales, day FROM data")
    table = picture.card_svg(rows.redraw(chart_type="table", sort="sales"))
    assert all(f">{text}<" in table for text in ("Marina", "Downtown", "12,000", "345", "area", "sales"))
    assert table.index(">Marina<") < table.index(">Downtown<")
    dates = picture.card_svg(rows.redraw(chart_type="date_range"))
    assert "5 Jan 2025 to 7 Feb 2025" in dates and "34 days" in dates
    saved = rows.redraw(chart_type="table").save(str(tmp_path / "table.png"))
    assert open(saved, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
    arabic = picture.card_svg(rows.redraw(chart_type="table").reword(text="جدول المبيعات."))
    assert "Marina" in arabic


# ----------------------------------------------------------------------------------------------------------------------
# The documentation= and stats= switches: what each step is sent
# ----------------------------------------------------------------------------------------------------------------------
def switch_ask(**settings):
    frame = pd.DataFrame({"kind": ["Flat", "Villa", "Flat"], "day": pd.to_datetime(["2020-01-01", "2022-06-01", "2024-01-01"]), "n": [1, 2, 3]})
    model = StandIn(lambda attempt: "SELECT SUM(n) AS n FROM data WHERE kind = 'flat' AND day IS NOT NULL" if attempt == 1
                    else "SELECT SUM(n) AS n FROM data WHERE kind = 'Flat' AND day IS NOT NULL")
    arrawi.use(model=model)
    table = arrawi.Table(frame, documentation={"kind": "KIND-DOCUMENTED", "n": "N-DOCUMENTED"})
    card = table.ask("How many flats?", **settings)
    return card, "\n".join(m for s, m in model.sent if s == "analyst"), "\n".join(m for s, m in model.sent if s == "writer")


def test_with_both_switches_on_every_step_gets_documentation_and_summary():
    card, analyst, writer = switch_ask()
    assert "KIND-DOCUMENTED" in analyst and "'Flat'" in analyst and "Did you mean 'Flat'" in analyst
    assert "N-DOCUMENTED" in writer and "2020-01-01" in writer
    assert card.context["sent"]["analyst"] == ["column names and kinds", "number of rows", "documentation", "summary of each column",
                                               "facts about the rows (empty rows, exact copies, different values in a column, names written more than one way)",
                                               "spelling hints if a text value matches nothing"]
    assert "documentation of the result's columns" in card.context["sent"]["writer"] and "date range of the dates the query used" in card.context["sent"]["writer"]
    assert "Sent to the model" in card.workings_html()


def test_stats_off_sends_no_fact_about_the_tables_values_to_any_step_or_retry():
    card, analyst, writer = switch_ask(stats=False)
    assert "matches no rows" in analyst                                             # the retry still says the value matched nothing
    assert "Flat'" not in analyst.replace("kind = 'Flat'", "") and "Villa" not in analyst and "Did you mean" not in analyst
    assert "2020" not in analyst + writer and "2024" not in analyst + writer         # no date range, to either step
    assert "KIND-DOCUMENTED" in analyst and "N-DOCUMENTED" in writer                  # documentation is its own switch
    assert card.context["sent"]["analyst"] == ["column names and kinds", "number of rows", "documentation"]
    assert "date range of the dates the query used" not in card.context["sent"]["writer"]
    again = card.reword(max_words=30)                                               # a later step keeps to the same switches
    assert again.context["stats"] is False and "date range of the dates the query used" not in again.context["sent"]["writer"]


def test_documentation_off_sends_no_documentation_to_any_step():
    card, analyst, writer = switch_ask(documentation=False)
    assert "DOCUMENTED" not in analyst + writer and "'Flat'" in analyst
    assert "documentation" not in " ".join(card.context["sent"]["analyst"] + card.context["sent"]["writer"])
    card, analyst, writer = switch_ask(documentation=False, stats=False)
    assert "DOCUMENTED" not in analyst + writer and "Villa" not in analyst + writer and "2020" not in analyst + writer
    assert card.context["sent"]["analyst"] == ["column names and kinds", "number of rows"]


def test_what_was_sent_is_saved_with_the_card_and_not_shared_between_cards(tmp_path):
    card, _, _ = switch_ask(stats=False)
    loaded = arrawi.Card.load(card.save(str(tmp_path / "card.json")))
    assert loaded.context == card.context
    own = card.requery(sql="SELECT COUNT(*) AS n FROM data")
    assert "analyst" not in own.context["sent"] and "analyst" in card.context["sent"]


# ----------------------------------------------------------------------------------------------------------------------
# Compact numbers
# ----------------------------------------------------------------------------------------------------------------------
def labels_of(chart):
    return [row["label"].replace("\u200f", "") for row in chart.specification["data"]["values"]]


def test_compact_writes_data_labels_short_or_in_full():
    frame = pd.DataFrame({"area": ["A", "B"], "n": [19551, 8200]})
    assert labels_of(draw(frame, "bar")) == ["19,551", "8,200"]
    assert labels_of(draw(frame, "bar", compact=True)) == ["19.6K", "8.2K"]
    assert labels_of(draw(frame, "bar", compact=True, decimals=2)) == ["19.55K", "8.20K"]
    assert labels_of(draw(frame, "bar", compact=True, lang="ar")) == ["19.6 ألف", "8.2 ألف"]
    millions = pd.DataFrame({"area": ["A", "B"], "n": [1234567, 2500000]})
    assert labels_of(draw(millions, "bar")) == ["1.2M", "2.5M"]
    assert labels_of(draw(millions, "bar", compact=False)) == ["1,234,567", "2,500,000"]
    assert labels_of(draw(millions, "bar", compact=True, lang="ar")) == ["1.2 مليون", "2.5 مليون"]
    assert labels_of(draw(frame, "bar", compact=True, style={"thousands_letter": "k"})) == ["19.6k", "8.2k"]      # one line in the style file
    chart = draw(frame, "bar").redraw(compact=True)
    assert "compact=True" in chart.code and "compact: on" in str(chart.plan)
    with pytest.raises(ChartProblem, match="compact= does not work on a date range"):
        draw(pd.DataFrame({"a": pd.to_datetime(["2025-01-01", "2025-02-01"])}), "date_range", compact=True)


def test_every_number_of_a_chart_has_the_same_decimal_places():
    def labels(values, **options):
        return labels_of(draw(pd.DataFrame({"area": [f"area {n}" for n in range(len(values))], "n": values}), "bar", **options))
    assert labels([1532400, 1451800]) == ["1.53M", "1.45M"]                         # 1.5M twice would hide the difference
    assert labels([1532400, 1500000]) == ["1.53M", "1.50M"]                         # .53 beside .50, never .5
    assert labels([1600000, 1360000]) == ["1.6M", "1.4M"] and labels([1600000, 1360000], decimals=2) == ["1.60M", "1.36M"]
    assert labels([2000000, 1500000]) == ["2.0M", "1.5M"]
    assert labels([2000000, 1000000]) == ["2M", "1M"] and labels([420, 330]) == ["420", "330"]       # whole numbers stay whole
    assert labels([1532400, 1451800], decimals=1) == ["1.5M", "1.5M"]               # decimals= is your own choice and wins
    assert labels([1532400, 1500000], lang="ar") == ["1.53 مليون", "1.50 مليون"]
    assert labels([1500000, 1500001]) == ["1.5M", "1.5M"]                           # too close for 3 places: left as they were


def test_compact_works_on_number_cards_and_tables():
    one = pd.DataFrame({"total": [19551]})
    assert draw(one, "number").content["value"] == "19,551"
    assert draw(one, "number", compact=True).content["value"] == "19.6K"
    assert draw(one, "number", compact=True, decimals=0).content["value"] == "20K"
    assert draw(one, "number", compact=True, unit="AED {}").content["value"] == "AED 19.6K"
    assert draw(one, "number", compact=True, lang="ar").content["value"].replace("\u200f", "") == "19.6 ألف"
    assert draw(pd.DataFrame({"total": [1234567]}), "number", compact=False).content["value"] == "1,234,567"
    table = draw(pd.DataFrame({"area": ["A", "B"], "n": [19551, 8200]}), "table", compact=True)
    assert [cells[1] for cells in table.content["rows"]] == ["19.6K", "8.2K"]


def test_a_page_can_set_compact_for_every_chart_and_a_card_keeps_its_own(tmp_path):
    frame = pd.DataFrame({"area": ["A", "B"], "n": [19551, 8200]})
    _, card, _ = ask(frame, "SELECT area, n FROM data")
    full = card.redraw(compact=False)
    page = arrawi.Dashboard(title="Page", layout="A B", cards={"A": card, "B": full}, file=str(tmp_path / "page.html"), compact=True)
    assert labels_of(page.cards["A"].chart) == ["19.6K", "8.2K"] and labels_of(page.cards["B"].chart) == ["19,551", "8,200"]
    assert labels_of(card.chart) == ["19,551", "8,200"]                             # the card itself is not changed
    story = arrawi.Narrative(title="Story", cards=[card], file=str(tmp_path / "story.html"), compact=True)
    assert labels_of(story.cards[0].chart) == ["19.6K", "8.2K"]
    with pytest.raises(arrawi.ArrawiProblem, match="compact= takes True"):
        arrawi.Dashboard(title="Page", layout="A", cards={"A": card}, file=None, compact="yes")
    saved = arrawi.Card.load(card.redraw(compact=True).save(str(tmp_path / "card.json")))
    assert labels_of(saved.chart) == ["19.6K", "8.2K"]


# ----------------------------------------------------------------------------------------------------------------------
# The files a release is made of
# ----------------------------------------------------------------------------------------------------------------------
def test_the_source_release_lists_everything_its_tests_need():
    manifest = open(os.path.join(os.path.dirname(HERE), "MANIFEST.in"), encoding="utf-8").read()
    for needed in ("tests", "examples", "gallery"):
        assert needed in manifest
    for name in os.listdir(HERE):
        if name.endswith((".py", ".json")):
            assert any(re.fullmatch(pattern.replace(".", r"\.").replace("*", ".*"), name)
                       for pattern in re.findall(r"recursive-include tests (.+)", manifest)[0].split())


# ---------------------------------------------------------------------------------------------------------------------
# Whole numbers at the edges: very large, with gaps, and identifiers in a CSV

def test_whole_numbers_too_large_for_the_usual_column_are_saved_and_loaded_as_they_are(tmp_path):
    frame = pd.DataFrame({"id": np.array([0, 2 ** 63, 2 ** 64 - 1], dtype="uint64"), "low": [-2 ** 63, 0, 2 ** 63 - 1]})
    _, card, _ = ask(frame, "SELECT id, low FROM data")
    assert card.result["id"].tolist() == [0, 2 ** 63, 2 ** 64 - 1]
    loaded = arrawi.Card.load(card.save(str(tmp_path / "card.json")))
    assert loaded.result["id"].tolist() == [0, 2 ** 63, 2 ** 64 - 1]
    assert loaded.result["low"].tolist() == [-2 ** 63, 0, 2 ** 63 - 1]
    chart = draw(frame, "table")
    again = Chart.load(chart.save(str(tmp_path / "chart.json")))
    assert again.table["id"].tolist() == [0, 2 ** 63, 2 ** 64 - 1]


def test_long_whole_numbers_beside_an_empty_cell_stay_different(tmp_path):
    frame = pd.DataFrame({"id": pd.array([9007199254740992, 9007199254740993, None], dtype="Int64"), "n": [1, 2, 3]})
    _, card, model = ask(frame, "SELECT id, n FROM data")
    assert [int(v) for v in card.result["id"].dropna()] == [9007199254740992, 9007199254740993]
    assert "9007199254740993" in [m for s, m in model.sent if s == "writer"][-1]
    loaded = arrawi.Card.load(card.save(str(tmp_path / "card.json")))
    assert [int(v) for v in loaded.result["id"].dropna()] == [9007199254740992, 9007199254740993] and loaded.result["id"].isna().sum() == 1
    chart = Chart.load(draw(frame, "table").save(str(tmp_path / "chart.json")))
    assert [int(v) for v in chart.table["id"].dropna()] == [9007199254740992, 9007199254740993]
    small = pd.DataFrame({"n": pd.array([1, None, 3], dtype="Int64"), "k": [1, 2, 3]})
    _, card, _ = ask(small, "SELECT n, k FROM data")
    assert str(card.result["n"].dtype) == "float64"                 # ordinary numbers with a gap are read as they always were


def test_a_saved_length_of_time_keeps_its_nanoseconds(tmp_path):
    frame = pd.DataFrame({"name": ["a", "b"], "took": [pd.Timedelta(days=100, nanoseconds=1), pd.Timedelta(days=100, nanoseconds=2)]})
    frame["n"] = [1, 2]
    chart = Chart.load(draw(frame, "bar", x="n", y="name").save(str(tmp_path / "chart.json")))
    assert chart.table["took"].tolist() == frame["took"].tolist()


@pytest.mark.parametrize("values", [["1e001", "10"], ["1.50", "1.5"], ["0012", "0034"], ["12345678901234567890", "12345678901234567891"]])
def test_a_csv_column_documented_as_an_identifier_is_read_as_text(tmp_path, values):
    path = tmp_path / "codes.csv"
    path.write_text("code,n\n" + "".join(f"{v},{i}\n" for i, v in enumerate(values)), encoding="utf-8")
    table = arrawi.Table(str(path), documentation={"code": {"description": "The code", "dataType": "identifier"}})
    assert table.types["code"] == "VARCHAR"
    assert [r[0] for r in table.connection.execute(f'SELECT code FROM "{table.name}" ORDER BY n').fetchall()] == values


def test_long_amounts_with_a_unit_are_not_rounded_into_one():
    table = arrawi.Table(pd.DataFrame({"paid": ["AED 9007199254740992", "AED 9007199254740993"], "n": [1, 2]}))
    assert table.connection.execute("SELECT COUNT(DISTINCT paid) FROM data").fetchone()[0] == 2


# ---------------------------------------------------------------------------------------------------------------------
# The number check, through a whole card

def test_the_number_of_rows_is_not_a_percentage():
    frame = pd.DataFrame({"seller": ["A"] * 91 + ["B"] * 29, "n": 1})
    _, card, _ = ask(frame, "SELECT seller, COUNT(*) AS sales FROM data GROUP BY seller ORDER BY sales DESC", text="A has a 120% share.")
    assert any("120%" in c for c in card.checks)
    _, card, _ = ask(frame, "SELECT seller, COUNT(*) AS sales FROM data GROUP BY seller ORDER BY sales DESC", text="A made 91 of the 120 sales, 76%.")
    assert not [c for c in card.checks if getattr(c, "code", None) == "numbers"]


def test_a_tiny_number_is_not_zero_through_a_whole_card():
    _, card, _ = ask(pd.DataFrame({"name": ["a"], "rate": [1.234e-11]}), "SELECT name, rate FROM data", text="The rate is 0.")
    assert any(c.code == "numbers" for c in card.checks if hasattr(c, "code"))


def test_the_minus_sign_and_a_decimal_without_a_zero_are_read():
    assert unsourced_numbers("A sold −120 units.", AB) == ["-120"]
    assert unsourced_numbers("A fell to −40.", pd.DataFrame({"area": ["A"], "change": [-40]})) == []
    assert unsourced_numbers("The rate is .99.", pd.DataFrame({"rate": [0.2]})) == [".99"]
    assert unsourced_numbers("The rate is .2.", pd.DataFrame({"rate": [0.2]})) == []
    assert unsourced_numbers("The rate is 0.", pd.DataFrame({"rate": [0.0]})) == []


# ---------------------------------------------------------------------------------------------------------------------
# Charts

@pytest.mark.parametrize("highlighted", [999, 1000, 1001, 2500])
def test_a_large_highlighted_group_does_not_empty_the_others(highlighted):
    count = 3000
    frame = pd.DataFrame({"x": np.arange(count) % 97, "y": np.arange(count) % 89,
                          "group": ["Highlighted"] * highlighted + ["Other"] * (count - highlighted)})
    chart = draw(frame, "scatter", breakdown="group", highlight="Highlighted")
    shown = pd.Series([row["group"] for row in chart.specification["data"]["values"]]).value_counts()
    assert shown.get("Other", 0) >= 1 and shown["Highlighted"] == min(highlighted, 1000)
    assert shown.get("Other", 0) == round((count - highlighted) / 3)
    assert any(f"{int(shown.sum()):,} of 3,000" in note for note in chart.plan.notes)
    panels = draw(frame, "scatter", breakdown="group", panels="group", highlight="Highlighted", size=(3, 2))
    drawn = [part["data"]["values"] for part in panels.specification["vconcat"][0]["hconcat"]]
    assert {rows[0]["panel"] for rows in drawn} == {"Highlighted", "Other"} and all(len(rows) >= 1 for rows in drawn)


def test_two_points_are_too_few_for_a_correlation_and_large_x_values_fit():
    chart = draw(pd.DataFrame({"x": [1, 2], "y": [3, 4]}), "scatter")
    assert "too few" in chart.plan.notes[0] and "never changes" not in chart.plan.notes[0]
    from arrawi.charts.views.scatter import _fits
    ends = _fits(pd.DataFrame({"x": 1e15 + np.arange(4.0), "y": np.arange(4.0)}), False)[None]
    assert ends[0][1] == pytest.approx(0, abs=1e-6) and ends[1][1] == pytest.approx(3, abs=1e-6)


def test_a_small_number_beside_a_large_one_is_not_written_as_zero():
    frame = pd.DataFrame({"name": ["large", "small", "zero"], "value": [19551, 1, 0]})
    assert [cells[1] for cells in draw(frame, "table", compact=True).content["rows"]] == ["19.6K", "1", "0"]
    assert labels_of(draw(frame, "bar", compact=True)) == ["19.6K", "1", "0"]
    assert labels_of(draw(pd.DataFrame({"name": ["a", "b"], "value": [19551, 430]}), "bar", compact=True)) == ["19.6K", "0.4K"]


def test_histogram_counts_follow_compact():
    frame = pd.DataFrame({"v": [1] * 3000 + [9] * 3000})
    short, full = (json.dumps(draw(frame, "histogram", compact=c).specification) for c in (True, False))
    assert "/ 1000, " in short and "/ 1000, " not in full
    many = pd.DataFrame({"v": [1] * 100001 + [9] * 100001})
    assert "/ 1000, " not in json.dumps(draw(many, "histogram", compact=False).specification)


def test_a_table_sorts_long_whole_numbers_exactly():
    frame = pd.DataFrame({"name": ["low", "high"], "value": [9007199254740992, 9007199254740993]})
    assert [cells[0] for cells in draw(frame, "table", sort="value", top=1, compact=False).content["rows"]] == ["high"]


# ---------------------------------------------------------------------------------------------------------------------
# Saved files

def test_a_loaded_card_keeps_its_own_category_order_until_it_is_asked_again(tmp_path):
    frame = pd.DataFrame({"level": ["Low", "Medium", "High"], "n": [3, 2, 1]})
    table = arrawi.Table(frame, documentation={"level": {"description": "Level", "order": ["Low", "Medium", "High"]}})
    arrawi.use(model=StandIn("SELECT level, n FROM data"))
    card = table.ask("By level?").redraw(chart_type="column")
    path = card.save(str(tmp_path / "card.json"))
    other = arrawi.Table(frame.iloc[::-1].reset_index(drop=True), documentation={"level": {"description": "Level", "order": ["High", "Medium", "Low"]}})
    loaded = arrawi.Card.load(path, table=other)
    def order(chart):
        return re.search(r'"sort": (\[[^\]]*\])', json.dumps(chart.specification)).group(1)
    assert order(loaded.chart) == order(card.chart) and order(card.chart).index("Low") < order(card.chart).index("High")


@pytest.mark.parametrize("form", ["3", 2.5, None, True, 0])
def test_a_saved_file_with_a_broken_form_number_is_refused(tmp_path, form):
    _, card, _ = ask(AB, "SELECT area, sales FROM data")
    saved = json.load(open(card.save(str(tmp_path / "card.json")), encoding="utf-8"))
    saved["arrawi_card"] = form
    json.dump(saved, open(tmp_path / "bad.json", "w", encoding="utf-8"))
    with pytest.raises(arrawi.ArrawiProblem, match="not a saved card"):
        arrawi.Card.load(str(tmp_path / "bad.json"))
    saved["arrawi_card"] = 2
    saved["result"]["types"] = saved["result"]["types"][:1]
    json.dump(saved, open(tmp_path / "bad.json", "w", encoding="utf-8"))
    with pytest.raises(arrawi.ArrawiProblem, match="not a saved card"):
        arrawi.Card.load(str(tmp_path / "bad.json"))
