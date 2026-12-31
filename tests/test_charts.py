"""Tests for arrawi.charts. They need no key, no network and no browser.

Most tests check the chart plan and the Vega-Lite specification; a few read the drawn SVG.
"""
import json
import os
import re
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from arrawi.charts import CHART_TYPES, ChartProblem, draw, read_style  # noqa: E402
from arrawi.charts.choose import FROM_CHOOSER, rules  # noqa: E402
from arrawi.charts.columns import column_types  # noqa: E402
from arrawi.charts.language import RLM  # noqa: E402
from arrawi.charts.views import VIEWS  # noqa: E402
from simulated import col, tables  # noqa: E402

SIZES = [(1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2)]
EN, AR = tables("en"), tables("ar")


def layer_with(spec, mark):
    return [l for l in spec.get("layer", []) if (l["mark"] if isinstance(l["mark"], str) else l["mark"]["type"]) == mark]


def bar_order(chart):
    layer = layer_with(chart.specification, "bar")[0]
    axis = "y" if chart.plan.chart_type in ("bar", "grouped_bar", "stacked_bar", "deviation") else "x"
    return [n.replace(RLM, "") for n in layer["encoding"].get(axis, chart.specification["layer"][0]["encoding"][axis])["sort"]] \
        if "sort" in layer["encoding"].get(axis, {}) else None


def ranked(chart):
    axis = "y" if chart.plan.chart_type in ("bar", "grouped_bar", "stacked_bar", "deviation", "dot") else "x"
    for layer in chart.specification["layer"]:
        if axis in layer.get("encoding", {}) and "sort" in layer["encoding"][axis]:
            return [n.replace(RLM, "") for n in layer["encoding"][axis]["sort"]]


# ----------------------------------------------------------------------------------------------------------------------
# Every table, every card size, both languages: a chart, or a plain refusal. Never a crash.
# ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("name", sorted(EN))
def test_every_table_draws_on_every_size(lang, name):
    table = (EN if lang == "en" else AR)[name][0]
    for size in SIZES:
        try:
            chart = draw(table, size=size, lang=lang)
        except ChartProblem:
            continue
        assert chart.body and len(chart.body) > 50


def test_gallery_has_no_crash():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gallery"))
    from build_gallery import entries
    for lang in ("en", "ar"):
        data = tables(lang)
        for section, chart_type, name, size, options in entries(lang):
            draw(data[name][0], chart_type, size=size, lang=lang, **options)      # at its own size every example is drawn
            for other_size in SIZES:
                try:
                    draw(data[name][0], chart_type, size=other_size, lang=lang, **options)
                except ChartProblem:
                    pass


# ----------------------------------------------------------------------------------------------------------------------
# Order of bars (the sorting rule) and sorting
# ----------------------------------------------------------------------------------------------------------------------
def test_bars_run_largest_first_with_labels_on():
    chart = draw(EN["rank"][0], "bar")
    values = EN["rank"][0].set_index("area")["sales"]
    order = ranked(chart)
    assert chart.plan.labels is True
    assert [values[n] for n in order] == sorted(values, reverse=True)


def test_ordered_categories_keep_their_order():
    chart = draw(EN["ordinal"][0], "column")
    assert ranked(chart) == ["Studio", "1 bedroom", "2 bedrooms", "3 bedrooms", "4+ bedrooms"]


def test_documented_order_wins():
    table = AR["ordinal"][0]
    order = ["استوديو", "غرفة واحدة", "غرفتان", "3 غرف", "4 غرف أو أكثر"]
    chart = draw(table, "column", lang="ar", documentation={col("rooms", "ar"): {"order": order}})
    assert ranked(chart) == list(reversed(order))                 # Arabic columns run right to left, so Vega's list is reversed


def test_sort_by_list_column_and_table_order():
    table = EN["rank"][0]
    chart = draw(table, "bar", sort=["Downtown", "Al Furjan"])
    assert ranked(chart)[:2] == ["Downtown", "Al Furjan"] and len(ranked(chart)) == len(table)
    assert ranked(draw(table, "bar", sort="area")) == sorted(table["area"])
    assert ranked(draw(table, "bar", sort="sales", ascending=True))[0] == table.sort_values("sales")["area"].iloc[0]
    assert ranked(draw(table, "bar", sort=False)) == list(table["area"])


def test_time_runs_in_time_order_even_when_the_table_does_not():
    table = EN["years"][0].sample(frac=1, random_state=3)
    chart = draw(table, "column")
    assert ranked(chart) == ["2019", "2020", "2021", "2022", "2023", "2024"]


def test_identifiers_rank_by_value_not_by_number():
    chart = draw(EN["ids_numbers"][0], "bar")
    assert ranked(chart)[0] == "3451027"                         # the largest value, not the smallest code


# ----------------------------------------------------------------------------------------------------------------------
# Numbers
# ----------------------------------------------------------------------------------------------------------------------
def test_whole_numbers_have_no_decimals_and_one_format_per_chart():
    table = pd.DataFrame({"area": ["a", "b", "c"], "count": [3.0, 1200.0, 45.0]})
    labels = [r["label"] for r in draw(table, "bar").specification["data"]["values"]]
    assert sorted(labels) == ["1,200", "3", "45"]


def test_tiny_numbers_keep_their_digits():
    chart = draw(EN["tiny"][0], "bar")
    labels = [r["label"] for r in chart.specification["data"]["values"]]
    assert len(set(labels)) == len(labels) and not any(l in ("0.00", "0") for l in labels)
    assert all(l in chart.svg for l in labels)                    # the SVG keeps every digit of a label


