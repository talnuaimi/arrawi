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


@pytest.fixture(autouse=True)
def _default_model_after():
    yield
    import arrawi
    arrawi.use(model="claude-haiku-5-5")                  # a stand-in model never leaks into the next test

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


# From the real-data test on 18 datasets (bugs-for-0.1.3)

def test_years_never_get_commas():
    years = pd.DataFrame({"year": [1955, 1980, 2005], "n": [1500, 2673, 1980]})
    assert _with_separators("rose between 1955 and 2005, peak 2673", years) == "rose between 1955 and 2005, peak 2,673"
    plain = pd.DataFrame({"n": [2017, 2018, 2019, 1927, 2673]})
    assert _with_separators("من 2017 إلى 2019 و2018", plain) == "من 2017 إلى 2019 و2018"
    assert _with_separators("2017, 2018 and 2019. 1927 off-plan", plain) == "2017, 2018 and 2019. 1,927 off-plan"


def test_the_writer_sees_the_newest_rows_of_a_long_result():
    import arrawi
    seen = {}

    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"],
                    "sql": "SELECT y, COUNT(*) AS n FROM t GROUP BY y ORDER BY y", "task": ""}
        seen["message"] = message
        return {"title": "Books per year", "subtitle": "Count", "text": "Counted each year.", "unit": ""}
    arrawi.use(model=model)
    frame = pd.DataFrame({"y": [1900 + i for i in range(65) for _ in range(2)]})
    table = arrawi.Table(frame, name="t")
    table.ask("How many books each year?")
    assert "1964" in seen["message"] and "1900" in seen["message"] and "more rows, not shown to you here" in seen["message"]


def test_a_mistyped_old_date_is_left_out_not_a_crash():
    import datetime
    frames = [pd.DataFrame({"year": [datetime.date(67, 1, 1)] + [datetime.date(y, 1, 1) for y in range(1990, 2026)], "n": range(37)})]
    try:                                                  # pandas 2.1 and later can hold such a date itself
        frames.append(pd.DataFrame({"year": pd.to_datetime(["0067-01-01"] + [f"{y}-01-01" for y in range(1990, 2026)], format="%Y-%m-%d"),
                                    "n": range(37)}))
    except (OverflowError, ValueError):
        pass
    for d in frames:
        for kind in (None, "line", "column"):
            chart = draw(d, kind)
            assert any("outside the years 1678 to 2262" in n for n in chart.plan.notes), kind


def test_a_date_column_with_an_empty_cell_stays_dates():
    import datetime
    e = pd.DataFrame({"w": [datetime.date(2024, 10, 1), datetime.date(2024, 10, 8), None, datetime.date(2024, 10, 22)], "n": [1, 2, 3, 4]})
    chart = draw(e)
    assert "1 row with no date left out." in chart.plan.notes and "Missing" not in chart.svg


def test_a_line_through_thousands_of_names_is_refused_in_one_sentence():
    d = pd.DataFrame({"author": [f"Author {i}" for i in range(4005)], "books": range(4005)})
    for kind in ("line", "area"):
        with pytest.raises(ChartProblem, match="cannot be read"):
            draw(d, chart_type=kind)


def test_long_names_under_columns_are_slanted_not_cut():
    d = pd.DataFrame({"area": ["AREA NORTH ZONE ONE", "AREA NORTH ZONE TWO", "AREA SOUTH", "Jumeirah Village Circle"], "n": [4, 3, 2, 1]})
    chart = draw(d, "column")
    assert "AREA NORTH ZONE ONE" in chart.svg and "AREA NORTH ZONE TWO" in chart.svg and "…" not in chart.svg


def test_one_number_redrawn_says_what_to_do():
    with pytest.raises(ChartProblem, match="single number"):
        draw(pd.DataFrame({"value": [5]})).redraw(chart_type="bar")


def test_the_analyst_is_told_to_use_names_in_the_answer_language():
    from arrawi.prompts import ANALYST
    assert "name_ar and name_en" in ANALYST.format(language="Arabic", table="t", tasks="")


