"""Pieces every view uses: the canvas a view draws on, axes, labels and checks."""
import dataclasses
import difflib

import pandas as pd

from ... import words
from .. import language
from ..columns import as_dates, as_numbers, documented, label_text, natural_order
from ..plan import ChartProblem, DoesNotAddUp


@dataclasses.dataclass
class Canvas:
    """Where a view draws, and what it knows about the page: size in pixels, language, style."""
    style: object
    lang: str
    direction: object
    width: float
    height: float
    size: tuple = (2, 1)
    fmt: object = None
    short: object = True                                        # how numbers are shortened: True, False or "always" (see NumberFormat)
    documentation: dict = None
    kinds: dict = None
    on_grid: bool = False                                       # in a dashboard's grid, where the card cannot grow
    # set by the panel step
    in_panel: bool = False
    show_x_axis: bool = True
    show_y_axis: bool = True
    shared: dict = None                                         # scales shared by every panel
    context: object = None
    colours: dict = None
    # filled by the view: the colour key shown above the picture, as (name, colour, shape)
    key: list = dataclasses.field(default_factory=list)

    @property
    def words(self):
        return language.words(self.lang)

    def copy(self, **changes):
        return dataclasses.replace(self, key=list(self.key), **changes)


def mark_colour_config(style):
    return {"color": style["neutral_colour"]}


def config(style, lang):
    """Vega-Lite settings shared by every chart."""
    label, muted = style.px("axis_label_size"), style["muted_colour"]
    return {
        "font": style["font"], "background": None, "view": {"stroke": None},
        "axis": {"labelFontSize": label, "titleFontSize": style.px("axis_title_size"), "labelColor": muted, "titleColor": muted,
                 "titleFontWeight": "normal", "labelFontWeight": "normal", "gridColor": style["grid_line_colour"], "domain": False,
                 "ticks": False, "labelPadding": 6, "titlePadding": 8, "labelFont": style["font"], "titleFont": style["font"]},
        "legend": {"disable": True},
        "text": {"fontSize": style.px("data_label_size"), "color": style["text_colour"], "fontWeight": int(float(style["data_label_weight"])),
                 "font": style["font"]},
        "title": {"font": style["font"], "fontSize": style.px("axis_label_size") + 1, "fontWeight": 500, "color": style["text_colour"],
                  "anchor": "end" if lang == "ar" else "start", "offset": 4},
        "mark": {"color": style["neutral_colour"]},
        "concat": {"spacing": 10},
    }


def grid_colour(style):
    """Light grid lines, and a darker line at zero."""
    return {"condition": {"test": "datum.value === 0", "value": style["baseline_colour"]}, "value": style["grid_line_colour"]}


def number_axis(canvas, orient, title=None, grid=True, count=4):
    axis = {"title": title, "orient": orient, "tickCount": count, "labelExpr": canvas.fmt.axis_expression(), "grid": grid,
            "gridColor": grid_colour(canvas.style), "labelFlush": True}
    if not (canvas.show_y_axis if orient in ("left", "right") else canvas.show_x_axis):
        axis.update({"labels": False, "title": None})
    return axis