def test_arabic_uses_scale_words_and_western_digits():
    chart = draw(AR["huge"][0], "bar", lang="ar")
    assert "مليار" in chart.svg
    assert not re.search(r"\d[kMB]\b", chart.svg)
    assert not re.search("[٠-٩]", chart.svg)


def test_identifiers_have_no_thousands_comma():
    chart = draw(EN["ids_numbers"][0], "bar")
    assert "3451027" in chart.svg and "3,451,027" not in chart.svg


# ----------------------------------------------------------------------------------------------------------------------
# Column types
# ----------------------------------------------------------------------------------------------------------------------
def test_codes_that_look_like_dates_are_names():
    kinds = column_types(EN["ids_dates"][0])
    assert kinds["plot_code"] == "C"


def test_identifier_numbers_are_names_but_number_of_is_a_number():
    table = pd.DataFrame({"plot_number": [1, 2], "number_of_sales": [3, 4], "licence_no": [5, 6], "year": [2020, 2021]})
    assert column_types(table) == {"plot_number": "C", "number_of_sales": "N", "licence_no": "C", "year": "T"}


def test_duration_is_a_number():
    table = pd.DataFrame({"a": ["x", "y"], "wait": pd.to_timedelta(["2 days", "5 days"])})
    assert column_types(table)["wait"] == "N"
    assert draw(table, "bar").plan.chart_type == "bar"


# ----------------------------------------------------------------------------------------------------------------------
# Missing is not zero
# ----------------------------------------------------------------------------------------------------------------------
def test_missing_name_is_its_own_bar_and_empty_value_is_noted():
    chart = draw(EN["missing"][0], "bar")
    assert "Missing" in ranked(chart)
    assert any("empty value" in n for n in chart.notes)


def test_line_breaks_at_missing_periods():
    chart = draw(EN["monthly_gaps"][0], "line")
    line = layer_with(chart.specification, "line")[0]
    segments = {r["segment"] for r in chart.specification["data"]["values"]}
    assert line["encoding"]["detail"]["field"] == "segment" and len(segments) >= 3
    assert all(r["value"] is not None for r in chart.specification["data"]["values"])


def test_lonely_value_gets_a_dot_and_one_point_line_is_visible():
    for name in ("monthly_lonely", "one_month"):
        assert layer_with(draw(EN[name][0], "line").specification, "point")


def test_hours_are_not_cut_to_days():
    chart = draw(EN["hourly"][0], "line")
    assert len(chart.specification["data"]["values"]) == 48


def test_infinite_values_are_refused():
    table = pd.DataFrame({"a": ["x", "y"], "v": [1.0, np.inf]})
    with pytest.raises(ChartProblem, match="infinite"):
        draw(table, "bar")


def test_all_negative_bars_start_at_zero():
    chart = draw(EN["all_negative"][0], "bar")
    domain = layer_with(chart.specification, "bar")[0]["encoding"]["x"]["scale"]["domain"]
    assert domain[1] == 0 and domain[0] < EN["all_negative"][0]["sales"].min()


# ----------------------------------------------------------------------------------------------------------------------
# Colours, limits and the agreed 1,000 points
# ----------------------------------------------------------------------------------------------------------------------
def test_colours_do_not_depend_on_what_was_drawn_before():
    first = draw(EN["grouped"][0], "grouped_bar").specification
    draw(EN["monthly_groups"][0], "line", breakdown="area")
    again = draw(EN["grouped"][0], "grouped_bar").specification
    assert json.dumps(first, sort_keys=True, default=str) == json.dumps(again, sort_keys=True, default=str)


def test_too_many_bars_keep_the_largest_with_a_note():
    chart = draw(EN["many"][0], "bar", size=(1, 1))
    assert len(ranked(chart)) < 40 and any("of 40" in n for n in chart.notes)


def test_top_and_other():
    chart = draw(EN["many"][0], "bar", top=5, other=True)
    assert ranked(chart)[-1] == "Other" and len(ranked(chart)) == 6
    with pytest.raises(ChartProblem, match="only honest"):
        draw(EN["many"][0].rename(columns={"sales": "average_price"}), "bar", top=5, other=True)


def test_scatter_draws_at_most_1000_points():
    chart = draw(EN["scatter_big"][0], "scatter")
    assert len(chart.specification["data"]["values"]) <= 1000
    assert any("1,000" in n and "5,000" in n for n in chart.notes)


def test_pie_more_than_five_slices_gets_other_and_negative_refused():
    chart = draw(EN["shares_many"][0], "pie")
    assert len(chart.specification["data"]["values"]) == 5
    with pytest.raises(ChartProblem, match="zero or more"):
        draw(EN["negative"][0], "pie")


def test_too_many_lines_are_refused_with_a_way_out():
    with pytest.raises(ChartProblem, match="panels="):
        draw(EN["monthly_12_groups"][0], "line", breakdown="area")
    assert draw(EN["monthly_12_groups"][0], "line", breakdown="area", highlight="Marsa Dubai")


# ----------------------------------------------------------------------------------------------------------------------
# Arabic: one mirroring step
# ----------------------------------------------------------------------------------------------------------------------
def test_arabic_bars_are_mirrored():
    chart = draw(AR["rank"][0], "bar", lang="ar")
    bar = layer_with(chart.specification, "bar")[0]["encoding"]
    assert bar["x"]["scale"]["reverse"] is True and bar["y"]["axis"]["orient"] == "right"


