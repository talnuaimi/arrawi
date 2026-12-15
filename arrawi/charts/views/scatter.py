"""Scatter and bubble charts: one point per row, the explaining number across and the outcome up.

A breakdown gives each group a colour and a shape; panels give one small scatter per value, with every other point
in faint grey behind. About 1,000 points are drawn when there are more (a random sample within each group), and the
note says so. Highlighted points are drawn on top of that sample, all of them up to 1,000, so a highlight never
empties the other groups. The sample is only for drawing: r, the trend line and the averages under panel names
come from every row.
"""
import math

import numpy
import pandas as pd

from .. import language
from ..colours import SHAPES, group_colours, group_shapes
from ..language import NumberFormat
from ..layout import most_point_labels
from ..plan import ChartProblem
from .common import categories, check_highlight, default_order, flat_title, log_axis, need_column, need_kind, number_axis, numbers

NAMES = ["scatter", "bubble"]
PANELS = True


def fill(plan, table, kinds):
    used = {plan.breakdown, plan.panels, plan.point_labels}
    measures = [c for c in table.columns if kinds[c] == "N" and c not in used]
    if plan.x is None:
        plan.x = next((m for m in measures if m not in (plan.y, plan.bubble_size)), None)
    if plan.y is None:
        plan.y = next((m for m in measures if m not in (plan.x, plan.bubble_size)), None)
    if plan.chart_type == "bubble" and plan.bubble_size is None:
        plan.bubble_size = next((m for m in measures if m not in (plan.x, plan.y)), None)
    return plan


