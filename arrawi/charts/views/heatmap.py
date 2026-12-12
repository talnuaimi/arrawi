"""Heatmap: a grid of cells, one shade per value on one scale. labels=True prints each value in its cell (a labeled heatmap).

Time, or an ordered category, goes across; otherwise the column with fewer values goes across. An empty cell stays empty, not zero.
"""
import math
import re

import pandas as pd

from .. import language
from ..colours import at_value, ink_on
from ..columns import as_dates, natural_order
from ..language import NumberFormat
from ..plan import ChartProblem
from .common import categories, check_unique, documented_order, need_kind, numbers

NAMES = ["heatmap"]
PANELS = False


def fill(plan, table, kinds):
    names = [c for c in table.columns if kinds[c] in ("C", "T")]
    if plan.value is None:
        plan.value = next((c for c in table.columns if kinds[c] == "N"), None)
    if plan.x is None or plan.y is None:
        rest = [c for c in names if c not in (plan.x, plan.y)]
        if plan.x is None and plan.y is None and len(rest) >= 2:
            first, second = rest[0], rest[1]
            timed = [c for c in (first, second) if kinds[c] == "T"]
            if timed:
                plan.x = timed[0]
                plan.y = second if timed[0] == first else first
            elif table[second].nunique() < table[first].nunique():
                plan.x, plan.y = second, first
            else:
                plan.x, plan.y = first, second
        elif plan.x is None and rest:
            plan.x = rest[0]
        elif plan.y is None and rest:
            plan.y = rest[0]
    return plan


def _order(table, column, kinds, names, documentation):
    if kinds[column] == "T":
        dates = as_dates(column, table[column])
        return list(dict.fromkeys(names[dates.sort_values(kind="stable").index]))
    found = list(dict.fromkeys(names))
    documented = documented_order(documentation, column)
    if documented:
        lookup = {language.plain(n): n for n in found}
        return [lookup[o] for o in documented if o in lookup] + [n for n in found if language.plain(n) not in documented]
    natural = natural_order([language.plain(n) for n in found])
    if natural:
        lookup = {language.plain(n): n for n in found}
        return [lookup[n] for n in natural]
    return found


