"""What each number of a result is: a count, an amount in a currency, a percentage, a change in percentage points,
or a plain number.

It is worked out once, when the result is made, from what the query does (lineage.describe) to the table's columns
and from what the table knows about those columns (the % sign or the currency its file writes, its documentation).
It is kept with the result (card.told["numbers"], and so in the card's file), and everything that needs to know
reads that one record: the check on the words, the number card, the axes and labels of a chart, the result table
and the writer. Nothing is worked out a second time somewhere else, so two places cannot disagree.

One entry for each column of the result, in the result's order:

    column    the result column's name
    what      "count", "amount", "percentage", "percentage points", "number", "unread" (worked out from a percentage
              in a way Arrawi cannot follow), or None for a column that holds no numbers
    scale     for a percentage: "points" (0.4 is 0.4%), "fraction" (0.004 is 0.4%), or "either" when the data does not
              settle it (a share known only by its name)
    currency  for an amount: the currency's code
    unit      for an amount whose file writes the unit ("AED 1200"): how it is written, with {} for the number
    worth     for a number worked out from amounts: the currency it is still in (revenue - cost), "" when it is no amount any
              more (a share, a count), None when that cannot be told
    kept_in   the table's columns in thousands it comes from, when its own scale could not be followed (shown as it is)
    times     what one of its numbers stands for, when the table keeps the column in thousands, millions or billions (1000
              for "in thousands of AED"), 1 when it is known to be in full, None when nothing says (scale.py)
    by        where this comes from: "data" (the file and the query), "documentation" or "guess" (a name)
"""
import re

import pandas as pd

from . import scale as kept_in
from . import words
from .checks import currencies_in
from .lineage import FRACTION, POINTS, UNRESOLVED, describe, money_in, times, trace, worked_out

COUNT, AMOUNT, PERCENTAGE, POINTS_CHANGE, NUMBER, UNREAD = "count", "amount", "percentage", "percentage points", "number", "unread"
PERCENTAGES = (PERCENTAGE, POINTS_CHANGE)
SURE = (COUNT, AMOUNT, PERCENTAGE, POINTS_CHANGE)        # what a unit proposed by the model is never allowed to contradict
RATIO_MOST = 1.5                                         # a division is only a hint of a share when every value is within this
_PERCENT_SIGNS = tuple(str(sign) for sign in words.WORDS["numbers"]["percent_signs"])
_AS_FRACTION = re.compile("|".join(re.escape(str(w)) for w in words.WORDS["described_as_fraction"]), re.I)
_TIMES_100 = re.compile(r"\*\s*100(?:\.0+)?(?![\w.])|(?<![\w.])100(?:\.0+)?\s*\*")


def plain(entry):
    """An entry of the record as a plain number, when what it was known to be may not be said."""
    return _entry(entry.get("column"), NUMBER)


def has_percent(unit):
    return any(sign in str(unit or "") for sign in _PERCENT_SIGNS)


def signed(table):
    """The table's columns the file writes with a % sign ("0.4%", kept in table.units), in lower case."""
    units = getattr(table, "units", None) or {}
    return {str(c).lower() for c, unit in units.items() if has_percent(unit)}


def _entry(column, what=None, scale=None, currency=None, unit=None, by=None):
    return {"column": str(column), "what": what, "scale": scale, "currency": currency, "unit": unit, "by": by, "times": None}