def test_arabic_bars_mirror_the_english_marks():
    """Each Arabic bar ends where the English bar ends, measured from the other side."""
    def ends(svg):
        return sorted(round(float(w), 0) for w in re.findall(r'aria-roledescription="bar"[^>]*d="M[\d.]+,[\d.]+h([\d.]+)', svg))
    english = draw(EN["rank"][0].assign(area=list("ABCDEFGH")), "bar", labels=False)
    arabic = draw(EN["rank"][0].assign(area=list("ABCDEFGH")), "bar", labels=False, lang="ar")
    assert ends(english.svg) == ends(arabic.svg) and ends(english.svg)


def test_arabic_scatter_and_line_run_right_to_left():
    scatter = draw(AR["scatter"][0], "scatter", lang="ar").specification["layer"][-1]["encoding"]
    assert scatter["x"]["scale"]["reverse"] is True and scatter["y"]["axis"]["orient"] == "right"
    line = draw(AR["monthly"][0], "line", lang="ar").specification["layer"][0]["encoding"]
    assert line["x"]["scale"]["reverse"] is True and line["y"]["axis"]["orient"] == "right"


def test_numbers_left_to_right_switch():
    style = read_style(arabic_charts="numbers_left_to_right")
    scatter = draw(AR["scatter"][0], "scatter", lang="ar", style=style).specification["layer"][-1]["encoding"]
    assert scatter["x"]["scale"]["reverse"] is False and scatter["y"]["axis"]["orient"] == "left"


def test_arabic_panels_start_at_the_top_right():
    chart = draw(AR["scatter"][0], "scatter", lang="ar", panels=col("area", "ar"), size=(3, 2))
    first_row = chart.specification["vconcat"][0]["hconcat"]
    english = draw(EN["scatter"][0], "scatter", panels="area", size=(3, 2)).specification["vconcat"][0]["hconcat"]
    assert len(first_row) == len(english)
    assert first_row[-1]["title"]["anchor"] == "end"


def test_arabic_month_names():
    chart = draw(AR["monthly"][0], "line", lang="ar")
    assert re.search("يناير|يوليو|أبريل|أكتوبر", chart.svg)
    assert not re.search(r"\b(Jan|Jul|Apr|Oct)\b", chart.svg)


def test_no_view_writes_left_or_right_itself():
    import arrawi.charts.views
    folder = os.path.dirname(os.path.abspath(arrawi.charts.views.__file__))
    for name in os.listdir(folder):
        if name.endswith(".py"):
            text = open(os.path.join(folder, name), encoding="utf-8").read()
            assert not re.search(r"\"orient\": \"(left|right)\"", text), name


# ----------------------------------------------------------------------------------------------------------------------
# Plain refusals for options that do not fit
# ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("chart_type, options, words", [
    ("bar", {"bubble_size": "sales"}, "does not work on a bar"),
    ("scatter", {"percent": True}, "does not work on a scatter"),
    ("bar", {"shade": "area"}, "not a chart option"),
    ("bar", {"colour": "area"}, "For a colour for each group of area, write breakdown='area'"),
    ("radar", {}, "not a chart Arrawi draws"),
    ("bar", {"y": "district"}, "not a column of this result"),
    ("line", {"log": True}, None),
])
def test_refusals_are_one_plain_sentence(chart_type, options, words):
    table = EN["rank"][0] if chart_type != "line" else EN["monthly"][0]
    if words is None:
        assert draw(table, chart_type, **options)
        return
    with pytest.raises(ChartProblem, match=words):
        draw(table, chart_type, **options)


def test_other_names_are_accepted():
    assert draw(EN["rank"][0], "columns").plan.chart_type == "column"
    assert draw(EN["monthly_groups"][0], "multiline", breakdown="area").plan.chart_type == "line"
    assert draw(EN["rank"][0], "bar", breakdown=None).plan.chart_type == "bar"


# ----------------------------------------------------------------------------------------------------------------------
# Plan, redraw, code line, saving
# ----------------------------------------------------------------------------------------------------------------------
def test_redraw_changes_the_plan_without_a_model_and_keeps_the_columns():
    chart = draw(EN["rank"][0], "bar", highlight="Downtown")
    column = chart.redraw(chart_type="column")
    assert column.plan.chart_type == "column" and column.plan.x == "area" and column.plan.y == "sales"
    assert column.plan.highlight == "Downtown"
    pie = chart.redraw(chart_type="pie")
    assert pie.plan.x == "area" and pie.plan.y == "sales"


def test_swapping_x_and_y_turns_bars_into_columns():
    assert draw(EN["rank"][0], "bar", x="area", y="sales").plan.chart_type == "column"


def test_code_line_redraws_the_same_chart():
    chart = draw(EN["scatter"][0], "scatter", breakdown="status", panels="area", size=(3, 2))
    card = draw(EN["scatter"][0], size=(3, 2))
    again = eval(chart.code, {"card": card})
    assert again.plan.to_dict() == chart.plan.to_dict() or json.dumps(again.specification, default=str) == json.dumps(chart.specification, default=str)


def test_breakdown_and_panels_together():
    chart = draw(EN["scatter"][0], "scatter", breakdown="status", panels="area", size=(3, 2))
    assert "vconcat" in chart.specification and len(chart.key) == 3


