"""Interval chart: one bar per item, from its start to its finish, so timing and overlap can be seen."""
import pandas as pd

from .. import language
from ..columns import as_dates
from ..layout import most_flat_bars
from ..plan import ChartProblem
from .common import apply_sort, categories, check_highlight, need_kind, numbers

NAMES = ["interval"]
PANELS = False


def fill(plan, table, kinds):
    times = [c for c in table.columns if kinds[c] == "T"]
    measures = [c for c in table.columns if kinds[c] == "N"]
    ends = times if len(times) >= 2 else measures
    if plan.start is None and ends:
        plan.start = ends[0]
    if plan.finish is None and len(ends) > 1:
        plan.finish = next(c for c in ends if c != plan.start)
    if plan.y is None:
        plan.y = next((c for c in table.columns if kinds[c] == "C"), None)
    return plan


def prepare(plan, table, kinds, canvas):
    if plan.start is None or plan.finish is None:
        raise ChartProblem("an interval chart needs start= and finish=, two columns of dates (or numbers).")
    timed = kinds.get(plan.start) == "T"
    for option in ("start", "finish"):
        need_kind(table, kinds, getattr(plan, option), option, ("T",) if timed else ("N",), "dates" if timed else "numbers")
    words = canvas.words
    frame = pd.DataFrame(index=table.index)
    if plan.y is not None:
        need_kind(table, kinds, plan.y, "y", ("C",), "names")
        frame["cat"] = categories(table, plan.y, kinds, canvas.lang)[0]
    else:
        frame["cat"] = [str(i + 1) for i in range(len(table))]
    frame["start"] = as_dates(plan.start, table[plan.start]) if timed else numbers(table, plan.start)
    frame["finish"] = as_dates(plan.finish, table[plan.finish]) if timed else numbers(table, plan.finish)
    empty = int(frame[["start", "finish"]].isna().any(axis=1).sum())
    frame = frame.dropna(subset=["start", "finish"])
    backwards = frame["finish"] < frame["start"]
    if backwards.any():
        plan.notes.append(("{n} rows finish before they start, so they are left out." if canvas.lang != "ar"
                           else "تُرك {n} صف ينتهي قبل أن يبدأ.").format(n=int(backwards.sum())))
        frame = frame[~backwards]
    if empty:
        plan.notes.append(words["dropped"].format(count=empty, s="" if empty == 1 else "s"))
    if frame.empty:
        raise ChartProblem("no row has both a start and a finish, so there is nothing to draw.")
    if frame["cat"].duplicated().any():                              # the same name twice: number them so each bar has its own row
        counts = frame.groupby("cat").cumcount() + 1
        repeated = frame["cat"].duplicated(keep=False)
        frame.loc[repeated, "cat"] = [language.shown(f"{language.plain(c)} ({n})") for c, n in zip(frame.loc[repeated, "cat"], counts[repeated])]
    starts = dict(zip(frame["cat"], frame["start"].astype("int64") if timed else frame["start"]))
    names = list(frame["cat"])
    if plan.sort in (None, plan.start):
        order = sorted(names, key=lambda n: starts[n], reverse=bool(plan.ascending is False))
    elif plan.sort == plan.finish:
        ends = dict(zip(frame["cat"], frame["finish"]))
        order = sorted(names, key=lambda n: ends[n], reverse=not (plan.ascending is None or plan.ascending))
    else:
        order = apply_sort(plan, names, starts, "C", "__none__", plan.y, canvas.documentation, table_order=names)
    limit = plan.top or most_flat_bars(canvas.height - 24)
    if len(order) > limit:
        plan.notes.append(words["top"].format(shown=limit, total=len(order)).replace("Top", "First") if canvas.lang != "ar"
                          else f"يظهر أول {limit} من {len(order)}.")
        order = order[:limit]
        frame = frame[frame["cat"].isin(order)]
    if timed:
        days = (frame["finish"] - frame["start"]).dt.total_seconds() / 86400
        frame["label"] = [language.shown(words["day"]) if round(v) == 1 else language.shown(words["days"].format(n=int(round(v)))) if canvas.lang == "ar"
                          else (words["day"] if round(v) == 1 else words["days"].format(n=int(round(v)))) for v in days]
    else:
        from ..language import NumberFormat
        fmt = NumberFormat(frame["finish"] - frame["start"], canvas.lang, plan.unit, plan.decimals)
        frame["label"] = [fmt.text(v) for v in frame["finish"] - frame["start"]]
    marked = check_highlight(plan, order, "items")
    frame["marked"] = frame["cat"].isin(marked) if marked else False
    if plan.labels is None:
        plan.labels = len(order) <= 15
    frame.attrs.update(order=order, timed=timed)
    return frame


def domains(plan, frame, canvas):
    return {}


def spec(plan, frame, canvas):
    style, d = canvas.style, canvas.direction
    rows = frame.copy()
    timed = frame.attrs["timed"]
    if timed:
        rows["start"] = rows["start"].dt.strftime("%Y-%m-%dT%H:%M:%S")
        rows["finish"] = rows["finish"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    reverse = d.reverse_time if timed else d.reverse_numbers
    span_years = ((frame["finish"].max() - frame["start"].min()).days / 365.25) if timed else 0
    axis = {"title": plan.x_title, "grid": True, "gridColor": style["grid_line_colour"], "labelFlush": True, "labelOverlap": True, "tickCount": 5}
    if timed:
        axis["format"] = "%b %Y" if span_years > 0.25 else "%-d %b"
    x = {"field": "start", "type": "temporal" if timed else "quantitative", "scale": {"reverse": reverse}, "axis": axis}
    if plan.labels:                                                 # room after the last bar end for its label
        low, high = frame["start"].min(), frame["finish"].max()
        extra = (high - low) * 0.18
        domain = [low, high + extra]
        x["scale"]["domain"] = [v.strftime("%Y-%m-%dT%H:%M:%S") for v in domain] if timed else [float(v) for v in domain]
    y = {"field": "cat", "type": "nominal", "sort": frame.attrs["order"],
         "axis": {"title": None, "orient": d.name_side, "labelColor": style["text_colour"], "labelLimit": round(min(220, canvas.width * 0.35)), "grid": False}}
    room = (canvas.height - 24) / max(1, len(frame.attrs["order"]))
    bar = {"type": "bar", "size": round(max(3, min(float(style["bar_thickness"]) * 0.7, room * 0.65)), 1), "cornerRadius": 2}
    colour = {"condition": {"test": "datum.marked", "value": style["highlight_colour"]}, "value": style.get("single_colour") or style["greys"][1]}
    layers = [{"mark": bar, "encoding": {"x": x, "x2": {"field": "finish"}, "y": y, "color": colour}}]
    if plan.labels:
        layers.append({"mark": {"type": "text", "baseline": "middle", "fontSize": style.px("axis_label_size"), "color": style["muted_colour"], "fontWeight": 400,
                                **d.after(reverse)},
                       "encoding": {"x": {**x, "field": "finish"}, "y": y, "text": {"field": "label", "type": "nominal"}}})
    return {"width": canvas.width, "height": canvas.height, "data": {"values": rows.to_dict("records")}, "layer": layers}