def log_axis(axis, fmt, domain, length, apart):
    """A log axis: round numbers a readable distance apart, each written at its own scale."""
    from ..language import log_ticks
    axis["labelExpr"] = fmt.axis_expression(log=True)
    ticks = log_ticks(domain[0], domain[1], max(2, int(length // apart)))
    if ticks:
        axis["values"] = ticks
        axis.pop("tickCount", None)
    return axis


def flat_title(axis, side):
    """A y-axis name read without turning the head: flat, above the top grid line, on the axis side."""
    axis.update({"titleAngle": 0, "titleAnchor": "end", "titleBaseline": "bottom", "titleY": -10, "titleX": 0,
                 "titleAlign": "right" if side == "right" else "left"})
    return axis


def label_layers(mark, encoding, marked_test, style):
    """Data labels: the highlighted one bold in the darker highlight colour, the rest dark."""
    if not marked_test:
        return [{"mark": mark, "encoding": encoding}]
    return [{"transform": [{"filter": f"!({marked_test})"}], "mark": mark, "encoding": encoding},
            {"transform": [{"filter": marked_test}], "mark": {**mark, "color": style["highlight_text_colour"], "fontWeight": 700}, "encoding": encoding}]


def js(text):
    """A string written safely inside a Vega expression."""
    return "'" + str(text).replace("\\", "\\\\").replace("'", "\\'") + "'"


def in_list_test(field, values):
    if not values:
        return None
    return " || ".join(f"datum.{field} === {js(v)}" for v in values)


# ----------------------------------------------------------------------------------------------------------------------
# Reading columns
# ----------------------------------------------------------------------------------------------------------------------
def need_column(table, column, option):
    if column is None:
        if len(table) == 1 and len(table.columns) == 1:
            raise ChartProblem("this result is a single number, so there is nothing to compare in a chart. "
                               "To see it split up, ask again with card.requery(prompt=\"... by area\") (or by month, by type).")
        raise ChartProblem(f"this chart needs {option}=, the name of a column. The columns are {', '.join(map(str, table.columns))}.")
    if column not in table.columns:
        close = difflib.get_close_matches(str(column), [str(c) for c in table.columns], n=1)
        raise ChartProblem(f"{option}={column!r} is not a column of this result." + (f" Did you mean {close[0]!r}?" if close else "")
                           + f" The columns are {', '.join(map(str, table.columns))}. If the column is in the data but not in this result, ask again (requery).")
    return column


def need_kind(table, kinds, column, option, allowed, what):
    need_column(table, column, option)
    if kinds[column] not in allowed:
        names = {"C": "names (categories)", "N": "numbers", "T": "dates or times"}
        raise ChartProblem(f"{option}={column!r} holds {names[kinds[column]]}, and this chart needs {what} there.")
    return column


def numbers(table, column):
    values = as_numbers(table[column])
    if values.isin([float("inf"), float("-inf")]).any():
        raise ChartProblem(f"{column!r} has an infinite value (a division by zero in the query?). Leave those rows out in the query.")
    return values


def categories(table, column, kinds, lang, grain=None):
    """A category column as display names; an empty cell becomes its own name, Missing."""
    if kinds.get(column) == "T":
        dates = as_dates(column, table[column])
        grain = grain or language.grain_of(dates)
        return pd.Series([language.date_text(d, grain, lang) if pd.notna(d) else language.shown(language.words(lang)["missing"]) for d in dates],
                         index=table.index), dates
    names = [label_text(v) for v in table[column]]
    names = [language.shown(n) if n is not None else language.shown(language.words(lang)["missing"]) for n in names]
    return pd.Series(names, index=table.index), None


def check_unique(frame, keys, names):
    repeated = frame[frame.duplicated(subset=keys, keep=False)]
    if len(repeated):
        example = language.plain(repeated.iloc[0][keys[0]])
        raise ChartProblem(f"the result has more than one row for the same {' and '.join(map(str, names))} (for example {example!r}), so there is "
                           "no single value to draw. Sum or average it in the query (GROUP BY), so there is one row each.")


def check_highlight(plan, choices, what):
    from ..colours import as_list
    marked = as_list(plan.highlight)
    plain_choices = [language.plain(c) for c in choices]
    for value in marked:
        if language.plain(value) not in plain_choices:
            close = difflib.get_close_matches(language.plain(value), plain_choices, n=1)
            raise ChartProblem(f"highlight={value!r} is not one of the {what}." + (f" Did you mean {close[0]!r}?" if close else "")
                               + f" Choose from {', '.join(plain_choices[:10])}" + (f" and {len(plain_choices) - 10} more." if len(plain_choices) > 10 else "."))
    return [language.shown(v) for v in marked]


def documented_order(documentation, column):
    order = documented(documentation, column).get("order")
    return [str(v) for v in order] if isinstance(order, (list, tuple)) else None


def default_order(names, totals, kind, documentation=None, column=None):
    """The sorting rule: ordered categories in their own order, time in time order, other names largest first."""
    names = list(dict.fromkeys(names))
    if kind == "T":
        return names                                                    # already in time order (prepared that way)
    order = documented_order(documentation, column)
    if order:
        plain_names = {language.plain(n): n for n in names}
        known = [plain_names[o] for o in order if o in plain_names]
        return known + [n for n in names if n not in known]
    natural = natural_order([language.plain(n) for n in names])
    if natural:
        lookup = {language.plain(n): n for n in names}
        return [lookup[n] for n in natural]
    return sorted(names, key=lambda n: (-totals.get(n, 0), language.plain(n)))


def apply_sort(plan, names, totals, kind, value_column, category_column, documentation=None, table_order=None):
    """The order of categories from sort= and ascending=, or the default rule."""
    if plan.sort is False:
        return list(dict.fromkeys(table_order if table_order is not None else names))
    if isinstance(plan.sort, (list, tuple)):
        wanted = [language.shown(str(v)) for v in plan.sort]
        present = [n for n in wanted if n in names]
        if not present:
            raise ChartProblem(f"none of the names in sort= are in the chart. The names are {', '.join(language.plain(n) for n in names[:10])}.")
        rest = [n for n in names if n not in present]
        if rest:
            plan.notes.append(f"Not in your sort list, so placed last: {', '.join(language.plain(n) for n in rest[:5])}{' ...' if len(rest) > 5 else ''}.")
        return present + rest
    if plan.sort is not None:
        if plan.sort == value_column:
            ascending = bool(plan.ascending)
            return sorted(names, key=lambda n: ((totals.get(n, 0) if ascending else -totals.get(n, 0)), language.plain(n)))
        if plan.sort == category_column:
            ascending = True if plan.ascending is None else bool(plan.ascending)
            natural = natural_order([language.plain(n) for n in names])
            if natural:
                lookup = {language.plain(n): n for n in names}
                ordered = [lookup[n] for n in natural]
            else:
                ordered = sorted(names, key=lambda n: language.plain(n).lower())
            return ordered if ascending else list(reversed(ordered))
        raise ChartProblem(f"sort={plan.sort!r} is not a column of this chart. Sort by {value_column!r} or {category_column!r}, "
                           "or give a list of names in your own order.")
    ordered = default_order(names, totals, kind, documentation=documentation, column=category_column)
    if plan.ascending is not None and kind != "T":
        ordered = list(reversed(ordered)) if plan.ascending else ordered
    return ordered


def rest_name(words, names):
    """The name of the bar or slice that adds the hidden ones together: "Other", unless the data has a row of that name
    already. Then it gets a name of its own, so the data's row and the added-up rest stay two things."""
    taken = {" ".join(language.plain(str(n)).split()).casefold() for n in names}
    name = words["other"]
    if name.casefold() in taken:
        name, count = words["other_rest"], 1
        while name.casefold() in taken:
            count += 1
            name = f"{words['other_rest']} {count}"
    return language.shown(name)


def can_be_added(value_column, documentation=None):
    """Whether a column's numbers may be added together, by what the query does to them (kinds.for_chart writes it down);
    by the column's name when the query does not say, or there is none."""
    entry = (documentation or {}).get(value_column)
    adds = entry.get("adds_up") if isinstance(entry, dict) else None
    return adds if isinstance(adds, bool) else not words.column_says(value_column, "not_additive")


def check_other_is_honest(value_column, documentation=None):
    """other=True adds hidden bars together, which is honest only for sums and counts."""
    if not can_be_added(value_column, documentation):
        raise DoesNotAddUp(f"other=True adds the hidden bars together, which is only honest for sums and counts, and {value_column!r} looks like an "
                           "average, a middle or highest value, a rate, a share or a count of different things. Leave other= out: the card then says how many are hidden.")


def period_names(spans, grain, lang, size, plan):
    """The words written once under a date axis: the month (day or week dates) or the year (month dates), each centred
    under its own stretch. Each span has its first "date" and the "room" it has in pixels; it gets "text" and "shade"
    (neighbours take turns in two greys). The year is written on the first month and wherever it changes; a year
    there is no room for goes in a note."""
    year_shown = set()
    for i, span in enumerate(spans):
        d, room = span["date"], span["room"]
        if grain == "month":
            choices = [str(d.year)]
        else:
            new_year = i == 0 or d.year != spans[i - 1]["date"].year
            full, short = language.MONTHS[lang][d.month - 1], language.SHORT_MONTHS[lang][d.month - 1]
            choices = ([f"{full} {d.year}"] if len(spans) == 1 else []) + ([f"{short} {d.year}"] if new_year else []) + [short]
        fits = [c for c in choices if len(c) * size * 0.62 <= room]
        span["text"] = fits[0] if fits else ""
        if str(d.year) in span["text"]:
            year_shown.add(d.year)
        if lang == "ar" and span["text"]:
            span["text"] = language.shown(span["text"])
        span["shade"] = i % 2
    missing_years = sorted({s["date"].year for s in spans} - year_shown)
    if missing_years:
        said = ", ".join(str(y) for y in missing_years)
        plan.notes.append(f"Year: {said}." if lang != "ar" else language.shown(f"السنة: {said}."))
    return spans