def test_task_from_the_rule_file():
    assert draw(EN["rank"][0], task="cn.rank").plan.chart_type == "bar"
    assert draw(EN["shares_many"][0], task="c.shares").plan.chart_type == "bar"
    assert draw(EN["shares"][0], task="c.shares").plan.chart_type == "pie"
    with pytest.raises(ChartProblem, match="not in the chart rules"):
        draw(EN["rank"][0], task="cn.rnak")


def test_save_and_load(tmp_path):
    chart = draw(AR["rank"][0], "bar", lang="ar", highlight="مرسى دبي")
    path = chart.save(str(tmp_path / "card.json"))
    from arrawi.charts import Chart
    loaded = Chart.load(path)
    assert loaded.svg == chart.svg
    folder = chart.debug_dump(str(tmp_path / "dump"))
    assert {"table.csv", "chart.json", "chart.html", "vega-lite.json", "plan.txt"} <= set(os.listdir(folder))


def test_style_file_problems_are_sentences(tmp_path):
    path = tmp_path / "style.yaml"
    path.write_text("highlight_colour: #E8553A\nhighlite_colour: \"#000000\"\n", encoding="utf-8")
    style = read_style(str(path))
    assert style["highlight_colour"] == "#E8553A"
    assert any("quotes" in m for m in style.messages) and any("Did you mean" in m for m in style.messages)


# ----------------------------------------------------------------------------------------------------------------------
# The rule file and the registry agree
# ----------------------------------------------------------------------------------------------------------------------
def test_every_chart_name_has_a_view():
    assert set(CHART_TYPES) == set(VIEWS)


def test_every_chooser_view_is_drawn_or_listed_as_not_yet():
    for view in rules()["views"]:
        assert view in FROM_CHOOSER, f"{view} is in the rule file and not in choose.FROM_CHOOSER"
        if FROM_CHOOSER[view]:
            assert FROM_CHOOSER[view][0] in VIEWS


def test_every_task_draws_a_chart_name():
    for case in rules()["cases"]:
        for row in case.get("tasks", []):
            from arrawi.charts.choose import views_for_task
            assert views_for_task(row["task"])[0][0] in VIEWS


# ----------------------------------------------------------------------------------------------------------------------
# redraw(prompt=...), tested with recorded sample replies, not live model output
# ----------------------------------------------------------------------------------------------------------------------
from arrawi.charts.prompt import RecordedModel, form  # noqa: E402

RECORDED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recorded_replies.json")


def test_prompt_gives_the_same_chart_as_the_code_line():
    card = draw(EN["scatter"][0], size=(3, 2))
    chart = card.redraw(prompt="small multiple scatter of price against size, one panel per area, coloured by status", model=RecordedModel(RECORDED))
    assert chart.code == "card.redraw(chart_type='scatter', x='size_sqm', y='price', breakdown='status', panels='area')"
    again = eval(chart.code, {"card": card})
    assert again.svg == chart.svg


def test_prompt_options_keep_the_rest_of_the_plan():
    card = draw(EN["many"][0], "bar")
    chart = card.redraw(prompt="make it a column chart, top 5 only, with the rest as Other", model=RecordedModel(RECORDED))
    assert chart.plan.chart_type == "column" and ranked(chart)[-1] == "Other"


def test_prompt_for_a_chart_arrawi_does_not_have_is_a_plain_no():
    with pytest.raises(ChartProblem, match="no radar chart"):
        draw(EN["rank"][0]).redraw(prompt="show it as a radar chart", model=RecordedModel(RECORDED))


def test_prompt_needing_a_missing_column_suggests_a_requery():
    with pytest.raises(ChartProblem, match="requery"):
        draw(EN["scatter"][0]).redraw(prompt="price against number of bedrooms", model=RecordedModel(RECORDED))


def test_a_bad_reply_is_sent_back_once_and_then_refused():
    model = RecordedModel(RECORDED)
    chart = draw(EN["shares"][0], "bar").redraw(prompt="same chart in pie form please", model=model)
    assert chart.plan.chart_type == "pie" and model.calls["same chart in pie form please"] == 2
    with pytest.raises(ChartProblem, match="could not be turned into a chart"):
        draw(EN["scatter"][0]).redraw(prompt="colour the dots by district", model=RecordedModel(RECORDED))


def test_the_form_allows_only_arrawi_charts_and_the_cards_columns():
    schema = form(draw(EN["rank"][0]))
    assert set(schema["properties"]["chart_type"]["enum"]) - {""} == set(CHART_TYPES)
    assert set(schema["properties"]["breakdown"]["enum"]) - {""} == {"area", "sales"}
    assert schema["additionalProperties"] is False


def test_prompt_without_a_key_says_so():
    os.environ.pop("ANTHROPIC_API_KEY", None)
    with pytest.raises(ChartProblem, match="key|anthropic package"):
        draw(EN["rank"][0]).redraw(prompt="make it a column chart")


def test_arabic_prompt():
    chart = draw(AR["many"][0], lang="ar").redraw(prompt="رسم أعمدة لأعلى 5 مناطق", model=RecordedModel(RECORDED))
    assert len(ranked(chart)) == 5


# ----------------------------------------------------------------------------------------------------------------------
# Structure: one place for the model, one way to copy a chart, every chart name wired up
# ----------------------------------------------------------------------------------------------------------------------
def test_saved_chart_keeps_its_style_and_colours(tmp_path):
    from arrawi.charts import Chart, read_style
    style = read_style(highlight_colour="#123456")
    chart = draw(EN["rank"][0], "bar", style=style, colours={"Downtown": "#654321"})
    loaded = Chart.load(chart.save(str(tmp_path / "chart.json")))
    assert loaded.style["highlight_colour"] == "#123456" and loaded.plan.colours == {"Downtown": "#654321"}
    assert loaded.svg == chart.svg