def test_a_number_code_named_by_a_count_task_is_drawn_as_counts_not_a_scatter():
    import re
    g = pd.DataFrame({"generation": [1, 2, 3, 4, 5, 6], "pokemon_count": [166, 106, 160, 121, 165, 82]})
    chart = draw(g, task="c.frequency")
    assert chart.plan.chart_type in ("bar", "column") and re.findall(r">([1-6])</text>", chart.svg) == ["1", "2", "3", "4", "5", "6"]
    assert not any("Pearson" in n for n in chart.plan.notes)


# From Tufool's first live battery run (findings 2 to 7)

def _card_with(sql, task, frame, text="Counted.", answer_in=None, replies=None):
    import arrawi
    sent = []

    def model(system, message, form, step=None):
        sent.append((step, message))
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"], "sql": sql, "task": task}
        if replies:
            return replies.pop(0)
        return {"title": "Result", "subtitle": "Measured", "text": text, "unit": ""}
    arrawi.use(model=model)
    table = arrawi.Table(frame, name="t")
    kwargs = {"answer_in": answer_in} if answer_in else {}
    return table.ask("A question?", **kwargs), sent


def test_no_pie_of_averages():
    chart = draw(pd.DataFrame({"gender": ["F", "M", "T"], "rate": [1.43, 0.23, 0.5]}), task="c.shares")
    assert chart.plan.chart_type != "pie"
    frame = pd.DataFrame({"gender": ["F", "M", "F", "M"], "value": [1.0, 2.0, 3.0, 4.0]})
    card, _ = _card_with("SELECT gender, AVG(value) AS value FROM t GROUP BY gender", "c.shares", frame)
    assert card.chart.plan.chart_type != "pie"


def test_a_long_raw_result_gives_the_writer_a_summary_and_a_gap_line_not_for_the_reader():
    frame = pd.DataFrame({"v": range(1000)})
    card, sent = _card_with("SELECT v FROM t", "n.spread", frame)
    writer = [m for s, m in sent if s == "writer"][0]
    assert "Summary of all 1,000 rows" in writer and "never mention this to the reader" in writer and "median 499.5" in writer


def test_row_counts_in_sentences_get_commas():
    frame = pd.DataFrame({"v": range(12000)})
    card, _ = _card_with("SELECT COUNT(*) AS n FROM t WHERE v < 2583", "", frame, text="2583 of the 12000 rows.")
    assert "2,583" in card.text and "12,000" in card.text


def test_numbers_inside_text_values_count_as_found():
    frame = pd.DataFrame({"season": ["2024/25", "summer 2025"], "goals": [10, 12]})
    card, _ = _card_with("SELECT season, goals FROM t", "", frame, text="In summer 2025 there were 12 goals, 10 in 2024/25.")
    assert not any(getattr(c, "code", None) == "numbers" for c in card.checks)


def test_words_that_stay_in_the_wrong_language_are_refused_plainly():
    english = {"title": "Sales rose", "subtitle": "Sales by month", "text": "Sales rose in the last month.", "unit": ""}
    frame = pd.DataFrame({"n": [1, 2]})
    card, _ = _card_with("SELECT SUM(n) AS n FROM t", "", frame, answer_in="ar", replies=[english] * 3)
    assert card.status == "failed" and "another language" in card.reason and card.sql


