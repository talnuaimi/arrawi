"""Lines over time: line (also called multiline) and area.

Missing periods are filled in and left as gaps, because missing is not zero. Each line carries its name and last
value at its end. A breakdown gives one coloured line per group; panels give one small chart per value.
"""
import math

import pandas as pd

from .. import language
from ..colours import group_colours, readable
from ..columns import as_dates, natural_order
from ..language import FREQUENCY, NumberFormat, grain_of, vega_date_format
from ..plan import ChartProblem
from .common import (categories, check_highlight, check_unique, default_order, documented_order, flat_title, log_axis, need_column, need_kind, number_axis, numbers,
                     period_names)

NAMES = ["line", "area"]
MOST_NAMES = 100                                             # names along a line, when x is names and not dates
PANELS = True
MOST_LINES = 6                      # more than this and the lines cannot be told apart by colour


def fill(plan, table, kinds):
    used = {plan.breakdown, plan.panels}
    if plan.x is None:
        times = [c for c in table.columns if kinds[c] == "T" and c not in used]
        names = [c for c in table.columns if kinds[c] == "C" and c not in used]
        plan.x = (times or names or [None])[0]
    if plan.y is None:
        measures = [c for c in table.columns if kinds[c] == "N" and c not in used]
        plan.y = measures[0] if len(measures) == 1 or plan.breakdown else (measures or [None])[0]
    if isinstance(plan.y, (list, tuple)) and len(plan.y) == 1:
        plan.y = plan.y[0]
    return plan


def _measures(plan):
    return list(plan.y) if isinstance(plan.y, (list, tuple)) else [plan.y]


