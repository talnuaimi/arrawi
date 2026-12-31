"""Bars and columns: bar, column, grouped_bar, grouped_column, stacked_bar, stacked_column, deviation, dot.

Flat charts (bar, grouped_bar, stacked_bar, deviation, dot) have the names on y and the numbers on x.
Upright charts (column, grouped_column, stacked_column) have the names on x and the numbers on y.
"""
import numpy as np
import pandas as pd

from .. import language
from ..colours import fixed_colour, group_colours
from ..columns import is_month_column
from ..language import NumberFormat
from ..layout import most_columns, most_date_columns, most_flat_bars
from ..plan import ChartProblem
from .common import (apply_sort, categories, check_highlight, check_other_is_honest, rest_name, check_unique, default_order, js, label_layers,
                     need_column, need_kind, number_axis, numbers, period_names)

NAMES = ["bar", "column", "grouped_bar", "grouped_column", "stacked_bar", "stacked_column", "deviation", "dot"]
PANELS = True
FLAT = {"bar", "grouped_bar", "stacked_bar", "deviation", "dot"}
UPRIGHT = {"bar": "column", "grouped_bar": "grouped_column", "stacked_bar": "stacked_column"}
FLAT_OF = {v: k for k, v in UPRIGHT.items()}


def roles(plan):
    """(category column, number column) for this chart."""
    return (plan.y, plan.x) if plan.chart_type in FLAT else (plan.x, plan.y)


def fill(plan, table, kinds):
    """Put the columns in their places when they are not given, and turn bars into columns when x holds the names."""
    used = {plan.breakdown, plan.panels}
    if plan.chart_type in FLAT and plan.x is not None and plan.y is not None and kinds.get(plan.x) in ("C", "T") and kinds.get(plan.y) == "N":
        plan.chart_type = UPRIGHT.get(plan.chart_type, plan.chart_type)          # x holds the names: the bars stand up
    elif plan.chart_type in FLAT_OF and plan.x is not None and plan.y is not None and kinds.get(plan.y) in ("C", "T") and kinds.get(plan.x) == "N":
        plan.chart_type = FLAT_OF[plan.chart_type]                                # y holds the names: the columns lie flat
    category, number = roles(plan)
    names = [c for c in table.columns if kinds[c] in ("C", "T") and c not in used]
    measures = [c for c in table.columns if kinds[c] == "N"]
    if category is None and names:
        category = names[0]
    if number is None and measures:
        number = measures[0]
    if plan.chart_type in ("bar", "column") and plan.breakdown:
        plan.notes.append(f"Grouped {plan.chart_type}s: breakdown={plan.breakdown!r} gives each name one {plan.chart_type} per group. "
                          f"For a stacked {plan.chart_type} use chart_type=\"stacked_{plan.chart_type}\".")
        plan.chart_type = "grouped_" + plan.chart_type
    if plan.chart_type.startswith(("grouped", "stacked")) and plan.breakdown is None:
        others = [c for c in names if c != category]
        if others:
            plan.breakdown = others[0]
    if plan.chart_type in FLAT:
        plan.x, plan.y = number, category
    else:
        plan.x, plan.y = category, number
    return plan


def _limit(plan, canvas, groups):
    if plan.chart_type in FLAT:
        return most_flat_bars(canvas.height - 20, groups if plan.chart_type.startswith("grouped") else 1)
    return most_columns(canvas.width - 40, groups if plan.chart_type.startswith("grouped") else 1)


