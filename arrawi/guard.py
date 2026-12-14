"""Guards around the query the model writes.

The model writes the SQL. Code makes sure it can only read the one table, cannot change anything, and cannot run
for ever or return more than a card can use:
1. One statement, and it must be a SELECT (WITH ... SELECT and UNION are fine).
2. It reads only the table (and the names it defines with WITH). No files, no web, no other tables.
3. No function that reads files or settings, even though DuckDB's own access to files is already switched off.
4. A time limit and a row limit.
5. Text values compared with a column are checked against the values that column really has (a warning, not a stop).
"""
import difflib
import re
import datetime
import decimal
import threading
import time

import duckdb
import pandas as pd

from .charts.saved import EXACT, whole_numbers
import sqlglot
from sqlglot import exp

from .model import ArrawiProblem

SECONDS = 30
MOST_ROWS = 10_000
MOST_READ = 2_000_000        # rows of a long result read before it is cut to MOST_ROWS evenly spread rows
_BLOCKED_FUNCTIONS = re.compile(r"^(read_|glob|sniff_|parquet_|query|query_table|getenv|current_setting|duckdb_|pragma_|"
                                r"range|generate_series|repeat|load|install|export|import|copy|attach|detach|checkpoint|httpfs|s3|delta_|iceberg_|sqlite_|postgres_|mysql_)",
                                re.I)


class QueryProblem(ArrawiProblem):
    """The query cannot run, and why."""


def check(sql, table):
    """(problems, warnings). Problems stop the query; warnings go on the card."""
    if not sql or not str(sql).strip():
        return ["there is no query."], []
    try:
        statements = [s for s in sqlglot.parse(str(sql).strip().rstrip(";"), read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as problem:
        return [f"the query does not read as SQL: {str(problem).splitlines()[0]}"], []
    if len(statements) != 1:
        return ["the query must be one statement."], []
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)):
        return ["the query must be a SELECT. It cannot change the data."], []
    problems, warnings = [], []
    defined = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for found in tree.find_all(exp.Table):
        if not isinstance(found.this, exp.Identifier):
            problems.append(f"the query reads something that is not the table: {found.sql(dialect='duckdb')}")
        elif found.name.lower() not in defined and found.name.lower() != table.name.lower():
            problems.append(f"the query reads a table called {found.name}. The only table is {table.name}.")
        elif found.args.get("db") or found.args.get("catalog"):
            problems.append(f"the query names a database ({found.sql(dialect='duckdb')}). Use the table {table.name} only.")
    for function in tree.find_all(exp.Func):
        name = function.sql_name() if not isinstance(function, exp.Anonymous) else str(function.this)
        if _BLOCKED_FUNCTIONS.match(name or ""):
            problems.append(f"the query uses {name}, which Arrawi does not allow.")
    made = _made_in_query(tree)
    for node in tree.find_all((exp.EQ, exp.NEQ)):
        column, value = node.this, node.expression
        if isinstance(value, exp.Column) and isinstance(column, exp.Literal):
            column, value = value, column
        if isinstance(column, exp.Column) and isinstance(value, exp.Literal) and value.is_string and column.name.lower() not in made:
            known = table.values_of(column.name)
            if known is not None and value.this not in known:
                warnings.append(_unknown_value(value.this, column.name, known, isinstance(node, exp.NEQ) != _negated(node)))
    for node in tree.find_all(exp.In):
        column = node.this
        if isinstance(column, exp.Column) and column.name.lower() not in made:
            known = table.values_of(column.name)
            for value in node.expressions:
                if known is not None and isinstance(value, exp.Literal) and value.is_string and value.this not in known:
                    warnings.append(_unknown_value(value.this, column.name, known, _negated(node)))
    return problems, warnings


def _made_in_query(tree):
    """The names the query gives to something it works out (UPPER(area) AS area, a count AS area). A value compared
    with such a name is compared with what the query made, not with the table's column, so the table's own values
    say nothing about it."""
    made = set()
    for alias in tree.find_all(exp.Alias):
        inner = alias.this
        if not (isinstance(inner, exp.Column) and inner.name.lower() == alias.alias.lower()):
            made.add(alias.alias.lower())
    return made


def _negated(node):
    """True when the comparison sits under an odd number of NOTs (NOT IN, NOT (a = 'x'))."""
    count, parent = 0, node.parent
    while parent is not None:
        count += isinstance(parent, exp.Not)
        parent = parent.parent
    return count % 2 == 1