def prepare(plan, table, kinds, canvas):
    need_kind(table, kinds, plan.x, "x", ("T", "C"), "dates (or names in order)")
    measures = _measures(plan)
    for measure in measures:
        need_kind(table, kinds, measure, "y", ("N",), "numbers")
    several = len(measures) > 1
    if several and plan.breakdown:
        raise ChartProblem("y= is a list of number columns, so each column is already its own line. Leave breakdown= out, or give one column in y=.")
    if plan.breakdown:
        need_column(table, plan.breakdown, "breakdown")
        if plan.breakdown == plan.x:
            raise ChartProblem("breakdown= and x= are the same column. Choose a different column for breakdown=.")
    words = canvas.words
    frame = pd.DataFrame(index=table.index)
    timed = kinds[plan.x] == "T"
    if timed:
        frame["when"] = as_dates(plan.x, table[plan.x])
    else:
        frame["when"] = categories(table, plan.x, kinds, canvas.lang)[0]
        names = frame["when"].nunique()
        if names > MOST_NAMES:
            raise ChartProblem(f"a {plan.chart_type} chart through {names:,} names cannot be read: it is for dates or a short run of names in order "
                               f"(up to {MOST_NAMES}). Use chart_type=\"bar\", which shows the largest with a note.")
    if plan.breakdown:
        frame["group"] = categories(table, plan.breakdown, kinds, canvas.lang)[0]
    if plan.panels:
        frame["panel"] = categories(table, plan.panels, kinds, canvas.lang)[0]
    if several:
        parts = []
        for measure in measures:
            part = frame.copy()
            part["value"] = numbers(table, measure)
            part["group"] = language.shown(str(measure).replace("_", " "))
            parts.append(part)
        frame = pd.concat(parts, ignore_index=True)
    else:
        frame["value"] = numbers(table, measures[0])
    undated = int(frame["when"].isna().sum())
    frame = frame.dropna(subset=["when"])
    if undated:
        plan.notes.append(("{n:,} row{s} with no date left out." if canvas.lang != "ar" else "تُرك {n:,} صف بلا تاريخ.").format(n=undated, s="" if undated == 1 else "s"))
    if frame["value"].notna().sum() == 0:
        raise ChartProblem(f"{measures[0]!r} has no values to draw: every cell is empty.")
    if "group" not in frame:
        frame["group"] = language.shown(str(measures[0]).replace("_", " "))
    keys = ["when", "group"] + (["panel"] if "panel" in frame else [])
    check_unique(frame, keys, [plan.x] + ([plan.breakdown] if plan.breakdown else []) + ([plan.panels] if plan.panels else []))

    grain = None
    if timed:
        grain = grain_of(frame["when"])
        frame = _fill_periods(frame, grain, keys)
        if frame["value"].isna().any():
            plan.notes.append(words["gap"])
        frame = frame.sort_values("when", kind="stable")
    else:
        order = list(dict.fromkeys(frame["when"]))
        documented = documented_order(canvas.documentation, plan.x)
        natural = natural_order([language.plain(n) for n in order])
        if documented:
            lookup = {language.plain(n): n for n in order}
            order = [lookup[o] for o in documented if o in lookup] + [n for n in order if language.plain(n) not in documented]
        elif natural:
            lookup = {language.plain(n): n for n in order}
            order = [lookup[n] for n in natural]
        frame["position"] = frame["when"].map({n: i for i, n in enumerate(order)})
        frame = frame.sort_values("position", kind="stable")
        frame.attrs["x_order"] = order

    # The groups: by their last value, largest first, so the line-end names run top to bottom
    last = frame.dropna(subset=["value"]).groupby("group", sort=False)["value"].last().to_dict()
    groups = default_order(list(dict.fromkeys(frame["group"])), last, kinds.get(plan.breakdown, "C"),
                           documentation=canvas.documentation, column=plan.breakdown)
    marked = check_highlight(plan, groups, "lines") if (plan.breakdown or several) else []
    if plan.top is not None and len(groups) > plan.top:
        totals = frame.groupby("group")["value"].sum()
        kept = sorted(groups, key=lambda g: -float(totals.get(g, 0)))[:plan.top]
        plan.notes.append(words["top"].format(shown=plan.top, total=len(groups)))
        groups = [g for g in groups if g in kept]
        frame = frame[frame["group"].isin(groups)]
    if len(groups) > MOST_LINES and not marked and plan.chart_type == "line":
        raise ChartProblem(f"{len(groups)} lines are too many to tell apart by colour. Use panels={plan.breakdown!r} for one small chart each, "
                           "highlight= one line, or top=6.")
    if plan.log and (frame["value"].dropna() <= 0).any():
        raise ChartProblem("a log scale has no place for zero or below, and some values are zero or below. Leave log= out.")
    if plan.chart_type == "area" and (frame["value"].dropna() < 0).any():
        raise ChartProblem("an area chart fills down to zero, so values below zero would be misread. Use a line chart.")
    if plan.chart_type == "area" and plan.percent and len(groups) < 2:
        raise ChartProblem("percent=True shows each group as a share of the whole, so the area chart needs groups: "
                           "add breakdown=, or give several number columns in y=.")
    if plan.chart_type == "area" and len(groups) > 1 and frame["value"].isna().any():
        # Stacked areas cannot show a gap in one layer: the layers above would have nothing to stand on. Said, not hidden.
        frame["value"] = frame["value"].fillna(0.0)
        if words["gap"] in plan.notes:
            plan.notes.remove(words["gap"])
        plan.notes.append("Periods with no value are drawn as zero, because the areas are stacked." if canvas.lang != "ar"
                          else "الفترات التي لا قيمة لها مرسومة صفرًا، لأن المساحات متراكمة.")
    canvas.fmt = NumberFormat(frame["value"].dropna(), canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    frame["label"] = [canvas.fmt.text(v) for v in frame["value"]]
    if plan.from_zero is None:
        plan.from_zero = True
    if plan.labels is None:
        plan.labels = (len(groups) <= 8 or bool(marked)) and not canvas.in_panel and not plan.panels
    frame.attrs.update(groups=groups, marked=marked, timed=timed, grain=grain, several=several or bool(plan.breakdown))
    if (several or plan.breakdown) and not _names_at_ends(plan, frame, canvas) and not marked:
        frame.attrs["key_names"] = groups
    return frame


def _fill_periods(frame, grain, keys):
    """Every period between the first and the last, for every line; a missing period has no value, so the line breaks."""
    start, end = frame["when"].min(), frame["when"].max()
    try:
        periods = pd.date_range(start, end, freq=FREQUENCY[grain])
    except (ValueError, OverflowError):
        return frame
    if len(periods) > 5000 or len(periods) < 2:
        return frame
    if grain == "year":                                            # values every 5 years (or two years far apart) are a
        years = sorted(set(frame["when"].dt.year))                 # regular step of their own: no year between is missing
        step = math.gcd(*[b - a for a, b in zip(years, years[1:])]) if len(years) > 1 else 1
        if step > 1:
            periods = periods[(periods.year - years[0]) % step == 0]
    others = [k for k in keys if k != "when"]
    combos = frame[others].drop_duplicates()
    full = combos.merge(pd.DataFrame({"when": periods}), how="cross")
    filled = full.merge(frame, on=keys, how="left")
    extra = frame[~frame["when"].isin(periods)]                    # dates off the regular step are kept as they are
    return pd.concat([filled, extra], ignore_index=True)


def _names_at_ends(plan, frame, canvas):
    groups = frame.attrs["groups"]
    if frame.attrs["marked"]:
        return plan.labels is not False and not canvas.in_panel
    if not plan.labels or len(groups) > 8 or canvas.in_panel:
        return False
    size = canvas.style.px("data_label_size")
    longest = max(len(language.plain(g)) + 8 for g in groups) * size * 0.58
    return longest <= canvas.width * 0.3


def domains(plan, frame, canvas):
    values = frame["value"].dropna()
    low, high = float(values.min()), float(values.max())
    if plan.from_zero and not plan.log:
        low, high = min(0.0, low), max(0.0, high)
    shared = {"y": [low, high]}
    if frame.attrs.get("timed"):
        shared["x"] = [frame["when"].min(), frame["when"].max()]
    return shared


def _x_encoding(plan, frame, canvas):
    d = canvas.direction
    if frame.attrs["timed"]:
        dates = frame["when"]
        span_years = (dates.max() - dates.min()).days / 365.25
        grain = frame.attrs["grain"]
        axis = {"title": plan.x_title, "format": vega_date_format(grain, span_years), "grid": False, "labelFlush": True, "labelOverlap": True,
                "labelPadding": 6, "labelSeparation": 6}
        unique = sorted(dates.dropna().unique())
        most = max(2, int(canvas.width // 90))
        if len(unique) <= most:
            axis["values"] = [int(pd.Timestamp(v).value // 1_000_000) for v in unique]
        else:
            step = math.ceil(len(unique) / most)
            if grain == "year":
                axis["values"] = [int(pd.Timestamp(v).value // 1_000_000) for v in unique[::step]]
            else:
                axis["tickCount"] = most
        if not canvas.show_x_axis:
            axis["labels"] = False
        two = _two_levels(plan, frame, canvas)
        if two:
            axis.update({"format": two["format"], "values": two["values"], "labelFlush": False, "labelOverlap": False,
                         "labelColor": {"condition": {"test": two["shade_test"], "value": canvas.style["muted_colour"]}, "value": canvas.style["text_colour"]}})
            axis.pop("tickCount", None)
        scale = {"reverse": d.reverse_time}
        if canvas.shared and "x" in canvas.shared:
            low, high = canvas.shared["x"]
            scale["domain"] = [int(pd.Timestamp(low).value // 1_000_000), int(pd.Timestamp(high).value // 1_000_000)]
        return {"field": "when", "type": "temporal", "scale": scale, "axis": axis, **({"_two": two} if two else {})}
    order = frame.attrs["x_order"]
    axis = {"title": plan.x_title, "grid": False, "labelAngle": 0, "labelOverlap": "greedy", "labelPadding": 6,
            "labelLimit": round(max(40, canvas.width / max(1, len(order)) * 1.8))}
    size = canvas.style.px("axis_label_size")
    if max((len(language.plain(n)) for n in order), default=0) * size * 0.56 > axis["labelLimit"]:
        axis.update({"labelAngle": -40, "labelAlign": "right", "labelBaseline": "middle", "labelLimit": 170})   # whole names on a slant
    if not canvas.show_x_axis:
        axis["labels"] = False
    return {"field": "when", "type": "ordinal", "sort": list(reversed(order)) if d.reverse_categories else order,
            "scale": {"padding": 0.2}, "axis": axis}


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    groups, marked = frame.attrs["groups"], frame.attrs["marked"]
    rows = _segments(frame)
    if frame.attrs["timed"]:
        rows["when"] = rows["when"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    rows = rows.astype(object).where(rows.notna(), None)
    x = _x_encoding(plan, frame, canvas)
    two = x.pop("_two", None)
    low, high = (canvas.shared or domains(plan, frame, canvas))["y"]
    y_scale = {"zero": bool(plan.from_zero) and not plan.log, "domain": [low, high], "nice": True}
    if plan.log:
        y_scale = {"type": "log", "domain": [low, high]}
    side = d.number_axis_side
    y_axis = number_axis(canvas, side, count=4 if canvas.height > 120 else 3)
    if plan.log:
        log_axis(y_axis, canvas.fmt, [low, high], canvas.height, 26)
    if plan.y_title:
        flat_title(y_axis, side)
        y_axis["title"] = plan.y_title
    y = {"field": "value", "type": "quantitative", "scale": y_scale, "axis": y_axis}
    if marked:
        colours = group_colours(groups, style, marked, fixed=canvas.colours)
        drawn = [g for g in groups if g not in marked] + [g for g in groups if g in marked]     # the highlighted line on top
    else:
        colours = group_colours(groups, style, fixed=canvas.colours)
        drawn = groups
        if not frame.attrs["several"]:
            colours = {groups[0]: style.get("single_colour") or style["greys"][0]}
    colour = {"field": "group", "type": "nominal", "scale": {"domain": drawn, "range": [colours[g] for g in drawn]}, "legend": None}
    layers = []
    if canvas.in_panel and canvas.context is not None and len(canvas.context):
        context = _segments(canvas.context)
        if frame.attrs["timed"]:
            context["when"] = context["when"].dt.strftime("%Y-%m-%dT%H:%M:%S")
        context["series"] = context["segment"]
        context = context[["when", "value", "series"]].astype(object).where(context[["when", "value", "series"]].notna(), None)
        layers.append({"data": {"values": context.to_dict("records")},
                       "mark": {"type": "line", "strokeWidth": 1, "color": style["faint_colour"], "interpolate": "linear"},
                       "encoding": {"x": x, "y": y, "detail": {"field": "series", "type": "nominal"}}})
    if plan.chart_type == "area":
        stacked = len(groups) > 1
        area_y = {**y, "stack": ("normalize" if plan.percent else "zero") if stacked else None}
        if plan.percent:
            area_y["axis"] = {**y_axis, "labelExpr": "format(datum.value * 100, ',.0f') + (datum.index == 1 ? '%' : '')"}
            area_y["scale"] = {"domain": [0, 1]}
        elif stacked:
            sums = frame.groupby("when")["value"].sum()
            area_y["scale"] = {"domain": [0, float(sums.max())], "nice": True}
        pieces = {} if stacked else {"detail": {"field": "segment", "type": "nominal"}}      # one area per unbroken stretch
        layers.append({"mark": {"type": "area", "interpolate": "linear", "opacity": 0.85 if stacked else 0.3, "invalid": None,
                                "stroke": style["card_background"] if stacked else None, "strokeWidth": 1},
                       "encoding": {"x": x, "y": area_y, "color": colour, "order": {"field": "rank", "type": "quantitative"}, **pieces}})
        rows["rank"] = rows["group"].map({g: i for i, g in enumerate(groups)})
        if not stacked:
            layers.append({"mark": {"type": "line", "strokeWidth": 2, "interpolate": "linear", "invalid": None},
                           "encoding": {"x": x, "y": y, "color": colour, **pieces}})
            layers += _lonely_layer(frame, x, y, colour)
    else:
        layers.append({"mark": {"type": "line", "strokeWidth": 2.5 if len(groups) < 4 else 2, "interpolate": "linear"},
                       "encoding": {"x": x, "y": y, "color": colour, "detail": {"field": "segment", "type": "nominal"}}})
        layers += _lonely_layer(frame, x, y, colour)
    if two:
        layers += _period_layers(two, x, canvas)
    result = {"width": canvas.width, "height": canvas.height, "data": {"values": rows.to_dict("records")}, "layer": layers}
    names = _names_at_ends(plan, frame, canvas)
    if frame.attrs["several"] and not names and not marked:
        canvas.key = [(g, colours[g], "circle") for g in groups]
    if plan.labels and plan.chart_type == "line":
        ends = _end_labels(plan, frame, canvas, names, colours, x, y, low, high)
        layers.extend(ends["layers"])
        if not canvas.in_panel:
            result["padding"] = {"left": 4, "right": 4, "top": 8, "bottom": 2, d.end_side: ends["room"] + 8}
    return result


# A date axis on two levels, as under columns: day numbers along the axis and the month written once under its days
# (or month names and the year once), neighbouring months in two greys, a thin line where a month ends.
def _two_levels(plan, frame, canvas):
    grain = frame.attrs["grain"]
    if grain not in ("day", "week", "month") or canvas.in_panel or plan.panels or not canvas.show_x_axis:
        return None
    dates = pd.Series(sorted(pd.to_datetime(frame["when"].dropna().unique())))
    if len(dates) < 2:
        return None
    first, last = dates.iloc[0], dates.iloc[-1]
    months = (last.year - first.year) * 12 + last.month - first.month + 1
    if (grain != "month" and months > 9) or (grain == "month" and months > 96):
        return None                                           # too long for day numbers or month names: one level, as before
    lang = "ar" if canvas.lang == "ar" else "en"
    size = canvas.style.px("axis_label_size")
    width = canvas.width - 60
    span_days = max(1.0, (last - first).total_seconds() / 86400)
    per_day = width / span_days
    if grain == "month":
        need = max(len(m) for m in language.SHORT_MONTHS[lang]) * size * 0.62 + 10
        every = next((k for k in (1, 2, 3, 6, 12) if k * 30.4 * per_day >= need), 12)
        values = [d for d in dates if (d.month - 1) % every == 0]
        keys = [d.year for d in dates]
        fmt = "%b"
    else:
        need = 2 * size * 0.62 + 8
        if grain == "week":
            every = max(1, math.ceil(need / (7 * per_day)))
            values = list(dates[::every])
        else:
            every = next((k for k in (1, 2, 7, 14) if k * per_day >= need), 31)
            picks = {1: range(1, 32), 2: range(1, 30, 2), 7: (1, 8, 15, 22), 14: (1, 15), 31: (1,)}[every]
            values = [d for d in dates if d.day in picks]
            if len(values) < 2:
                values = [first, last]
        keys = [(d.year, d.month) for d in dates]
        fmt = "%-d"
    spans = []
    for d, key in zip(dates, keys):
        if not spans or spans[-1]["key"] != key:
            spans.append({"key": key, "date": d, "start": d})
        spans[-1]["end"] = d
    half = pd.Timedelta(days=15) if grain == "month" else pd.Timedelta(days=3.5 if grain == "week" else 0.5)
    for span in spans:
        low, high = max(first, span["start"] - half), min(last, span["end"] + half)
        span["middle"] = low + (high - low) / 2
        span["room"] = (high - low).total_seconds() / 86400 * per_day - 4
    period_names(spans, grain, lang, size, plan)
    edges = [span["start"] - half for span in spans[1:]]
    stamp = lambda d: int(pd.Timestamp(d).value // 1_000_000)
    if grain == "month":
        shade_test = f"(year(datum.value) - {first.year}) % 2 === 1"
    else:
        shade_test = f"(year(datum.value) * 12 + month(datum.value) - {first.year * 12 + first.month - 1}) % 2 === 1"
    return {"format": fmt, "values": [stamp(v) for v in values], "shade_test": shade_test, "spans": spans, "edges": [stamp(e) for e in edges],
            "middles": [stamp(s["middle"]) for s in spans]}


def _period_layers(two, x, canvas):
    style, size = canvas.style, canvas.style.px("axis_label_size")
    top = 6 + size + 7
    texts = [{"when": m, "text": s["text"], "shade": s["shade"]} for s, m in zip(two["spans"], two["middles"]) if s["text"]]
    layers = []
    if texts:
        layers.append({"data": {"values": texts},
                       "mark": {"type": "text", "baseline": "top", "align": "center", "fontSize": size, "fontWeight": 600, "clip": False},
                       "encoding": {"x": x, "y": {"value": {"expr": f"height + {top}"}}, "text": {"field": "text"},
                                    "color": {"condition": {"test": "datum.shade === 1", "value": style["muted_colour"]}, "value": style["text_colour"]}}})
    if two["edges"]:
        layers.append({"data": {"values": [{"when": e} for e in two["edges"]]},
                       "mark": {"type": "rule", "color": style["grid_line_colour"], "strokeWidth": 1, "clip": False},
                       "encoding": {"x": x, "y": {"value": {"expr": "height + 4"}}, "y2": {"value": {"expr": f"height + {top + size + 2}"}}}})
    return layers


def _segments(frame):
    """Rows with a value, each with the number of the unbroken stretch it belongs to, so a missing period breaks the line."""
    keys = ["group"] + (["panel"] if "panel" in frame else [])
    frame = frame.copy()
    broken = frame["value"].isna().astype(int).groupby([frame[k] for k in keys], sort=False).cumsum()
    frame["segment"] = frame[keys].astype(str).agg("|".join, axis=1) + "|" + broken.astype(str)
    return frame[frame["value"].notna()]


def _lonely_layer(frame, x, y, colour):
    """A dot for each value that stands alone between two empty periods, where a line or an area has nothing to draw."""
    lonely = _lonely_points(frame)
    if not len(lonely):
        return []
    lonely = lonely.copy()
    if frame.attrs["timed"]:
        lonely["when"] = lonely["when"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    return [{"data": {"values": lonely.astype(object).where(lonely.notna(), None).to_dict("records")},
             "mark": {"type": "point", "filled": True, "size": 36, "opacity": 1}, "encoding": {"x": x, "y": y, "color": colour}}]


def _lonely_points(frame):
    """Values with an empty period on both sides: a line cannot show them, so they get a dot."""
    found = []
    for _, part in frame.groupby(["group"] + (["panel"] if "panel" in frame else []), sort=False):
        values = part["value"].tolist()
        for i, v in enumerate(values):
            if pd.isna(v):
                continue
            before = values[i - 1] if i > 0 else None
            after = values[i + 1] if i + 1 < len(values) else None
            if (before is None or pd.isna(before)) and (after is None or pd.isna(after)):
                found.append(part.iloc[i])
    return pd.DataFrame(found)


def _end_labels(plan, frame, canvas, names, colours, x, y, low, high):
    """The last value of each line (and its name, when there is room) at the line's end, moved apart so none overlap."""
    style, d = canvas.style, canvas.direction
    ends = []
    for group in frame.attrs["groups"]:
        part = frame[(frame["group"] == group) & frame["value"].notna()]
        if part.empty:
            continue
        last = part.iloc[-1]
        if frame.attrs["marked"] and group not in frame.attrs["marked"]:
            continue                                                # with a highlight, only the highlighted lines are named
        named = (names and frame.attrs["several"]) or bool(frame.attrs["marked"])
        text = (language.plain(group) + "  " if named else "") + language.plain(last["label"])
        ends.append({"group": group, "value": float(last["value"]), "when": last["when"], "text": language.shown(text) if canvas.lang == "ar" or language.has_arabic(text) else text})
    if not ends:
        return {"layers": [], "room": 0}
    size = style.px("data_label_size")
    line_height = size * 1.25
    plot = max(40, canvas.height - style.px("axis_label_size") - 14)
    span = (high - low) or 1
    ends.sort(key=lambda e: -e["value"])
    natural = [(1 - (e["value"] - low) / span) * plot for e in ends]
    placed = list(natural)
    for i in range(1, len(placed)):
        placed[i] = max(placed[i], placed[i - 1] + line_height)
    overshoot = max(0, placed[-1] - plot)
    placed = [p - overshoot for p in placed]
    layers = []
    for end, spot, was in zip(ends, placed, natural):
        mark = {"type": "text", "baseline": "middle", "dy": round(spot - was, 1), **d.after(x["scale"].get("reverse", False) if "scale" in x else False)}
        if end["group"] in frame.attrs["marked"]:
            mark.update({"color": style["highlight_text_colour"], "fontWeight": 700})
        elif frame.attrs["several"]:
            mark["color"] = readable(colours.get(end["group"], style["text_colour"]), style["card_background"]) \
                if not frame.attrs["marked"] else style["muted_colour"]
        when = end["when"]
        if frame.attrs["timed"]:
            when = pd.Timestamp(when).strftime("%Y-%m-%dT%H:%M:%S")
        layers.append({"data": {"values": [{"when": when, "value": end["value"], "text": end["text"]}]}, "mark": mark,
                       "encoding": {"x": x, "y": y, "text": {"field": "text", "type": "nominal"}}})
    room = max(len(language.plain(e["text"])) for e in ends) * size * 0.58
    return {"layers": layers, "room": round(room)}
