"""Things the live run of 0.1.2 showed: a highlight kept from the chart before, small tables cut, mixed row order,
and numbers in the model's words without separators."""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from arrawi.charts import draw  # noqa: E402
from arrawi.charts.plan import ChartProblem  # noqa: E402
from arrawi.steps import _with_separators  # noqa: E402

BANDS = ["Under 40", "40 to 60", "60 to 80", "80 to 120", "120 and over"]


def bands():
    counts = [(2673, 196), (341, 684), (1927, 593), (1102, 628), (614, 553)]
    rows = []
    for band, (a, b) in zip(BANDS, counts):
        pair = [("Off-plan", a), ("Ready", b)] if band != "40 to 60" else [("Ready", a), ("Off-plan", b)]
        rows += [(band, t, n) for t, n in pair]
    return pd.DataFrame(rows, columns=["size_band", "sale_type", "count"])


def test_a_highlight_kept_from_before_never_stops_a_redraw():
    chart = draw(bands(), chart_type="table", highlight="60 to 80", unit="{} flats")
    again = chart.redraw(chart_type="grouped_column", sort=BANDS, colours={"Ready": "teal"})
    assert again.plan.chart_type == "grouped_column" and again.plan.highlight is None and again.plan.unit == "{} flats"
    assert any("highlight='60 to 80'" in n for n in again.plan.notes)


def test_a_highlight_you_type_that_does_not_fit_is_still_refused():
    with pytest.raises(ChartProblem):
        draw(bands(), chart_type="table").redraw(chart_type="grouped_column", highlight="60 to 80")


def test_a_small_table_shows_every_row():
    chart = draw(bands(), chart_type="table", size=(1, 1))
    assert len(chart.content["rows"]) == 10 and not any("rows shown" in n for n in chart.plan.notes)


def test_a_table_in_a_dashboard_grid_shows_what_fits_and_says_so():
    chart = draw(bands(), chart_type="table", size=(1, 1)).copy(on_grid=True)
    assert len(chart.content["rows"]) < 10 and any("rows shown" in n for n in chart.plan.notes)


def test_rows_with_the_same_name_keep_one_order():
    rows = draw(bands(), chart_type="table").content["rows"]
    assert [r[1] for r in rows] == ["Off-plan", "Ready"] * 5 and [r[0] for r in rows[::2]] == BANDS


def test_numbers_from_the_result_get_separators_but_years_do_not():
    result = pd.DataFrame({"n": [2673, 1927, 2026, 1604118]})
    text = "In 2026: 2673 off-plan, 1927 ready, 2026 flats, AED 1604118, August 2026, ID 99999."
    assert _with_separators(text, result) == "In 2026: 2,673 off-plan, 1,927 ready, 2,026 flats, AED 1,604,118, August 2026, ID 99999."


def test_counts_for_two_names_are_drawn_as_grouped_bars_with_their_numbers():
    for task in ("cc.counts", "ccn.exact"):
        chart = draw(bands(), task=task)
        assert chart.plan.chart_type.startswith("grouped") and chart.plan.labels and "2,673" in chart.svg, task


def test_the_writer_is_not_asked_for_a_highlight():
    from arrawi.prompts import WRITER, writer_form
    assert "highlight" not in writer_form()["properties"] and "highlight:" not in WRITER
