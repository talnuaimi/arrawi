"""The first chart, picked by code the same way every time: from the task in the chart rules when one is named,
otherwise from the shape of the result (which kinds of columns, in which order, and how many rows).
The model never picks the first chart.
"""
import os
import re

import yaml

from .. import words
from .columns import is_month_column
from .plan import ChartProblem, Plan

RULES_FILE = os.path.join(os.path.dirname(__file__), "chart_rules.yaml")

# The chooser's view names and the chart that draws each one. None: not drawn yet, so the next view is used.
FROM_CHOOSER = {
    "card": ("number", {}), "range": ("date_range", {}), "table": ("table", {}), "pivot": ("table", {}),
    "bars": ("bar", {}), "columns": ("column", {}), "dots": ("dot", {}), "pie": ("pie", {}), "histogram": ("histogram", {}),
    "line": ("line", {}), "multiline": ("line", {}), "smalllines": ("line", {"panels": True}),
    "scatter": ("scatter", {}), "groupScatter": ("scatter", {"breakdown": True}), "smallscatter": ("scatter", {"panels": True}),
    "bubble": ("bubble", {}), "heatmap": ("heatmap", {}), "labeled": ("heatmap", {"labels": True}),
    "grouped": ("grouped_bar", {}), "stacked": ("stacked_bar", {}), "deviation": ("deviation", {}), "intervals": ("interval", {}),
    "points": None, "pairplots": None, "shadescatter": None, "nested": None, "facetheats": None,
}

_rules = {}


def rules():
    if not _rules:
        with open(RULES_FILE, encoding="utf-8") as file:
            _rules.update(yaml.safe_load(file))
    return _rules


def limit(name):
    """One of the chooser's numbers, from the limits section of chart_rules.yaml."""
    return rules()["limits"][name]


def task_row(task):
    for case in rules()["cases"]:
        for row in case.get("tasks", []):
            if row["task"] == task:
                return row
    known = [row["task"] for case in rules()["cases"] for row in case.get("tasks", [])]
    import difflib
    close = difflib.get_close_matches(str(task), known, n=2)
    raise ChartProblem(f"task={task!r} is not in the chart rules." + (f" Did you mean {' or '.join(close)}?" if close else ""))


def views_for_task(task):
    """The task's views as chart names, first choice first, skipping views not drawn yet."""
    row = task_row(task)
    found = []
    for view in [row["view"]] + list(row.get("other_views") or []):
        if FROM_CHOOSER.get(view):
            found.append(FROM_CHOOSER[view])
    return found or [("table", {})]


def _columns(table, kinds, kind):
    return [c for c in table.columns if kinds[c] == kind]


def choose(table, kinds, task=None, documentation=None, lang="en", size=(2, 1)):
    if task:
        chart_type, extra = views_for_task(task)[0]
        plan = Plan(chart_type=chart_type)
        plan.notes.append(f"Chosen from task {task}.")
        _roles_from_task(plan, extra, table, kinds, task)
        _check_pie(plan, table, kinds, task, documentation)
        plan = _check_pivot(plan, table, kinds, task)
        _check_date_columns(plan, table, kinds, size)
        return plan
    plan = _from_shape(table, kinds)
    _check_date_columns(plan, table, kinds, size)
    return plan


def _check_date_columns(plan, table, kinds, size):
    """Columns over dates show every period. When there are too many periods to fit as columns, a line instead."""
    if plan.chart_type != "column" or plan.breakdown or plan.panels or not _columns(table, kinds, "T") or not _columns(table, kinds, "N"):
        return
    from .layout import card_pixels, most_date_columns
    from .style import read_style
    width = card_pixels(read_style(None), size)[0] - 40
    periods = table[_columns(table, kinds, "T")[0]].nunique()
    if periods > most_date_columns(width):
        plan.chart_type = "line"
        plan.notes.append(f"A line, not columns: {periods} periods are too many for columns on this card.")


def _roles_from_task(plan, extra, table, kinds, task):
    names, measures = _columns(table, kinds, "C"), _columns(table, kinds, "N")
    if extra.get("panels") and len(names) >= 1:
        plan.panels = names[-1]
    if extra.get("breakdown") and names:
        plan.breakdown = names[-1]
    if extra.get("labels"):
        plan.labels = True
    if plan.chart_type in ("heatmap",) and measures:
        plan.value = measures[-1]


def _check_pivot(plan, table, kinds, task):
    """Exact numbers for each pair of two names (a pivot table in the chooser, not drawn yet) become grouped bars with
    every number written on them, when the groups are few enough to tell apart. Otherwise the table."""
    if plan.chart_type != "table" or views_for_task(task)[0] != FROM_CHOOSER["pivot"] or task_row(task).get("view") != "pivot":
        return plan
    names, measures = _columns(table, kinds, "C"), _columns(table, kinds, "N")
    if len(names) != 2 or len(measures) != 1 or len(table.columns) != 3:
        return plan
    if table[names[1]].nunique() > limit("pivot_groups") or table[names[0]].nunique() > limit("pivot_names"):
        return plan
    shaped = _from_shape(table, kinds)
    if not shaped.chart_type.startswith("grouped"):
        return plan
    shaped.labels = True
    shaped.notes.append(f"Chosen from task {task}: grouped bars with every number written, instead of a table.")
    return shaped


