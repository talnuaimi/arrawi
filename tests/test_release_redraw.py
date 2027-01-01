"""A redraw draws the number you name, and the card remembers which number its words are about."""

import pandas as pd
import pytest

import arrawi
from arrawi.charts import draw
from arrawi.charts.plan import ChartProblem


def _writer(*args, **kwargs):
    return dict(title="Revenue", subtitle="By area", text="North took 900 in revenue.",
                unit="", highlight="")


@pytest.mark.parametrize("intermediate", ["table", "scatter"])
def test_changed_measure_still_warns_after_an_intermediate_chart(intermediate):
    df = pd.DataFrame(dict(area=["North", "South"], revenue=[900, 100],
                           sales=[5, 10], cost=[20, 25]))
    with arrawi.Table(df, name="t") as table:
        original = table.ask("Revenue by area?", sql="SELECT area, revenue, sales, cost FROM t",
                             chart_type="bar", model=_writer)
        assert original.chart.plan.x == "revenue" and not original.review()
        assert any(c.code == "chart_measure" for c in original.redraw(x="sales").checks)
        if intermediate == "table":
            through = original.redraw(chart_type="table")
            changed = through.redraw(chart_type="bar", x="sales", y="area")
            assert changed.chart.plan.x == "sales"
        else:
            through = original.redraw(chart_type="scatter", x="cost")
            assert through.chart.plan.y == "revenue"
            changed = through.redraw(y="sales")
            assert (changed.chart.plan.x, changed.chart.plan.y) == ("cost", "sales")
        assert changed.text == original.text
        assert any(c.code == "chart_measure" for c in changed.checks), changed.checks
        assert changed.review()


def test_heatmap_keeps_both_grouping_columns_when_orientation_changes():
    df = pd.DataFrame(dict(region=["North", "South", "East", "West"],
                           product=["Bread", "Milk", "Bread", "Milk"],
                           period=["Last year", "Last year", "This year", "This year"],
                           sales=[1, 2, 3, 4]))
    horizontal = draw(df, "grouped_bar", x="sales", y="period", breakdown="product")
    vertical = draw(df, "grouped_column", x="period", y="sales", breakdown="product")
    for start in (vertical, horizontal):
        plan = start.redraw(chart_type="heatmap").plan
        assert plan.value == "sales"
        assert {plan.x, plan.y} == {"period", "product"}


def test_country_map_stays_at_country_level_through_a_bar():
    df = pd.DataFrame(dict(country=["UAE", "Qatar"], city=["Dubai", "Doha"], growth=[4, 5]))
    first = draw(df, "map", y="country", value="growth")
    bars = first.redraw(chart_type="bar")
    assert first.plan.y == bars.plan.y == "country"
    again = bars.redraw(chart_type="map")
    assert again.plan.y == "country"


def test_negative_city_growth_cannot_silently_become_country_growth():
    df = pd.DataFrame(dict(country=["UAE", "Qatar"], city=["Dubai", "Doha"], growth=[-4, 5]))
    bars = draw(df, "bar", y="city", x="growth")
    # A change of chart type alone must not promote city data to national totals: the cities stay, and colour shows the number.
    for chart in (draw(df, "map", y="city", value="growth"), draw(df, "map"), bars.redraw(chart_type="map")):
        assert chart.plan.y == "city" and len(chart.specification["layer"][1]["data"]["values"]) == 2


@pytest.mark.parametrize("measure", ["sales", "revenue"])
def test_map_redraw_uses_the_same_explicit_measure_as_a_fresh_map(measure):
    df = pd.DataFrame(dict(city=["Dubai", "Doha"], sales=[5, 10], revenue=[900, 100]))
    bars = draw(df, "bar", x="sales", y="city")
    fresh = draw(df, "map", x=measure, y="city")
    changed = bars.redraw(chart_type="map", x=measure, y="city")
    assert fresh.plan.value == measure
    assert changed.plan.value == measure
    assert changed.specification["layer"][1]["data"] == fresh.specification["layer"][1]["data"]


def test_control_value_keyword_gives_the_requested_map_measure():
    frame = pd.DataFrame(dict(city=["Dubai", "Doha"], sales=[5, 10], revenue=[900, 100]))
    bars = draw(frame, "bar", x="sales", y="city")
    for measure in ("sales", "revenue"):
        drawn = bars.redraw(chart_type="map", value=measure, y="city")
        assert drawn.plan.value == measure
        points = drawn.specification["layer"][1]["data"]["values"]
        assert sorted(point["size"] for point in points) == sorted(frame[measure])
