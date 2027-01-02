"""The card's chart: the first one, picked by code from the analyst's chart rule or the shape of the result,
and the same chart at another size for a page."""
import copy
import re

import pandas as pd

from . import markup, quantity, scale
from .checks import Check, _numbers_at as numbers_at, code_of, currencies_in, numbers_in, sentences, unsourced_numbers
from .words import WORDS
from .charts import draw
from .charts.carry import measures
from .kinds import for_chart
from .lineage import ordered_by, ranks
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
    """{result column: "points" or "fraction"} for the columns Arrawi knows to be percentages, or changes in
    percentage points, on a scale it is sure of (quantity.py)."""
    return {name: entry["scale"] for name, entry in quantity.named(card).items()
            if entry["what"] in quantity.PERCENTAGES and entry["scale"] in ("points", "fraction")}


def column_units(card, lang="en"):
    """{result column: how its numbers are written} for the columns whose unit Arrawi is sure of: the % sign of a
    percentage, "pp" for a change in percentage points, and the currency a file writes ("AED 1200")."""
    units = {}
    for name, entry in quantity.named(card).items():
        if entry["what"] in quantity.PERCENTAGES and entry["scale"] in ("points", "fraction"):
            units[name] = PERCENT if entry["what"] == quantity.PERCENTAGE else WORDS["numbers"]["percentage_points"]["ar" if lang == "ar" else "en"]
        elif entry["what"] == quantity.AMOUNT and entry["unit"] and str(entry["unit"]).count("{}") == 1:
            units[name] = str(entry["unit"])
        elif (entry["what"] == quantity.AMOUNT or entry.get("worth")) and isinstance(getattr(card, "unit", None), str) and card.unit.count("{}") == 1:
            codes = set().union(*currencies_in(card.unit).values()) if currencies_in(card.unit) else set()
            if (entry["currency"] or entry.get("worth")) in codes:                   # the words' own way to write it, on the amounts alone: never on 52 flats
                units[name] = scale.without(card.unit) if entry.get("times") else card.unit
    return units


def _with_units(documentation, card):
    """The chart's documentation with each column's own unit, so a table writes a rate with its % and a count without."""
    documentation = dict(documentation or {})
    for name, unit in column_units(card, card.answer_in).items():
        entry = documentation.get(name)
        documentation[name] = {**(entry if isinstance(entry, dict) else {"description": entry} if entry else {}), "unit": unit}
    return documentation or None


def shown_frame(card):
    """The result as the picture draws it: the same table, with each column that is a fraction of a percentage
    (0.004 for 0.4%) written as the percentage (0.4). Rounded to 12 figures so 0.004 * 100 is 0.4 and not 0.4000000001."""
    fractions = [name for name, kind in _known_percentages(card).items() if kind == "fraction"]
    full = quantity.in_full(card)                           # and each column kept in thousands multiplied out
    if not fractions:
        return full
    frame = full.copy()
    for name in fractions:
        if pd.api.types.is_numeric_dtype(frame[name]):
            frame[name] = (frame[name].astype(float) * 100).map(lambda v: v if pd.isna(v) else float(f"{v:.12g}"))
    return frame


def _measures(chart):
    """The number columns whose values the chart's unit is written on."""
    plan, table = chart.plan, chart.table
    def numeric(names):
        names = [names] if isinstance(names, str) else list(names or [])
        kinds = getattr(chart, "kinds", None) or {}          # a floor or a month is a name on the chart, though it is written in digits
        return [n for n in names if n in table.columns and kinds.get(n, "N") == "N" and pd.api.types.is_numeric_dtype(table[n]) and not pd.api.types.is_bool_dtype(table[n])]
    if plan.chart_type == "table":
        return numeric([str(c) for c in table.columns if chart.kinds.get(c) == "N"] if getattr(chart, "kinds", None) else list(table.columns))
    if plan.chart_type == "histogram":
        return numeric(plan.x)
    return numeric(plan.value) or numeric(plan.y) or ([] if plan.chart_type in ("scatter", "bubble") else numeric(plan.x))