def prepare(plan, table, kinds, canvas):
    need_kind(table, kinds, plan.x, "x", ("C", "T"), "names or dates")
    need_kind(table, kinds, plan.y, "y", ("C", "T"), "names or dates")
    need_kind(table, kinds, plan.value, "value", ("N",), "numbers")
    if plan.x == plan.y:
        raise ChartProblem("x= and y= are the same column. A heatmap needs one column across and a different one down.")
    words = canvas.words
    across, down = categories(table, plan.x, kinds, canvas.lang)[0], categories(table, plan.y, kinds, canvas.lang)[0]
    frame = pd.DataFrame({"across": across, "down": down, "value": numbers(table, plan.value)})
    check_unique(frame, ["across", "down"], [plan.x, plan.y])
    across_order = _order(table, plan.x, kinds, across, canvas.documentation)
    down_order = _order(table, plan.y, kinds, down, canvas.documentation)
    if kinds[plan.y] != "T" and not documented_order(canvas.documentation, plan.y) and not natural_order([language.plain(n) for n in down_order]):
        totals = frame.groupby("down")["value"].sum()
        down_order = sorted(down_order, key=lambda n: (-float(totals.get(n, 0)), language.plain(n)))
    frame = frame.dropna(subset=["value"])
    if frame.empty:
        raise ChartProblem(f"{plan.value!r} has no values to draw: every cell is empty.")
    if plan.log:
        if (frame["value"] <= 0).any():
            raise ChartProblem("a log colour scale has no place for zero or below, and some cells are zero or below. Leave log= out.")
    most_across = max(3, int((canvas.width - 90) // 26))
    most_down = max(3, int((canvas.height - 24) // 16))
    if len(across_order) > most_across:
        plan.notes.append(("Last {shown} of {total} across shown." if kinds[plan.x] == "T" else words["top"]).format(shown=most_across, total=len(across_order))
                          if canvas.lang != "ar" else f"يظهر {most_across} من {len(across_order)} أفقيًا.")
        across_order = across_order[-most_across:] if kinds[plan.x] == "T" else across_order[:most_across]
    if len(down_order) > most_down:
        plan.notes.append(words["top"].format(shown=most_down, total=len(down_order)))
        down_order = down_order[:most_down]
    frame = frame[frame["across"].isin(across_order) & frame["down"].isin(down_order)]
    canvas.fmt = NumberFormat(frame["value"], canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    in_cells = canvas.fmt
    if plan.unit and re.search(r"[^\W\d_]", str(plan.unit).replace("{}", "")):      # a word ("{} sales", "AED {}"): said once in the key
        in_cells = NumberFormat(frame["value"], canvas.lang, None, plan.decimals, canvas.short, canvas.style.thousands_letter)
    frame["label"] = [in_cells.text(v) for v in frame["value"]]
    cell_width = (canvas.width - 90) / max(1, len(across_order))
    cell_height = (canvas.height - 24) / max(1, len(down_order))
    widest = max(len(language.plain(t)) for t in frame["label"]) * canvas.style.px("axis_label_size") * 0.6 + 4
    if plan.labels is None:
        plan.labels = cell_width >= widest and cell_height >= canvas.style.px("axis_label_size") + 4
    low, high = float(frame["value"].min()), float(frame["value"].max())
    colours = canvas.style["heatmap_colours"]
    frame.attrs.update(across=across_order, down=down_order)
    return frame


def domains(plan, frame, canvas):
    return {}


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    low, high = float(frame["value"].min()), float(frame["value"].max())
    colours = style["heatmap_colours"]
    steps = len(colours) - 1
    if plan.log:
        stops = [low * (high / low) ** (i / steps) for i in range(steps + 1)] if high > low else [low] * (steps + 1)
        scale = {"type": "log", "domain": stops, "range": colours}
    else:
        stops = [low + (high - low) * i / steps for i in range(steps + 1)] if high > low else [low - 1, low, low + 1][:steps + 1]
        scale = {"type": "linear", "domain": stops, "range": colours}
    if plan.log and high > low:                                       # the text on each cell: white or dark, from the cell's own colour
        place = [math.log(v) if v > 0 else math.log(low) for v in frame["value"]]
        frame["ink"] = [ink_on(at_value([math.log(s) for s in stops], colours, v)) for v in place]
    else:
        frame["ink"] = [ink_on(at_value(stops, colours, v)) for v in frame["value"]]
    across = frame.attrs["across"]
    x = {"field": "across", "type": "ordinal", "sort": list(reversed(across)) if d.reverse_categories else across,
         "axis": {"title": plan.x_title, "labelAngle": 0, "labelOverlap": "greedy", "orient": "top", "labelColor": style["text_colour"],
                  "labelLimit": round(max(30, (canvas.width - 90) / max(1, len(across)) * 1.6))}}
    y = {"field": "down", "type": "ordinal", "sort": frame.attrs["down"],
         "axis": {"title": plan.y_title, "orient": d.name_side, "labelColor": style["text_colour"], "labelLimit": round(min(200, canvas.width * 0.3))}}
    layers = [{"mark": {"type": "rect", "stroke": style["card_background"], "strokeWidth": 1.5},
               "encoding": {"x": x, "y": y, "color": {"field": "value", "type": "quantitative", "scale": scale, "legend": None}}}]
    if plan.labels:
        for ink in ("#FFFFFF", "#1A1A1A"):                          # one layer per text colour: the colour is the mark's own
            layers.append({"transform": [{"filter": f"datum.ink === '{ink}'"}],
                           "mark": {"type": "text", "baseline": "middle", "fontSize": style.px("axis_label_size"), "fontWeight": 500, "color": ink},
                           "encoding": {"x": x, "y": y, "text": {"field": "label", "type": "nominal"}}})
    canvas.key = [(f"{language.plain(canvas.fmt.text(low))}", colours[0], "square"), (f"{language.plain(canvas.fmt.text(high))}", colours[-1], "square")]
    return {"width": canvas.width, "height": canvas.height, "data": {"values": frame.to_dict("records")}, "layer": layers}
