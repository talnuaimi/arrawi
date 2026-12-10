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


def test_a_month_of_days_has_whole_labels():
    """The day over the month ("12" over "Aug"), never cut with an ellipsis; the year is said once in a note."""
    chart = draw(month_of_days(days=20).iloc[:20], "column")
    assert "All in August 2026." in chart.plan.notes and "…" not in chart.svg
    assert re.search(r">17<", chart.svg) and re.search(r">Aug<", chart.svg) and "Aug 2026" not in chart.svg


def test_a_whole_month_of_days_writes_the_day_alone_so_labels_never_touch():
    chart = draw(month_of_days(), "column")
    assert "All in August 2026." in chart.plan.notes and not re.search(r">Aug<", chart.svg) and re.search(r">31<", chart.svg)


def test_days_in_arabic_name_the_month_once():
    chart = draw(month_of_days(), "column", lang="ar")
    assert any("أغسطس" in n for n in chart.plan.notes)


def test_days_over_two_months_keep_the_month_and_drop_the_year():
    frame = pd.DataFrame({"day": pd.date_range("2026-07-20", periods=20, freq="D"), "n": range(20)})
    chart = draw(frame, "column")
    assert chart.plan.notes[0] == "All in 2026." and "Aug" in chart.svg and "2026" not in re.sub(r"All in 2026", "", chart.svg)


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
