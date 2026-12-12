"""The shape of a table, said in words a model can act on: rows that are empty in every column, what one row stands for,
and names written in more than one way. Facts about the whole table, worked out once by code, never rows.

Each of these has led a model to a true number with a wrong meaning: 41% "of 999 Pokemon" when 199 rows were empty,
"2 incidents per hour" when each row was one hour for one incident type, "Business Bay 1,278" when 33 more sales were
written "Business Bay" beside "BUSINESS BAY"."""
import re

import duckdb

from .charts.language import ARABIC_LETTERS

PAIR_CANDIDATES = 8          # the columns tried two at a time when no one column tells the rows apart
LONGEST_SPELLING_CHECK = 5000  # a text column with more different values than this is not checked for names written two ways
EXAMPLES = 2                 # names written two ways shown for each column
_ID_WORDS = re.compile(r"(^|_|\b)(id|ids|no|num|number|code|key|ref|reference|رقم|معرف|معرّف|الرقم)($|_|\b)", re.IGNORECASE)


def _q(column):
    return '"' + str(column).replace('"', '""') + '"'


def shape(table):
    """{"rows_with_data", "empty_rows", "key", "per_value", "near_key", "spellings"}, worked out once and kept on the table."""
    found = getattr(table, "_shape", None)
    if found is not None:
        return found
    name, con = table.quoted_name, table.connection
    columns = list(table.columns)
    all_empty = " AND ".join(f"{_q(c)} IS NULL" for c in columns)
    empty = int(con.execute(f"SELECT COUNT(*) FROM {name} WHERE {all_empty}").fetchone()[0])
    with_data = table.rows - empty
    rows = f"(SELECT * FROM {name} WHERE NOT ({all_empty}))"
    found = {"rows_with_data": with_data, "empty_rows": empty, "key": None, "per_value": None, "near_key": None, "spellings": {}}
    if with_data > 1:
        for step in (_key, _spellings):             # a column of an unusual type never stops the description
            try:
                step(table, con, rows, with_data, found) if step is _key else step(table, con, rows, found)
            except duckdb.Error:
                pass
    table._shape = found
    return found


def _candidates(table, con, rows):
    """Columns that may tell rows apart: text, dates and whole numbers (a measure such as 3.75 is never a key)."""
    picked = []
    for column in table.columns:
        kind = table.kind(column)
        if kind == "number":
            whole = con.execute(f"SELECT COUNT(*) FILTER (WHERE {_q(column)} <> ROUND({_q(column)})) FROM {rows}").fetchone()[0]
            if whole:
                continue
        elif kind not in ("text", "date", "date and time", "time"):
            continue
        picked.append(column)
    if not picked:
        return {}
    counts = con.execute("SELECT " + ", ".join(f"COUNT(DISTINCT {_q(c)}), COUNT({_q(c)})" for c in picked) + f" FROM {rows}").fetchone()
    return {c: (int(counts[2 * i]), int(counts[2 * i + 1])) for i, c in enumerate(picked)}


def _key(table, con, rows, with_data, found):
    candidates = _candidates(table, con, rows)
    unique = [c for c, (distinct, filled) in candidates.items() if distinct == with_data and filled == with_data
              and (table.kind(c) != "number" or _ID_WORDS.search(str(c)))]      # a count such as pop differs on every row by chance
    if unique:
        found["key"] = [sorted(unique, key=lambda c: (not _ID_WORDS.search(str(c)), table.columns.index(c)))[0]]
        return
    near = [c for c, (distinct, filled) in candidates.items()
            if _ID_WORDS.search(str(c)) and filled == with_data and with_data * 0.99 <= distinct < with_data]
    if near:
        column = near[0]
        found["near_key"] = {"column": column, "repeated": with_data - candidates[column][0]}
        return
    tried = sorted((c for c, (distinct, filled) in candidates.items() if 1 < distinct < with_data and filled == with_data
                    and (table.kind(c) != "number" or _ID_WORDS.search(str(c)) or distinct <= 100)),
                   key=lambda c: -candidates[c][0])[:PAIR_CANDIDATES]
    pairs = []
    for i, first in enumerate(tried):
        for second in tried[i + 1:]:
            together = con.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT {_q(first)}, {_q(second)} FROM {rows})").fetchone()[0]
            if together == with_data:
                pairs.append((candidates[first][0] * candidates[second][0], first, second))
    if pairs:
        _, first, second = min(pairs)
        found["key"] = [first, second]
        found["per_value"] = {"column": first, "rows": round(with_data / candidates[first][0], 1)}