def _table_percentages(table):
    """{column in lower case: ("points" or "either", by)} for the table's columns that are percentages. A column the
    file writes with a % sign is in points. One the documentation calls a percentage is in points when it holds a
    value over 1.5 (45 can only be 45%); otherwise, and for a column known by its name alone, the data does not say."""
    if table is None:
        return {}
    found = {column: ("points", "data") for column in signed(table)}
    stats = None
    for column, (kind, by) in (getattr(table, "kinds", None) or {}).items():
        if kind != "percentage" or str(column).lower() in found:
            continue
        if by != "documentation" and (kept_in.of_column(table, column) or 1) != 1:     # "Growth in revenue, in thousands of AED" is an amount
            continue
        scale = "either"
        entry = (getattr(table, "documentation", None) or {}).get(column)
        described = " ".join(str(entry.get(k) or "") for k in ("description", "notes")) if isinstance(entry, dict) else str(entry or "")
        if _AS_FRACTION.search(described):                   # "stored as a fraction", "0 to 1": said, so no value overrules it
            found[str(column).lower()] = ("fraction", "documentation")
            continue
        if by == "documentation":
            stats = table._stats() if stats is None else stats
            facts = stats.get(column, {})
            try:
                biggest = max(abs(float(facts.get("min"))), abs(float(facts.get("max"))))
            except (TypeError, ValueError):
                biggest = 0
            scale = "points" if biggest > RATIO_MOST else "either"
        found[str(column).lower()] = (scale, "documentation" if by == "documentation" else "guess")
    return found


def _table_currency(table, column):
    """(currency code, unit as the file writes it or None, by) of a table column, or None. The file's own unit
    ("AED 1200") comes first; then the one currency its name and its documentation name."""
    unit = (getattr(table, "units", None) or {}).get(column)
    if unit and not has_percent(unit):
        codes = set().union(*currencies_in(unit).values()) if currencies_in(unit) else set()
        if len(codes) == 1:
            return sorted(codes)[0], str(unit), "data"
    named = currencies_in(str(column))
    by = "data"
    if not named:
        entry = (getattr(table, "documentation", None) or {}).get(column)
        described = " ".join(str(entry.get(k) or "") for k in ("description", "notes")) if isinstance(entry, dict) else str(entry or "")
        named, by = currencies_in(described), "documentation"
    codes = set.intersection(*named.values()) if named else set()
    return (sorted(codes)[0], None, by) if len(named) and len(codes) == 1 else None


def _maybe_percent(card, name, series):
    """For a column whose query could not be followed: does the query itself hint at a percentage? It multiplies by
    100, it uses a percentage column, or it divides and every value is a fraction. A hint is not knowledge: such a
    column is left "unread", so no percentage is confirmed for it on either scale, and none is drawn. The name the
    query gives a column (AS rate, AS share) is no hint at all: the same query reads the same under any name."""
    table = card.source
    expressions = worked_out(str(card.sql or ""), table, name)
    if any(_TIMES_100.search(e) for e in expressions):
        return True
    columns = {str(c).lower(): c for c in table.columns} if table is not None else {}
    recorded = getattr(table, "kinds", {}) or {}
    for expression in expressions:
        for word in re.findall(r"[^\W\d]\w*", expression):
            if word.lower() in columns and recorded.get(columns[word.lower()], ("",))[0] == "percentage":
                return True
    values = series.dropna().astype(float).to_numpy()
    return any("/" in e for e in expressions) and len(values) > 0 and bool((abs(values) <= RATIO_MOST).all())


