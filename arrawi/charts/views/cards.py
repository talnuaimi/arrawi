"""Cards made of words and numbers, not pictures: number, date_range and table."""
import html as markup

import numpy
import pandas as pd

from .. import language
from ..columns import as_dates, label_text
from ..language import NumberFormat, date_text, grain_of
from ..plan import ChartProblem
from .common import need_kind, numbers

NAMES = ["number", "date_range", "table"]
PANELS = False


def fill(plan, table, kinds):
    typed = [c for c in dict.fromkeys((plan.x, plan.y)) if kinds.get(c) == "N"] if plan.chart_type == "number" else []
    if len(set(typed) | ({plan.value} - {None} if typed else set())) > 1:
        raise ChartProblem("a number card shows one number. Name it with value=.")
    if typed:
        plan.value = typed[0]
    if plan.chart_type == "number" and plan.value is None:
        plan.value = next((c for c in table.columns if kinds[c] == "N"), None)
    if plan.chart_type == "date_range":
        times = [c for c in table.columns if kinds[c] == "T"]
        if plan.start is None and times:
            plan.start = times[0]
        if plan.finish is None and times:
            plan.finish = times[1] if len(times) > 1 else times[0]
    return plan


def prepare(plan, table, kinds, canvas):
    if plan.chart_type == "number":
        need_kind(table, kinds, plan.value, "value", ("N",), "a number")
        if len(table) != 1:
            raise ChartProblem(f"a number card shows one row, and this result has {len(table):,}. Use a chart, or sum it in the query.")
    if plan.chart_type == "date_range":
        need_kind(table, kinds, plan.start, "start", ("T",), "dates")
        need_kind(table, kinds, plan.finish, "finish", ("T",), "dates")
    return table


def domains(plan, frame, canvas):
    return {}


def html_text(text):
    return markup.escape(language.plain(text))


def _bdi(text):
    return f"<bdi>{html_text(text)}</bdi>"


def _own_unit(canvas, column):
    """The unit a column's own numbers are written with, when its documentation gives one ("{}%" for a rate)."""
    entry = (canvas.documentation or {}).get(column)
    unit = entry.get("unit") if isinstance(entry, dict) else None
    return unit if isinstance(unit, str) and unit.count("{}") == 1 else None