def test_the_writer_is_not_told_about_dates_the_query_did_not_use():
    frame = pd.DataFrame({"loaded": pd.to_datetime(["2021-11-09"] * 3), "day": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01"]), "n": [1, 2, 3]})
    card, sent = _card_with("SELECT SUM(n) AS n FROM t", "", frame)
    writer = [m for s, m in sent if s == "writer"][0]
    assert "2021-11-09" not in writer and "loaded" not in writer.split("Query:")[0]


def test_a_card_whose_words_failed_is_whole_again_after_a_reword_that_works():
    english = {"title": "Sales rose", "subtitle": "Sales", "text": "Sales rose.", "unit": ""}
    arabic = {"title": "ارتفعت المبيعات", "subtitle": "المبيعات", "text": "ارتفعت المبيعات.", "unit": ""}
    frame = pd.DataFrame({"area": ["A", "B"], "n": [1, 2]})
    card, _ = _card_with("SELECT area, n FROM t", "", frame, answer_in="ar", replies=[english] * 3 + [arabic])
    assert card.status == "failed" and card.failed_step == "words"
    again = card.reword(answer_in="ar")
    assert again.status == "answered" and again.failed_step is None and again.chart is not None and again.text == "ارتفعت المبيعات."


def test_a_title_in_the_wrong_language_is_caught_too():
    mixed = {"title": "Sales rose in August", "subtitle": "المبيعات", "text": "ارتفعت المبيعات.", "unit": ""}
    arabic = {"title": "ارتفعت المبيعات", "subtitle": "المبيعات", "text": "ارتفعت المبيعات.", "unit": ""}
    frame = pd.DataFrame({"area": ["A", "B"], "n": [1, 2]})
    card, sent = _card_with("SELECT area, n FROM t", "", frame, answer_in="ar", replies=[mixed, arabic])
    assert card.title == "ارتفعت المبيعات" and len([s for s, _ in sent if s == "writer"]) == 2


def test_a_year_in_the_table_name_counts_as_found():
    import arrawi
    frame = pd.DataFrame({"fee": [1000000, 2590400]})
    sent = []

    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"],
                    "sql": "SELECT SUM(fee) AS total FROM arrivals_summer2025", "task": "n.total"}
        return {"title": "Summer 2025 fees total 3,590,400", "subtitle": "Fees", "text": "Fees in summer 2025 add up to 3,590,400.", "unit": ""}
    arrawi.use(model=model)
    card = arrawi.Table(frame, name="arrivals_summer2025").ask("Total fees?")
    assert not any(getattr(c, "code", None) == "numbers" for c in card.checks)


def _named_chart_card(chart, sql, frame):
    import arrawi

    def model(system, message, form, step=None):
        if step == "analyst":
            assert "chart" in form["properties"]
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"], "sql": sql,
                    "task": "c.shares", "chart": chart}
        return {"title": "Result", "subtitle": "Measured", "text": "A result.", "unit": ""}
    arrawi.use(model=model)
    return arrawi.Table(frame, name="t").ask("Draw a chart")


def test_a_chart_named_in_the_question_comes_back():
    frame = pd.DataFrame({"gender": ["F", "M", "T"], "n": [3, 2, 1]})
    card = _named_chart_card("column", "SELECT gender, n FROM t", frame)
    assert card.chart.plan.chart_type == "column" and card.asked_chart == "column"


def test_a_named_chart_that_cannot_be_drawn_says_so_plainly():
    frame = pd.DataFrame({"n": [3, 2, 1]})
    card = _named_chart_card("line", "SELECT SUM(n) AS n FROM t", frame)
    assert card.chart.plan.chart_type == "number" and "A line chart does not fit this result" in card.chart.plan.notes[0]


# Re-check run (11 Dec): the same questions through table.ask, the way the live notebook asks them


def _asked_card(frame, sql, question, task="", chart="", words=None, name="t"):
    import arrawi
    reply = words or {"title": "Result", "subtitle": "Measured", "text": "A result.", "unit": ""}

    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"], "sql": sql,
                    "task": task, "chart": chart}
        return dict(reply)
    arrawi.use(model=model)
    return arrawi.Table(frame, name=name).ask(question)


GENERATIONS = pd.DataFrame({"generation": [1] * 6 + [2] * 4 + [3] * 5 + [4] * 3 + [5] * 6 + [6] * 2, "name": list("abcdefghijklmnopqrstuvwxyz")})
PER_GENERATION = "SELECT generation AS generation, COUNT(*) AS {} FROM t WHERE generation IS NOT NULL GROUP BY generation ORDER BY generation"


@pytest.mark.parametrize("task,chart,expected", [("c.frequency", "column", "column"), ("c.frequency", "", "bar"),
                                                 ("c.frequency", "bar", "bar"), ("", "column", "column"),
                                                 ("c.frequency", "line", "line"), ("", "pie", "pie")])