def test_copy_keeps_style_colours_and_words():
    from arrawi.charts import read_style
    chart = draw(EN["rank"][0], "bar", style=read_style(highlight_colour="#123456"), colours={"Downtown": "#654321"}, title="T")
    bigger = chart.copy(size=(3, 2))
    assert bigger.plan.size == (3, 2) and bigger.style["highlight_colour"] == "#123456"
    assert bigger.plan.colours == {"Downtown": "#654321"} and "#654321" in bigger.svg and bigger.title == "T"


def test_every_chart_name_is_wired_up():
    """Adding a chart type: see "Adding a chart type" in the README. This test fails if a step is missed."""
    from arrawi.charts.plan import ACCEPTS
    from arrawi.charts.views import MISSING
    from arrawi.charts.choose import rules
    assert MISSING == []
    assert set(ACCEPTS) == set(CHART_TYPES)
    for name, module in VIEWS.items():
        assert hasattr(module, "fill") and hasattr(module, "prepare") and (hasattr(module, "spec") or hasattr(module, "html")), name
    from arrawi.charts.choose import FROM_CHOOSER
    drawn = [found[0] for found in FROM_CHOOSER.values() if found]
    assert set(drawn) <= set(CHART_TYPES), "FROM_CHOOSER names a chart that does not exist"
    named = {view for case in rules()["cases"] for row in case.get("tasks", []) for view in [row["view"]] + list(row.get("other_views") or [])}
    assert named <= set(FROM_CHOOSER), f"chart_rules.yaml names views missing from FROM_CHOOSER: {sorted(named - set(FROM_CHOOSER))}"


def test_charts_use_and_arrawi_use_are_one_setting():
    import arrawi
    from arrawi.charts import use as charts_use
    from arrawi.model import SETTINGS
    before = dict(SETTINGS)
    try:
        charts_use(model="some-model")
        assert arrawi.model.settings()["model"] == "some-model"
        with pytest.raises(arrawi.ArrawiProblem):
            charts_use(provider="nowhere")
    finally:
        SETTINGS.clear()
        SETTINGS.update(before)


def _walk(schema):
    yield schema
    for value in schema.values():
        if isinstance(value, dict):
            yield from _walk(value)
    for item in (schema.get("properties") or {}).values():
        yield from _walk(item)


def test_every_form_fits_the_model_services_rules():
    """Structured outputs allow at most 16 fields with two types, need additionalProperties false and every property required,
    and refuse some keywords. The recorded replies never send a form anywhere, so this test is the only guard."""
    from arrawi.prompts import analyst_form, documenter_form, writer_form
    forms = {"analyst": analyst_form(), "writer": writer_form(), "documenter": documenter_form(["a", "b"]),
             "redraw": form(draw(EN["scatter"][0]))}
    for name, schema in forms.items():
        nodes = list(_walk(schema))
        two_types = [n for n in nodes if isinstance(n.get("type"), list) or "anyOf" in n]
        assert len(two_types) <= 16, f"{name}: {len(two_types)} fields with two types"
        for node in nodes:
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False, name
                assert set(node.get("required", [])) == set(node.get("properties", {})), name
            assert not {"minimum", "maximum", "minLength", "maxLength", "oneOf", "not", "pattern"} & set(node), name


def test_redraw_reply_with_empty_values_and_other_capitals_is_understood():
    from arrawi.charts.prompt import _options
    chart = draw(EN["rank"][0])
    schema = form(chart)
    reply = {name: ("" if prop.get("type") == "string" else [] if prop.get("type") == "array" else 0 if prop.get("type") == "integer" else True)
             for name, prop in schema["properties"].items()}
    reply.update({"decimals": -1, "chart_type": "Column", "top": 3, "labels": "no", "trend": "keep", "ascending": "keep",
                  "other": "keep", "percent": "keep", "donut": "keep", "log": "keep", "from_zero": "keep"})
    assert _options(reply, chart) == {"chart_type": "column", "top": 3, "labels": False}


def test_highlight_on_a_scatter_says_what_it_needs():
    table = pd.DataFrame({"area": list("abcdef"), "size": [1, 2, 3, 4, 5, 6], "price": [2, 4, 5, 4, 5, 7]})
    with pytest.raises(ChartProblem, match="needs breakdown= or point_labels="):
        draw(table, "scatter", x="size", y="price", highlight="a")
    assert draw(table, "scatter", x="size", y="price", point_labels="area", highlight="a").plan.highlight == "a"


def test_scatter_panels_share_axes_and_start_level():
    random = np.random.default_rng(3)
    table = pd.DataFrame({"size": random.uniform(30, 200, 120), "group": np.repeat(list("abcd"), 30)})
    table["price"] = table["size"] * 9000 + random.normal(0, 50000, 120)
    chart = draw(table, "scatter", x="size", y="price", panels="group", size=(3, 1))
    pictures = [picture for row in chart.specification["vconcat"] for picture in row["hconcat"]]
    points = [picture["layer"][-1]["encoding"] for picture in pictures]
    assert len({json.dumps(e["x"]["scale"]["domain"]) + json.dumps(e["y"]["scale"]["domain"]) for e in points}) == 1    # one scale for all
    assert [e["y"]["axis"].get("labels", True) for e in points] == [True, False, False, False]                          # numbers on the left only
    assert all(e["x"]["axis"]["title"] == "size" for e in points)                                                      # a name under every bottom panel
    assert "titleAngle" not in points[0]["y"]["axis"] and all(p["title"]["fontWeight"] == 700 for p in pictures)       # level tops, bold names


