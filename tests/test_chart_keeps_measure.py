"""Another chart type for the same result: the chart keeps the names it compares and the number it measures."""
import pandas as pd
import pytest

import arrawi
from arrawi.charts import draw
from arrawi.charts.plan import CHART_TYPES
from arrawi.checks import code_of
from arrawi.model import ArrawiProblem

AREAS = pd.DataFrame({"city": ["X", "Y", "X", "Y"], "area": ["a", "b", "c", "d"], "sales": [5, 9, 2, 4], "revenue": [900, 100, 700, 300],
                      "cost": [30, 20, 10, 40]})
MONTHS = pd.DataFrame({"month": pd.date_range("2026-01-01", periods=4, freq="MS"), "sales": [5, 9, 2, 4], "revenue": [900, 100, 700, 300]})


def shown(chart):
    from arrawi.charts.carry import measures
    return measures(chart.plan, chart.kinds)


@pytest.mark.parametrize("new", ["column", "line", "dot", "pie", "area", "deviation"])
def test_another_type_keeps_the_names_and_the_measure(new):
    chart = draw(AREAS, "bar", x="revenue", y="area").redraw(chart_type=new)
    assert shown(chart) == ["revenue"] and "area" in (chart.plan.x, chart.plan.y)
    assert not chart.notes


def test_there_and_back_is_the_same_chart():
    bar = draw(AREAS, "bar", x="revenue", y="area", x_title="Revenue, AED")
    column = bar.redraw(chart_type="column")
    assert (column.plan.x, column.plan.y, column.plan.y_title, column.plan.x_title) == ("area", "revenue", "Revenue, AED", None)
    assert column.redraw(chart_type="bar").code == bar.code


def test_a_line_over_time_keeps_its_measure():
    line = draw(MONTHS, "line", x="month", y="revenue")
    assert [shown(line.redraw(chart_type=t)) for t in ("column", "area", "histogram")] == [["revenue"]] * 3


def test_what_you_name_wins():
    bar = draw(AREAS, "bar", x="revenue", y="area")
    assert shown(bar.redraw(chart_type="column", y="cost")) == ["cost"]
    assert shown(bar.redraw(chart_type="column", x="area")) == ["revenue"]
    assert shown(bar.redraw(chart_type="column", x="cost")) == ["cost"]            # numbers across: the bars lie flat
    assert shown(bar.redraw(chart_type="pie", y="sales")) == ["sales"]


def test_a_chart_that_needs_one_more_column_asks_when_there_is_a_choice():
    bar = draw(AREAS, "bar", x="revenue", y="area")
    with pytest.raises(ArrawiProblem, match="x='sales', x='cost'"):
        bar.redraw(chart_type="scatter")
    chart = bar.redraw(chart_type="scatter", x="sales")
    assert (chart.plan.x, chart.plan.y) == ("sales", "revenue")
    two = draw(AREAS[["area", "sales", "revenue"]], "bar", x="revenue", y="area").redraw(chart_type="scatter")
    assert (two.plan.x, two.plan.y) == ("sales", "revenue")                         # one choice only: no question


def test_two_measures_do_not_become_one_without_a_word():
    scatter = draw(AREAS, "scatter", x="sales", y="revenue", point_labels="area")
    with pytest.raises(ArrawiProblem, match="y='sales', y='revenue'"):
        scatter.redraw(chart_type="column", x="area")
    assert shown(scatter.redraw(chart_type="column", x="area", y="revenue")) == ["revenue"]
    lines = draw(MONTHS, "line", x="month", y=["sales", "revenue"])
    with pytest.raises(ArrawiProblem, match="y='sales', y='revenue'"):
        lines.redraw(chart_type="column")


def test_a_table_shows_everything_so_a_chart_of_one_number_asks_which():
    with pytest.raises(ArrawiProblem, match="more than one to choose from"):
        draw(AREAS, "table").redraw(chart_type="bar")
    assert shown(draw(AREAS[["area", "revenue"]], "table").redraw(chart_type="bar")) == ["revenue"]


def test_a_bubble_chart_and_a_scatter_keep_their_axes():
    bubble = draw(AREAS, "bubble", x="cost", y="revenue", bubble_size="sales", point_labels="area")
    scatter = bubble.redraw(chart_type="scatter")
    assert (scatter.plan.x, scatter.plan.y, scatter.plan.point_labels) == ("cost", "revenue", "area")


def test_every_change_of_type_keeps_the_measure_or_says_why():
    starts = [draw(AREAS, "bar", x="revenue", y="area"), draw(AREAS, "column", x="area", y="cost"), draw(MONTHS, "line", x="month", y="revenue"),
              draw(AREAS, "pie", x="area", y="revenue"), draw(AREAS, "histogram", x="cost"),
              draw(AREAS, "stacked_bar", x="revenue", y="area", breakdown="city"), draw(AREAS, "heatmap", x="area", y="city", value="revenue")]
    kept = 0
    for start in starts:
        for new in CHART_TYPES:
            try:
                chart = start.redraw(chart_type=new)
            except ArrawiProblem as problem:
                assert str(problem)
                continue
            if shown(chart):
                assert shown(start)[0] in shown(chart), (start.plan.chart_type, new)
                kept += 1
    assert kept > 40


# ---- on a card, with words about the measure

@pytest.fixture
def card():
    arrawi.use(model=lambda system, message, form, step=None: {"title": "a took the most, 900", "subtitle": "Revenue by area", "text": "a took 900 in revenue.",
                                                               "unit": "", "highlight": ""})
    table = arrawi.Table(AREAS, name="areas")
    made = table.ask("Which area earned the most?", sql="SELECT area, sales, revenue FROM areas ORDER BY revenue DESC")
    return made.redraw(chart_type="bar", x="revenue", y="area").reword(text="a took 900 in revenue.")   # written beside this chart


def lines(card):
    return [line for line in card.checks if code_of(line) == "chart_measure"]


def test_the_card_keeps_quiet_when_the_chart_keeps_its_measure(card):
    card.checks = []
    assert not lines(card.redraw(chart_type="column")) and not lines(card.redraw(chart_type="scatter"))


def test_another_measure_is_said_until_the_words_or_the_chart_agree_again(card, capsys, tmp_path):
    card.checks = []
    other = card.redraw(x="sales")
    assert lines(other) == ["Review the chart: it now shows sales, and the words were written when it showed revenue."]
    assert other.text == card.text
    assert lines(other.redraw(chart_type="column")) and not lines(other.redraw(chart_type="column", y="revenue"))
    assert not lines(other.reword(text="a sold 5."))
    capsys.readouterr()
    other.save(str(tmp_path / "card.svg"))
    assert "chart shows another number" in capsys.readouterr().out
    assert "Review the chart" in other._repr_html_()
    assert lines(arrawi.Card.load(other.save(str(tmp_path / "card.json"))))


def test_the_line_is_in_arabic_on_an_arabic_card(card):
    from arrawi.number_sources import review_lines
    card.checks, card.answer_in = [], "ar"
    assert any("راجع الرسم" in line for line in review_lines(card.redraw(x="sales")))


def test_a_prompt_follows_the_same_rule(card):
    from arrawi.charts.prompt import form
    empty = {name: ("keep" if kind.get("enum", [None])[0] == "keep" else {"string": "", "array": [], "integer": 0, "boolean": True}[kind["type"]])
             for name, kind in form(card.chart)["properties"].items()}
    empty["decimals"] = -1
    arrawi.use(model=lambda system, message, form, step=None: {**empty, "chart_type": "column"})
    assert shown(card.redraw(prompt="as columns").chart) == ["revenue"]
