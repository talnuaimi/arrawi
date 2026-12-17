"""The shape of a table, said in words a model can act on: rows that are empty in every column, rows that are exact
copies of another, how many different values a column has, and names written in more than one way. Facts about the
whole table, worked out once by code, never rows. They are always true, and they say nothing of what a row means.

What one row stands for is knowledge about the data, so it is the author's to give: one line of the documentation,
"Each row is one sale (sale_id)". Arrawi checks the columns the line names against the data and says when they are
not different on every row; it never writes the line itself (each_row, below).

Each of these has led a model to a true number with a wrong meaning: 41% "of 999 Pokemon" when 199 rows were empty,
"2 incidents per hour" when each row was one hour for one incident type, "Business Bay 1,278" when 33 more sales were
written "Business Bay" beside "BUSINESS BAY"."""
import re

import duckdb

from . import words

LONGEST_SPELLING_CHECK = 5000  # a text column with more different values than this is not checked for names written two ways
EXAMPLES = 2                 # names written two ways shown for each column
ALMOST_EVERY_ROW = 0.99      # a column with at least this share of different values gets a count of the values that repeat
LONGEST_LINE = 400           # the author's line is cut to this for a model, like a column's documentation
NESTED_BRACKETS = 4          # a column's own name may hold brackets: this many opening brackets before the last closing one are tried
_OPEN, _CLOSE = "(（", ")）"
_BETWEEN_NAMES = re.compile(r"[,،;؛+/，、]")
_QUOTES = "\"'`“”‘’«» "


def _q(column):
    return '"' + str(column).replace('"', '""') + '"'


def _rows(table):
    """(the rows that are not empty in every column, as SQL; how many they are; how many rows are empty in every column)."""
    all_empty = " AND ".join(f"{_q(c)} IS NULL" for c in table.columns)
    empty = int(table.connection.execute(f"SELECT COUNT(*) FROM {table.quoted_name} WHERE {all_empty}").fetchone()[0])
    return f"(SELECT * FROM {table.quoted_name} WHERE NOT ({all_empty}))", table.rows - empty, empty


def shape(table):
    """{"rows_with_data", "empty_rows", "copies", "columns", "spellings"}, worked out once and kept on the table.
    columns is {column: {"different", "filled", "repeated"}} for text, dates and whole numbers."""
    found = getattr(table, "_shape", None)
    if found is not None:
        return found
    con = table.connection
    rows, with_data, empty = _rows(table)
    found = {"rows_with_data": with_data, "empty_rows": empty, "copies": 0, "columns": {}, "spellings": {}}
    if with_data > 1:
        for step in (_copies, _columns, _spellings):            # a column of an unusual type never stops the description
            try:
                step(table, con, rows, found)
            except duckdb.Error:
                pass
    table._shape = found
    return found


def _copies(table, con, rows, found):
    """Rows that are the same as another row in every column."""
    different = con.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {rows})").fetchone()[0]
    found["copies"] = found["rows_with_data"] - int(different)


def _columns(table, con, rows, found):
    """How many different values each column has, for text, dates and whole numbers (a measure such as 3.75 is left out)."""
    picked = []
    for column in table.columns:
        kind = table.kind(column)
        if table.holds_lists(column):
            continue
        if kind == "number":
            whole = con.execute(f"SELECT COUNT(*) FILTER (WHERE {_q(column)} <> ROUND({_q(column)})) FROM {rows}").fetchone()[0]
            if whole:
                continue
        elif kind not in ("text", "date", "date and time", "time"):
            continue
        picked.append(column)
    if not picked:
        return
    counts = con.execute("SELECT " + ", ".join(f"COUNT(DISTINCT {_q(c)}), COUNT({_q(c)})" for c in picked) + f" FROM {rows}").fetchone()
    with_data = found["rows_with_data"]
    for i, column in enumerate(picked):
        different, filled = int(counts[2 * i]), int(counts[2 * i + 1])
        entry = {"different": different, "filled": filled, "repeated": None}
        if filled == with_data and with_data * ALMOST_EVERY_ROW <= different < with_data:
            entry["repeated"] = int(con.execute(
                f"SELECT COUNT(*) FROM (SELECT {_q(column)} FROM {rows} GROUP BY 1 HAVING COUNT(*) > 1)").fetchone()[0])
        found["columns"][column] = entry