def _check_pie(plan, table, kinds, task, documentation=None):
    """Pie only for five parts or fewer, every part zero or more. Otherwise the next view (bars)."""
    if plan.chart_type != "pie":
        return
    measures = _columns(table, kinds, "N")
    most = limit("pie_parts")
    if len(table) > most or not measures or (table[measures[0]] < 0).any():
        plan.chart_type = "bar"
        plan.notes.append(f"Bars, not a pie: a pie needs {most} parts or fewer, all zero or more.")
    elif not_parts(measures[0], documentation, table[measures[0]]):
        plan.chart_type = "bar"
        plan.notes.append(f"Bars, not a pie: {measures[0]!r} looks like an average, a rate, a count of different things, or percentages that do not come to 100% together, and those are not parts of a whole.")


def not_parts(column, documentation=None, values=None):
    """An average, a rate or a price: not parts of a whole. What the query does decides. Where it does not say, the
    column's name does, and a column named for a share or a percentage is a whole when its values come to 100% together:
    the occupancy of two hotels, 10% and 40%, does not."""
    entry = (documentation or {}).get(column)
    if isinstance(entry, dict) and isinstance(entry.get("adds_up"), bool):
        return not entry["adds_up"]
    if not words.column_says(column, "not_additive"):
        return False
    if not words.column_says(column, "parts_of_a_whole"):
        return True
    unit = str(entry.get("unit") or "") if isinstance(entry, dict) else ""
    if values is None or float(values.max()) > 100 or unit and not re.search(r"[%٪]", unit):        # an amount: a share of the profit in AED, 500 shares
        return False
    total, rounded = float(values.sum()), 0.5 * max(1, len(values))
    return not any(abs(total - whole) <= rounded * whole / 100 + 1e-9 for whole in (1, 100))


def _from_shape(table, kinds):
    """The first chart from the result's shape, following the class chooser."""
    rows = len(table)
    names, measures, times = _columns(table, kinds, "C"), _columns(table, kinds, "N"), _columns(table, kinds, "T")
    unique = {c: table[c].nunique(dropna=False) for c in table.columns}
    if rows == 1 and measures and not names and not times:
        return Plan(chart_type="number", value=measures[0])
    if rows == 1 and len(times) == 2 and not measures:
        return Plan(chart_type="date_range", start=times[0], finish=times[1])
    if len(times) >= 2 and names and not measures and unique[names[0]] == rows:
        return Plan(chart_type="interval", y=names[0], start=times[0], finish=times[1])
    if len(times) == 1 and rows > 1 and not names and not measures:
        return Plan(chart_type="date_range", start=times[0], finish=times[0])
    if times and measures:
        time = times[0]
        if len(measures) > 1 and not names:
            return Plan(chart_type="line", x=time, y=measures)
        if names:
            groups = unique[names[0]]
            if groups <= limit("colours"):
                return Plan(chart_type="line", x=time, y=measures[0], breakdown=names[0])
            return Plan(chart_type="line", x=time, y=measures[0], panels=names[0])
        periods = unique[time]
        return Plan(chart_type="line" if periods >= limit("line_periods") else "column", x=time, y=measures[0])
    if len(measures) >= 2 and rows >= 3:
        x, y = measures[0], measures[1]
        plan = Plan(chart_type="bubble" if len(measures) >= 3 else "scatter", x=x, y=y)
        if len(measures) >= 3:
            plan.bubble_size = measures[2]
        for name in names:
            if unique[name] == rows and rows <= limit("point_labels"):
                plan.point_labels = name
            elif unique[name] <= limit("colours") and plan.breakdown is None:
                plan.breakdown = name
            elif plan.panels is None and plan.breakdown is None:
                plan.panels = name
        return plan
    if len(names) >= 2 and measures:
        first, second = names[0], names[1]
        if unique[second] <= limit("grouped_bars") and unique[first] * unique[second] == rows or unique[second] <= limit("grouped_bars_always"):
            return Plan(chart_type="grouped_bar", y=first, x=measures[0], breakdown=second)
        return Plan(chart_type="heatmap", x=second if unique[second] <= unique[first] else first,
                    y=first if unique[second] <= unique[first] else second, value=measures[0])
    if names and measures:
        name = names[0]
        if unique[name] == rows:
            if is_month_column(name, table, name):           # January to December from left to right, every month shown
                return Plan(chart_type="column", x=name, y=measures[0])
            if (table[measures[0]].dropna() < 0).any() and (table[measures[0]].dropna() > 0).any():
                return Plan(chart_type="deviation", y=name, x=measures[0])
            return Plan(chart_type="bar", y=name, x=measures[0])
        return Plan(chart_type="table")
    if measures and not names and rows > 1:
        return Plan(chart_type="histogram", x=measures[0])
    return Plan(chart_type="table")