@pytest.mark.parametrize("count", ["count", "pokemon_count"])
def test_a_count_for_each_number_code_asked_through_ask_is_never_a_scatter(task, chart, expected, count):
    card = _asked_card(GENERATIONS, PER_GENERATION.format(count), "chart of the number of pokemon per generation", task, chart)
    assert card.chart.plan.chart_type == expected
    assert not any("correlation" in note or "does not fit" in note for note in card.chart.plan.notes)
    assert not any("did not fit" in check for check in card.checks)


def test_a_share_of_the_rows_in_the_table_is_found():
    frame = pd.DataFrame({"language": ["ara"] * 2583 + ["eng"] * 7417})
    words = {"title": "2,583 Arabic books", "subtitle": "Of all books",
             "text": "There are 2,583 Arabic books out of 10,000, about 26% of all books.", "unit": ""}
    card = _asked_card(frame, "SELECT COUNT(*) AS value FROM t WHERE language = 'ara'", "How many books are in Arabic?", "n.total",
                       words=words)
    assert not any(getattr(check, "code", None) == "numbers" for check in card.checks)
    words["text"] = "There are 2,583 Arabic books out of 10,000, about 41% of all books."
    card = _asked_card(frame, "SELECT COUNT(*) AS value FROM t WHERE language = 'ara'", "How many books are in Arabic?", "n.total",
                       words=words)
    assert "Review 41%: this value could not be matched to the result." in card.checks


def test_a_top_10_asked_for_shows_all_10_even_on_a_full_card():
    frame = pd.DataFrame({"community": [f"Community number {i}" for i in range(30)], "spaces": [10000 - 300 * i for i in range(30)]})
    long_words = {"title": "Community number 0 has the most parking spaces, well ahead of the rest of the list",
                  "subtitle": "The ten communities with the most parking spaces in the city",
                  "text": "Community number 0 has 10,000 spaces, followed by Community number 1 and Community number 2. The rest of the ten "
                          "trail some way behind the first three on the list.", "unit": ""}
    sql = "SELECT community, SUM(spaces) AS spaces FROM t GROUP BY community ORDER BY spaces DESC LIMIT 10"
    card = _asked_card(frame, sql, "Top 10 communities with the most parking spaces", "cn.rank", words=long_words)
    assert card.chart.plan.chart_type == "bar" and not any("of 10 shown" in note for note in card.chart.plan.notes)
    pie = card.redraw(chart_type="pie")
    assert pie.chart.plan.top is None                                        # a pie keeps its own few slices
    unasked = _asked_card(frame, sql, "Which communities have the most parking spaces?", "cn.rank", words=long_words)
    assert unasked.chart.plan.top is None                                    # 10 not asked for: the card fits what it can


def test_a_text_over_its_word_limit_after_the_retries_loses_its_last_sentence():
    frame = pd.DataFrame({"gender": ["F", "M"], "n": [3, 2]})
    words = {"title": "Women lead", "subtitle": "Count by gender",
             "text": "Women number 3 and men number 2, so women lead by one in this small table of people counted here today. "
                     "Men are fewer than women in every part of the table that we were given to look at here. "
                     "The table holds only two groups.", "unit": ""}
    card = _asked_card(frame, "SELECT gender, n FROM t", "Who leads?", "cn.rank", words=words)
    assert card.text.endswith("given to look at here.") and not any(c.startswith("Too many words") for c in card.checks)
    assert any(c.startswith("Last sentence of the text left out: it had ") and c.endswith("most 40.") for c in card.checks)


def test_a_heatmap_says_its_unit_once_in_the_key_and_plain_numbers_in_the_cells():
    frame = pd.DataFrame({"day": ["Mon", "Mon", "Tue", "Tue"], "rooms": ["Studio", "1 bedroom"] * 2, "sales": [956, 844, 749, 2]})
    chart = draw(frame, chart_type="heatmap", x="day", y="rooms", value="sales", labels=True, unit="{} sales")
    cells = chart.specification["data"]["values"]
    assert sorted(c["label"] for c in cells) == ["2", "749", "844", "956"]
    assert [k[0] for k in chart.key] == ["2 sales", "956 sales"]
    shares = draw(frame.assign(sales=[45, 30, 20, 5]), chart_type="heatmap", x="day", y="rooms", value="sales", labels=True, unit="{}%")
    values = shares.specification["data"]["values"]
    assert sorted(c["label"] for c in values) == ["20%", "30%", "45%", "5%"]     # a sign, not a word: kept in each cell