def column_note(table, column):
    """A fact for one column's line: different on every row, or how many different values it has. Nothing about meaning."""
    found = shape(table)
    entry = found["columns"].get(column)
    if not entry:
        return None
    with_data = found["rows_with_data"]
    if entry["different"] == with_data and entry["filled"] == with_data:
        return "different on every row"
    note = f"{_values(entry['different'])} in {with_data:,} rows"
    if entry["repeated"]:
        note += f" ({entry['repeated']:,} of its values {'is' if entry['repeated'] == 1 else 'are'} on more than one row)"
    return note


# ---------------------------------------------------------------------------------------------------------------------
# What one row stands for: the author's line, checked against the data.

def table_names(columns=()):
    """The names the entry about the whole table may have, without any that is a real column of this data."""
    taken = {str(c).strip().lower() for c in columns}
    return [str(w) for w in words.WORDS["documentation"]["table_row"] if str(w).lower() not in taken]


def table_line(documentation, columns=()):
    """(the line that says what one row is, the documentation without it). The line is the entry named (table); the
    first one that says something is used. A column of the data that really has that name keeps its own entry."""
    names = {name.lower() for name in table_names(columns)}
    line, rest = None, {}
    for name, entry in (documentation or {}).items():
        if str(name).strip().lower() in names:
            written = entry.get("description") if isinstance(entry, dict) else entry
            if line is None and _said(written):
                line = " ".join(str(written).split())
        else:
            rest[name] = entry
    return line, rest


def _said(written):
    """Whether a documentation cell says anything: not empty, not a missing value."""
    if written is None or (isinstance(written, float) and written != written):
        return False
    return str(written).strip().lower() not in ("", "nan", "none", "null", "<na>", "nat")


def _named(line, columns):
    """(the columns the line names in brackets, what was written there that is no column).

    The brackets are the last ones of the line. They hold one column name, or several with a comma, a semicolon, a
    plus, a slash or the word and between them. A name is matched as written, then without capitals, then without
    quotes around it. A column whose own name holds a comma or brackets is found when the brackets hold that name alone
    (the few opening brackets nearest the last closing one are tried, so the work does not grow with the line)."""
    spelled = {}
    for column in columns:
        spelled.setdefault(str(column).strip().lower(), column)
    exact = {str(column).strip(): column for column in columns}

    def column_of(part):
        for written in (part.strip(), part.strip().strip(_QUOTES)):
            if written in exact or written.lower() in spelled:
                return exact.get(written, spelled.get(written.lower()))
        return None

    def read(content):
        joined = "|".join(re.escape(str(w)) for w in words.WORDS["documentation"]["between_columns"])
        ways = [[content], _BETWEEN_NAMES.split(content), re.split(rf"{_BETWEEN_NAMES.pattern}|\s(?:{joined})\s", content)]
        ways = [[part for part in way if part.strip()] for way in ways]
        for way in ways:
            if way and all(column_of(part) is not None for part in way):
                return [column_of(part) for part in way], []
        last = ways[-1]
        return [column_of(part) for part in last if column_of(part) is not None], [part.strip() for part in last if column_of(part) is None]

    close = max((line.rfind(letter) for letter in _CLOSE), default=-1)
    if close < 0:
        return [], []
    opens = [i for i in range(close - 1, -1, -1) if line[i] in _OPEN][:NESTED_BRACKETS]
    partly = None
    for start in opens:
        found, missing = read(line[start + 1:close])
        if found and not missing:
            return list(dict.fromkeys(found)), []
        partly = partly or ((found, missing) if found else None)
    return ([], partly[1]) if partly else ([], [])                  # some names are columns, some are not