def _unknown_value(value, column, known, leaves_out):
    """The warning for a text value the column does not have. A filter that keeps only that value matches no rows;
    a filter that leaves it out (<>, NOT IN) changes nothing, which is said differently and does not call for a new query."""
    if leaves_out:
        return f"'{value}' is not a value of {column}, so leaving it out changes nothing among the rows that have a {column}.{_hint(value, known)}"
    return f"'{value}' is not a value of {column}, so it matches no rows.{_hint(value, known)}"


def _hint(value, known):
    """A close value, or the column's values when there are few (an English word asked of Arabic values, or the other way)."""
    close = [v for v in known if str(v).lower() == str(value).lower()]
    if close:
        return f" Did you mean '{close[0]}'?"
    plain = {_plain(v): v for v in map(str, known)}
    if _plain(value) in plain:                             # the same words in another spelling: ة/ه, أ/ا, ى/ي, spaces
        return f" Did you mean '{plain[_plain(value)]}'?"
    if len(known) <= 12:
        return " Its values are: " + ", ".join(f"'{v}'" for v in sorted(map(str, known))) + "."
    near = difflib.get_close_matches(_plain(value), list(plain), n=3, cutoff=0.6)
    if near:
        return " Close values: " + ", ".join(f"'{plain[v]}'" for v in near) + "."
    return ""


_HINT = re.compile(r" (Did you mean '|Its values are: |Close values: ).*$", re.S)


def without_values(warning):
    """A warning without the column's real values in it (the "did you mean" part), for an ask made with stats=False."""
    return _HINT.sub("", warning)


_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"|(?<![\w.])\d[\d.,]*(?!\w)")


def without_cells(problem, sql, table):
    """The reason a query did not run, without anything from the table's cells, for an ask made with stats=False.
    The database quotes the cell it stumbled on ("could not convert 'Jane Doe' to a number"). A quoted piece or a
    number stays only when the model already has it: it is in the query the model wrote, or it is a column's name."""
    known = {str(c).lower() for c in table.columns} | {table.name.lower()}
    query = str(sql or "").lower()

    def keep(match):
        piece = match.group(0).strip("'\"").lower()
        return match.group(0) if piece in known or (piece and piece in query) else "(a value in the data)"
    return _QUOTED.sub(keep, problem)


