"""Histogram: how the values of one number column are spread. Each bar counts the rows in one band; the note gives the band width."""
import math

import numpy
import pandas as pd

from ..language import NumberFormat
from ..plan import ChartProblem
from .common import need_kind, number_axis, numbers

NAMES = ["histogram"]
PANELS = False
UNFIT = "the numbers are too large, or too close together for how large they are, to be put in that many bands. Leave bins= and log= out, or draw a table."


def fill(plan, table, kinds):
    if plan.x is None:
        plan.x = next((c for c in table.columns if kinds[c] == "N"), None)
    return plan


def _edges(values, bins):
    """The bands, or a sentence when the numbers are too large and too close together for that many."""
    try:
        return numpy.histogram_bin_edges(values, bins)
    except ValueError as problem:
        raise ChartProblem(UNFIT) from problem


def prepare(plan, table, kinds, canvas):
    need_kind(table, kinds, plan.x, "x", ("N",), "numbers")
    if plan.bins is not None and plan.bin_width is not None:
        raise ChartProblem("bins= and bin_width= both set the bands. Give one of them, or neither.")
    for option in ("bins", "bin_width"):
        amount = getattr(plan, option)
        if amount is not None and not (isinstance(amount, (int, float)) and amount > 0):
            raise ChartProblem(f"{option}={amount!r} has to be a number above 0.")
    words = canvas.words
    values = numbers(table, plan.x)
    empty = int(values.isna().sum())
    values = values.dropna()
    if empty:
        plan.notes.append(words["dropped"].format(count=empty, s="" if empty == 1 else "s"))
    if plan.log:
        if (values <= 0).any():
            plan.notes.append(("{n} values at zero or below left out of the log scale." if canvas.lang != "ar"
                               else "تُركت {n} قيمة عند الصفر أو أقل.").format(n=int((values <= 0).sum())))
        values = values[values > 0]
    if values.empty:
        raise ChartProblem(f"{plan.x!r} has no numbers to count.")
    low, high = float(values.min()), float(values.max())
    if plan.log:
        if plan.bin_width:
            raise ChartProblem("log=True makes bands that widen as the numbers grow, so bin_width= cannot be used with it. Use bins=.")
        edges = numpy.geomspace(low, high if high > low else low * 10, int(plan.bins or 20) + 1)
        if not (numpy.diff(edges) > 0).all():
            raise ChartProblem(UNFIT)
    elif plan.bin_width:
        start = math.floor(low / plan.bin_width) * plan.bin_width
        count = max(1, math.ceil((high - start) / plan.bin_width) + (1 if high == start + math.ceil((high - start) / plan.bin_width) * plan.bin_width else 0))
        if count > 200:
            raise ChartProblem(f"bin_width={plan.bin_width:g} would make {count:,} bands. Choose a wider band.")
        edges = [start + i * plan.bin_width for i in range(count + 1)]
    elif plan.bins:
        edges = _edges(values, int(plan.bins))
    elif low == high:
        around = max(0.5, abs(low) * 1e-9)                  # half a unit is lost beside a very large number
        edges = [low - around, high + around]
    else:
        edges = _edges(values, "auto" if len(values) < 200000 else "sturges")
        most = max(5, min(40, int(canvas.width // 14)))
        if not 5 <= len(edges) - 1 <= most:
            edges = _edges(values, min(most, max(5, len(edges) - 1)))
    counts, edges = numpy.histogram(values, bins=edges)
    frame = pd.DataFrame({"start": edges[:-1].astype(float), "end": edges[1:].astype(float), "count": counts.astype(int)})
    highlight = plan.highlight
    if isinstance(highlight, (list, tuple)) and len(highlight) == 2:
        marked_from, marked_to = float(highlight[0]), float(highlight[1])
    elif highlight is not None:
        try:
            marked_from = marked_to = float(highlight)
        except (TypeError, ValueError):
            raise ChartProblem(f"highlight= on a histogram is a number, or (from, to), and {highlight!r} is neither.")
    else:
        marked_from, marked_to = math.inf, -math.inf
    frame["marked"] = (frame["start"] <= marked_to) & ((frame["end"] > marked_from) | ((frame.index == len(frame) - 1) & (frame["end"] >= marked_from)))
    canvas.fmt = NumberFormat(frame["count"], canvas.lang, None, None, canvas.short, canvas.style.thousands_letter)
    frame.attrs["x_fmt"] = NumberFormat(list(frame["start"]) + list(frame["end"]), canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    if not plan.log:
        width = frame["end"].iloc[0] - frame["start"].iloc[0]
        plan.notes.append(words["bins"].format(width=frame.attrs["x_fmt"].text(width).replace("‏", "")))
    return frame


def domains(plan, frame, canvas):
    return {}


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    x_fmt = frame.attrs["x_fmt"]
    x = {"field": "start", "type": "quantitative", "bin": {"binned": True}, "scale": {"type": "log"} if plan.log else {"zero": False, "nice": False},
         "axis": {"title": plan.x_title or str(plan.x).replace("_", " "), "grid": False, "tickCount": 6, "labelFlush": True, "labelOverlap": True,
                  "labelExpr": x_fmt.axis_expression()}}
    x["scale"]["reverse"] = d.reverse_numbers
    if plan.log and len(frame) > 1:
        from .common import log_axis
        log_axis(x["axis"], x_fmt, [float(frame["start"].min()), float(frame["end"].max())], canvas.width, 48)
    if len(frame) == 1:                                             # every value the same: one bar, one number under it
        x["axis"]["values"] = [(frame["start"].iloc[0] + frame["end"].iloc[0]) / 2]
    y_axis = number_axis(canvas, d.number_axis_side, title=plan.y_title, count=4)
    colour = {"condition": {"test": "datum.marked", "value": style["highlight_colour"]}, "value": style["neutral_colour"]}
    return {"width": canvas.width, "height": canvas.height, "data": {"values": frame.to_dict("records")},
            "mark": {"type": "bar", "binSpacing": 1},
            "encoding": {"x": x, "x2": {"field": "end"}, "y": {"field": "count", "type": "quantitative", "axis": y_axis}, "color": colour}}