def _spellings(table, con, rows, found):
    """Text columns where one name is written in more than one way: capitals, spaces at the ends or twice inside."""
    stats = table._stats()
    for column in table.columns:
        if table.kind(column) != "text" or not (1 < stats.get(column, {}).get("distinct", 0) <= LONGEST_SPELLING_CHECK):
            continue
        q = _q(column)
        groups = con.execute(
            f"SELECT LIST(DISTINCT v ORDER BY v) FROM (SELECT CAST({q} AS VARCHAR) AS v, LOWER(REGEXP_REPLACE(TRIM(CAST({q} AS VARCHAR)), '\\s+', ' ', 'g')) AS k "
            f"FROM {rows} WHERE {q} IS NOT NULL) GROUP BY k HAVING COUNT(DISTINCT v) > 1 ORDER BY COUNT(*) DESC").fetchall()
        if groups:
            found["spellings"][column] = {"names": len(groups), "examples": [list(g[0])[:3] for g in groups[:EXAMPLES]]}


def describe_lines(table):
    """The shape, as lines for the analyst's description of the table."""
    found = shape(table)
    lines = []
    if found["empty_rows"]:
        lines.append(f"{found['empty_rows']:,} of the {table.rows:,} rows {'is' if found['empty_rows'] == 1 else 'are'} empty in every column, so {found['rows_with_data']:,} rows hold data. "
                     "Leave the empty rows out when you count rows or take shares of them.")
    if found["key"] and len(found["key"]) == 2:
        first, second = found["key"]
        lines.append(f"One row is one pair of {first} and {second}: together they are different on every row, while {first} alone "
                     f"repeats (about {found['per_value']['rows']:g} rows for each {first}). So one row is not one {first}: "
                     f"a figure for each {first} needs its rows grouped first (GROUP BY {first}).")
    elif found["key"]:
        lines.append(f"One row is one {found['key'][0]}: it is different on every row.")
    elif found["near_key"]:
        near = found["near_key"]
        lines.append(f"{near['column']} is different on almost every row, but {near['repeated']:,} of its values appear on more than "
                     f"one row. Count different {near['column']} values (COUNT(DISTINCT ...)) when you count them.")
    return lines


def spelling_note(table, column):
    """A note for one column's line: the same name written in more than one way, and how to put them together."""
    found = shape(table)["spellings"].get(column)
    if not found:
        return None
    examples = "; ".join(" / ".join(f"'{v}'" for v in group) for group in found["examples"])
    return (f"{found['names']:,} name{'s are' if found['names'] > 1 else ' is'} written in more than one way (capitals or spaces), "
            f"e.g. {examples}: group by UPPER(TRIM({column})) to put them together")


def writer_lines(table):
    """The shape, as a line for the writer: what the rows of the table are, so a count of rows is never called something else."""
    found = shape(table)
    parts = []
    if found["empty_rows"]:
        parts.append(f"{found['empty_rows']:,} of these rows {'is' if found['empty_rows'] == 1 else 'are'} empty in every column ({found['rows_with_data']:,} rows hold data).")
    if found["key"] and len(found["key"]) == 2:
        parts.append(f"One row of the table is one pair of {found['key'][0]} and {found['key'][1]}, "
                     f"so a row is not one {found['key'][0]}.")
    return " ".join(parts)


# ---------------------------------------------------------------------------------------------------------------------
# Currencies: the writer may name a currency only when the data gives it.
CURRENCIES = {
    "AED": ("aed", "dhs", "dh", "dirham", "dirhams", "درهم", "دراهم", "د.إ"),
    "SAR": ("sar", "riyal", "riyals", "rial", "rials", "ريال", "ريالات", "ر.س"),
    "QAR": ("qar", "qatari"),
    "KWD": ("kwd", "dinar", "dinars", "دينار"),
    "BHD": ("bhd",),
    "OMR": ("omr",),
    "EGP": ("egp", "جنيه"),
    "USD": ("usd", "dollar", "dollars", "دولار", "دولارات", "$"),
    "EUR": ("eur", "euro", "euros", "يورو", "€"),
    "GBP": ("gbp", "sterling", "إسترليني", "£"),
}


def _mentions(text, word):
    text = str(text).lower()
    if not word.isalpha():                       # $ € £ د.إ
        return word in text
    if ARABIC_LETTERS.search(word):              # Arabic: the word, with a prefix such as ب or ال allowed
        return re.search(r"(?<![؀-ۿ])(?:ال|بال|وال|لل|ب|و)?" + re.escape(word) + r"(?![؀-ۿ])", text) is not None
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None


def currencies_in(text):
    """The currencies a piece of text names, as codes (AED, SAR ...)."""
    return {code for code, words in CURRENCIES.items() if any(_mentions(text, w) for w in words)}


def unsupported_currencies(words, givens):
    """Currencies named in words that no given text (column names, documentation, units, the question, the result) names."""
    known = set()
    for given in givens:
        known |= currencies_in(given)
    return sorted(currencies_in(words) - known)
