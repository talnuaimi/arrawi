"""The card's chart: the first one, picked by code from the analyst's chart rule or the shape of the result,
and the same chart at another size for a page."""
import re

import pandas as pd

from . import markup
from .checks import numbers_in
from .words import WORDS
from .charts import draw
from .kinds import for_chart
from .charts.layout import card_size
from .charts.plan import ChartProblem


MOST_ASKED_ROWS = 20


def asked_rows(card):
    """How many rows the person asked for ("top 10", LIMIT 10 in the query and 10 in the question), when the result
    has no more than that: those rows are all drawn, even when the card would fit fewer."""
    limit = re.findall(r"\bLIMIT\s+(\d+)\s*;?\s*$", card.sql or "", re.IGNORECASE)
    if not limit or card.result is None:
        return None
    wanted = int(limit[-1])
    if not 2 <= wanted <= MOST_ASKED_ROWS or len(card.result) > wanted:
        return None
    if wanted not in {value for _, value, _, _ in numbers_in(card.question or "")}:
        return None
    return len(card.result)


# ---------------------------------------------------------------------------------------------------------------------
# Percentages on the picture. What a result column is (steps.percent_points, steps.percent_fractions: read from the
# file's own % signs and from what the query does) decides how the picture writes it, the same reading the number
# check uses. The card's result is never changed; the picture is drawn from a copy in which a fraction (0.004 that
# is 0.4%) is turned into the percentage it is, once, and the % sign is put on by Arrawi. The unit the model
# proposes is only used where Arrawi knows nothing itself: it cannot put a % on a count or take one off a rate.
PERCENT = "{}%"


def _known_percentages(card):
    """{result column: "points" or "fraction"} for the columns Arrawi knows to be percentages."""
    if card.result is None:
        return {}
    from . import steps
    names = [str(c) for c in card.result.columns]
    known = {names[p]: "points" for p in steps.percent_points(card)}
    known.update({names[p]: "fraction" for p in steps.percent_fractions(card)})
    return {name: kind for name, kind in known.items() if names.count(name) == 1}


def shown_frame(card):
    """The result as the picture draws it: the same table, with each column that is a fraction of a percentage
    (0.004 for 0.4%) written as the percentage (0.4). Rounded to 12 figures so 0.004 * 100 is 0.4 and not 0.4000000001."""
    fractions = [name for name, kind in _known_percentages(card).items() if kind == "fraction"]
    if not fractions:
        return card.result
    frame = card.result.copy()
    for name in fractions:
        if pd.api.types.is_numeric_dtype(frame[name]):
            frame[name] = (frame[name].astype(float) * 100).map(lambda v: v if pd.isna(v) else float(f"{v:.12g}"))
    return frame


def _measures(chart):
    """The number columns whose values the chart's unit is written on."""
    plan, table = chart.plan, chart.table
    def numeric(names):
        names = [names] if isinstance(names, str) else list(names or [])
        return [n for n in names if n in table.columns and pd.api.types.is_numeric_dtype(table[n]) and not pd.api.types.is_bool_dtype(table[n])]
    if plan.chart_type == "table":
        return numeric([str(c) for c in table.columns if chart.kinds.get(c) == "N"] if getattr(chart, "kinds", None) else list(table.columns))
    if plan.chart_type == "histogram":
        return numeric(plan.x)
    return numeric(plan.value) or numeric(plan.y) or ([] if plan.chart_type in ("scatter", "bubble") else numeric(plan.x))


def with_percent(card, chart, proposed=False):
    """The chart with the % sign Arrawi knows it needs: on when every number it writes the unit on is a percentage,
    off when only some are (a count beside a rate never gets one sign for both). A unit you set yourself with
    redraw(unit=...) is yours and stays. proposed: the chart's unit came from the model, not from you."""
    if chart is None:
        return chart
    if proposed and "unit" in (chart.plan.given or []):
        chart.plan.given.remove("unit")
    if "unit" in (chart.plan.given or []):
        return chart
    known = _known_percentages(card)
    measures = _measures(chart)
    if proposed and measures and chart.plan.unit and any(str(sign) in str(chart.plan.unit) for sign in WORDS["numbers"]["percent_signs"]):
        from . import steps                                 # a % the model proposes stays only on numbers that may be
        names = [str(c) for c in card.result.columns]       # percentages by the number check's own reading
        allowed = {names[p] for p in steps.percent_columns(card)}
        if not all(m in allowed for m in measures):
            chart = chart.copy(unit=None)
    if not known or not measures or not any(m in known for m in measures):
        return chart
    wanted = PERCENT if all(m in known for m in measures) else None
    return chart if chart.plan.unit == wanted else chart.copy(unit=wanted)


