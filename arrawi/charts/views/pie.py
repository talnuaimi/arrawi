"""Pie: shares of one complete whole, five slices or fewer, every part zero or more. donut=True leaves a hole.

More slices than the style allows are kept as the largest ones plus one "Other" slice, so the pie still adds up to the whole.
"""
import math

import pandas as pd

from .. import language
from ..colours import fixed_colour, group_colours, ink_on
from ..language import NumberFormat
from ..plan import ChartProblem
from .common import apply_sort, categories, check_highlight, check_unique, need_kind, numbers, rest_name

NAMES = ["pie"]
PANELS = False


def fill(plan, table, kinds):
    if plan.x is None:
        plan.x = next((c for c in table.columns if kinds[c] in ("C", "T")), None)
    if plan.y is None:
        plan.y = next((c for c in table.columns if kinds[c] == "N"), None)
    return plan


def prepare(plan, table, kinds, canvas):
    need_kind(table, kinds, plan.x, "x", ("C", "T"), "the names of the slices")
    need_kind(table, kinds, plan.y, "y", ("N",), "the size of each slice")
    words = canvas.words
    frame = pd.DataFrame(index=table.index)
    frame["cat"] = categories(table, plan.x, kinds, canvas.lang)[0]
    frame["value"] = numbers(table, plan.y)
    empty = int(frame["value"].isna().sum())
    frame = frame.dropna(subset=["value"])
    if empty:
        plan.notes.append(words["dropped"].format(count=empty, s="" if empty == 1 else "s"))
    check_unique(frame, ["cat"], [plan.x])
    if (frame["value"] < 0).any():
        raise ChartProblem("a pie shows parts of one whole, so every part must be zero or more, and some are below zero. Use a bar chart.")
    if frame["value"].sum() <= 0:
        raise ChartProblem("the slices add up to zero, so there is no whole to divide. Use a bar chart.")
    totals = dict(zip(frame["cat"], frame["value"]))
    names = list(frame["cat"])
    rest_called = None
    order = apply_sort(plan, names, totals, kinds[plan.x], plan.y, plan.x, canvas.documentation, table_order=names)
    wanted = check_highlight(plan, order, "slices")
    most = plan.top if plan.top is not None else int(canvas.style["most_pie_slices"])
    if len(order) > most:
        if "other" in plan.given and not plan.other:
            raise ChartProblem(f"a pie with {len(order)} slices hides the small ones. Use other=True to add them up into one slice, or a bar chart.")
        entry = (canvas.documentation or {}).get(plan.y)
        if isinstance(entry, dict) and entry.get("adds_up") is False:
            raise ChartProblem(f"a pie with {len(order)} slices adds the small ones together, and {plan.y!r} is an average, a middle or highest value, a "
                               "rate or a count of different things: those do not add up. Use a bar chart.")
        keep = max(1, most - 1) if plan.top is None else most
        biggest = (wanted + [n for n in sorted(names, key=lambda n: -totals[n]) if n not in wanted])[:max(keep, len(wanted))]   # a highlighted slice is always kept
        rest = frame[~frame["cat"].isin(biggest)]
        other = rest_called = rest_name(words, names)
        frame = pd.concat([frame[frame["cat"].isin(biggest)], pd.DataFrame({"cat": [other], "value": [rest["value"].sum()]})], ignore_index=True)
        order = [n for n in order if n in biggest] + [other]
        plan.notes.append(f"{language.plain(other)}: {len(rest)} " + ("smaller slices added together." if canvas.lang != "ar" else "شرائح أصغر مجموعة معًا."))
    from ..choose import not_parts
    if not_parts(plan.y, canvas.documentation):
        plan.notes.append(f"Check this pie: {language.plain(str(plan.y))} looks like an average, a rate or a count of different things, and those are not parts of a whole. "
                          "A bar chart compares them." if canvas.lang != "ar" else
                          f"راجع هذا الرسم: {language.plain(str(plan.y))} متوسط أو معدل أو عدد لقيم مختلفة، وليست هذه أجزاء من كل. الأعمدة أنسب للمقارنة.")
    total = frame["value"].sum()
    frame["share"] = frame["value"] / total * 100
    canvas.fmt = NumberFormat(frame["share"], canvas.lang, "{}%", 0 if plan.decimals is None else plan.decimals, short=False)
    frame["label"] = [canvas.fmt.text(v) for v in frame["share"]]
    marked = check_highlight(plan, order, "slices")
    frame["marked"] = frame["cat"].isin(marked) if marked else False
    frame["position"] = frame["cat"].map({n: i for i, n in enumerate(order)})
    frame = frame.sort_values("position")
    if plan.labels is None:
        plan.labels = True
    frame.attrs.update(order=order, marked=marked, key_names=order, rest=rest_called)
    return frame


SMALLEST_LABELLED = 6     # a slice under this share (in percent) is too thin for a label inside it; the key still gives it


def _ink(colour):
    return ink_on(colour)


def domains(plan, frame, canvas):
    return {}


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    order, marked = frame.attrs["order"], frame.attrs["marked"]
    other = frame.attrs.get("rest")                               # the slice Arrawi added up, never a row of the data named Other
    if marked:
        colours = group_colours(order, style, marked)
        greys = [style["greys"][i % len(style["greys"])] for i in (2, 4, 5, 1, 3)]
        rest = [n for n in order if n not in marked]
        colours.update({n: greys[i % len(greys)] for i, n in enumerate(rest)})
    else:
        colours = group_colours([n for n in order if n != other], style)
        if other is not None:
            colours[other] = style["neutral_colour"]
    for name in order:                                              # a slice given a colour by name
        colours[name] = fixed_colour(canvas.colours, name) or colours[name]
    frame = frame.copy()
    frame["ink"] = [_ink(colours[n]) for n in frame["cat"]]
    radius = max(20, min(canvas.width, canvas.height) / 2 - 6)
    angle = {"field": "value", "type": "quantitative", "stack": True}
    if d.rtl:                                                       # Arabic pies run counter-clockwise from the top
        angle["scale"] = {"range": [2 * math.pi, 0]}
    colour = {"field": "cat", "type": "nominal", "scale": {"domain": order, "range": [colours[n] for n in order]}, "legend": None}
    arc = {"type": "arc", "outerRadius": radius, "stroke": style["card_background"], "strokeWidth": 1.5}
    if plan.donut:
        arc["innerRadius"] = radius * 0.55
    sort = {"field": "position", "type": "quantitative"}
    layers = [{"mark": arc, "encoding": {"theta": angle, "color": colour, "order": sort}}]
    if plan.labels:
        middle = radius * (0.78 if plan.donut else 0.66)
        text = {"type": "text", "radius": middle, "fontWeight": int(float(style["data_label_weight"])), "baseline": "middle", "align": "center"}
        # every slice stays in the labels' layer, so each label sits on its own slice; a thin slice's label is left empty
        frame["label_shown"] = [label if share >= SMALLEST_LABELLED else "" for label, share in zip(frame["label"], frame["share"])]
        layers.append({"mark": text,
                       "encoding": {"theta": angle, "order": sort, "text": {"field": "label_shown", "type": "nominal"},
                                    "color": {"condition": {"test": "datum.ink === '#FFFFFF'", "value": "#FFFFFF"}, "value": "#1A1A1A"}}})
    canvas.key = [(f"{language.plain(n)}  {language.plain(frame.loc[frame['cat'] == n, 'label'].iloc[0])}", colours[n], "square") for n in order]
    return {"width": canvas.width, "height": canvas.height, "data": {"values": frame.to_dict("records")}, "layer": layers}
