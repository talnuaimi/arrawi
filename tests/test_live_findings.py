"""Things the first live run on Deepnote showed: daily dates under columns, and fonts in a notebook."""
import os
import re
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from arrawi.charts import draw  # noqa: E402


def month_of_days(days=30, skip=9):
    when = [d for d in pd.date_range("2026-08-01", periods=days + 1, freq="D") if d.day != skip]
    return pd.DataFrame({"sale_date": when, "flats_sold": [(i * 37) % 500 + 3 for i in range(len(when))]})


def labels(svg):
    return re.findall(r">([^<>]+)</text>", svg)


def test_a_month_of_days_writes_day_numbers_and_the_month_once():
    """Day numbers under the columns, the month and year written once under them, never cut with an ellipsis."""
    chart = draw(month_of_days(days=20).iloc[:20], "column")
    shown = labels(chart.svg)
    assert "…" not in chart.svg and "17" in shown and "August 2026" in shown and shown.count("August 2026") == 1
    assert not any(n.startswith("All in") for n in chart.plan.notes)


def test_a_whole_month_of_days_keeps_every_day_number():
    shown = labels(draw(month_of_days(), "column").svg)
    assert all(str(d) in shown for d in range(1, 32) if d != 9) and "August 2026" in shown


def test_days_in_arabic_name_the_month_once():
    chart = draw(month_of_days(), "column", lang="ar")
    assert sum("أغسطس" in t for t in labels(chart.svg)) == 1


def test_two_months_write_each_month_once_with_the_year_on_the_first():
    frame = pd.DataFrame({"day": pd.date_range("2026-07-20", periods=20, freq="D"), "n": range(1, 21)})
    shown = labels(draw(frame, "column").svg)
    assert "Jul 2026" in shown and "Aug" in shown and shown.count("Aug") == 1 and "1" in shown


def test_the_year_is_written_again_when_it_changes():
    frame = pd.DataFrame({"day": pd.date_range("2026-12-10", periods=40, freq="D"), "n": range(1, 41)})
    for kind in ("column", "line"):
        shown = labels(draw(frame, kind).svg)
        assert "Dec 2026" in shown and "Jan 2027" in shown, kind


def test_months_write_the_year_once_under_them():
    frame = pd.DataFrame({"m": pd.date_range("2025-07-01", periods=18, freq="MS"), "n": range(1, 19)})
    for kind in ("column", "line"):
        shown = labels(draw(frame, kind).svg)
        assert shown.count("2025") == 1 and shown.count("2026") == 1 and "Jan" in shown, kind


def test_neighbouring_months_take_turns_in_two_greys():
    frame = pd.DataFrame({"day": pd.date_range("2026-08-01", periods=61, freq="D"), "n": range(1, 62)})
    svg = draw(frame, "column", size=(3, 1)).svg
    colour = lambda text: re.search(r'fill="(#[0-9A-Fa-f]+)"[^>]*>' + text + "<", svg).group(1)
    assert colour("Aug 2026") != colour("Sep")


def test_columns_sorted_by_value_keep_whole_dates():
    frame = pd.DataFrame({"day": pd.date_range("2026-08-01", periods=10, freq="D"), "n": [5, 3, 9, 1, 7, 2, 8, 4, 6, 10]})
    shown = labels(draw(frame, "column", sort="n").svg)
    assert "August 2026" not in shown


def test_years_apart_keep_the_whole_date():
    frame = pd.DataFrame({"day": pd.to_datetime(["2025-12-30", "2025-12-31", "2026-01-01"]), "n": [1, 2, 3]})
    assert not any(n.startswith("All in") for n in draw(frame, "column").plan.notes)


def test_a_notebook_never_falls_back_to_a_serif_font():
    chart = draw(month_of_days(), "column")
    shown = chart._repr_html_()
    assert 'font-family="IBM Plex Sans Arabic"' not in shown and "sans-serif" in shown and "@font-face" in shown and "base64" in shown


def test_the_model_never_highlights_words():
    import arrawi
    from simulated_sales import sales

    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"],
                    "sql": "SELECT area, COUNT(*) AS n FROM sales GROUP BY area ORDER BY n DESC", "task": "cn.rank"}
        return {"title": "==Al Waha== sold the most", "subtitle": "Sales ==by area", "text": "==Al Waha== led.", "highlight": "", "unit": ""}
    arrawi.use(model=model)
    try:
        card = arrawi.Table(sales(), name="sales").ask("Which areas sold the most?")
    finally:
        arrawi.use(model="claude-haiku-5-5")
    assert card.title == "Al Waha sold the most" and card.subtitle == "Sales by area" and card.text == "Al Waha led."
    assert card.reword(text="==Al Waha== led.").text == "==Al Waha== led."        # the author may highlight


def test_a_missing_day_keeps_an_empty_slot():
    chart = draw(month_of_days(), "column", top=40)
    assert "No data for 9 Aug: left empty, not zero." in chart.plan.notes
    assert re.search(r">9<", chart.svg)                       # its label is on the axis, with no column above it


def test_uneven_dates_get_no_slots():
    frame = pd.DataFrame({"day": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-03-30"]), "n": [1, 2, 3]})
    assert not any(n.startswith("No data") for n in draw(frame, "column").plan.notes)