_ARABIC_SAME = str.maketrans({"ة": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي", "ـ": None})


def _plain(text):
    """Text for comparing spellings: Arabic letters that are often swapped made the same, marks and spacing removed."""
    text = re.sub(r"[\u064B-\u0652]", "", str(text).lower()).translate(_ARABIC_SAME)
    return re.sub(r"[\s\-–_]+", "", text)


def rows_used(sql, table, seconds=None):
    """How many rows of the table the query's filter keeps, for a simple query on the table itself. None otherwise,
    and None when the count does not finish in the seconds that are left."""
    if seconds is not None and seconds <= 0:
        return None
    try:
        tree = sqlglot.parse_one(str(sql).strip().rstrip(";"), read="duckdb")
        if not isinstance(tree, exp.Select) or tree.args.get("with") or not tree.args.get("where"):
            return None
        sources = list(tree.find_all(exp.Table))
        if len(sources) != 1 or sources[0].name.lower() != table.name.lower():
            return None
        count = exp.select("COUNT(*)").from_(table.quoted_name).where(tree.args["where"].this)
        cursor = table.connection.cursor()
        timer = threading.Timer(seconds if seconds is not None else SECONDS, cursor.interrupt)
        timer.start()
        try:
            return int(cursor.execute(count.sql(dialect="duckdb")).fetchone()[0])
        finally:
            timer.cancel()
            cursor.close()
    except Exception:
        return None


def _unique_names(names):
    """Two result columns with the same name get _2, _3 ..., so every column can be found by its name."""
    taken, unique = set(), []
    for name in map(str, names):
        new, number = name, 1
        while new in taken:
            number += 1
            new = f"{name}_{number}"
        taken.add(new)
        unique.append(new)
    return unique


def _tidy(result, warnings):
    """Values the charts and checks can use: exact decimals as numbers, time spans as days, lists and other objects as text."""
    for column in result.columns:
        values = result[column].dropna()
        if values.empty or result[column].dtype != object:
            if pd.api.types.is_timedelta64_dtype(result[column]):
                result[column] = result[column].dt.total_seconds() / 86400
                warnings.append(f"{column} is a length of time, shown in days.")
            continue
        first = values.iloc[0]
        if isinstance(first, decimal.Decimal):
            if any(v is not None and v.is_finite() and decimal.Decimal(repr(float(v))) != v for v in values):
                warnings.append(f"{column} holds numbers with more digits than Arrawi keeps (about 15), so their last digits are rounded.")
            result[column] = pd.to_numeric(result[column].map(lambda v: None if v is None else float(v)), errors="coerce")
        elif isinstance(first, datetime.timedelta):
            result[column] = result[column].map(lambda v: None if v is None or pd.isna(v) else v.total_seconds() / 86400)
            warnings.append(f"{column} is a length of time, shown in days.")
        elif isinstance(first, (bool, int, float)):
            continue
        elif not isinstance(first, (str, datetime.date, datetime.time)):
            result[column] = result[column].map(lambda v: None if v is None else str(v))
    return result


def _exact_whole_numbers(result, rows):
    """A column of whole numbers with a gap is read as decimal numbers, which changes whole numbers above
    9,007,199,254,740,992 (two different long identifiers become one). Such a column is built again from the
    query's own values, so each number stays exactly what the query returned."""
    for position in range(result.shape[1]):
        if result.iloc[:, position].dtype != "float64":
            continue
        cells = [row[position] for row in rows]
        present = [v for v in cells if v is not None]
        if present and all(isinstance(v, int) and not isinstance(v, bool) for v in present) and max(abs(v) for v in present) > EXACT:
            result.isetitem(position, whole_numbers(cells).set_axis(result.index))
    return result


def run(sql, table, seconds=SECONDS, most_rows=MOST_ROWS):
    """Run a checked query. Returns (result, warnings, facts) or raises QueryProblem with the reason.
    The seconds are one limit for the query and the count of the rows it used together."""
    started = time.monotonic()
    problems, warnings = check(sql, table)
    if problems:
        raise QueryProblem(" ".join(problems))
    try:                                                   # DuckDB's own reading must agree: one SELECT, nothing else
        statements = table.connection.extract_statements(str(sql).strip().rstrip(";"))
    except Exception as problem:
        raise QueryProblem(f"the query does not read as SQL: {str(problem).splitlines()[0]}") from problem
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise QueryProblem("the query must be one SELECT statement.")
    cursor = table.connection.cursor()
    timer = threading.Timer(max(0.001, seconds - (time.monotonic() - started)), cursor.interrupt)
    timer.start()
    try:
        cursor.execute(str(sql).strip().rstrip(";"))
        names = [d[0] for d in cursor.description]
        rows = cursor.fetchmany(most_rows + 1)
        cut, seen, every = len(rows) > most_rows, len(rows), 1
        while cut:                                         # too many rows to keep: rows evenly spread from the first to
            while len(rows) > most_rows:                   # the last are kept, never only the first ones (after ORDER BY
                rows, every = rows[::2], every * 2         # those are one end of the data)
            more = cursor.fetchmany(most_rows)
            if not more or seen >= MOST_READ:
                read_all = not more
                break
            rows += more[(-seen) % every::every]
            seen += len(more)
    except Exception as problem:
        message = str(problem).splitlines()[0]
        if "interrupt" in message.lower():
            raise QueryProblem(f"the query took longer than {seconds} seconds and was stopped.") from problem
        raise QueryProblem(f"the query did not run: {message}") from problem
    finally:
        timer.cancel()
        cursor.close()
    result = _tidy(_exact_whole_numbers(pd.DataFrame(rows, columns=_unique_names(names)), rows), warnings)
    facts = {"rows_in_table": table.rows, "rows_in_result": len(result), "result_cut": cut}
    if cut:
        facts.update(rows_before_cut=seen, kept_one_in=every)
    used = rows_used(sql, table, seconds - (time.monotonic() - started))
    if used is not None:
        facts["rows_used"] = used
    if cut:
        warnings.append((f"the result had {seen:,} rows, more than {most_rows:,}, so " if read_all else
                         f"the result had more than {seen:,} rows, so of the first {seen:,} ")
                        + f"1 row in every {every:,} is kept, evenly spread from the first to the last ({len(result):,} rows). "
                          "Totals and counts worked out from these rows are not those of the whole result.")
    if len(result) == 0:
        warnings.append("the query returned no rows.")
    return result, warnings, facts