def content(plan, table, canvas):
    """What the card says, as plain parts. The page (html) and the saved picture are both written from this,
    so they always show the same words and numbers."""
    if plan.chart_type == "number":
        value = numbers(table, plan.value).iloc[0]
        fmt = NumberFormat([value], canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
        written = table[plan.value].iloc[0]                 # a whole number goes to the card as it is, so no digit of a
        if isinstance(written, (int, numpy.integer)) and not isinstance(written, (bool, numpy.bool_)):   # long one is lost
            value = int(written)
        caption = []
        for column in table.columns:
            if column == plan.value:
                continue
            cell = table[column].iloc[0]
            if canvas.kinds.get(column) == "N":
                text = NumberFormat([cell], canvas.lang, _own_unit(canvas, column), None, canvas.short, canvas.style.thousands_letter).text(cell)
            elif canvas.kinds.get(column) == "T":
                text = date_text(as_dates(column, table[column]).iloc[0], "day", canvas.lang)
            else:
                text = label_text(cell) or "–"
            caption.append((str(column).replace("_", " "), text))
        return {"kind": "number", "value": fmt.text(value), "name": str(plan.value).replace("_", " "), "caption": caption}
    if plan.chart_type == "date_range":
        first = as_dates(plan.start, table[plan.start]).min()
        last = as_dates(plan.finish, table[plan.finish]).max()
        if pd.isna(first) or pd.isna(last):
            raise ChartProblem("the dates are empty, so there is no range to show.")
        grain = "hour" if (first.hour or last.hour) else "day"
        days = (last.normalize() - first.normalize()).days + 1
        words = canvas.words
        return {"kind": "date_range", "first": date_text(first, grain, canvas.lang), "to": words["to"],
                "last": date_text(last, grain, canvas.lang), "caption": words["day"] if days == 1 else words["days"].format(n=days)}
    return _table(plan, table, canvas)


def html(found):
    """The card's words as HTML, from content()."""
    if found["kind"] == "number":
        caption = [f"{html_text(name)}: {_bdi(text)}" for name, text in found["caption"]]
        return (f"<p class='ar-number'>{_bdi(found['value'])}</p><p class='ar-caption'>{html_text(found['name'])}"
                + (" · " + " · ".join(caption) if caption else "") + "</p>")
    if found["kind"] == "date_range":
        return (f"<div class='ar-range'><b>{_bdi(found['first'])}</b><span>{html_text(found['to'])}</span>"
                f"<b>{_bdi(found['last'])}</b></div><p class='ar-caption'>{html_text(found['caption'])}</p>")
    head = "".join(f"<th class='{'ar-num' if number else ''}'>{html_text(name)}</th>" for name, number in found["head"])
    body = []
    for cells, marked in zip(found["rows"], found["marked"]):
        row = "".join(f"<td class='{'ar-num' if number else ''}'>{_bdi(text)}</td>".replace(" class=''", "")
                      for text, (_, number) in zip(cells, found["head"]))
        body.append(f"<tr class='{'ar-marked' if marked else ''}'>{row}</tr>")
    return f"<table class='ar-table'><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _all_whole(column):
    """Whole numbers sort as themselves, so two very long numbers one apart stay in their order."""
    return all(isinstance(v, (int, numpy.integer)) and not isinstance(v, bool) for v in column.dropna())


def _sorted(plan, table, kinds):
    """The table's rows in the order sort= and ascending= ask for. Numbers go largest first unless ascending=True;
    names and dates go first to last unless ascending=False. Empty cells go last."""
    if plan.sort is None or plan.sort is False:
        if plan.ascending is not None and plan.sort is None:
            raise ChartProblem("ascending= on a table needs sort= as well: name the column to sort by, such as "
                               f"sort={str(table.columns[0])!r}.")
        return table
    if isinstance(plan.sort, (list, tuple)):
        first = table.columns[0]
        names = [str(label_text(v)) for v in table[first]]
        wanted = {str(v): position for position, v in enumerate(plan.sort)}
        if not any(n in wanted for n in names):
            raise ChartProblem(f"none of the names in sort= are in the table's first column, {first!r}.")
        order = sorted(range(len(names)), key=lambda i: (wanted.get(names[i], len(wanted)), i))
        return table.iloc[order]
    if plan.sort not in table.columns:
        raise ChartProblem(f"sort={plan.sort!r} is not a column of this table. The columns are {', '.join(map(str, table.columns))}.")
    kind = kinds.get(plan.sort)
    whole = kind == "N" and (pd.api.types.is_integer_dtype(table[plan.sort]) or table[plan.sort].dtype == object)
    keys = table[plan.sort] if whole and _all_whole(table[plan.sort]) else numbers(table, plan.sort) if kind == "N" else as_dates(plan.sort, table[plan.sort]) if kind == "T" \
        else table[plan.sort].map(lambda v: None if label_text(v) is None else str(label_text(v)).lower())
    ascending = (kind != "N") if plan.ascending is None else bool(plan.ascending)
    return table.loc[keys.sort_values(ascending=ascending, kind="stable", na_position="last").index] if table.index.is_unique \
        else table.iloc[keys.reset_index(drop=True).sort_values(ascending=ascending, kind="stable", na_position="last").index]


def _together(table, kinds):
    """Rows that share a first name stay together, and the second names come in one order in every group
    (Off-plan before Ready each time, if Off-plan came first), whatever order the query left them in."""
    names = [c for c in table.columns[:2] if kinds.get(c) not in ("N", "T")]
    if len(names) < 2 or len(table) < 3:
        return table
    first, second = (table[c].map(lambda v: str(label_text(v))) for c in names)
    rank1 = {v: i for i, v in enumerate(dict.fromkeys(first))}
    rank2 = {v: i for i, v in enumerate(dict.fromkeys(second))}
    keys = sorted(range(len(table)), key=lambda i: (rank1[first.iloc[i]], rank2[second.iloc[i]], i))
    return table.iloc[keys]

SMALL_TABLE = 12                                         # rows a table always shows in full, however small the card


def _table(plan, table, canvas):
    rows = max(1, int((canvas.height - 30) // 26))
    if len(table) <= SMALL_TABLE and not canvas.on_grid:
        rows = max(rows, len(table))                     # a small table is always shown whole: the card grows to hold it
    kinds = canvas.kinds
    shown = _sorted(plan, table, kinds)
    if plan.sort is None:
        shown = _together(shown, kinds)
    if plan.top is not None:
        shown = shown.head(int(plan.top))
    if len(shown) > rows:
        plan.notes.append(canvas.words["rows_shown"].format(shown=rows, total=len(shown)))
        shown = shown.head(rows)
    formats = {c: NumberFormat(numbers(table, c), canvas.lang, plan.unit or _own_unit(canvas, c), plan.decimals, canvas.short, canvas.style.thousands_letter)
               for c in table.columns if kinds.get(c) == "N"}
    grains = {c: grain_of(as_dates(c, table[c])) for c in table.columns if kinds.get(c) == "T"}
    first = table.columns[0]
    body, marks = [], []
    for row in shown.itertuples(index=False, name=None):   # each value as its own column keeps it: a row read as one
        cells = []                                          # series turns a long identifier beside a price into a float
        for column, value in zip(table.columns, row):
            if column in formats:
                cells.append(formats[column].text(value))
            elif column in grains:
                cells.append(date_text(as_dates(column, pd.Series([value])).iloc[0], grains[column], canvas.lang))
            else:
                cells.append(label_text(value) or "–")
        body.append(cells)
        marks.append(plan.highlight is not None and str(label_text(row[0])) == str(plan.highlight))
    return {"kind": "table", "head": [(str(c).replace("_", " "), c in formats) for c in table.columns], "rows": body, "marked": marks}