def first_chart(card, chart_type=None, plan=None):
    """The first chart, picked by code from the chart rule the analyst named, or from the shape of the result."""
    if card.result is None or card.result.empty:
        card.chart = None
        return
    documentation = for_chart(card)                         # the table's documentation and what each result column holds
    sizing = (card.title, f"{card.subtitle} {markup.plain(card.text)}")
    names = set()
    for column in card.result.columns:
        if not pd.api.types.is_numeric_dtype(card.result[column]):
            names.update(str(v) for v in card.result[column].dropna().unique()[:5000])
    extra = {}
    if card.highlight and str(card.highlight) in names:
        extra["highlight"] = str(card.highlight)
    if card.unit and isinstance(card.unit, str) and card.unit.count("{}") == 1:
        extra["unit"] = card.unit
    shown = shown_frame(card)
    tries = []
    averaged = bool(card.sql and re.search(r"\b(avg|average|mean|median)\s*\(", card.sql, re.IGNORECASE))
    if chart_type:
        tries.append({"chart_type": chart_type, **({"task": card.task} if card.task else {})})
    if card.task and averaged and str(card.task).endswith(".shares"):
        if not chart_type:
            card.checks.append(f"Not drawn as parts of a whole ({card.task}): the query takes averages, and averages are not parts of a whole.")
    elif card.task:
        tries.append({"task": card.task})
    tries.append({})
    last = None
    rows = asked_rows(card)
    for base in tries:
        choices = [extra, {k: v for k, v in extra.items() if k != "highlight"}, {}]
        if rows:
            choices.insert(0, {**extra, "top": rows})
        labels = [c for c in card.result.columns if not pd.api.types.is_numeric_dtype(card.result[c])]
        if "highlight" in extra and len(labels) == 1 and str(base.get("task", "")).split(".")[0] in ("cnn", "nn", "nnn", "ntt"):
            choices.insert(0, {**extra, "point_labels": labels[0]})       # a named point on a scatter needs its names
        for options in choices:
            try:
                card.chart = with_percent(card, draw(shown, size=card.size, lang=card.answer_in, documentation=documentation,
                                                     title=sizing[0], subtitle=sizing[1], **base, **options), proposed=True)
                if base.get("chart_type") is None and chart_type:
                    card.checks.append(f"The chart {chart_type} did not fit this result, so Arrawi chose one: {last}")
                    card.chart.plan.notes.insert(0, f"A {chart_type.replace('_', ' ')} chart does not fit this result, so this is a "
                                                    f"{card.chart.plan.chart_type.replace('_', ' ')} chart instead: {last}"
                                                 if card.answer_in != "ar" else
                                                 f"الرسم المطلوب ({chart_type}) لا يناسب هذه النتيجة، فهذا رسم آخر يناسبها.")
                elif "task" not in base and card.task and not chart_type and last:   # the chart rule the analyst named did not fit: said, not hidden
                    card.checks.append(f"The chart rule {card.task} did not fit this result, so Arrawi chose from the result's shape: {last}")
                return
            except ChartProblem as problem:
                last = str(problem)
    try:
        card.chart = with_percent(card, draw(shown, chart_type="table", size=card.size, lang=card.answer_in, title=sizing[0], subtitle=sizing[1]))
        card.checks.append(f"No chart fits this result, so it is shown as a table: {last}")
    except ChartProblem as problem:
        card.chart = None
        card.checks.append(f"No chart: {problem}")


def resized(card, size):
    """The same chart at another size (for a dashboard). No model call."""
    if card.chart is None:
        return None
    size = card_size(size)
    if tuple(card.chart.plan.size) == size:
        return card.chart
    return card.chart.copy(size=size)