def test_gridlines_off_takes_every_grid_line_away_and_keeps_an_axis_line():
    table = pd.DataFrame({"size": [1.0, 2, 3, 4, 5, 6], "price": [2.0, 4, 5, 4, 5, 7]})
    with_grid = json.dumps(draw(table, "scatter", x="size", y="price").specification)
    chart = draw(table, "scatter", x="size", y="price", gridlines=False)
    without = json.dumps(chart.specification)
    assert '"grid": true' in with_grid and '"grid": true' not in without and '"domain": true' in without
    assert "gridlines=False" in chart.code and "gridlines: off" in str(chart.plan)
    assert '"grid": true' in json.dumps(chart.redraw(gridlines=True).specification)
    with pytest.raises(ChartProblem, match="gridlines= does not work on a pie"):
        draw(pd.DataFrame({"a": ["x", "y"], "n": [1, 2]}), "pie", gridlines=False)


def test_grey_others_off_leaves_each_panel_with_its_own_points():
    random = np.random.default_rng(3)
    table = pd.DataFrame({"size": random.uniform(30, 200, 90), "price": random.uniform(1, 9, 90), "group": np.repeat(list("abc"), 30)})
    def layers(chart):
        return [len(picture["layer"]) for row in chart.specification["vconcat"] for picture in row["hconcat"]]
    shown = draw(table, "scatter", x="size", y="price", panels="group", size=(3, 1))
    hidden = shown.redraw(grey_others=False)
    assert layers(shown) == [2, 2, 2] and layers(hidden) == [1, 1, 1] and "grey_others=False" in hidden.code
    with pytest.raises(ChartProblem, match="grey_others= does not work on a bar"):
        draw(pd.DataFrame({"a": ["x", "y"], "n": [1, 2]}), "bar", grey_others=False)


# ---- a request in words that changes nothing, and saved pictures ----------------------------------------------------
def test_prompt_that_changes_nothing_says_so():
    from arrawi.charts.prompt import NothingChanged, form as prompt_form
    chart = draw(EN["rank"][0])
    empty = {}
    for name, field in prompt_form(chart)["properties"].items():
        empty[name] = True if name == "possible" else [] if field["type"] == "array" else \
            (-1 if name == "decimals" else 0) if field["type"] == "integer" else "keep" if field.get("enum") == ["keep", "yes", "no"] else ""
    with pytest.raises(NothingChanged, match="nothing changed.*reword.*requery"):
        chart.redraw(prompt="make the bars blue", model=lambda system, message, schema: dict(empty))
    again = chart.redraw(prompt="make the bars blue", top=3, model=lambda system, message, schema: dict(empty))   # typed options still count
    assert again.plan.top == 3
    same = chart.redraw(prompt="make this a bar chart", model=lambda system, message, schema: {**empty, "chart_type": chart.plan.chart_type})
    assert same.code == chart.code and same.plan.notes[0] == "The chart already is that way: nothing in the request changes it."


def test_saved_png_has_a_white_background(tmp_path):
    chart = draw(EN["rank"][0])
    path = chart.save(str(tmp_path / "chart.png"))
    import zlib
    raw = open(path, "rb").read()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    start = raw.index(b"IDAT") + 4
    length = int.from_bytes(raw[start - 8:start - 4], "big")
    first_row = zlib.decompressobj().decompress(raw[start:start + length], 64)
    assert first_row[1:5] == b"\xff\xff\xff\xff"                       # the first pixel: white, not see-through


def test_chart_is_not_saved_under_an_ending_it_cannot_write(tmp_path):
    chart = draw(EN["rank"][0])
    with pytest.raises(ChartProblem, match="not .jpg"):
        chart.save(str(tmp_path / "chart.jpg"))
    assert not os.path.exists(str(tmp_path / "chart.jpg"))


def test_panel_notes_write_one_figure_under_each_panel_name():
    table = pd.DataFrame({"area": ["A"] * 4 + ["B"] * 4, "status": ["Ready", "Ready", "Off-plan", "Off-plan"] * 2,
                          "size": [1, 2, 3, 4, 1, 2, 3, 4], "price": [10, 20, 30, 50, 100, 200, 300, 500]})
    chart = draw(table, "scatter", x="size", y="price", breakdown="status", panels="area", panel_notes=True, size=(3, 1))
    notes = {p["title"]["text"]: p["title"]["subtitle"] for row in chart.specification["vconcat"] for p in row["hconcat"]}
    assert notes == {"B": "Ready 150, Off-plan 400", "A": "Ready 15, Off-plan 40"}
    assert "panel_notes=True" in chart.code and "Under each panel name: the average of price." in chart.plan.notes
    plain = draw(table, "scatter", x="size", y="price", panels="area", panel_notes=True, size=(3, 1))
    assert [p["title"]["subtitle"] for p in plain.specification["vconcat"][0]["hconcat"]] == ["Average 275", "Average 28"]
    without = draw(table, "scatter", x="size", y="price", panels="area", size=(3, 1))
    assert "subtitle" not in without.specification["vconcat"][0]["hconcat"][0]["title"]


