"""What each column holds, worked out once and used everywhere: a year, a percentage, an identifier, a latitude,
a longitude, a country or a city. A column that is none of these is just a number, text or a date.

One record, three sources, in this order:
1. the documentation's dataType, when the author gave one: it always wins;
2. the file itself: a column written as 45% is a percentage;
3. a guess from the column's name and its values together (the names are in words.yaml): a column named year
   that holds whole numbers from 1900 to 2100 is a year. A guess is shown as a guess in table.summary(), and a
   dataType in the documentation corrects it.

The result of a query has columns too. Each one is traced back to the table's column it is (SELECT year AS time),
so the table's record follows it into the sentences, the result table and the chart.
"""
import re

import pandas as pd

from . import words
from .lineage import trace

KINDS = ("year", "percentage", "identifier", "latitude", "longitude", "country", "city")
FIRST_YEAR, LAST_YEAR = 1900, 2100
_DESCRIBED_AS_PERCENT = re.compile("|".join(re.escape(str(w)) for w in words.WORDS["described_as_percentage"]), re.I)


def _number_kind(name, low, high, whole):
    """A guess for a column of numbers, from its name and the range of its values."""
    if low is None or high is None:
        return None
    if words.column_says(name, "year") and whole and FIRST_YEAR <= low and high <= LAST_YEAR:
        return "year"
    if words.column_says(name, "latitude") and -90 <= low and high <= 90:
        return "latitude"
    if words.column_says(name, "longitude") and -180 <= low and high <= 180:
        return "longitude"
    if words.column_says(name, "share"):
        return "percentage"
    if words.column_says(name, "identifier") and whole:
        return "identifier"
    return None


def _text_kind(name):
    for kind in ("country", "city", "identifier"):
        if words.column_says(name, kind):
            return kind
    return None


def of_table(table, documentation=True):
    """{column: (kind, where it came from)} for the columns of a table that are more than a plain number, text or date.
    Where it came from is "documentation", "data" or "guess". documentation=False: as if the table had none, for a
    model that is not sent it."""
    found = {}
    stats = table._stats()
    for column in table.columns:
        base = table.kind(column)
        entry = (table.documentation.get(column) or {}) if documentation else {}
        said = words.data_type(entry.get("dataType")) if isinstance(entry, dict) else None
        if isinstance(entry, dict) and str(entry.get("dataType") or "").strip().lower() in words.IDENTIFIER_TYPES:
            found[column] = ("identifier", "documentation")  # the author says so, whatever the column is called
            continue                                         # and however the file keeps it (digits or text)
        if said in KINDS:
            found[column] = (said, "documentation")
            continue
        if said:                                             # the author says number, text or date: no guess on top
            continue
        unit = str(table.units.get(column, ""))
        if "%" in unit or "٪" in unit:
            found[column] = ("percentage", "data")
            continue
        described = " ".join(str(entry.get(k) or "") for k in ("description", "notes")) if isinstance(entry, dict) else str(entry)
        if base == "number" and described and _DESCRIBED_AS_PERCENT.search(described):
            found[column] = ("percentage", "documentation")
            continue
        if base == "number":
            facts = stats.get(column, {})
            whole = "INT" in table.types[column].upper() or _all_whole(table, column)
            kind = _number_kind(column, facts.get("min"), facts.get("max"), whole)
        elif base == "text":
            kind = _text_kind(column)
        else:
            kind = None
        if kind:
            found[column] = (kind, "guess")
    return found


def _all_whole(table, column):
    from .table import quote
    q = quote(column)
    try:
        return table.connection.execute(f"SELECT COUNT(*) FROM {table.quoted_name} WHERE {q} <> ROUND({q})").fetchone()[0] == 0
    except Exception:                                        # a column the check cannot read is not called whole
        return False


def of_values(name, values):
    """A guess for one column of a result that is no column of the table: from its name and its values."""
    if pd.api.types.is_bool_dtype(values):
        return None
    if pd.api.types.is_numeric_dtype(values):
        present = values.dropna()
        if len(present) == 0:
            return None
        return _number_kind(name, float(present.min()), float(present.max()), bool((present % 1 == 0).all()))
    if pd.api.types.is_datetime64_any_dtype(values):
        return None
    return _text_kind(name)


def different_years(values):
    """Two or more different whole numbers, every one from 1900 to 2100: years, whatever the column is called."""
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return False
    present = values.dropna()
    return (len(present) >= 2 and bool((present % 1 == 0).all()) and bool(present.between(FIRST_YEAR, LAST_YEAR).all())
            and not present.duplicated().any())