def read_line(table, line):
    """{"line", "columns", "holds", "note", "repeat"} for one line against one table (see each_row)."""
    found = {"line": line, "columns": [], "holds": None, "note": None, "repeat": []}
    columns, missing = _named(line, table.columns)
    if missing:
        found["note"] = (f"It names {', '.join(missing)}, which {'is not a column' if len(missing) == 1 else 'are not columns'} "
                         "of the data, so it was not checked.")
    elif not columns:
        found["note"] = "It names no column in brackets, so it was not checked against the data."
    else:
        found["columns"] = columns
        try:
            found["holds"], found["note"], found["repeat"] = _holds(table, columns)
        except Exception:                                       # a closed table, a column of an unusual type: said, never a crash
            found["note"] = "It could not be checked against the data."
    return found


def each_row(table):
    """What one row stands for, as the documentation says it, and whether the data agrees:
    {"line", "columns", "holds", "note", "repeat"}, or None when the documentation has no such line.

    The columns are the ones the line names in brackets: "Each row is one sale (sale_id)",
    "Each row is one hour for one incident type (hour_id, incident_type)". holds is True when those columns, together,
    are filled and different on every row that has data; False when they are not (note says how); None when the line
    names no columns, so there was nothing to check. repeat lists the named columns that, alone, are on more than one row."""
    line = getattr(table, "row_line", None)
    if not line:
        return None
    kept = getattr(table, "_each_row", None)
    if kept is not None and kept["line"] == line:
        return kept
    table._each_row = read_line(table, line)
    return table._each_row


def _values(count):
    return f"{count:,} different value{'' if count == 1 else 's'}"


def _holds(table, columns):
    """(whether the columns together are filled and different on every row with data, what was found when not,
    the columns that alone are on more than one row)."""
    rows, with_data, _ = _rows(table)
    if with_data == 0:
        return None, "The table has no rows with data, so it was not checked.", []
    listed = ", ".join(_q(c) for c in columns)
    con = table.connection
    different = int(con.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT {listed} FROM {rows})").fetchone()[0])
    empty = int(con.execute(f"SELECT COUNT(*) FROM {rows} WHERE {' OR '.join(_q(c) + ' IS NULL' for c in columns)}").fetchone()[0])
    alone = con.execute("SELECT " + ", ".join(f"COUNT(DISTINCT {_q(c)}), COUNT({_q(c)})" for c in columns) + f" FROM {rows}").fetchone()
    repeat = [column for i, column in enumerate(columns) if int(alone[2 * i]) < int(alone[2 * i + 1])]   # on two rows; an empty cell is no repeat
    names = " and ".join(str(c) for c in columns)
    of_rows = f"{with_data:,} row{'' if with_data == 1 else 's'}"
    if empty:
        return False, (f"{names} {'is empty' if len(columns) == 1 else 'are not all filled'} on {empty:,} of the {of_rows}."), repeat
    if different < with_data:
        counted = _values(different) if len(columns) == 1 else f"{different:,} different combination{'' if different == 1 else 's'}"
        return False, (f"{names} {'has' if len(columns) == 1 else 'together have'} {counted} in {of_rows}, "
                       f"so {with_data - different:,} row{'s repeat' if with_data - different > 1 else ' repeats'} one that is on another row."), repeat
    return True, None, repeat


def _sentence(line):
    """The author's line, cut for a model and closed with a full stop."""
    line = line if len(line) <= LONGEST_LINE else line[:LONGEST_LINE].rstrip() + " ..."
    return line if line.endswith((".", "!", "?", "؟", "。", "...")) else line + "."