def test_a_redraw_prompt_for_what_the_card_already_shows_comes_back_with_a_note_and_its_code():
    import arrawi
    frame = pd.DataFrame({"area": ["A", "B", "C"], "sales": [30, 20, 10]})
    mode = {}

    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"],
                    "sql": "SELECT area, sales FROM t", "task": "cn.rank", "chart": ""}
        if step == "writer":
            return {"title": "A leads", "subtitle": "Sales", "text": "A has 30.", "unit": ""}
        reply = {}
        for name, field in form["properties"].items():
            reply[name] = "keep" if "keep" in (field.get("enum") or []) else [] if field.get("type") == "array" else \
                (-1 if name == "decimals" else 0) if field.get("type") == "integer" else ""
        reply.update(possible=True, **mode)
        return reply
    arrawi.use(model=model)
    card = arrawi.Table(frame, name="t").ask("Sales by area").redraw(chart_type="column")
    mode["chart_type"] = "column"
    again = card.redraw(prompt="make it a column chart")
    assert again.chart.code == card.chart.code and again.chart.plan.notes[0].startswith("The chart already is that way")
    assert "As code: card.redraw(chart_type='column', x='area', y='sales')" in repr(again) and "As code" in again._repr_html_()
    assert "As code" not in repr(card) and "As code" not in card._repr_html_()        # typed redraws: the code is what you typed
    mode.clear()
    from arrawi.charts.prompt import NothingChanged
    with pytest.raises(NothingChanged):
        card.redraw(prompt="make the title shorter")


# Contrast (Tufool, 12 Dec): text that can be read on its colour, and a note for a colour too pale to see


def test_contrast_follows_wcag():
    from arrawi.charts.colours import contrast, ink_on, readable
    assert round(contrast("#000000", "#FFFFFF"), 1) == 21.0 and round(contrast("#FFFF00", "#FFFFFF"), 2) == 1.07
    assert ink_on("#FFFF00") == "#1A1A1A" and ink_on("#000080") == "#FFFFFF"
    darker = readable("#FFFF00")
    assert contrast(darker, "#FFFFFF") >= 4.5 and readable("#1A1A1A") == "#1A1A1A"


def test_heatmap_cell_text_is_dark_on_a_pale_chosen_colour():
    frame = pd.DataFrame({"day": ["Mon", "Mon", "Tue", "Tue"], "rooms": ["S", "1"] * 2, "sales": [956, 844, 749, 2]})
    pale = draw(frame, chart_type="heatmap", x="day", y="rooms", value="sales", labels=True, colour="yellow")
    assert {c["ink"] for c in pale.specification["data"]["values"]} == {"#1A1A1A"}         # never white on yellow
    dark = draw(frame, chart_type="heatmap", x="day", y="rooms", value="sales", labels=True, colour="navy")
    assert [c["ink"] for c in dark.specification["data"]["values"] if c["value"] == 956] == ["#FFFFFF"]
    assert "yellow is very pale" in pale.plan.notes[-1] and not any("pale" in n for n in dark.plan.notes)


def test_highlighted_text_in_a_pale_colour_is_darkened_but_the_bar_keeps_it():
    from arrawi.charts.colours import contrast
    frame = pd.DataFrame({"area": ["A", "B", "C"], "sales": [30, 20, 10]})
    chart = draw(frame, "bar", highlight="B", highlight_colour="yellow")
    assert chart.style["highlight_colour"] == "#FFFF00" and contrast(chart.style["highlight_text_colour"], "#FFFFFF") >= 4.5
    plain = draw(frame, "bar")
    assert not any("pale" in n for n in plain.plan.notes)                                   # Arrawi's own greys: no note


def test_readable_takes_a_short_code_or_a_name():
    from arrawi.charts.colours import contrast, readable
    for given in ("#fff", "#ff0", "yellow"):
        assert contrast(readable(given), "#FFFFFF") >= 4.5