def of_result(card):
    """The record for a card's result, worked out from its query and its table (see the top of this file)."""
    found = _kinds_of(card)
    table = card.source
    if table is None:                                       # a file with no table: nothing is known that it does not say
        return found
    sizes = {str(c).lower(): kept_in.of_column(table, c) for c in table.columns if table.kind(c) == "number"}
    written = {str(c).lower() for c in table.columns if kept_in.plainly_described(table, c)}
    sizes = {column: size or 1.0 for column, size in sizes.items() if size is not None or column in written}
    rates = {str(c).lower() for c in table.columns if table.kind(c) == "number" and table.kinds.get(c, ("",))[0] == "percentage" and sizes.get(str(c).lower(), 1) == 1}
    sizes.update({c: 1.0 for c in rates})                    # a rate has no scale
    paid = {str(c).lower(): _table_currency(table, c) for c in table.columns if table.kind(c) == "number"}
    counted = {str(c).lower() for c in table.columns if kept_in.counts(table, c)}
    money = {c: True if code else False if c in sizes and sizes[c] == 1 and c in rates or c in counted
             else None for c, code in paid.items()}
    unread = {str(c).lower() for c in table.columns if table.kind(c) == "number" and str(c).lower() not in sizes and kept_in.unread(table, c)}
    names = [str(c) for c in card.result.columns] if card.result is not None else []
    for position, entry in enumerate(found):
        if entry["what"] == NUMBER and names[position].lower() in counted:
            entry["counts"] = True
        if entry["what"] in (NUMBER, UNREAD) and card.sql:   # worked out: still money, or not any more
            codes = {code[0] for column, code in paid.items() if code and re.search(rf"(?<!\w){re.escape(column)}(?!\w)", card.sql, re.I)}
            said = set().union(*currencies_in(names[position]).values()) if currencies_in(names[position]) else set()
            worth = money_in(card.sql, table, names[position], money, position, names.count(names[position]) == 1) if len(codes) == 1 else None
            entry["worth"] = (said or codes).copy().pop() if worth and len(said or codes) == 1 else "" if worth is False else None
        if entry["what"] in (AMOUNT, NUMBER, UNREAD):
            by_name = kept_in.named(names[position])
            if not card.sql:
                entry["times"] = sizes.get(names[position].lower())
                continue
            entry["times"], scaled = times(card.sql, table, names[position], sizes, position, names.count(names[position]) == 1,
                                            by_name or kept_in.named(names[position], divided=True), unread)
            if entry["times"] is None:                       # not followed: what the query itself calls it, or a line for the author
                entry["times"] = by_name
                entry["kept_in"] = None if by_name else scaled or None
                entry["unread"] = bool(set(scaled) & unread)
    return found


def in_full(card):
    """The card's result with every number in full: a column the table keeps in thousands is multiplied by 1000. The
    result itself (card.result) is never changed. Every place that shows a number of the result, or compares one with
    the words, reads this."""
    result = card.result
    sizes = {position: entry["times"] for position, entry in enumerate(record(card)) if (entry["times"] or 1) != 1} if result is not None else {}
    if not sizes:
        return result
    full = result.copy()
    for position, size in sizes.items():
        full.isetitem(position, _full(result.iloc[:, position], size))
    return full


def _full(series, size):
    if pd.api.types.is_integer_dtype(series) and series.abs().max() * size < 2 ** 62:
        return series * int(size)
    return series.astype(float).map(lambda v: v if pd.isna(v) else float(f"{v * size:.15g}"))


def times_of(card):
    """{result column: what one of its numbers stands for}, for those that are not in full."""
    return {name: entry["times"] for name, entry in named(card).items() if (entry["times"] or 1) != 1}


def _kinds_of(card):
    result, table = card.result, card.source
    if result is None:
        return []
    percentages = _table_percentages(table)
    sql = card.sql
    found = []
    for position in range(result.shape[1]):
        name, series = str(result.columns[position]), result.iloc[:, position]
        if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            found.append(_entry(name))
            continue
        said = describe(sql, table, name, set(percentages), position)
        if said.reading in (POINTS, FRACTION):                  # worked out from percentage columns, and the operations
            came = trace(sql, table, name, position) if sql else None   # say what it is now
            from_columns = [str(c).lower() for c in (came.columns if came is not None else [name]) if str(c).lower() in percentages]
            used = [percentages[c] for c in from_columns]
            scales = {scale for scale, _ in used}
            sure = scales == {"points"}
            if said.ratio and len(set(from_columns)) == 1 and not said.difference:   # one rate over itself (this group's over that
                found.append(_entry(name, PERCENTAGE, "fraction" if said.ratio == 1.0 else "points",   # one's): the column's own scale
                                    by="guess" if used[0][1] == "guess" else "data"))                   # cancels, so 6.1 is 610%
                continue
            if scales == {"fraction"} and said.reading == POINTS:      # the column as it is kept: a fraction, by its documentation
                found.append(_entry(name, POINTS_CHANGE if said.difference else PERCENTAGE, "fraction", by="documentation"))
                continue
            by = "guess" if any(b == "guess" for _, b in used) else "documentation" if any(b == "documentation" for _, b in used) else "data"
            found.append(_entry(name, POINTS_CHANGE if said.difference else PERCENTAGE, said.reading if sure else "either", by=by))
            continue
        if said.reading == UNRESOLVED:
            found.append(_entry(name, UNREAD))
            continue
        if said.count:
            found.append(_entry(name, COUNT, by="data"))
        elif said.ratio:                                    # a part over its whole, as the query shows it: never by its size
            found.append(_entry(name, PERCENTAGE, "fraction" if said.ratio == 1.0 else "points", by="data"))
        elif said.alone is not None and _table_currency(table, said.alone):
            code, unit, by = _table_currency(table, said.alone)
            found.append(_entry(name, AMOUNT, currency=code, unit=unit, by=by))
        elif said.followed:
            found.append(_entry(name, NUMBER, by="data"))
        elif _maybe_percent(card, name, series):
            found.append(_entry(name, UNREAD, by="guess"))
        else:
            found.append(_entry(name, NUMBER, by="query" if table is not None else None))   # not followed, and no hint in it
    return found