def test_panel_notes_on_lines_and_bars_and_where_they_do_not_fit():
    table = pd.DataFrame({"year": [2022, 2023, 2024] * 2, "area": ["A"] * 3 + ["B"] * 3, "sales": [1, 2, 3, 30, 20, 10]})
    line = draw(table.assign(year=pd.to_datetime(table["year"].astype(str) + "-01-01")), "line", x="year", y="sales", panels="area",
                panel_notes=True, size=(3, 1))
    assert [p["title"]["subtitle"] for p in line.specification["vconcat"][0]["hconcat"]] == ["2024: 10", "2024: 3"]
    column = draw(table.assign(year=table["year"].astype(str)), "column", x="year", y="sales", panels="area", panel_notes=True, size=(3, 1))
    assert [p["title"]["subtitle"] for p in column.specification["vconcat"][0]["hconcat"]] == ["Largest: 2022 30", "Largest: 2024 3"]
    with pytest.raises(ChartProblem, match="needs panels= as well"):
        draw(table, "scatter", x="year", y="sales", panel_notes=True)
    with pytest.raises(ChartProblem, match="panel_notes= does not work on a pie"):
        draw(pd.DataFrame({"a": ["x", "y"], "n": [1, 2]}), "pie", panel_notes=True)


def test_days_and_months_keep_their_own_order():
    from arrawi.charts.columns import natural_order
    assert natural_order(["Friday", "Monday", "Sunday", "Tuesday"]) == ["Monday", "Tuesday", "Friday", "Sunday"]
    assert natural_order(["Mar", "Jan", "Dec"]) == ["Jan", "Mar", "Dec"]
    assert natural_order(["الأحد", "الاثنين", "الجمعة"]) == ["الاثنين", "الجمعة", "الأحد"]
    assert natural_order(["Monday", "Creek Side"]) is None
    table = pd.DataFrame({"day": ["Friday", "Monday", "Sunday", "Tuesday"] * 2, "rooms": ["Studio"] * 4 + ["1 bedroom"] * 4,
                          "sales": [5, 9, 2, 7, 6, 8, 3, 4]})
    heatmap = draw(table, chart_type="heatmap", x="day", y="rooms", value="sales")
    across = heatmap.svg
    assert across.index(">Monday<") < across.index(">Tuesday<") < across.index(">Friday<") < across.index(">Sunday<")
    bars = draw(table[table["rooms"] == "Studio"][["day", "sales"]], chart_type="column")
    assert bars.svg.index(">Monday<") < bars.svg.index(">Friday<") < bars.svg.index(">Sunday<")


def test_log_axes_use_round_numbers_each_written_at_its_own_scale():
    table = pd.DataFrame({"size": [30.0, 60, 90, 150, 400], "price": [40_000.0, 300_000, 900_000, 4_000_000, 20_000_000]})
    chart = draw(table, "scatter", x="size", y="price", log=True)
    encoding = next(layer["encoding"] for layer in chart.specification["layer"] if "labelExpr" in layer["encoding"]["x"].get("axis", {}))
    x_axis, y_axis = encoding["x"]["axis"], encoding["y"]["axis"]
    assert x_axis["values"] == [50, 100, 200, 500] and "tickCount" not in x_axis          # no 70 and 90 running into each other
    assert set(y_axis["values"]) <= {50_000, 100_000, 200_000, 500_000, 1e6, 2e6, 5e6, 1e7, 2e7} and len(y_axis["values"]) >= 3
    assert "datum.value >= 1e+06" in y_axis["labelExpr"] and "'K'" in y_axis["labelExpr"]   # 500K and 2M, never 0M
    plain = draw(table, "scatter", x="size", y="price")
    assert "values" not in json.dumps(plain.specification["layer"][0]["encoding"]["y"]["axis"])
    from arrawi.charts.language import log_ticks
    assert log_ticks(1, 1e9, 5) == [1.0, 100.0, 1e4, 1e6, 1e8] and log_ticks(120, 180, 5) is None and log_ticks(0, 10, 5) is None


def test_colours_as_you_please_on_one_chart():
    table = pd.DataFrame({"area": ["A", "B", "C"], "sales": [3, 2, 1]})
    one = draw(table, "bar", x="sales", y="area", colour="teal")
    assert "#008080" in one.svg and "colour='#008080'" in one.code and one.style_changes() == {}
    marked = one.redraw(highlight="B", highlight_colour="#123")
    assert "#112233" in marked.svg and "#008080" in marked.svg                               # the rest keep the one colour
    named = draw(table, "column", x="area", y="sales", colours={"a": "orange", "C": "navy"})   # capitals do not matter
    assert "#FFA500" in named.svg and "#000080" in named.svg and named.redraw(top=2).plan.colours == {"a": "#FFA500", "C": "#000080"}
    assert "#FFA500" not in named.redraw(colours=None).svg
    groups = pd.DataFrame({"area": ["A", "A", "B", "B"], "status": ["Ready", "Off-plan"] * 2, "sales": [3, 2, 1, 4]})
    partial = draw(groups, "grouped_column", x="area", y="sales", breakdown="status", colours={"Ready": "teal"})
    assert dict((name, colour) for name, colour, _ in partial.key) == {"Off-plan": "#0072B2", "Ready": "#008080"}
    listed = draw(groups, "stacked_bar", x="sales", y="area", breakdown="status", colours=["black", "gold"])
    assert [colour for _, colour, _ in listed.key] == ["#000000", "#FFD700"]
    pie = draw(table, "pie", x="area", y="sales", colours={"B": "pink"})
    assert ("B  2", "#FFC0CB", "square") in [(n.split("  ")[0] + "  2", c, s) for n, c, s in pie.key if n.startswith("B")]