def with_percent(card, chart, proposed=False):
    """The chart with the unit Arrawi knows its numbers have. When every number the unit is written on is of one
    kind Arrawi is sure of (percentages, changes in percentage points, amounts the file writes with their currency),
    that unit is put on; when they are of different kinds (a count beside a rate) the chart has no one unit, and a
    table writes each column with its own. A unit the model proposes is used only where Arrawi knows nothing that
    contradicts it: it cannot put a % on a count or a temperature, nor a currency on a count or a percentage.
    A unit you set yourself with redraw(unit=...) is yours and stays. proposed: the chart's unit came from the model."""
    if chart is None:
        return chart
    again = False
    if proposed and "unit" in (chart.plan.given or []):
        chart.plan.given.remove("unit")
        again = True                                        # drawn while the unit still counted as yours: draw it again
    entries, units = quantity.named(card), column_units(card, chart.plan.lang)
    measures = _measures(chart)
    sizes = [(entries.get(m) or {}).get("times") for m in measures]
    if "unit" in (chart.plan.given or []):                  # yours, but the numbers are in full now: "{} thousand AED" is "{} AED"
        said = scale.without(chart.plan.unit) if sizes and all(size and size != 1 for size in sizes) else chart.plan.unit
        return chart if said == chart.plan.unit else chart.copy(unit=said)
    unit = chart.plan.unit
    if unit is None and measures and isinstance(getattr(card, "unit", None), str) and currencies_in(card.unit):
        codes = set().union(*currencies_in(card.unit).values())                # back to the money after a chart of flats
        if all((entries.get(m) or {}).get("what") == quantity.AMOUNT and entries[m]["currency"] in codes for m in measures):
            unit = card.unit
    if unit and sizes and (all(sizes) or any(size and size != 1 for size in sizes)):    # every number drawn is in full: no "thousand" of the model's beside it
        unit = scale.without(unit)
    if unit in _own_units(card) and unit != getattr(card, "unit", None):   # a unit Arrawi put on for other numbers (the chart
        unit = None                                         # showed a rate, now a count): worked out afresh, never carried over
    if measures and unit:                                   # a unit from the model, now or at the first draw
        whats = [(entries.get(m) or {}).get("what") for m in measures]
        if quantity.has_percent(unit):                      # a % only on percentages (a change in points is not one), or on numbers nothing is known about
            if not all(what == quantity.PERCENTAGE or (entries.get(m) or {}).get("by") is None and what in (quantity.NUMBER, None)
                       for m, what in zip(measures, whats)):
                unit = None
        else:
            named = currencies_in(unit)
            codes = set().union(*named.values()) if named else set()
            paid = [name for name, entry in entries.items() if entry["what"] == quantity.AMOUNT and entry["currency"] in codes]
            if codes and paid and not any(m in paid or (entries.get(m) or {}).get("worth") in codes for m in measures):       # the money is in another column of this result: these are
                unit = None                                                   # flats, visitors, days
            elif codes and any((entries.get(m) or {}).get("worth") == "" or (entries.get(m) or {}).get("worth") not in (None, *codes) for m in measures):
                unit = None                                                   # a share of the money, or the amount in another currency
            elif codes and any(what in (quantity.COUNT,) + quantity.PERCENTAGES
                             or (what == quantity.AMOUNT and entries[m]["currency"] not in codes) for m, what in zip(measures, whats)):
                unit = None
    own = [units.get(m) for m in measures]
    if any(own):
        unit = own[0] if all(own) and len(set(own)) == 1 else None
    return chart.copy(unit=unit) if again or chart.plan.unit != unit else chart


def note_measure(card, before):
    """A line for the author when a redraw put another number column on the chart than the one it showed when the words
    were written ("AED 3,000 in revenue" beside a chart of sales). Taken away when the chart shows that column again.
    The words stay as they are: only you know which of the two you meant."""
    written_for = card.written_for
    if written_for is None:                                 # a card from a file that does not keep it
        earlier = next((line for line in card.checks if code_of(line) == "chart_measure"), None)
        listed = getattr(earlier, "items", None)
        written_for = card.written_for = list(listed[1]) if listed and len(listed) == 2 else measures(before.plan, before.kinds)
    card.checks = [line for line in card.checks if code_of(line) != "chart_measure"]
    now = measures(card.chart.plan, card.chart.kinds)
    if now and written_for and not set(now) & set(written_for) and (card.title or card.subtitle or card.text):
        card.checks = card.checks + [Check("chart_measure", f"Review the chart: it now shows {', '.join(now)}, and the words were written when it "
                                                            f"showed {', '.join(written_for)}.", [now, written_for])]


def with_words(chart, title, subtitle, **changes):
    """The chart drawn with other words above it. What was said about how it came to be ("a map does not fit this result")
    is still true, so it stays; what the drawing itself says is said afresh."""
    drawn = chart.copy(title=title, subtitle=subtitle, **changes)
    if chart.plan.notes and "lang" not in changes:
        own = chart.copy().plan.notes
        drawn.plan.notes = [note for note in chart.plan.notes if note not in own and note not in drawn.plan.notes] + drawn.plan.notes
    return drawn