def from_percentages(card):
    """The record for a card loaded from a file saved before this record was kept: what that file says about its
    percentages, and nothing more."""
    if card.result is None:
        return []
    saved = getattr(card, "percentages", None) or {}
    listed = {key: {str(c) for c in saved.get(key) or []} for key in ("columns", "points", "fractions", "unread")}
    found = []
    for position in range(card.result.shape[1]):
        name, series = str(card.result.columns[position]), card.result.iloc[:, position]
        if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            found.append(_entry(name))
        elif name in listed["unread"]:
            found.append(_entry(name, UNREAD))
        elif name in listed["points"] or name in listed["fractions"] or name in listed["columns"]:
            found.append(_entry(name, PERCENTAGE, "points" if name in listed["points"] else "fraction" if name in listed["fractions"] else "either"))
        else:
            found.append(_entry(name, NUMBER))
    return found


def record(card):
    """The record of a card's result: the one kept with it. A card from an older file gets what that file can say."""
    if card.result is None:
        return []
    from .steps import told
    kept = told(card).get("numbers")
    if isinstance(kept, list) and len(kept) == card.result.shape[1] and all(isinstance(entry, dict) for entry in kept):
        return [{**_entry(card.result.columns[position]), **entry} for position, entry in enumerate(kept)]
    return from_percentages(card)


def positions(card, whats=None, scale=None):
    """The positions of the result's columns of these kinds (and, for percentages, this scale)."""
    return {position for position, entry in enumerate(record(card))
            if (whats is None or entry["what"] in whats) and (scale is None or entry["scale"] == scale)}


def named(card):
    """{result column: its entry} for the columns whose name is used once."""
    entries = record(card)
    names = [entry["column"] for entry in entries]
    return {entry["column"]: entry for entry in entries if names.count(entry["column"]) == 1}


_IN_WORDS = {COUNT: "a count", PERCENTAGE: "a percentage", POINTS_CHANGE: "a change in percentage points (write it as percentage points, never with a % sign)"}


def for_writer(card):
    """One line for the writer on what the result's numbers are, from the data and the query only (never from the
    documentation, which is not always sent). "" when there is nothing sure to say."""
    said = []
    for entry in record(card):
        if entry["by"] != "data" or entry["what"] not in SURE:
            continue
        if entry["what"] == AMOUNT:
            words_ = f"an amount in {entry['currency']}"
        elif entry["what"] == PERCENTAGE and entry["scale"] in ("points", "fraction"):
            words_ = "a percentage (0.4 is 0.4%)" if entry["scale"] == "points" else "a share written as a fraction (0.25 is 25%)"
        else:
            words_ = _IN_WORDS.get(entry["what"])
        if words_:
            said.append(f"{entry['column']}: {words_}")
    for name, size in times_of(card).items():
        said.append(f"{name}: written in full above, already multiplied by {size:,.0f}, so a number as it stands there never takes the word "
                    f"{kept_in.in_words(size)[:-1]}; shorten it as any other large number (1.5 million)")
    return " What the result's numbers are: " + "; ".join(said) + "." if said else ""
