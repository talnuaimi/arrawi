"""Changing the chart type keeps what the chart is about: the names it compares and the number it measures.

The words beside a chart are about one number column. A new chart type puts that same column where the new chart
needs it (a bar's numbers lie on x, a column's stand on y). A column that you name in the same call always wins. When
the new chart needs a number column that the old one cannot tell it, and the result has several to choose from, the
change is refused in one sentence that names them, so a chart never moves to another measure without a word.
"""
from ..words import column_says
from .plan import ROLES, ChartProblem
from .views.bars import FLAT, UPRIGHT

STANDING = set(UPRIGHT.values())
BARS = FLAT | STANDING
POINTS = ("scatter", "bubble")


def _several(value):
    return list(value) if isinstance(value, (list, tuple)) else [value] if value is not None else []


def measures(plan, kinds):
    """The number columns a chart draws, in the order x, y, value, size."""
    kind = plan.chart_type
    if kind in FLAT:
        found = [plan.x]
    elif kind in STANDING or kind in ("line", "area", "pie"):
        found = _several(plan.y)
    elif kind in POINTS:
        found = [plan.x, plan.y, plan.bubble_size]
    elif kind == "histogram":
        found = [plan.x]
    elif kind in ("number", "heatmap", "map"):
        found = [plan.value]
    elif kind == "interval":
        found = [plan.start, plan.finish]
    else:
        found = []
    return [c for c in found if c is not None and kinds.get(c) == "N"]


def _names(plan):
    """The column of names or dates a chart compares, and a heatmap's second one."""
    kind = plan.chart_type
    if kind in FLAT or kind in ("interval", "map"):
        return plan.y, None
    if kind == "heatmap":
        return plan.x, plan.y
    if kind in STANDING or kind in ("line", "area", "pie"):
        return plan.x, plan.breakdown
    return None, None


def _choose(new_type, role, columns, how="one number column"):
    listed = ", ".join(f"{role}={c!r}" for c in columns[:12])
    article = "an" if new_type[0] in "aeiou" else "a"
    raise ChartProblem(f"{article} {new_type.replace('_', ' ')} chart needs {how}, and there is more than one to choose from. "
                       f"Say which: {listed}.")


def carried(plan, new_type, table, kinds, options):
    """{role: column} for the columns the new chart type takes over from the chart before. options: what was typed in
    the same call. A role that is not in the answer is filled as for a new chart, where there is only one choice."""
    given = {role: options[role] for role in ROLES if options.get(role) is not None}
    taken = {str(c) for value in given.values() for c in _several(value)}
    beside = {getattr(plan, r) for r in ("breakdown", "panels")} - {None}           # these stay with the chart when it can show them
    category, second = _names(plan)
    if category in taken or kinds.get(category) not in ("C", "T"):
        category = None
    shown = [c for c in dict.fromkeys(measures(plan, kinds)) if c not in taken]
    numbers = [str(c) for c in table.columns if kinds.get(c) == "N" and str(c) not in taken and str(c) not in beside]

    def one(role):
        """The one number column for this role: the one shown before, or None when the result has just one."""
        if len(shown) == 1:
            return shown[0]
        if len(shown or numbers) > 1:
            _choose(new_type, role, shown or numbers)
        return None

    roles = {}
    if new_type in BARS:
        typed = {role: kinds.get(given[role]) for role in ("x", "y") if role in given and not isinstance(given[role], (list, tuple))}
        number_at = next((role for role, kind in typed.items() if kind == "N"), None)
        names_at = next((role for role, kind in typed.items() if kind in ("C", "T")), None)
        if len([r for r in ("x", "y") if r in given]) < 2:
            if number_at:
                roles["y" if number_at == "x" else "x"] = category
            else:
                free = "x" if new_type in FLAT else "y"
                if names_at:
                    free = "y" if names_at == "x" else "x"
                else:
                    roles["y" if free == "x" else "x"] = category
                roles[free] = one(free)
        if new_type.startswith(("grouped", "stacked")) and plan.breakdown is None and "breakdown" not in options \
                and second is not None and second not in taken:
            roles["breakdown"] = second
    elif new_type in ("line", "area", "pie"):
        if "x" not in given:
            roles["x"] = category
        if "y" not in given:
            lines = new_type != "pie" and plan.chart_type in ("line", "area") and len(shown) > 1       # several lines stay several lines
            roles["y"] = shown if lines else one("y")
    elif new_type == "histogram" and "x" not in given:
        roles["x"] = one("x")
    elif new_type == "number" and "value" not in given:
        roles["value"] = one("value")
    elif new_type == "map" and "value" not in given:
        amounts = [c for c in shown or numbers if not (column_says(c, "latitude") or column_says(c, "longitude"))]
        if len(amounts) > 1:
            _choose(new_type, "value", amounts)
        roles["value"] = amounts[0] if amounts else None
    elif new_type == "heatmap":
        if "value" not in given:
            roles["value"] = one("value")
        names = [c for c in table.columns if kinds.get(c) in ("C", "T")]
        if len(names) > 2 and "x" not in given and "y" not in given and category is not None:
            roles["x"], roles["y"] = category, second if second not in taken else None
    elif new_type in POINTS:
        places = ("x", "y", "bubble_size") if new_type == "bubble" else ("x", "y")
        if plan.chart_type == "map" and plan.x is not None:
            shown = [c for c in (plan.x, plan.y, plan.value if new_type == "bubble" else None) if c is not None and c not in taken]
        if plan.chart_type in POINTS and not taken & {plan.x, plan.y, plan.bubble_size}:
            roles.update({role: getattr(plan, role) for role in places if role not in given})
        else:
            free = [role for role in places if role not in given]
            if len(shown) > len(free) > 0:
                _choose(new_type, free[0], shown)
            order = free if len(shown) != 1 else sorted(free, key=("y", "x", "bubble_size").index)     # one measure goes up the chart
            roles.update(zip(order, shown))
        if plan.chart_type in POINTS and "point_labels" not in options:
            roles["point_labels"] = plan.point_labels
        missing = [role for role in places if role not in given and roles.get(role) is None]
        left = [c for c in numbers if c not in roles.values()]
        if missing and len(left) > len(missing):
            _choose(new_type, missing[0], left, "another number column")
    elif new_type == "interval":
        if "y" not in given and kinds.get(category) == "C":
            roles["y"] = category
        times = [c for c in table.columns if kinds.get(c) == "T"]
        missing = [role for role in ("start", "finish") if role not in given]
        if len(times) < 2 and len(numbers) > len(missing) > 0:
            _choose(new_type, missing[0], numbers, "a start and a finish")
    return {role: column for role, column in roles.items() if column is not None}


def turned(plan, new_type):
    """True when the names and the numbers change places, so the names written beside the axes change places too."""
    standing = STANDING | {"line", "area"}
    return (plan.chart_type in FLAT and new_type in standing) or (plan.chart_type in standing and new_type in FLAT)