def words_are_new(card):
    """The words on the card were written now: they go with the number columns its chart shows now. A table shows them
    all and names none, so nothing is kept to compare a later chart with."""
    card.written_for = measures(card.chart.plan, card.chart.kinds) if card.chart is not None else []


def asks_for_the_chart(card):
    """The line a model is sent when the chart shows another number than the words were written about. "" when it does not."""
    line = next((line for line in card.checks if code_of(line) == "chart_measure"), None)
    if line is None or card.chart is None:
        return ""
    before = f", and the words tell of {', '.join(card.written_for)}" if card.written_for else ""
    return f"Its chart now shows {', '.join(measures(card.chart.plan, card.chart.kinds))}{before}. Write about the number the chart shows."


def speaks_of_the_chart(card, earlier):
    """Whether a card's new words go with the number its chart shows. Asked only of a card that says the chart shows
    another number than the words (chart_measure). Words that are the same as on the earlier card do not settle it; new
    words do when they name a column on the chart, or give a number of it. A number that only the columns shown before
    account for keeps the line, whatever the title says; unless the words name that column, and give a number of the
    chart too ("sales fell to 5, while revenue reached 900")."""
    if card.chart is None or not any(code_of(line) == "chart_measure" for line in card.checks):
        return True

    def said(one):
        return " ".join(markup.plain(str(part or "")) for part in (one.title, one.subtitle, one.text))
    if markup.plain(card.text or "") == markup.plain(earlier.text or "") or card.result is None:
        return False
    result = quantity.in_full(card)
    words_now, names = said(card).lower(), [str(c) for c in result.columns]
    now = measures(card.chart.plan, card.chart.kinds)
    before = [name for name in card.written_for or [] if name not in now]

    def named(columns, text):
        return any(re.search(r"(?<!\w)" + re.escape(form) + r"(?!\w)", text) for name in columns for form in {str(name).lower(), str(name).lower().replace("_", " ")})

    def cells(columns):
        return [float(v) for place, name in enumerate(names) if name in columns
                for v in pd.to_numeric(result.iloc[:, place], errors="coerce").dropna().unique()[:5000]]
    shown, hidden = cells(now), cells(before)
    beside = result.iloc[:, [place for place, name in enumerate(names) if name in now]]

    def fits(number, values):
        return any(abs(v - number["value"]) <= number["tolerance"] for v in values)
    def of(columns):                                        # with the names beside them: the 66 of Route 66 is no measure
        return result.iloc[:, [place for place, name in enumerate(names) if name in columns or not pd.api.types.is_numeric_dtype(result.iloc[:, place])]]
    figures = [number for part in (card.title, card.subtitle, card.text) for sentence in sentences(markup.plain(str(part or "")))
               for number in numbers_at(sentence) if not _a_count(number, result)]
    limits = [value for _, value, _, _ in numbers_in(f"{card.sql or ''} {card.question or ''}")]
    beside_it = any(fits(number, shown) for number in numbers_at(said(card))) and (      # column names in another language than the words cannot be looked for
        named(before, words_now) or card.answer_in == "ar" and all(str(name).isascii() for name in before))
    for number in figures if before and not beside_it else ():
        if number["value"] not in limits and unsourced_numbers(number["written"], of(now)) and not unsourced_numbers(number["written"], of(before)):
            return False                                     # a figure the earlier words told of
    if named(now, words_now):
        return True
    for number in numbers_at(said(card)):
        value, near = number["value"], number["tolerance"]
        if any(abs(v - value) <= near for v in shown):
            return True
        if _a_count(number, result):
            continue
        if not any(abs(v - value) <= near for v in hidden) and not unsourced_numbers(number["written"], beside):
            return True                                     # a total, a difference or a share of what the chart shows
    return False


def _a_count(number, result):
    """A rank, a count of rows or a year: no measure."""
    return number["value"] == int(number["value"]) and 0 <= number["value"] <= len(result) or re.fullmatch(r"(19|20)\d\d", number["written"]) is not None


def _own_units(card):
    """Every unit Arrawi itself may have put on one of this card's charts, in either language."""
    return {PERCENT, *WORDS["numbers"]["percentage_points"].values(), *column_units(card, "en").values()}


