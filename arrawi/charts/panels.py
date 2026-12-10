"""Small multiples: one small chart per value of the panels column, on shared scales.

Built in Python as rows of pictures (not Vega-Lite's facet), so that in Arabic the first panel is at the top right
and a short last row starts on the right.
"""

from . import language
from .columns import natural_order
from .language import NumberFormat, date_text
from .layout import most_panels, panel_grid
from .plan import ChartProblem
from .views.common import categories, documented_order, need_column, numbers


def panel_values(plan, table, kinds, canvas, measure=None):
    """The panel names in order, the ones that fit, and the panel grid."""
    need_column(table, plan.panels, "panels")
    if plan.panels in (plan.x, plan.y):
        raise ChartProblem("panels= is the same column as x= or y=. Choose a different column for panels=.")
    names, dates = categories(table, plan.panels, kinds, canvas.lang)
    if dates is not None:
        order = list(dict.fromkeys(names[dates.sort_values(kind="stable").index]))
    else:
        order = list(dict.fromkeys(names))
        documented = documented_order(canvas.documentation, plan.panels)
        natural = natural_order([language.plain(n) for n in order])
        if documented:
            lookup = {language.plain(n): n for n in order}
            order = [lookup[o] for o in documented if o in lookup] + [n for n in order if language.plain(n) not in documented]
        elif natural:
            lookup = {language.plain(n): n for n in order}
            order = [lookup[n] for n in natural]
        else:                                                        # the biggest panels first
            weight = numbers(table, measure).abs().groupby(names).sum() if measure is not None and kinds.get(measure) == "N" else names.value_counts()
            order = sorted(order, key=lambda n: (-float(weight.get(n, 0)), language.plain(n)))
    limit = most_panels(canvas.width, canvas.height)
    if len(order) > limit:
        plan.notes.append(canvas.words["panels_top"].format(shown=limit, total=len(order)))
        order = order[:limit]
    grid = panel_grid(len(order), canvas.width, canvas.height)
    if grid is None:
        raise ChartProblem("the panels do not fit in a card this size. Make the card bigger, or leave panels= out.")
    return order, names, grid


def panel_notes(plan, frame, canvas, order, width):
    """One short line per panel: its key figure in words. Scatter: the average of y (per colour group when there are two
    or three). Line: the latest value. Bar: the largest bar."""
    words, figures = canvas.words, {}
    for name in order:
        part = frame[frame["panel"] == name]
        if "y" in part:                                              # scatter and bubble: from every row, not the drawn sample
            groups = list(dict.fromkeys(frame["group"])) if "group" in frame else []
            whole = frame.attrs.get("panel_figures", {}).get(name)
            if whole is None:
                by_group = part.groupby("group", sort=False)["y"].mean() if groups else {}
                whole = {"all": float(part["y"].mean()) if len(part) else None, "groups": {g: float(by_group[g]) for g in groups if g in by_group}}
            figures[name] = {"all": [(None, whole["all"])] if whole["all"] is not None else [],
                             "groups": [(g, whole["groups"][g]) for g in groups if g in whole["groups"]] if 2 <= len(groups) <= 3 else None}
            explained = words["note_average"].format(column=language.shown(plan.y_title or str(plan.y).replace("_", " ")))
        elif "when" in part:                                         # line and area
            filled = part.dropna(subset=["value"])
            latest = filled.groupby("group", sort=False).tail(1)
            if frame.attrs.get("several"):
                figures[name] = {"groups": [(g, float(v)) for g, v in zip(latest["group"], latest["value"])][:3], "all": None}
            else:
                when = [date_text(w, frame.attrs["grain"], canvas.lang) if frame.attrs.get("timed") else w for w in latest["when"]]
                figures[name] = {"all": [(f"{when[0]}:", float(latest["value"].iloc[0]))] if len(latest) else [], "groups": None}
            explained = words["note_latest"]
        else:                                                        # bar and column
            top = part.loc[part["value"].idxmax()] if len(part) else None
            figures[name] = {"all": [(top["cat"], float(top["value"]))] if top is not None else [], "groups": None, "largest": True}
            explained = words["note_largest"]
    values = [v for figure in figures.values() for kind in ("all", "groups") for _, v in (figure[kind] or [])]
    fmt = NumberFormat(values, canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    comma = "، " if canvas.lang == "ar" else ", "

    def written(figure, kind):
        items = figure[kind] or []
        if figure.get("largest"):
            return words["largest"].format(name=items[0][0], value=fmt.text(items[0][1])) if items else ""
        if kind == "all" and items and items[0][0] is None:
            return words["average"].format(value=fmt.text(items[0][1]))
        return comma.join(f"{label} {fmt.text(value)}" for label, value in items)

    room = width / (canvas.style.px("axis_label_size") * 0.55)
    grouped = all(figure["groups"] is not None for figure in figures.values())
    if grouped and any(figure["all"] is not None for figure in figures.values()) \
            and any(len(language.plain(written(figure, "groups"))) > room for figure in figures.values()):
        grouped = False                                              # the group figures do not fit: one figure per panel
    plan.notes.append(explained)
    return {name: written(figure, "groups" if grouped else "all") for name, figure in figures.items()}


def compose(view, plan, frame, canvas, order, grid):
    """The panels as one picture: rows of small charts."""
    across, down, width, height = grid
    notes = panel_notes(plan, frame, canvas, order, width) if plan.panel_notes else {}
    if notes:
        height -= canvas.style.px("axis_label_size") + 4
    shared = view.domains(plan, frame, canvas)
    pictures, key = [], {}
    for position, name in enumerate(order):
        part = frame[frame["panel"] == name].copy()
        part.attrs = dict(frame.attrs)
        context = frame[frame["panel"] != name] if plan.grey_others is not False else None
        panel = canvas.copy(width=round(width), height=round(height), in_panel=True, shared=shared, context=context,
                            show_y_axis=position % across == 0, show_x_axis=position + across >= len(order))
        if part.empty:
            picture = {"width": round(width), "height": round(height), "data": {"values": [{}]}, "mark": {"type": "text", "text": ""}}
        else:
            picture = view.spec(plan, part, panel)
        picture["title"] = {"text": name, "anchor": "end" if canvas.direction.rtl else "start", "limit": round(width), "fontWeight": 700}
        if notes:
            picture["title"].update(subtitle=notes.get(name) or " ", subtitleColor=canvas.style["muted_colour"],
                                    subtitleFontSize=canvas.style.px("axis_label_size"), subtitleFontWeight=400, subtitlePadding=3)
        pictures.append(picture)
        for entry in panel.key:
            key.setdefault(entry[0], entry)
    canvas.key = list(key.values())
    rows = []
    for start in range(0, len(pictures), across):
        row = pictures[start:start + across]
        if canvas.direction.rtl:
            blanks = [{"width": round(width), "height": round(height), "data": {"values": [{}]}, "mark": {"type": "text", "text": ""}}
                      for _ in range(across - len(row))]
            row = blanks + list(reversed(row))
        rows.append({"hconcat": row, "spacing": 10})
    return {"vconcat": rows, "spacing": 12}