def about_time(task):
    """Whether a chart task is about time: its letters before the dot hold a t (nt.change, cnt.lines)."""
    return bool(task) and "t" in str(task).split(".")[0]


def source_column(card, name):
    """The table's column a result column is, when the query takes it as it is (year, or year AS time). None otherwise."""
    table = getattr(card, "source", None)
    if table is None:
        return None
    found = trace(getattr(card, "sql", None), table, name)      # followed through every WITH part and inner query
    if found is None:                                           # no query: the result is the table's own columns
        return {str(c).lower(): c for c in table.columns}.get(str(name).lower())
    return found.columns[0] if found.as_is and found.columns else None


def of_result(card):
    """{result column: kind} for the columns of a card's result that are more than a plain number, text or date.

    A column the query takes from the table as it is keeps the table's record, as long as its values still fit.
    Any other column is guessed from its name and values. And when the question is about time and the result has no
    time column, a column of different years is the time, whatever the query called it."""
    result = getattr(card, "result", None)
    if result is None:
        return {}
    kept = getattr(card, "told", None)                      # worked out when the result was made, and kept with it
    if kept is not None and "kinds" in kept:
        return {name: kind for name, kind in kept["kinds"].items() if name in {str(c) for c in result.columns}}
    recorded = getattr(getattr(card, "source", None), "kinds", {}) or {}
    found = {}
    for position in range(result.shape[1]):
        name, values = str(result.columns[position]), result.iloc[:, position]
        source = source_column(card, name)
        kind = recorded[source][0] if source in recorded else None
        if kind == "year" and not _fits_years(values):
            kind = None
        if kind is None and (source is None or source not in recorded):
            kind = of_values(name, values) if source is None else None
        if kind:
            found[name] = kind
    has_time = "year" in found.values() or any(pd.api.types.is_datetime64_any_dtype(result[c]) for c in result.columns
                                               if list(result.columns).count(c) == 1)
    if about_time(getattr(card, "task", None)) and not has_time:
        for position in range(result.shape[1]):
            name = str(result.columns[position])
            if name not in found and different_years(result.iloc[:, position]):
                found[name] = "year"
                break
    return found


def _fits_years(values):
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return False
    present = values.dropna()
    return len(present) > 0 and bool((present % 1 == 0).all()) and bool(present.between(FIRST_YEAR, LAST_YEAR).all())


def for_chart(card):
    """The documentation a card's chart is drawn with: the table's, and the kind of each result column as a dataType,
    so the chart reads a year as time and an identifier as a name."""
    kept = getattr(card, "told", None)                      # worked out when the result was made, and kept with it
    if kept is not None and "chart" in kept:
        return dict(kept["chart"]) or None
    table = getattr(card, "source", None)
    from .charts.columns import is_clock_column
    documentation = dict(table.documentation) if table is not None and table.documentation else {}
    result = getattr(card, "result", None)
    for name in ([] if result is None else map(str, result.columns)):      # a documented column keeps its documentation
        source = source_column(card, name)                                  # under another name (reference AS label)
        if source is not None and source != name and source in documentation and name not in documentation:
            documentation[name] = documentation[source]
        elif (source is not None and source not in table.kinds and name not in documentation
              and list(result.columns).count(name) == 1 and pd.api.types.is_numeric_dtype(result[name])
              and not is_clock_column(source, result[name])):              # month 1 to 12 stays a name, in its own order
            documentation[name] = {"dataType": "number"}                    # the table's plain number, whatever the query
    for name, kind in of_result(card).items():
        if kind in ("year", "identifier", "latitude", "longitude", "country", "city"):
            entry = documentation.get(name)
            documentation[name] = {**(entry if isinstance(entry, dict) else {}), "dataType": kind}
    if result is not None and getattr(card, "sql", None) and table is not None:
        from .lineage import adds_up
        for position, name in enumerate(map(str, result.columns)):         # whether an "Other" bar may add this column's numbers up
            adds = adds_up(card.sql, table, name, position) if pd.api.types.is_numeric_dtype(result.iloc[:, position]) else None
            if adds is not None:
                entry = documentation.get(name)
                documentation[name] = {**(entry if isinstance(entry, dict) else {}), "adds_up": adds}
    return documentation or None


def written_like_a_year(written, value=None, percent=False):
    """A number written like a year in a sentence: four digits from 1900 to 2100, no separator, decimals or % sign."""
    written = str(written).strip()
    return not percent and re.fullmatch(r"\d{4}", written) is not None and FIRST_YEAR <= int(written) <= LAST_YEAR
