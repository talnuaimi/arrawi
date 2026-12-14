"""The card's chart: the first one, picked by code from the analyst's chart rule or the shape of the result,
and the same chart at another size for a page."""
import re

import pandas as pd

from . import markup
from .checks import numbers_in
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
                card.chart = draw(card.result, size=card.size, lang=card.answer_in, documentation=documentation,
                                  title=sizing[0], subtitle=sizing[1], **base, **options)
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
        card.chart = draw(card.result, chart_type="table", size=card.size, lang=card.answer_in, title=sizing[0], subtitle=sizing[1])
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