@pytest.mark.parametrize("options, words", [
    ({"colour": "banana"}, "is not a colour Arrawi knows"),
    ({"colour": "tael"}, 'Did you mean "teal"'),
    ({"colour": "red;'><script>"}, "is not a colour Arrawi knows"),
    ({"colours": "red"}, "takes names with their colours"),
    ({"colours": {"Z": "red"}}, "colours= names Z, which is not on this chart. The names here are A, B, C"),
    ({"highlight_colour": "red"}, "needs highlight= as well"),
])
def test_colour_mistakes_are_said_in_one_sentence(options, words):
    with pytest.raises(ChartProblem, match=words):
        draw(pd.DataFrame({"area": ["A", "B", "C"], "sales": [3, 2, 1]}), "bar", x="sales", y="area", **options)


def test_one_colour_is_refused_where_each_group_has_its_own():
    groups = pd.DataFrame({"area": ["A", "A", "B", "B"], "status": ["Ready", "Off-plan"] * 2, "sales": [3, 2, 1, 4]})
    with pytest.raises(ChartProblem, match="this chart has a colour for each group"):
        draw(groups, "dot", x="sales", y="area", breakdown="status", colour="red")
    with pytest.raises(ChartProblem, match="colours= does not work on a number chart"):
        draw(pd.DataFrame({"n": [5]}), "number", colours=["red"])
    with pytest.raises(ChartProblem, match="does not work on an interval chart"):
        draw(groups, "interval", panels="status")
    styled = draw(pd.DataFrame({"area": ["A", "B"], "sales": [3, 2]}), "bar", x="sales", y="area", highlight="A",
                  style={"highlight_colour": "#00AA00"})                                     # a few style lines, with no file
    assert styled.style.messages == [] and "#00AA00" in styled.svg


# ---------------------------------------------------------------------------------------------------------------------
# Maps

def _places():
    return pd.DataFrame({"place": ["a", "b", "c", "d"], "lat": [25.1, 25.2, 24.4, 24.9], "lng": [55.2, 55.3, 54.4, 55.0],
                         "spaces": [120, 40, 300, 75], "zone": ["north", "north", "south", "south"]})


def test_a_map_of_dots_is_drawn_from_a_longitude_and_a_latitude():
    chart = draw(_places(), "map")
    assert (chart.plan.x, chart.plan.y, chart.plan.value) == ("lng", "lat", "spaces")        # found from the names and values
    body = json.dumps(chart.specification)
    assert '"longitude"' in body and '"geoshape"' in body and any("Dot size: spaces" in note for note in chart.plan.notes)
    coloured = draw(_places(), "map", breakdown="zone")
    assert [name for name, _, _ in coloured.key] == ["north", "south"]
    renamed = _places().rename(columns={"lat": "a", "lng": "b"})                                # no name to go by: the documentation says
    with pytest.raises(ChartProblem, match="longitude and a latitude"):
        draw(renamed, "map")
    documented = draw(renamed, "map", documentation={"a": {"dataType": "latitude"}, "b": {"dataType": "longitude"}})
    assert (documented.plan.x, documented.plan.y) == ("b", "a")
    far = pd.DataFrame({"lat": [2500.0, 2600.0], "lng": [5500.0, 5600.0]})
    with pytest.raises(ChartProblem, match="longitude"):
        draw(far, "map", x="lng", y="lat")


def test_a_map_of_countries_finds_them_by_name_code_or_arabic_name():
    sales = pd.DataFrame({"country": ["United Arab Emirates", "KSA", "EG", "USA", "Côte d'Ivoire", "Atlantis"], "sales": [120, 300, 180, 900, 40, 5]})
    chart = draw(sales, "map")
    assert chart.plan.y == "country" and chart.plan.value == "sales"
    assert any("Not on the map (1): Atlantis" in note for note in chart.plan.notes)
    shaded = [f["properties"]["id"] for f in chart.specification["layer"][0]["data"]["values"] if f["properties"]["value"] is not None]
    assert sorted(shaded) == ["ARE", "CIV", "EGY", "SAU", "USA"]
    assert [label for label, _, _ in chart.key] == ["40", "900"]
    arabic = draw(pd.DataFrame({"الدولة": ["الإمارات", "السعودية", "عُمان", "البحرين"], "السكان": [9.4, 35.0, 4.5, 1.5]}), "map", lang="ar")
    assert arabic.plan.notes == [] and arabic.specification["projection"]["type"] == "mercator"      # a region: drawn close in
    with pytest.raises(ChartProblem, match="more than one row"):
        draw(pd.DataFrame({"country": ["Egypt", "EG"], "n": [1, 2]}), "map")
    with pytest.raises(ChartProblem, match="none of the names"):
        draw(pd.DataFrame({"country": ["Dubai", "Sharjah"], "n": [1, 2]}), "map")


def test_the_map_file_is_bundled_and_every_outline_is_usable():
    from arrawi.charts.views.maps import world
    features, names = world()
    assert len(features) > 200 and names["uae"] == "ARE" and names["bh"] == "BHR" and names["مصر"] == "EGY"
    for feature in features:
        for polygon in feature["geometry"]["coordinates"]:
            ring = polygon[0]
            assert sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) < 0, feature["id"]    # clockwise, or it would cover the world