def refreshed(card, chart):
    """The chart with its columns' own units written for the card's language now (a table's "pp" after a translation)."""
    if chart is None:
        return chart
    chart = copy.copy(chart)                                # the card this one was made from keeps its own
    chart.documentation = _with_units({name: ({k: v for k, v in entry.items() if k != "unit"} if isinstance(entry, dict) else entry)
                                       for name, entry in (chart.documentation or {}).items()}, card)
    return chart


def main_number(card):
    """The number column the answer is about, when the result has several: the one the query puts its rows in order by
    ("ORDER BY revenue DESC"), or else the one amount in the currency of the unit the words are written with. None when
    neither says."""
    numeric = [str(c) for c in card.result.columns if pd.api.types.is_numeric_dtype(card.result[c]) and not pd.api.types.is_bool_dtype(card.result[c])] \
        if card.result.columns.is_unique else []
    numeric = [name for name in numeric if name not in ranks(card.sql, [str(c) for c in card.result.columns])]
    if len(numeric) < 2:
        return None
    first = ordered_by(card.sql, [str(c) for c in card.result.columns])
    if first in numeric:
        return first
    named = currencies_in(card.unit) if isinstance(card.unit, str) else {}
    codes = set().union(*named.values()) if named else set()
    paid = [name for name, entry in quantity.named(card).items() if name in numeric and entry["what"] == quantity.AMOUNT and entry["currency"] in codes]
    return paid[0] if len(paid) == 1 else None


def _showing(card, chart, main):
    """The first chart, when it draws one number of several: the one the answer is about, not the first in the table."""
    shown = measures(chart.plan, chart.kinds)
    if main is None or len(shown) != 1 or shown[0] == main or chart.kinds.get(main) != "N" or main in (chart.plan.breakdown, chart.plan.panels):
        return chart
    role = next((role for role in ("value", "x", "y") if getattr(chart.plan, role) in (shown[0], [shown[0]])), None)
    if role is None:
        return chart
    try:                                                    # with the unit the words gave, looked at afresh for this number
        return with_percent(card, chart.copy(**{role: main}, unit=card.unit), proposed=True)
    except ChartProblem:
        return chart


def first_chart(card, chart_type=None, plan=None):
    """The first chart, picked by code from the chart rule the analyst named, or from the shape of the result."""
    if card.result is None or card.result.empty:
        card.chart = None
        return
    documentation = _with_units(for_chart(card), card)      # the table's documentation, what each result column holds, its unit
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
    main = main_number(card)
    shown = shown_frame(card)
    tries = []
    averaged = bool(card.sql and re.search(r"\b(avg|average|mean|median)\s*\(", card.sql, re.IGNORECASE))
    if chart_type:
        tries.append({"chart_type": chart_type, **({"task": card.task} if card.task else {})})
    if card.task and averaged and str(card.task).endswith(".shares"):
        if not chart_type:
            card.checks.append(Check("chart", f"Not drawn as parts of a whole ({card.task}): the query takes averages, and averages are not parts of a whole."))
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
                card.chart = _showing(card, card.chart, main)
                if base.get("chart_type") is None and chart_type:
                    card.checks.append(Check("chart", f"The chart {chart_type} did not fit this result, so Arrawi chose one: {last}"))
                    card.chart.plan.notes.insert(0, f"A {chart_type.replace('_', ' ')} chart does not fit this result, so this is a "
                                                    f"{card.chart.plan.chart_type.replace('_', ' ')} chart instead: {last}"
                                                 if card.answer_in != "ar" else
                                                 f"الرسم المطلوب ({chart_type}) لا يناسب هذه النتيجة، فهذا رسم آخر يناسبها.")
                elif "task" not in base and card.task and not chart_type and last:   # the chart rule the analyst named did not fit: said, not hidden
                    card.checks.append(Check("chart", f"The chart rule {card.task} did not fit this result, so Arrawi chose from the result's shape: {last}"))
                return
            except ChartProblem as problem:
                last = str(problem)
    try:
        card.chart = with_percent(card, draw(shown, chart_type="table", size=card.size, lang=card.answer_in, documentation=documentation, title=sizing[0], subtitle=sizing[1]))
        card.checks.append(Check("chart", f"No chart fits this result, so it is shown as a table: {last}"))
    except ChartProblem as problem:
        card.chart = None
        card.checks.append(Check("chart", f"No chart: {problem}"))


def resized(card, size):
    """The same chart at another size (for a dashboard). No model call."""
    if card.chart is None:
        return None
    size = card_size(size)
    if tuple(card.chart.plan.size) == size:
        return card.chart
    return card.chart.copy(size=size)