def prepare(plan, table, kinds, canvas):
    need_kind(table, kinds, plan.x, "x", ("N",), "numbers")
    need_kind(table, kinds, plan.y, "y", ("N",), "numbers")
    if plan.x == plan.y:
        raise ChartProblem("x= and y= are the same column. A scatter compares two different columns of numbers.")
    words = canvas.words
    frame = pd.DataFrame({"x": numbers(table, plan.x), "y": numbers(table, plan.y)}, index=table.index)
    if plan.chart_type == "bubble":
        if plan.bubble_size is None:
            raise ChartProblem("a bubble chart needs bubble_size=, a third column of numbers shown as bubble area.")
        need_kind(table, kinds, plan.bubble_size, "bubble_size", ("N",), "numbers")
        frame["size"] = numbers(table, plan.bubble_size)
        if (frame["size"].dropna() < 0).any():
            raise ChartProblem(f"bubble_size={plan.bubble_size!r} has values below zero, and an area cannot be negative.")
    if plan.breakdown:
        need_column(table, plan.breakdown, "breakdown")
        frame["group"] = categories(table, plan.breakdown, kinds, canvas.lang)[0]
    if plan.panels:
        frame["panel"] = categories(table, plan.panels, kinds, canvas.lang)[0]
    if plan.point_labels:
        need_column(table, plan.point_labels, "point_labels")
        frame["name"] = categories(table, plan.point_labels, kinds, canvas.lang)[0]
    total = len(frame)
    frame = frame.dropna(subset=["x", "y"] + (["size"] if "size" in frame else []))
    if len(frame) < total:
        plan.notes.append(words["dropped"].format(count=total - len(frame), s="" if total - len(frame) == 1 else "s"))
    if plan.log:
        positive = frame[(frame["x"] > 0) & (frame["y"] > 0)]
        if len(positive) < len(frame):
            gone = len(frame) - len(positive)
            plan.notes.append(("{n} rows at zero or below left out: a log scale has no place for them." if canvas.lang != "ar"
                               else "تُرك {n} صف عند الصفر أو أقل: المقياس اللوغاريتمي لا يتسع لها.").format(n=gone))
        frame = positive
    if len(frame) < 2:
        raise ChartProblem("a scatter needs at least two rows that have both numbers.")

    groups = []
    if "group" in frame:
        counts = frame["group"].value_counts().to_dict()
        groups = default_order(list(dict.fromkeys(frame["group"])), counts, kinds.get(plan.breakdown), documentation=canvas.documentation, column=plan.breakdown)
        if len(groups) > len(SHAPES) and not plan.highlight:
            raise ChartProblem(f"breakdown={plan.breakdown!r} has {len(groups)} groups, more than can be told apart. "
                               f"Use panels={plan.breakdown!r} for one small scatter each, or highlight= one group.")
    if plan.highlight is not None and not groups and "name" not in frame:
        raise ChartProblem("highlight= on a scatter picks a group or a named point, so it needs breakdown= or point_labels= as well, "
                           "for example breakdown=\"area\", highlight=\"Old Town\".")
    marked = check_highlight(plan, groups or list(dict.fromkeys(frame["name"])), "groups" if groups else "points") \
        if plan.highlight is not None else []

    # The correlation, from every row, before any sample
    if len(frame) >= 3 and frame["x"].nunique() > 1 and frame["y"].nunique() > 1:
        across, up = (numpy.log10(frame["x"]), numpy.log10(frame["y"])) if plan.log else (frame["x"], frame["y"])
        r = float(numpy.corrcoef(across, up)[0, 1])
        plan.notes.insert(0, words["correlation"].format(r=f"{r:.2f}", count=len(frame)))
    elif len(frame) < 3:
        plan.notes.insert(0, words["few_rows"].format(count=len(frame), s="" if len(frame) == 1 else "s"))
    else:
        plan.notes.insert(0, words["no_correlation"].format(count=len(frame)))

    # Figures in words and the trend line come from every row. Only the points that are drawn are a sample.
    frame["marked"] = (frame["group"].isin(marked) if groups else frame["name"].isin(marked)) if marked else False
    figures, fits = _panel_figures(frame, groups), (_fits(frame, plan.log) if plan.trend else {})
    if plan.trend and plan.log:
        plan.notes.append("The trend line is fitted on the log values, as r is." if canvas.lang != "ar"
                          else "خط الاتجاه محسوب على القيم اللوغاريتمية، وكذلك r.")
    most = int(canvas.style["most_points"])
    if len(frame) > most:
        every = int(frame["marked"].sum())
        frame = _sample(frame, most)
        whole = 0 < every == int(frame["marked"].sum()) < len(frame)        # every highlighted point is there, the others are a sample
        plan.notes.append(words["sample_highlight" if whole else "sample"].format(shown=len(frame), total=total))

    canvas.fmt = NumberFormat(frame["y"], canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    frame.attrs["x_fmt"] = NumberFormat(frame["x"], canvas.lang, _x_unit(canvas, plan), None, canvas.short, canvas.style.thousands_letter)
    frame.attrs.update(panel_figures=figures, fits=fits)
    frame = frame.sort_values("marked", kind="stable")             # highlighted points are drawn last, on top
    if plan.point_labels:
        frame["show_name"] = _names_to_show(plan, frame, canvas, marked)
        shown_count = int(frame["show_name"].sum())
        if shown_count < frame["name"].nunique():
            plan.notes.append(words["names_shown"].format(shown=shown_count))
    frame.attrs.update(groups=groups, marked=marked)
    if groups:
        frame.attrs["key_names"] = groups
    if plan.from_zero is None:
        plan.from_zero = False
    return frame


def _sample(frame, most):
    """The points to draw when there are too many, the same every time. The other points are drawn at the share the
    limit allows for the whole chart (1,000 of 3,000 is a third), within each group and panel, and every group keeps
    at least one point, so none drops out of the picture. Every highlighted point is drawn on top of that, up to the
    limit; beyond it the highlighted points are a random sample too. So a highlight never takes the others' room."""
    marked = numpy.asarray(frame["marked"], dtype=bool)
    share = min(1.0, most / len(frame))
    random = numpy.random.RandomState(1)
    kept = marked.copy()
    chosen = numpy.flatnonzero(marked)
    if len(chosen) > most:
        kept[:] = False
        kept[random.choice(chosen, size=most, replace=False)] = True
    rest = numpy.flatnonzero(~marked)
    if len(rest):
        keys = [k for k in ("panel", "group") if k in frame]
        parts = frame.iloc[rest].groupby(keys, sort=False).indices.values() if keys else [numpy.arange(len(rest))]
        for positions in parts:
            count = min(len(positions), max(1, int(round(len(positions) * share))))
            kept[rest[random.choice(positions, size=count, replace=False)]] = True
    return frame[kept]


def _panel_figures(frame, groups):
    """The average of y for each panel, and for each group in it, from every row (never from the drawn sample)."""
    if "panel" not in frame:
        return {}
    figures = {}
    for name, part in frame.groupby("panel", sort=False):
        by_group = part.groupby("group", sort=False)["y"].mean() if groups else {}
        figures[name] = {"all": float(part["y"].mean()), "groups": {g: float(by_group[g]) for g in groups if g in by_group}}
    return figures


def _fits(frame, log):
    """The straight line that fits the points best, for each panel (or the whole chart), from every row:
    {panel: [(x, y), (x, y)]}, its two ends. On a log scale the line is fitted on the log values."""
    fits = {}
    for name, part in (frame.groupby("panel", sort=False) if "panel" in frame else [(None, frame)]):
        across, up = (numpy.log10(part["x"]), numpy.log10(part["y"])) if log else (part["x"], part["y"])
        if len(part) < 3 or across.nunique() < 2:
            continue
        across, up = across.astype(float), up.astype(float)
        middle, spread = float(across.mean()), float(across.std()) or 1.0      # fitted around the middle, so very large x values fit as well
        slope, start = numpy.polyfit((across - middle) / spread, up, 1)
        ends = [float(across.min()), float(across.max())]
        line = [(x, start + slope * (x - middle) / spread) for x in ends]
        fits[name] = [(10 ** x, 10 ** y) for x, y in line] if log else line
    return fits


def _names_to_show(plan, frame, canvas, marked):
    """Names on the highlighted points and the largest ones, as many as the card has room for."""
    limit = most_point_labels(canvas.size)
    ranking = frame["size"] if "size" in frame else frame["y"]
    chosen = set(frame.index[frame["marked"]]) if marked else set()
    for index in ranking.sort_values(ascending=False).index:
        if len(chosen) >= limit:
            break
        chosen.add(index)
    return frame.index.isin(list(chosen))


def _x_unit(canvas, plan):
    """The unit of the column across: its own (a rate across keeps its %), never the one given for the numbers up."""
    entry = (canvas.documentation or {}).get(plan.x) if isinstance(plan.x, str) else None
    unit = entry.get("unit") if isinstance(entry, dict) else None
    return unit if isinstance(unit, str) and unit.count("{}") == 1 and "unit" not in (plan.given or []) else None


def domains(plan, frame, canvas):
    def padded(values):
        low, high = float(values.min()), float(values.max())
        if plan.log:
            return [low / 1.25, high * 1.25]
        if plan.from_zero:
            low, high = min(0.0, low), max(0.0, high)
        spread = (high - low) or abs(high) or 1
        return [low - spread * 0.04 if not (plan.from_zero and low == 0) else low, high + spread * 0.04]
    shared = {"x": padded(frame["x"]), "y": padded(frame["y"])}
    if "size" in frame:
        shared["size"] = [0, float(frame["size"].max()) or 1]
    return shared


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    shared = canvas.shared or domains(plan, frame, canvas)
    groups, marked = frame.attrs["groups"], frame.attrs["marked"]
    x_fmt = frame.attrs["x_fmt"]

    def scale(name):
        found = {"domain": shared[name], "nice": False, "zero": False}
        if plan.log:
            found["type"] = "log"
        if name == "x":
            found["reverse"] = d.reverse_numbers
        return found

    y_side = d.number_axis_side
    x_axis = {"title": plan.x_title or str(plan.x).replace("_", " "), "tickCount": 5, "labelExpr": x_fmt.axis_expression(), "grid": True,
              "gridColor": style["grid_line_colour"], "labelFlush": True, "labelOverlap": True}
    y_axis = number_axis(canvas, y_side, title=plan.y_title or str(plan.y).replace("_", " "), count=5 if canvas.height > 160 else 3)
    if canvas.show_y_axis and not canvas.in_panel:
        flat_title(y_axis, y_side)                                  # in panels the name runs up the axis, so every panel starts level
    if not canvas.show_x_axis:
        x_axis.update({"labels": False, "title": None})
    if canvas.in_panel:
        x_axis["tickCount"] = 3
    if plan.log:
        log_axis(x_axis, x_fmt, shared["x"], canvas.width, 48)
        log_axis(y_axis, canvas.fmt, shared["y"], canvas.height, 26)
    encoding = {"x": {"field": "x", "type": "quantitative", "scale": scale("x"), "axis": x_axis},
                "y": {"field": "y", "type": "quantitative", "scale": scale("y"), "axis": y_axis}}
    count = len(frame)
    point = {"type": "point", "filled": True, "opacity": float(style["dot_opacity"]) if count > 30 else min(0.85, float(style["dot_opacity"]) + 0.2),
             "size": 46 if count <= 300 else 26 if count <= 700 else 16, "strokeWidth": 0}
    if groups:
        colours = group_colours(groups, style, marked or None, fixed=canvas.colours)
        shapes = group_shapes(groups)
        encoding["color"] = {"field": "group", "type": "nominal", "scale": {"domain": list(colours), "range": list(colours.values())}, "legend": None}
        encoding["shape"] = {"field": "group", "type": "nominal", "scale": {"domain": list(shapes), "range": list(shapes.values())}, "legend": None}
        point["size"] = point["size"] * 1.4                          # shapes are read better a little larger
        canvas.key = [(g, colours[g], "circle") for g in groups]
    elif marked:
        encoding["color"] = {"condition": {"test": "datum.marked", "value": style["highlight_colour"]}, "value": style.get("single_colour") or style["greys"][1]}
    else:
        point["color"] = style.get("single_colour") or style["greys"][1]
    if "size" in frame:
        top = shared["size"][1]
        biggest = max(120, min(canvas.width, canvas.height) ** 2 / 40)
        encoding["size"] = {"field": "size", "type": "quantitative", "scale": {"domain": [0, top], "range": [0, biggest], "zero": True}, "legend": None}
        point["opacity"] = 0.55
        point["stroke"] = style["card_background"]
        point["strokeWidth"] = 0.75
    layers = []
    if canvas.in_panel and canvas.context is not None and len(canvas.context):
        faint = canvas.context[["x", "y"]].to_dict("records")
        layers.append({"data": {"values": faint}, "mark": {"type": "point", "filled": True, "size": point["size"] * 0.7, "color": style["faint_colour"], "opacity": 1},
                       "encoding": {"x": encoding["x"], "y": encoding["y"]}})
    rows = frame.to_dict("records")
    layers.append({"mark": point, "encoding": encoding})
    fit = frame.attrs.get("fits", {}).get(frame["panel"].iloc[0] if "panel" in frame and len(frame) else None)
    if plan.trend and fit:
        layers.append({"data": {"values": [{"x": x, "y": y} for x, y in fit]},
                       "mark": {"type": "line", "color": style["text_colour"], "strokeWidth": 1.5, "strokeDash": [5, 4], "clip": True},
                       "encoding": {"x": {"field": "x", "type": "quantitative", "scale": scale("x")}, "y": {"field": "y", "type": "quantitative", "scale": scale("y")}}})
    if "name" in frame:
        names = frame[frame["show_name"]].copy()
        if len(names):
            placed = _place_names(names, shared, canvas, plan)
            for align, dx in (("left", 8), ("right", -8)):
                side = [p for p in placed if p["align"] == align]
                if side:
                    layers.append({"data": {"values": side}, "mark": {"type": "text", "baseline": "middle", "align": align, "dx": dx,
                                                                      "fontSize": style.px("axis_label_size"), "fontWeight": 500, "color": style["text_colour"]},
                                   "encoding": {"x": encoding["x"], "y": encoding["y"], "text": {"field": "name", "type": "nominal"}}})
    return {"width": canvas.width, "height": canvas.height, "data": {"values": rows}, "layer": layers}


def _place_names(names, shared, canvas, plan):
    """Each name beside its point, on the side with room, skipping names that would sit on another name."""
    size = canvas.style.px("axis_label_size")
    d = canvas.direction

    def position(value, low, high, length, reverse=False, log=False):
        if log:
            value, low, high = math.log10(value), math.log10(low), math.log10(high)
        share = (value - low) / ((high - low) or 1)
        return (1 - share if reverse else share) * length

    boxes, placed = [], []
    for _, row in names.sort_values("marked", ascending=False).iterrows():
        px = position(row["x"], *shared["x"], canvas.width, d.reverse_numbers, plan.log)
        py = canvas.height - position(row["y"], *shared["y"], canvas.height, False, plan.log)
        width = len(language.plain(row["name"])) * size * 0.58 + 4
        for side in ((1, -1) if not d.rtl else (-1, 1)):
            left = px + 8 if side > 0 else px - 8 - width
            box = (left, py - size * 0.7, left + width, py + size * 0.7)
            inside = box[0] >= -2 and box[2] <= canvas.width + 2
            clash = any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in boxes)
            if inside and not clash:
                boxes.append(box)
                placed.append({"x": row["x"], "y": row["y"], "name": row["name"], "align": "left" if side > 0 else "right", "dx": 8 * side})
                break
    return placed