def prepare(plan, table, kinds, canvas):
    category, number = roles(plan)
    which = "y" if plan.chart_type in FLAT else "x"
    need_kind(table, kinds, category, which, ("C", "T"), "names or dates")
    need_kind(table, kinds, number, "x" if which == "y" else "y", ("N",), "numbers")
    grouped = plan.chart_type.startswith(("grouped", "stacked"))
    if grouped:
        if plan.breakdown is None:
            raise ChartProblem(f"a {plan.chart_type.replace('_', ' ')} chart needs breakdown=, the column whose groups sit side by side or on top of each other.")
        need_column(table, plan.breakdown, "breakdown")
    if plan.chart_type == "dot" and plan.breakdown:
        need_column(table, plan.breakdown, "breakdown")
        grouped = True
    for option in ("breakdown", "panels"):
        if getattr(plan, option) is not None and getattr(plan, option) == category:
            raise ChartProblem(f"{option}= and {which}= are the same column. Choose a different column for {option}=.")
    words = canvas.words
    frame = pd.DataFrame(index=table.index)
    frame["cat"], dates = categories(table, category, kinds, canvas.lang)
    if dates is not None and dates.isna().any():           # a row with no date has no place on a time axis: left out, said
        undated = int(dates.isna().sum())
        keep = dates.notna()
        table, frame, dates = table[keep], frame[keep], dates[keep]
        plan.notes.append(f"{undated:,} row{'' if undated == 1 else 's'} with no date left out." if canvas.lang != "ar"
                          else language.shown(f"تُرك {undated:,} صف بلا تاريخ."))
        if frame.empty:
            raise ChartProblem(f"{category!r} has no dates to draw: every cell is empty.")
    if dates is not None:
        frame["cat"] = _short_dates(frame["cat"], dates, plan, canvas)
    frame["value"] = numbers(table, number)
    if dates is not None:
        frame["_when"] = dates
    if grouped:
        frame["group"] = categories(table, plan.breakdown, kinds, canvas.lang)[0]
    if plan.panels:
        frame["panel"] = categories(table, plan.panels, kinds, canvas.lang)[0]
    empty = int(frame["value"].isna().sum())
    frame = frame.dropna(subset=["value"])
    if empty:
        plan.notes.append(words["dropped"].format(count=empty, s="" if empty == 1 else "s"))
    if frame.empty:
        raise ChartProblem(f"{number!r} has no values to draw: every cell is empty.")
    keys = ["cat"] + (["group"] if grouped else []) + (["panel"] if plan.panels else [])
    check_unique(frame, keys, [category] + ([plan.breakdown] if grouped else []) + ([plan.panels] if plan.panels else []))
    if dates is not None:
        frame = frame.sort_values("_when", kind="stable")
        if not grouped and not plan.panels:
            frame = _empty_slots(frame, plan, canvas)
    if plan.chart_type.startswith("stacked") and (frame["value"] < 0).any():
        raise ChartProblem("stacked bars add parts together, so every value must be zero or more. Some are below zero: use grouped_bar instead.")

    totals = frame.groupby("cat", sort=False)["value"].sum().to_dict()
    names = list(dict.fromkeys(frame["cat"]))
    order = apply_sort(plan, names, totals, kinds[category], number, category, canvas.documentation, table_order=names)
    if plan.chart_type == "deviation" and plan.sort is None:
        order = sorted(names, key=lambda n: (-totals[n], language.plain(n)))

    # Groups (the breakdown dimension), in their own order or largest first
    groups = []
    if grouped:
        group_totals = frame.groupby("group", sort=False)["value"].sum().to_dict()
        groups = default_order(list(dict.fromkeys(frame["group"])), group_totals, kinds.get(plan.breakdown),
                               documentation=canvas.documentation, column=plan.breakdown)
        if len(groups) > len(canvas.style["palette"]) and not plan.highlight:
            raise ChartProblem(f"breakdown={plan.breakdown!r} has {len(groups)} groups, more than can be told apart by colour. "
                               f"Use panels={plan.breakdown!r} for one small chart each, or highlight= one group.")

    # Too many bars for the card: keep the largest (or the latest periods) and say so
    limit = _limit(plan, canvas, max(1, len(groups)))
    if dates is not None and plan.chart_type not in FLAT and not grouped:
        limit = max(limit, most_date_columns(canvas.width - 40))       # dates are never trimmed while thin columns still fit
    if is_month_column(category, table, category):
        limit = max(limit, 12)                                         # nor are the twelve months
    keep = plan.top if plan.top is not None else (limit if len(order) > limit else None)
    if keep is not None and keep < 1:
        raise ChartProblem("top= needs a whole number of 1 or more.")
    if keep is not None and len(order) > keep:
        total = len(order)
        if kinds[category] == "T" and plan.top is None:
            kept = order[-keep:]
            plan.notes.append(words["top"].format(shown=keep, total=total).replace("Top", "Last") if canvas.lang != "ar"
                              else f"يظهر آخر {keep} من {total}.")
        else:
            size = (lambda n: -totals[n]) if plan.top is not None else (lambda n: -abs(totals[n]))   # top=3 is the three
            biggest = sorted(names, key=lambda n: (size(n), language.plain(n)))[:keep]           # highest; a card too small
                                                                                                 # keeps the longest bars
            kept = [n for n in order if n in biggest]
            if plan.other:
                check_other_is_honest(number, canvas.documentation)
                rest = frame[~frame["cat"].isin(kept)]
                group_keys = [k for k in ("group", "panel") if k in frame]
                summed = rest.groupby(group_keys, sort=False)["value"].sum().reset_index() if group_keys else pd.DataFrame({"value": [rest["value"].sum()]})
                rest_called = rest_name(words, names)
                summed["cat"] = rest_called
                frame = pd.concat([frame[frame["cat"].isin(kept)], summed], ignore_index=True)
                kept = kept + [rest_called]
                totals[rest_called] = float(summed["value"].sum())
                plan.notes.append(f"{language.plain(rest_called)}: {total - keep} " + ("more" if canvas.lang != "ar" else "أخرى") + ".")
            else:
                plan.notes.append(words["top"].format(shown=keep, total=total))
        order = [n for n in order if n in kept] + [n for n in kept if n not in order]
        frame = frame[frame["cat"].isin(order)]
    elif plan.other:
        plan.notes.append("other=True has nothing to add up: every bar is shown." if canvas.lang != "ar" else "كل الأعمدة ظاهرة، فلا شيء يُجمع في أخرى.")

    marked = check_highlight(plan, groups if grouped and plan.chart_type != "dot" else order, "groups" if grouped else "bars")
    if plan.top is not None and marked and not any(m in order or m in groups for m in marked):
        plan.notes.append("The highlighted bar is not among those shown." if canvas.lang != "ar" else "العمود المميز ليس بين الظاهرة.")

    if plan.percent:
        sums = frame.groupby(["cat"] + (["panel"] if plan.panels else []))["value"].transform("sum")
        frame["value"] = (frame["value"] / sums.where(sums != 0)).fillna(0) * 100
        canvas.fmt = NumberFormat(frame["value"], canvas.lang, "{}%", 0 if plan.decimals is None else plan.decimals, short=False)
    else:
        shown_values = frame["value"].dropna().tolist()
        if plan.chart_type.startswith("stacked"):
            shown_values += frame.groupby("cat")["value"].sum().tolist()
        canvas.fmt = NumberFormat(shown_values, canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    frame["label"] = [canvas.fmt.text(v) if pd.notna(v) else "" for v in frame["value"]]
    frame["marked"] = frame["group" if grouped and plan.chart_type != "dot" else "cat"].isin(marked) if marked else False
    date_axis = _date_axis(frame, order, plan, canvas) if dates is not None and not grouped and not plan.panels and plan.chart_type not in FLAT else None
    if date_axis:                                             # the month (or year) is written under the axis, so no note for it
        plan.notes[:] = [n for n in plan.notes if not language.plain(n).startswith(("All in", "كلها في"))]
    frame = frame.drop(columns=[c for c in ("_when",) if c in frame])
    frame.attrs.update(order=order, groups=groups, marked=marked, number=number, category=category, date_axis=date_axis)
    if plan.labels is None:
        plan.labels = _labels_fit(plan, frame, canvas, len(order), max(1, len(groups)))
    return frame


def _labels_fit(plan, frame, canvas, bars, groups):
    """Numbers go on the bars when there is room for them."""
    if plan.chart_type == "dot" or plan.percent and plan.chart_type.startswith("stacked"):
        return False
    size = canvas.style.px("data_label_size")
    widest = max(len(language.plain(t)) for t in frame["label"]) * size * 0.6 + 6
    per_bar = 1 if plan.chart_type.startswith("stacked") else groups
    if plan.chart_type in FLAT:
        return (canvas.height - 20) / (bars * per_bar) >= size * 1.05
    return (canvas.width - 40) / (bars * per_bar) >= widest * 0.95


def domains(plan, frame, canvas):
    if plan.chart_type.startswith("stacked"):
        if plan.percent:
            return {"value": [0, 100]}
        sums = frame.groupby(["cat"] + (["panel"] if "panel" in frame else []))["value"].sum()
        return {"value": [min(0.0, float(sums.min())), max(0.0, float(sums.max()))]}
    low, high = float(frame["value"].min()), float(frame["value"].max())
    if plan.chart_type == "dot" and not plan.from_zero:
        spread = (high - low) or abs(high) or 1
        return {"value": [low - spread * 0.05, high + spread * 0.05]}
    return {"value": [min(0.0, low), max(0.0, high)]}


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    flat = plan.chart_type in FLAT
    order, groups, marked = frame.attrs["order"], frame.attrs["groups"], frame.attrs["marked"]
    grouped = bool(groups) and plan.chart_type != "dot"
    stacked = plan.chart_type.startswith("stacked")
    present = [n for n in order if n in set(frame["cat"])] if not canvas.in_panel else order
    low, high = (canvas.shared or domains(plan, frame, canvas))["value"]
    size = style.px("data_label_size")
    length = (canvas.width * 0.6) if flat else (canvas.height - 24)
    labels_on = bool(plan.labels)
    if labels_on:                                                   # room at the ends of the bars for their numbers
        widest = max(len(language.plain(t)) for t in frame["label"]) * size * 0.6 + 10 if flat else size * 1.6
        share = min(0.45, widest / max(length, 1))
        span = (high - low) or abs(high) or 1
        if high > 0:
            high = high + span * share / (1 - share)
        if low < 0:
            low = low - span * share / (1 - share)
    reverse_value = d.reverse_bars if flat else False
    value_axis = None if labels_on else number_axis(canvas, "bottom" if flat else d.start_side, count=4 if flat else 5)
    if plan.chart_type == "dot":
        value_axis = number_axis(canvas, "bottom", count=5)
    if value_axis is not None and plan.percent:
        value_axis["labelExpr"] = "format(datum.value, ',.0f') + (datum.index == 1 ? '%' : '')"
    if value_axis is not None and (plan.x_title if flat else plan.y_title):
        value_axis["title"] = plan.x_title if flat else plan.y_title
    value = {"field": "value", "type": "quantitative", "scale": {"domain": [low, high], "nice": False, "zero": plan.chart_type != "dot" or bool(plan.from_zero),
                                                                   "reverse": reverse_value}, "axis": value_axis}
    if stacked:
        value["stack"] = "normalize" if False else "zero"
    axis_order = present if flat or not d.reverse_categories else list(reversed(present))
    name_axis = {"title": (plan.y_title if flat else plan.x_title), "labelColor": style["text_colour"], "labelFontSize": style.px("axis_label_size"),
                 "labelPadding": 8, "grid": False}
    if flat:
        name_axis.update({"orient": d.name_side, "labelLimit": round(min(240, canvas.width * 0.4))})
        if not canvas.show_y_axis:
            name_axis.update({"labels": False})
    else:
        step = (canvas.width - 40) / max(1, len(present))
        name_axis.update({"orient": "bottom", "labelAngle": 0, "labelLimit": round(max(30, step - 4)), "labelOverlap": False, "labelSeparation": 4})
        if _names_too_long(present, step, style.px("axis_label_size")):
            # names that two lines cannot hold are written on a slant, whole up to 26 characters, instead of cut short
            slant = -40
            name_axis.update({"labelAngle": slant, "labelAlign": "right" if slant < 0 else "left", "labelBaseline": "middle",
                              "labelLimit": 170, "labelOverlap": "parity" if step < style.px("axis_label_size") + 2 else False})
            name_axis["labelExpr"] = "length(datum.label) > 26 ? slice(datum.label, 0, 25) + '…' : datum.label"
        else:
            name_axis["labelExpr"] = _wrapped_names(present, step, style.px("axis_label_size"))
        if not canvas.show_x_axis:
            name_axis.update({"labels": False})
    date_axis = frame.attrs.get("date_axis") if not flat and canvas.show_x_axis and not canvas.in_panel else None
    if date_axis:
        name_axis["labelExpr"] = _fine_labels(date_axis, present, step, style.px("axis_label_size"))
        name_axis["labelColor"] = _alternating(date_axis, style)
    category = {"field": "cat", "type": "nominal", "sort": axis_order, "axis": name_axis, "scale": {"paddingInner": 0.25, "paddingOuter": 0.1}}
    encoding = {"y": category, "x": value} if flat else {"x": category, "y": value}
    rows = frame.to_dict("records")
    layers = []
    if plan.chart_type == "dot":
        colour = _colour(plan, frame, canvas, grouped=bool(groups))
        mark = {"type": "point", "filled": True, "size": 90, "opacity": 1}
        layers.append({"mark": {"type": "rule", "color": style["grid_line_colour"], "strokeWidth": 1},
                       "encoding": {**encoding, "x" if flat else "y": {**value, "aggregate": "min"}, "x2" if flat else "y2": {"field": "value", "aggregate": "max"}}}
                      if groups else None)
        layers = [l for l in layers if l]
        layers.append({"mark": mark, "encoding": {**encoding, "color": colour}})
    else:
        bar = {"type": "bar"}
        bands = len(present) * (1 if stacked or not grouped else len(groups))
        room = ((canvas.height - 20) if flat else (canvas.width - 40)) / max(1, bands)
        if not grouped:
            bar["size"] = round(max(2, min(float(style["bar_thickness"]), room * 0.72)), 1)
        bar_encoding = {**encoding, "color": _colour(plan, frame, canvas, grouped)}
        if grouped and not stacked:
            bar_encoding["yOffset" if flat else "xOffset"] = {"field": "group", "type": "nominal", "sort": groups if flat or not d.reverse_categories else list(reversed(groups))}
        if stacked:
            bar_encoding["order"] = {"field": "position", "type": "quantitative"}
            for row in rows:
                row["position"] = groups.index(row["group"])
            if plan.percent:
                bar_encoding["x" if flat else "y"] = {**value, "stack": "zero"}
            bar["stroke"] = style["card_background"]
            bar["strokeWidth"] = 0.75
        layers.append({"mark": bar, "encoding": bar_encoding})
        if labels_on:
            layers += _label_layers(plan, frame, canvas, encoding, flat, grouped, stacked, groups, reverse_value)
    if date_axis:
        layers += _period_layers(date_axis, axis_order, step, canvas, name_axis)
    if groups:
        colours = group_colours(groups, style, marked or None, fixed=canvas.colours)
        canvas.key = [(g, colours[g], "circle" if plan.chart_type == "dot" else "square") for g in groups]
    return {"width": canvas.width, "height": canvas.height, "data": {"values": rows}, "layer": layers}


def _colour(plan, frame, canvas, grouped):
    style = canvas.style
    if grouped:
        groups = frame.attrs["groups"]
        colours = group_colours(groups, style, frame.attrs["marked"] or None, fixed=canvas.colours)
        return {"field": "group", "type": "nominal", "scale": {"domain": list(colours), "range": list(colours.values())}, "legend": None}
    if plan.chart_type == "deviation":
        return {"condition": {"test": "datum.value < 0", "value": style["negative_colour"]},
                "value": style.get("single_colour") or style["highlight_colour"]}
    names = list(dict.fromkeys(frame["cat"]))
    if any(fixed_colour(canvas.colours, name) for name in names):      # bars given a colour by name
        marked = set(frame.loc[frame["marked"], "cat"])
        usual = {name: style["highlight_colour"] if name in marked else style["neutral_colour"] for name in names}
        return {"field": "cat", "type": "nominal", "legend": None,
                "scale": {"domain": names, "range": [fixed_colour(canvas.colours, name) or usual[name] for name in names]}}
    return {"condition": {"test": "datum.marked", "value": style["highlight_colour"]}, "value": style["neutral_colour"]}


def _label_layers(plan, frame, canvas, encoding, flat, grouped, stacked, groups, reverse_value):
    style, d = canvas.style, canvas.direction
    marked_test = "datum.marked" if frame.attrs["marked"] and not grouped else None
    if stacked:                                                     # one number per stack: its total, at its end
        sums = frame.groupby(["cat"], sort=False)["value"].sum().reset_index()
        sums["label"] = [canvas.fmt.text(v) for v in sums["value"]]
        sums["marked"] = False
        after = d.after(reverse_value) if flat else {"align": "center", "baseline": "bottom", "dy": -4}
        mark = {"type": "text", "baseline": "middle", **after} if flat else {"type": "text", **after}
        return [{"data": {"values": sums.to_dict("records")}, "mark": mark,
                 "encoding": {**encoding, "text": {"field": "label", "type": "nominal"}}}]
    text = {**encoding, "text": {"field": "label", "type": "nominal"}}
    if grouped:
        text["yOffset" if flat else "xOffset"] = {"field": "group", "type": "nominal", "sort": groups if flat or not d.reverse_categories else list(reversed(groups))}
    layers = []
    for test, sign in (("datum.value >= 0", 1), ("datum.value < 0", -1)):
        if flat:
            place = d.after(reverse_value) if sign > 0 else d.before(reverse_value)
            mark = {"type": "text", "baseline": "middle", **place}
        else:
            mark = {"type": "text", "align": "center", "baseline": "bottom" if sign > 0 else "top", "dy": -4 if sign > 0 else 4}
        for layer in label_layers(mark, text, marked_test, style):
            layer["transform"] = [{"filter": test}] + layer.get("transform", [])
            layers.append(layer)
    return layers


def _empty_slots(frame, plan, canvas):
    """A period the result has no row for keeps its place on the axis, empty: missing is shown, never drawn as 0."""
    when = pd.to_datetime(frame["_when"]).dropna()
    if len(when) < 2:
        return frame
    grain = language.grain_of(when)
    if grain not in language.FREQUENCY or grain == "hour":
        return frame
    every = pd.date_range(when.min(), when.max(), freq=language.FREQUENCY[grain])
    if not set(when).issubset(set(every)) or len(every) > 3 * len(when):
        return frame                                         # uneven dates: no regular slots to fill
    missing = [d for d in every if d not in set(when)]
    if not missing:
        return frame
    shown = dict(zip(pd.to_datetime(frame["_when"]), frame["cat"]))
    day_only = grain == "day" and all(str(v).strip().isdigit() for v in shown.values())   # labels written as the day alone
    year = when.dt.year.nunique() == 1
    names = [language.date_text(d, grain, canvas.lang, with_year=not year) for d in missing]
    if not year or grain not in ("day", "week", "month"):
        names = [language.date_text(d, grain, canvas.lang) for d in missing]
    if day_only:
        names = [str(d.day) for d in missing]
    empty = pd.DataFrame({"cat": names, "value": float("nan"), "_when": missing})
    frame = pd.concat([frame, empty], ignore_index=True).sort_values("_when", kind="stable")
    listed = ", ".join(language.plain(language.date_text(d, grain, canvas.lang, with_year=not year)) for d in missing[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    plan.notes.append(f"No data for {listed}: left empty, not zero." if canvas.lang != "ar"
                      else language.shown(f"لا بيانات لـ {listed}: تُرك فارغًا، لا صفرًا."))
    return frame


def _short_dates(names, dates, plan, canvas):
    """Dates under columns without the year when all are in one year ("12 Aug", the day over the month), so no label
    has to be cut. The year, or the month and year, is said once in a note ("All in August 2026.")."""
    known = dates.dropna()
    if known.empty or len(names) != len(dates):
        return names
    grain = language.grain_of(known)
    if grain not in ("day", "week", "month") or known.dt.year.nunique() != 1:
        return names
    one_month = grain in ("day", "week") and known.dt.to_period("M").nunique() == 1
    first = known.iloc[0]
    periods = len(pd.date_range(known.min(), known.max(), freq=language.FREQUENCY[grain])) if grain in language.FREQUENCY else len(known)
    room = (canvas.width - 40) / max(1, periods)               # the width each column gets, empty slots counted
    month_fits = room >= 3 * canvas.style.px("axis_label_size") * 0.62 + 8
    if one_month and grain == "day" and not month_fits:
        texts = [str(pd.Timestamp(d).day) if pd.notna(d) else n for d, n in zip(dates, names)]   # the month is in the note
    else:
        texts = [language.date_text(d, grain, canvas.lang, with_year=False) if pd.notna(d) else n for d, n in zip(dates, names)]
    period = f"{language.MONTHS['ar' if canvas.lang == 'ar' else 'en'][first.month - 1]} {first.year}" if one_month else str(first.year)
    plan.notes.append(f"All in {period}." if canvas.lang != "ar" else language.shown(f"كلها في {period}."))
    return pd.Series(texts, index=names.index)


# A date axis on two levels: day numbers under the columns, and the month written once, centred under its days
# (or month names under the columns and the year once under them). Neighbouring months take turns in two greys,
# with a thin line where one month ends and the next begins.
INNER = 0.25                                                  # the gap between columns, as a share of a step (paddingInner)


def _date_axis(frame, order, plan, canvas):
    when = dict(zip(frame["cat"], pd.to_datetime(frame["_when"])))
    if not order or any(pd.isna(when.get(n)) for n in order):
        return None
    dates = [when[n] for n in order]
    if any(b <= a for a, b in zip(dates, dates[1:])):
        return None                                           # not in time order (sorted by value): one level only
    grain = language.grain_of(pd.Series(dates))
    if grain not in ("day", "week", "month") or (grain == "month" and len(dates) < 2):
        return None
    lang = "ar" if canvas.lang == "ar" else "en"
    size = canvas.style.px("axis_label_size")
    step = (canvas.width - 40) / max(1, len(order))
    fine, spans = {}, []
    for name, d in zip(order, dates):
        key = d.year if grain == "month" else (d.year, d.month)
        fine[name] = language.SHORT_MONTHS[lang][d.month - 1] if grain == "month" else str(d.day)
        if not spans or spans[-1]["key"] != key:
            spans.append({"key": key, "names": [], "date": d})
        spans[-1]["names"].append(name)
    if grain == "month" and len(spans) == 1 and step < 3 * size * 0.62 + 6:
        return None
    for span in spans:
        span["room"] = len(span["names"]) * step - 4
    period_names(spans, grain, lang, size, plan)
    return {"grain": grain, "fine": fine, "spans": spans}


def _fine_labels(date_axis, names, step, size):
    """Day numbers (or month names) under the columns; every second or third one when the columns are too thin."""
    widest = max(len(t) for t in date_axis["fine"].values())
    every = max(1, int(np.ceil((widest * size * 0.62 + 4) / max(step, 1))))
    shown = []                                                # positions in time order, each month counted from its start
    i = 0
    for span in date_axis["spans"]:
        for k, n in enumerate(span["names"]):
            if k % every == 0:
                while k == 0 and shown and i - shown[-1] < every:   # a month's first day wins over the end of the last
                    shown.pop()
                if not shown or i - shown[-1] >= every:
                    shown.append(i)
            i += 1
    ordered = [n for s in date_axis["spans"] for n in s["names"]]
    keep = {ordered[i] for i in shown}
    table = {n: (date_axis["fine"][n] if n in keep else "") for n in ordered}
    pairs = ", ".join(f"{js(k)}: {js(v)}" for k, v in table.items())
    return f"({{{pairs}}})[datum.label]"


def _alternating(date_axis, style):
    second = [n for s in date_axis["spans"] if s["shade"] for n in s["names"]]
    if not second:
        return style["text_colour"]
    names = ", ".join(f"{js(n)}: 1" for n in second)
    return {"condition": {"test": f"({{{names}}})[datum.label] === 1", "value": style["muted_colour"]}, "value": style["text_colour"]}


def _period_layers(date_axis, axis_order, step, canvas, axis):
    """The month (or year) once under its columns, and a thin line between neighbouring periods."""
    style, size = canvas.style, canvas.style.px("axis_label_size")
    place = {n: i for i, n in enumerate(axis_order)}
    texts, lines = [], []
    for span in date_axis["spans"]:
        at = sorted(place[n] for n in span["names"] if n in place)
        if not at:
            continue
        middle = (at[0] + at[-1]) / 2
        left = axis_order[int(np.floor(middle))]
        offset = 0.5 if middle == int(middle) else 0.5 + 0.5 / (1 - INNER)   # halfway across the gap after the left column
        if span["text"]:
            texts.append({"cat": left, "text": span["text"], "shade": span["shade"], "where": offset})
        if span is not date_axis["spans"][0]:
            lines.append({"cat": axis_order[at[0]] if not canvas.direction.reverse_categories else axis_order[at[-1]]})
    top = 8 + size + 7                                       # below the day numbers
    layers = []
    for where in sorted({t["where"] for t in texts}):
        layers.append({
            "data": {"values": [t for t in texts if t["where"] == where]},
            "mark": {"type": "text", "baseline": "top", "align": "center", "fontSize": size, "fontWeight": 600, "clip": False},
            "encoding": {"x": {"field": "cat", "type": "nominal", "sort": axis_order, "bandPosition": where, "axis": axis},
                         "y": {"value": {"expr": f"height + {top}"}},
                         "text": {"field": "text"},
                         "color": {"condition": {"test": "datum.shade === 1", "value": style["muted_colour"]}, "value": style["text_colour"]}}})
    if lines:
        edge = -0.5 * INNER / (1 - INNER)
        layers.append({
            "data": {"values": lines},
            "mark": {"type": "rule", "color": style["grid_line_colour"], "strokeWidth": 1, "clip": False},
            "encoding": {"x": {"field": "cat", "type": "nominal", "sort": axis_order, "bandPosition": edge, "axis": axis},
                         "y": {"value": {"expr": "height + 4"}}, "y2": {"value": {"expr": f"height + {top + size + 2}"}}}})
    return layers


def _names_too_long(names, step, size):
    """True when some name would be cut short on two lines under its column."""
    per_line = max(3, int((step - 4) / (size * 0.56)))
    for name in names:
        words, lines, line = language.plain(name).split(), [], ""
        for word in words:
            if not line or len(line) + 1 + len(word) <= per_line:
                line = f"{line} {word}".strip()
            else:
                lines.append(line)
                line = word
        lines.append(line)
        if len(lines) > 2 or any(len(l) > per_line for l in lines):
            return True
    return False


def _wrapped_names(names, step, size):
    """Names under columns on up to two lines, so long names are not dropped or run into each other."""
    per_line = max(3, int((step - 4) / (size * 0.56)))
    table = {}
    for name in names:
        words, lines, line = language.plain(name).split(), [], ""
        for word in words:
            if not line or len(line) + 1 + len(word) <= per_line:
                line = f"{line} {word}".strip()
            else:
                lines.append(line)
                line = word
        lines.append(line)
        if len(lines) > 2:
            lines = [lines[0], " ".join(lines[1:])]
        lines = [l if len(l) <= per_line else l[:max(1, per_line - 1)] + "…" for l in lines]
        if language.has_arabic(name):
            lines = [language.shown(l) for l in lines]
        table[name] = lines
    pairs = ", ".join(f"{js(k)}: [{', '.join(js(l) for l in v)}]" for k, v in table.items())
    return f"({{{pairs}}})[datum.label] || datum.label"