def row_lines(table, stats=True):
    """The author's line for the analyst, and beside it what the data says of it when facts about the data are sent."""
    found = each_row(table)
    if not found:
        return []
    line = f"What one row is, as the documentation says: {_sentence(found['line'])}"
    if stats and found["holds"] is False:
        line += f" The data does not agree: {found['note']}"
        if found["repeat"]:
            line += " Count different values (COUNT(DISTINCT ...)) when you count them."
    elif stats and found["holds"] and len(found["columns"]) > 1 and found["repeat"]:
        repeat = found["repeat"]
        line += (f" One row is not one {' or one '.join(str(c) for c in repeat)} alone: {' and '.join(str(c) for c in repeat)} "
                 f"{'repeats' if len(repeat) == 1 else 'each repeat'}, so a figure for each value of "
                 f"{'it' if len(repeat) == 1 else 'one of them'} needs its rows grouped first (GROUP BY).")
    return [line]


def one_spelling(quoted):
    """The SQL that makes the spellings of one name the same: capitals, spaces at the ends, spaces twice inside.
    Written once: the note that finds such names and the advice on how to put them together use this expression."""
    return f"LOWER(REGEXP_REPLACE(TRIM(CAST({quoted} AS VARCHAR)), '\\s+', ' ', 'g'))"


def _spellings(table, con, rows, found):
    """Text columns where one name is written in more than one way: capitals, spaces at the ends or twice inside."""
    stats = table._stats()
    for column in table.columns:
        if table.kind(column) != "text" or not (1 < stats.get(column, {}).get("distinct", 0) <= LONGEST_SPELLING_CHECK):
            continue
        q = _q(column)
        groups = con.execute(
            f"SELECT LIST(DISTINCT v ORDER BY v) FROM (SELECT CAST({q} AS VARCHAR) AS v, {one_spelling(q)} AS k "
            f"FROM {rows} WHERE {q} IS NOT NULL) GROUP BY k HAVING COUNT(DISTINCT v) > 1 ORDER BY COUNT(*) DESC").fetchall()
        if groups:
            found["spellings"][column] = {"names": len(groups), "examples": [list(g[0])[:3] for g in groups[:EXAMPLES]]}


def describe_lines(table):
    """The facts about the table's rows, as lines for the analyst's description of the table."""
    found = shape(table)
    lines = []
    if found["empty_rows"]:
        lines.append(f"{found['empty_rows']:,} of the {table.rows:,} rows {'is' if found['empty_rows'] == 1 else 'are'} empty in every column, so {found['rows_with_data']:,} rows hold data. "
                     "Leave the empty rows out when you count rows or take shares of them.")
    if found["copies"]:
        lines.append(_copies_line(found))
    return lines


def _copies_line(found):
    return (f"{found['copies']:,} row{'s are exact copies' if found['copies'] > 1 else ' is an exact copy'} of another row "
            "(the same in every column).")


def spelling_note(table, column):
    """A note for one column's line: the same name written in more than one way, and how to put them together."""
    found = shape(table)["spellings"].get(column)
    if not found:
        return None
    examples = "; ".join(" / ".join(f"'{v}'" for v in group) for group in found["examples"])
    return (f"{found['names']:,} name{'s are' if found['names'] > 1 else ' is'} written in more than one way (capitals or spaces), "
            f"e.g. {examples}: group by {one_spelling(_q(column))} to put them together")


def writer_lines(table):
    """The facts about the table's rows, as a line for the writer, so a count of rows is never called something else."""
    found = shape(table)
    parts = []
    if found["empty_rows"]:
        parts.append(f"{found['empty_rows']:,} of these rows {'is' if found['empty_rows'] == 1 else 'are'} empty in every column ({found['rows_with_data']:,} rows hold data).")
    if found["copies"]:
        parts.append(_copies_line(found))
    return " ".join(parts)


def writer_row_line(table, stats=True):
    """The author's line for the writer: what one row of the table is, and that the data does not agree when it does not.
    No counts: the writer is given no number here that it could repeat as a number of the result."""
    found = each_row(table)
    if not found:
        return ""
    line = f"What one row of the table is, as the documentation says: {_sentence(found['line'])}"
    if stats and found["holds"] is False:
        line += " The data does not agree: the columns it names are not filled and different on every row, so do not call a count of rows a count of those."
    return line


# ---------------------------------------------------------------------------------------------------------------------
# Currencies: the writer may name a currency only when the data gives it.
