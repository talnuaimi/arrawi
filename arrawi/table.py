"""Table: your data, its documentation and its summary, ready for questions.

    table = arrawi.Table("sales.csv")
    table = arrawi.Table("sales.csv", documentation="sales_documentation.csv")
    card = table.ask("Which areas sold the most flats?")
"""
import copy
import csv
import decimal
import hashlib
import os
import re
import time

import duckdb
import numpy
import pandas as pd
import sqlglot

from . import words
from .model import ArrawiProblem

_NAME_HEADERS = ("column_name", "column", "name", "field", "field_name", "variable", "اسم_العمود", "العمود")
_KIND_WORDS = {"year": "a year", "percentage": "a percentage", "identifier": "an identifier, not a measurement",
               "latitude": "a latitude", "longitude": "a longitude", "country": "a country", "city": "a city"}
_FROM_WORDS = {"documentation": "from your documentation", "data": "as written in the file",
               "guess": "a guess from the name and values"}
_TYPE_WORDS = {"VARCHAR": "text", "BOOLEAN": "yes/no", "DATE": "date", "TIMESTAMP": "date and time", "TIME": "time"}
MOST_TOP_VALUES = 10           # the most common values shown for each text column
MEDIANS_AT_ONCE = 50           # the number columns whose medians are worked out in one query: a wide table takes several
FEW_VALUES = 40                # a text column with this many different values or fewer is a short list even when no value repeats
MAX_UNIQUE_VALUES = 200               # Table(max_unique_values=...): a column of categories with this many different values or fewer has them all listed
VALUES_IN_ALL = 5              # all the listed columns of one table together hold at most this many times max_unique_values
LONGEST_VALUE = 80            # a longer value is cut when the model is told about it, so one long cell cannot make every ask cost more
LONGEST_NOTE = 400            # the same for a long text a model is shown from a result. Documentation is never cut.
KNOWN_VALUES = 2000            # text columns with up to this many values are checked when a query compares them with text


ARABIC_WORD = re.compile(r"(?<![A-Za-z])[\u0621-\u064A]{3,}(?![A-Za-z])")
# Documentation headers in other spellings, and in Arabic, mapped to the usual ones
_HEADER_WORDS = {"description": "description", "الوصف": "description", "وصف": "description", "notes": "notes", "ملاحظات": "notes",
                 "datatype": "dataType", "data_type": "dataType", "نوع_البيانات": "dataType"}


def _header(text):
    return re.sub(r"[\s\-]+", "_", str(text).strip().lower())


def _guess_encoding(raw):
    """The encoding of a file that is not clean UTF-8: UTF-16 when it starts with its mark; UTF-8 with the few bad bytes
    replaced when nearly all of it is UTF-8; Windows-1256 when that gives Arabic letters; else Windows-1252 (Western)."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16", "strict"
    bad = len(raw.decode("utf-8", errors="replace")) - len(raw.decode("utf-8", errors="ignore"))
    if bad <= max(3, len(raw) // 1000) and len(raw.decode("utf-8", errors="ignore").strip()) > 0 and _has_multibyte(raw):
        return "utf-8", "replace"
    if ARABIC_WORD.search(raw.decode("cp1256", errors="replace")):          # whole Arabic words, not one odd letter inside a Latin word
        return "cp1256", "strict"
    return "cp1252", "replace"


def _has_multibyte(raw):
    return any(byte >= 0xC2 for byte in raw[:200000]) and len(raw.decode("utf-8", errors="ignore")) > 0 and \
        any(ord(ch) > 127 for ch in raw.decode("utf-8", errors="ignore")[:200000])


def _read_text_csv(path, dtype=None):
    """A CSV that DuckDB or a strict UTF-8 reader could not read: (DataFrame, what was done) or (None, None)."""
    with open(path, "rb") as file:
        raw = file.read()
    encoding, errors = _guess_encoding(raw)
    first_line = raw.decode(encoding, errors="replace").lstrip("\ufeff").splitlines()[0] if raw else ""
    separator = next((mark for mark in (",", ";", "\t", "|") if mark in first_line), ",")
    try:
        frame = pd.read_csv(path, encoding=encoding, encoding_errors=errors, sep=separator, dtype=dtype, keep_default_na=dtype is None)
    except (UnicodeError, pd.errors.ParserError, ValueError, csv.Error):
        return None, None
    done = {"utf-8": "read as UTF-8, with a few broken characters replaced by \ufffd",
            "utf-16": "read as UTF-16", "cp1256": "read as Windows Arabic (1256)",
            "cp1252": "read as Windows Western (1252)"}[encoding]
    return frame, done


def _sql_name(text):
    name = re.sub(r"[^a-z0-9_]", "_", str(text).lower()).strip("_")
    name = re.sub(r"_+", "_", name)
    return name if name and name[0].isalpha() else "data"


def read_documentation(documentation, columns=None):
    """Documentation as {column: {"description": ..., "dataType": ..., "notes": ...}}.

    Takes a CSV file (one row per column: column_name, description, dataType, notes; any of the last three may be missing),
    a pandas DataFrame laid out the same way, or a dict such as {"amount_aed": "The price in dirhams"}.
    """
    if documentation is None:
        return {}
    if isinstance(documentation, (str, os.PathLike)):
        if not os.path.exists(documentation):
            raise ArrawiProblem(f"there is no documentation file at {documentation}.")
        frame = None
        try:
            frame = pd.read_csv(documentation, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            if frame.shape[1] == 1 and ";" in str(frame.columns[0]):
                frame = pd.read_csv(documentation, dtype=str, keep_default_na=False, encoding="utf-8-sig", sep=";")
        except (UnicodeError, pd.errors.ParserError, ValueError):
            frame, done = _read_text_csv(documentation, dtype=str)
            if frame is not None:
                print(f"Note: {os.path.basename(documentation)} is not saved as CSV UTF-8, so it was {done}. Check that the text looks right.")
        if frame is None:
            raise ArrawiProblem(f"{documentation} could not be read as a CSV file. Save it as \"CSV UTF-8\".")
        documentation = frame
    if isinstance(documentation, pd.DataFrame):
        frame = documentation.copy()
        frame.columns = [_HEADER_WORDS.get(_header(c), str(c).strip()) for c in frame.columns]
        header = next((c for c in frame.columns if _header(c) in _NAME_HEADERS), None)
        if header is None:
            raise ArrawiProblem(f"the documentation needs a column that names the data's columns, called column_name. "
                                f"It has: {', '.join(frame.columns)}.")
        result = {}
        for _, row in frame.iterrows():
            name = str(row[header]).strip()
            if name:
                entry = {}
                for key in frame.columns:
                    if key == header:
                        continue
                    value = row[key]
                    if pd.isna(value) or str(value).strip() == "":
                        continue
                    entry["dataType" if _header(key) in ("datatype", "data_type", "type") else key] = str(value).strip()
                result[name] = entry
        return result
    if isinstance(documentation, dict):
        return {str(k): (dict(v) if isinstance(v, dict) else {"description": str(v)}) for k, v in documentation.items()}
    raise ArrawiProblem("documentation= takes a CSV file, a DataFrame or a dict.")


class Table:
    """Your data in a small database inside Python, with its documentation and summary.

    data            a CSV or Parquet file, or a pandas DataFrame
    documentation   optional: a CSV file, DataFrame or dict describing the columns (column_name, description, dataType, notes)
    name            the table's name in the SQL (from the file name if left out)
    terms           optional: your own terms and the Arabic to use for them, as a CSV file, DataFrame or list of dicts
                    (english, arabic, and if you like wrong and note); see arrawi/terms.py
    source          optional: where the data comes from, in your words ("Dubai Land Department, open data");
                    cards and pages show it with the time the data was loaded
    """

    def __init__(self, data, documentation=None, name=None, source=None, terms=None, max_unique_values=MAX_UNIQUE_VALUES):
        """max_unique_values: with stats on, a model is told every different value of a column of categories (a text column
        whose values repeat) that has this many different values or fewer, each with its count; a column with more
        gets its 5 most common. 0 lists none in full. Values only, never rows."""
        self.connection, self.closed, self.own_settings = None, False, {}
        import numbers
        if isinstance(max_unique_values, bool) or not isinstance(max_unique_values, numbers.Integral) or max_unique_values < 0:
            raise ArrawiProblem("max_unique_values is a whole number, 0 or more: the most different values of one column a model is told in full. "
                                f"You gave {max_unique_values!r}.")
        self.max_unique_values, self._listed = int(max_unique_values), None
        try:
            self._open(data, documentation, name, source, terms)
        except BaseException:                                    # a table that could not be made leaves nothing open
            self.close()
            raise

    def _open(self, data, documentation, name, source, terms):
        from .terms import read_terms
        self.terms = read_terms(terms)                           # your own terms and their Arabic; Arrawi has none of its own
        self.connection = duckdb.connect()
        self.named_source = str(source).strip() if source is not None and str(source).strip() else None
        self.loaded = time.strftime("%Y-%m-%d %H:%M")           # the data is as of this moment
        keep = _kept_as_text(read_documentation(documentation)) if documentation is not None else set()
        as_text = []
        if isinstance(data, pd.DataFrame):
            if data.shape[1] == 0:
                raise ArrawiProblem("the DataFrame has no columns, so there is nothing to ask about.")
            if data.columns.duplicated().any():
                raise ArrawiProblem("the DataFrame has two columns with the same name: "
                                    + ", ".join(map(str, data.columns[data.columns.duplicated()])) + ". Rename one first.")
            data = _plain_frame(data)
            self.source = "a DataFrame"
            self.name = self._usable_name(_sql_name(name or "data"))
            try:
                self.connection.register("_incoming", _times_as_written(data))
                self.connection.execute(f'CREATE TABLE "{self.name}" AS SELECT * FROM _incoming')
                self.connection.unregister("_incoming")
            except duckdb.Error as problem:
                raise ArrawiProblem(_unread_column(data, problem)) from problem
            self.fingerprint = _frame_fingerprint(data)
        elif isinstance(data, (str, os.PathLike)):
            path = os.fspath(data)
            if re.match(r"(https?|s3|gs|ftp)://", path, re.I):
                raise ArrawiProblem("Table() reads a file on this computer, not a web address. Download the file first, "
                                    "or read it with pandas (pandas.read_csv(address)) and give Arrawi the DataFrame.")
            if os.path.isdir(path):
                raise ArrawiProblem(f"{path} is a folder. Table() takes a CSV or Parquet file, or a pandas DataFrame.")
            if not os.path.exists(path):
                raise ArrawiProblem(f"there is no file at {path}.")
            self.source = os.path.basename(path)
            self.name = self._usable_name(_sql_name(name or os.path.splitext(os.path.basename(path))[0]))
            reader = "read_parquet" if path.lower().endswith(".parquet") else "read_csv"
            quoted = path.replace("'", "''")
            with open(path, "rb") as file:
                start = file.read(8)
            if start.startswith(b"PK\x03\x04") or start.startswith(b"\xd0\xcf\x11\xe0"):
                raise ArrawiProblem(f"{self.source} is an Excel file. Save it as \"CSV UTF-8\" in Excel, "
                                    "or read it with pandas.read_excel() and give Arrawi the DataFrame.")
            try:
                self.connection.execute(f"CREATE TABLE \"{self.name}\" AS SELECT * FROM {reader}('{quoted}')")
                # A column the documentation calls text or an identifier is read from the file as text, before any
                # reading as a number: 1e001 and 10 are two codes, and 1.50 is not 1.5.
                as_text = [row[0] for row in self.connection.execute(f'DESCRIBE "{self.name}"').fetchall()
                           if str(row[0]).lower() in keep and row[1] != "VARCHAR"] if reader == "read_csv" else []
                if as_text:
                    self.connection.execute(f'DROP TABLE "{self.name}"')
                    self.connection.execute(f"CREATE TABLE \"{self.name}\" AS SELECT * FROM read_csv('{quoted}', types={{{_text_types(as_text)}}})")
            except duckdb.Error as problem:
                frame, done = (None, None) if reader == "read_parquet" else _read_text_csv(path)
                if frame is None:
                    raise ArrawiProblem(f"{self.source} could not be read: {str(problem).splitlines()[0]}") from problem
                print(f"Note: {self.source} is not saved as CSV UTF-8, so it was {done}. Check that the text looks right.")
                written = [c for c in frame.columns if str(c).lower() in keep and frame[c].dtype != object and str(frame[c].dtype) != "str"]
                if written:                                                  # the same rule: read those columns as text
                    text, _ = _read_text_csv(path, dtype=str)
                    for column in written:
                        frame[column] = text[column].map(lambda v: None if v is None or pd.isna(v) or str(v).strip() == "" else str(v)).astype(object)
                self.connection.register("_incoming", frame)
                self.connection.execute(f'CREATE TABLE "{self.name}" AS SELECT * FROM _incoming')
                self.connection.unregister("_incoming")
            self.fingerprint = _file_fingerprint(path)
        else:
            raise ArrawiProblem("Table() takes a CSV or Parquet file, or a pandas DataFrame.")
        if isinstance(data, pd.DataFrame):
            zoned = [str(c) for c in data.columns if isinstance(data[c].dtype, pd.DatetimeTZDtype)]
            if zoned:
                print(f"Note: {', '.join(zoned)} {'has' if len(zoned) == 1 else 'have'} a time zone. "
                      "Times are kept as the clock showed them in that time zone.")
        else:
            _times_without_zone(self.connection, self.name, path if reader == "read_csv" else None, as_text)
        _numbers_in_text(self.connection, self.name, keep)
        self.units = _numbers_with_units(self.connection, self.name, keep)           # {column: "{}%"} for columns written as 45% or AED 1200
        _say_nearly_numbers(self.connection, self.name, keep)
        self.connection.execute("SET enable_external_access = false")          # queries cannot read files or the web
        self.connection.execute("SET lock_configuration = true")               # and cannot switch that back on
        described = self.connection.execute(f'DESCRIBE "{self.name}"').fetchall()
        self.types = {row[0]: row[1] for row in described}
        self.columns = list(self.types)
        self.rows = int(self.connection.execute(f'SELECT COUNT(*) FROM "{self.name}"').fetchone()[0])
        if self.rows == 0:
            raise ArrawiProblem(f"{self.source} has no rows of data, so there is nothing to ask about.")
        self._values, self._summary, self._shape, self._kinds, self._kinds_plain = {}, None, None, None, None
        self.documentation, self.documentation_status, self.row_line, self._each_row = {}, "none", None, None
        if documentation is not None:
            self.document(documentation)

    def _usable_name(self, name):
        """The table's name in queries. A word SQL keeps for itself (order, group, table) gets _data added, so a query can say it."""
        try:
            self.connection.extract_statements(f"SELECT 1 FROM {name}")
            sqlglot.parse_one(f"SELECT 1 FROM {name}", read="duckdb")
            return name
        except (duckdb.Error, sqlglot.errors.SqlglotError):
            print(f"Note: the table is called {name}_data in queries, because {name} is a word SQL keeps for itself.")
            return f"{name}_data"

    @property
    def quoted_name(self):
        return f'"{self.name}"'

    # ------------------------------------------------------------------------------------------------------------------
    def document(self, documentation):
        """Give the table its documentation. It replaces what was there before: a second call does not add to the first.
        Says which documented columns are not in the data. Questions asked from now on use it, and so does
        card.requery(...) on a card made earlier; the words of that earlier card stay as they were."""
        draft = isinstance(documentation, pd.DataFrame) and documentation.attrs.get("arrawi_draft")
        from .shape import each_row, table_line
        self.row_line, self.documentation = table_line(read_documentation(documentation, self.columns), self.columns)
        self._each_row = None
        self._kinds = None                                   # what each column holds is worked out again from the new documentation
        self.documentation_status = "draft, not reviewed" if draft else "given"
        unknown = [c for c in self.documentation if c not in self.types]
        if unknown:
            print(f"The documentation describes {len(unknown)} column{'s' if len(unknown) > 1 else ''} the data does not have: "
                  f"{', '.join(unknown[:8])}{' ...' if len(unknown) > 8 else ''}.")
        found = each_row(self)                               # what one row is, as the documentation says, against the data
        if found and found["holds"] is False:
            print(f"Note: the documentation says \"{found['line']}\", but the data does not agree: {found['note']}")
        elif found and found["holds"] is None:
            print(f"Note: the documentation says \"{found['line']}\". {found['note']}")
        if draft:
            print("This documentation is the model's draft. Read it and correct it, then pass the corrected file.")
        return self

    @property
    def kinds(self):
        """{column: (what it holds, where that came from)} for the columns that are more than a plain number, text or date:
        a year, a percentage, an identifier, a latitude, a longitude, a country or a city. It comes from the
        documentation's dataType when there is one, from the file, or from a guess by the column's name and values.
        Worked out once; every later step (the sentences, the result table, the chart) reads this one record."""
        if self._kinds is None:
            from .kinds import of_table
            self._kinds = of_table(self)
        return self._kinds

    def holds_lists(self, column):
        """True for a column whose cells are lists, records or lengths of time rather than one plain value."""
        duck = self.types[column].upper()
        return duck.endswith("]") or duck.startswith(("STRUCT", "MAP", "UNION", "INTERVAL"))

    def kind(self, column):
        """number, text, date or yes/no."""
        duck = self.types[column].upper()
        if self.holds_lists(column):                           # lists and the like are read as text
            return "text"
        if any(word in duck for word in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "REAL", "HUGEINT", "NUMERIC")):
            return "number"
        for word, kind in _TYPE_WORDS.items():
            if duck.startswith(word):
                return kind
        return "text"

    def known_names(self):
        """The text values of every text column with few values (place names and the like), to tell names from words."""
        names = []
        for column in self.columns:
            if self.kind(column) == "text":
                found = self.values_of(column)
                if found and len(found) <= FEW_VALUES * 10:
                    names += [str(v) for v in found]
        return names

    def values_of(self, column):
        """The set of values of a text column with few enough values, or None."""
        match = next((c for c in self.columns if c.lower() == str(column).lower()), None)
        if match is None or self.kind(match) != "text" or self.holds_lists(match):     # a list is not a value a query compares with
            return None
        if match not in self._values:
            q = quote(match)
            count = self.connection.execute(f"SELECT COUNT(DISTINCT {q}) FROM {self.quoted_name}").fetchone()[0]
            if count > KNOWN_VALUES:
                self._values[match] = None
            else:
                found = self.connection.execute(f"SELECT DISTINCT {q} FROM {self.quoted_name} WHERE {q} IS NOT NULL").fetchall()
                self._values[match] = {row[0] for row in found}
        return self._values[match]

    def listed_values(self):
        """{column: [(value, rows), ...]}: every different value of each column of categories, most common first. A
        column is listed when it is text, has max_unique_values different values or fewer, repeats its values (each value is
        on two of its filled rows or more, on average) or is a short list anyway, and has no value that would be cut
        or that runs over a line, since a cut value cannot be used in a query. The columns with the fewest values come
        first, and listing stops for the rest once the table's share is used up."""
        if self._listed is not None:
            return self._listed
        listed, room = {}, self.max_unique_values * VALUES_IN_ALL
        stats = self._stats()
        fits = [c for c in self.columns if self.kind(c) == "text" and not self.holds_lists(c)
                and 0 < stats[c]["distinct"] <= self.max_unique_values]
        for column in sorted(fits, key=lambda c: stats[c]["distinct"]):      # sorted keeps the table's order among equals
            if stats[column]["distinct"] > room:
                break
            q = quote(column)
            found = self.connection.execute(
                f"SELECT {q}, COUNT(*) AS n FROM {self.quoted_name} WHERE {q} IS NOT NULL GROUP BY 1 ORDER BY n DESC, 1").fetchall()
            filled = sum(n for _, n in found)                # rows where the column has a value: empty rows repeat nothing
            if len(found) > FEW_VALUES and len(found) * 2 > filled:
                continue                                     # names, addresses, notes: nearly a value a row
            if any(len(str(value)) > LONGEST_VALUE or "\n" in str(value) or "\r" in str(value) for value, _ in found):
                continue
            listed[column] = [(str(value), int(n)) for value, n in found]
            room -= len(found)
        self._listed = listed
        return listed

    # ------------------------------------------------------------------------------------------------------------------
    def _stats(self):
        """One SUMMARIZE pass and one pass for the medians, kept. Facts only: counts, ranges, middles and the most
        common values. Never rows."""
        if self._summary is not None:
            return self._summary
        found = self._summarize()
        medians, different = self._each("MEDIAN({})", [c for c in self.columns if self.kind(c) == "number"]), self._each("COUNT(DISTINCT {})", self.columns)
        stats = {}
        for _, row in found.iterrows():
            column = row["column_name"]
            kind = self.kind(column)
            facts = {"distinct": int(different[column] if different.get(column) is not None else row["approx_unique"]), "empty_share": float(str(row["null_percentage"]).rstrip("%") or 0) / 100}
            if kind == "number":
                facts.update(min=_as_number(row["min"]), median=_as_number(medians.get(column)), max=_as_number(row["max"]))
            elif kind.startswith("date") or kind == "time":
                facts.update(min=row["min"], max=row["max"])
            elif kind == "text":
                q = quote(column)
                top = self.connection.execute(
                    f"SELECT {q}, COUNT(*) AS n FROM {self.quoted_name} WHERE {q} IS NOT NULL GROUP BY 1 ORDER BY n DESC, 1 LIMIT {MOST_TOP_VALUES}").fetchall()
                facts.update(top=[(str(v), int(n)) for v, n in top])
            stats[column] = facts
        self._summary = stats
        return stats

    def _each(self, worked_out, columns):
        """{column: what worked_out ("MEDIAN({})", "COUNT(DISTINCT {})") gives for it}, exactly as a query gives it. The
        middle and the number of different values in SUMMARIZE are estimates that can differ from that and from one load
        to the next, so they are not used. One query for many columns; if it fails, each column on its own, and a
        column that still fails has None, never a guess."""
        found = {}
        for start in range(0, len(columns), MEDIANS_AT_ONCE):
            some = columns[start:start + MEDIANS_AT_ONCE]
            try:
                row = self.connection.execute(f"SELECT {', '.join(worked_out.format(quote(c)) for c in some)} FROM {self.quoted_name}").fetchone()
                found.update(zip(some, row))
            except duckdb.Error:
                for column in some:
                    try:
                        found[column] = self.connection.execute(f"SELECT {worked_out.format(quote(column))} FROM {self.quoted_name}").fetchone()[0]
                    except duckdb.Error:
                        found[column] = None
        return found

    def _summarize(self):
        """DuckDB's SUMMARIZE. If it fails on one column (it does on very old dates, such as Hijri dates read as years 1446),
        each column is summarised on its own, and a column that still fails gets plain counts, min and max."""
        try:
            return self.connection.execute(f"SUMMARIZE {self.quoted_name}").df()
        except duckdb.Error:
            pass
        rows = []
        for column in self.columns:
            q = quote(column)
            try:
                rows.append(self.connection.execute(f"SUMMARIZE SELECT {q} FROM {self.quoted_name}").df())
            except duckdb.Error:
                low, high, distinct, empty = self.connection.execute(
                    f"SELECT MIN({q}), MAX({q}), COUNT(DISTINCT {q}), 100.0 * COUNT(*) FILTER (WHERE {q} IS NULL) / GREATEST(COUNT(*), 1) "
                    f"FROM {self.quoted_name}").fetchone()
                rows.append(pd.DataFrame([{"column_name": column, "min": str(low), "max": str(high), "approx_unique": distinct,
                                           "q50": None, "null_percentage": f"{empty:.2f}%"}]))
        return pd.concat(rows, ignore_index=True)

    def date_spans(self):
        """{date column: (first, last)} as year-month-day text."""
        spans = {}
        for column, facts in self._stats().items():
            if "min" in facts and self.kind(column) in ("date", "date and time") and facts["min"] is not None:
                spans[column] = (str(facts["min"])[:10], str(facts["max"])[:10])
        return spans

    def _kinds_alone(self):
        """What each column holds, worked out as if the table had no documentation: what a model that is not sent
        the documentation is told, so that nothing of it reaches the model by another way."""
        if getattr(self, "_kinds_plain", None) is None:
            from .kinds import of_table
            self._kinds_plain = of_table(self, documentation=False)
        return self._kinds_plain

    def without_documentation(self):
        """This table as a model knows it that is not sent the documentation: the same data, and no word of what you said
        about it. For Arrawi's own steps."""
        if not self.documentation and not self.row_line:
            return self
        plain = copy.copy(self)
        plain.documentation, plain.documentation_status, plain.row_line, plain._each_row = {}, "none", None, None
        plain._kinds = self._kinds_alone()
        return plain

    def describe(self, documentation=True, stats=True):
        """What a model is told about the table: the columns and their kinds, with documentation and summary if asked. No rows."""
        lines = [f"Table {self.name}: {self.rows:,} rows, {len(self.columns)} columns."]
        summary = self._stats() if stats else {}
        every = self.listed_values() if stats else {}
        from .shape import column_note, describe_lines, row_lines
        if documentation:                            # what one row is: the author's line, never a guess
            lines += row_lines(self, stats)
        if stats:                                    # facts about the rows: empty rows, exact copies
            lines += describe_lines(self)
        for column in self.columns:
            kind = self.kind(column)
            held = (self.kinds if documentation else self._kinds_alone()).get(column)
            if held and held[1] == "guess" and not stats:    # guessed from the name and the values together, so it goes with the
                held = None                                  # facts about the values, and never with what you wrote of another column
            line = (f"- {column} ({kind}" + (f", {_KIND_WORDS[held[0]]}" if held and held[1] != "data" else "")
                    + (f", written in the data as {self.units[column].format('N')}" if column in self.units else "") + ")")
            entry = self.documentation.get(column, {}) if documentation else {}
            words = _documentation_words(entry)
            if words:
                line += ": " + words                             # the author's words in full, never cut
            facts = summary.get(column)
            if facts:
                parts = []
                if facts["empty_share"] >= 0.005:
                    parts.append(f"empty on {facts['empty_share']:.0%} of rows")
                if kind == "number":                # only what is known: a column with no values has no lowest, middle or highest
                    plain = held is not None and held[0] == "year"       # a year is written as a year: 2018, never 2,018
                    known = [f"{word} {_year(facts[word]) if plain else _number(facts[word])}" for word in ("min", "median", "max") if facts.get(word) is not None]
                    if known:
                        parts.append(", ".join(known))
                elif "min" in facts:
                    parts.append(f"from {str(facts['min'])[:19]} to {str(facts['max'])[:19]}")
                elif kind == "text":
                    parts.append(column_note(self, column) or f"{facts['distinct']:,} different value{'' if facts['distinct'] == 1 else 's'}")
                    if column in every:                 # a column of categories: every value it has, so a query can name any of them
                        parts.append("values: " + ", ".join(f"'{v}' ({n:,})" for v, n in every[column]))
                    elif facts.get("top") and facts["distinct"] <= min(self.max_unique_values, FEW_VALUES):       # a short list not given whole
                        parts.append("values: " + ", ".join(f"'{clip(v)}' ({n:,})" for v, n in facts["top"]) +
                                     (" ..." if facts["distinct"] > len(facts["top"]) else ""))
                    elif facts.get("top") and (facts["distinct"] < self.rows * 0.9 or facts["distinct"] <= FEW_VALUES):
                        parts.append("most common: " + ", ".join(f"'{clip(v)}' ({n:,})" for v, n in facts["top"][:5]))
                    from .shape import spelling_note
                    note = spelling_note(self, column)
                    if note:
                        parts.append(note)
                if kind != "text" and column_note(self, column):
                    parts.append(column_note(self, column))
                if parts:
                    line += "\n    " + "; ".join(parts)
            lines.append(line)
        return "\n".join(lines)

    @property
    def each_row(self):
        """What one row stands for, as your documentation says it, and whether the data agrees: {"line", "columns",
        "holds", "note"}. None when the documentation has no such line. The line is the documentation entry named
        (table): "Each row is one sale (sale_id)", with the columns that tell rows apart in brackets."""
        from .shape import each_row
        found = each_row(self)
        return dict(found) if found else None

    def summary(self):
        """The summary a model is sent, as a table you can read."""
        stats = self._stats()
        rows = []
        for column in self.columns:
            facts = stats[column]
            held = self.kinds.get(column)
            rows.append({"column": column, "kind": self.kind(column),
                         "read as": f"{held[0]} ({_FROM_WORDS[held[1]]})" if held else None,
                         "different values": facts["distinct"],
                         "empty": f"{facts['empty_share']:.0%}", "smallest": facts.get("min"), "middle": facts.get("median"),
                         "largest": facts.get("max"),
                         "most common": ", ".join(v for v, _ in facts.get("top", [])[:3]) or None,
                         "documentation": _documentation_words(self.documentation.get(column, {})) or None})
        return pd.DataFrame(rows)

    def query(self, sql):
        """Run your own query, with the same guards as the model's. Returns a DataFrame."""
        from .guard import run
        result, warnings, _ = run(sql, self)
        for warning in warnings:
            print("Note: " + warning)
        return result

    def ask(self, question, *, sql=None, answer_in=None, asked_in=None, documentation=True, stats=True, chart_type=None, size=(2, 1),
            max_words=None, model=None):
        """Ask a question about this table, or ask for something ("show me ..."). One ask gives one card.

        answer_in       "en" or "ar". Left out, the answer is in the language of the question.
        asked_in        the language of the question, when Arrawi should not work it out (for example Arabic written in Latin letters)
        documentation   send the table's documentation to the model (True) or only the column names (False)
        stats           send the summary of each column (ranges, most common values) to the model
        chart_type      a chart name, when you already know the chart you want
        size            the card's size on the three-unit grid, such as (2, 1); a dashboard redraws it at its own size
        max_words       the most words in the text (40), or {"title": 12, "subtitle": 15, "text": 40}
        model           a model for this one ask (and for later requery or reword of its card), in place of the table's
                        or arrawi.use's: table.ask("...", model="claude-opus-5-5")
        sql             your own query: the model does not write one, it only writes the words for your result.
                        table.ask("Average price by sale type", sql="SELECT sale_type, AVG(price_aed) AS price FROM sales GROUP BY 1")

        When the query has run but a later step fails (the words or the chart), ask still gives back the card, with the
        query and its result on it and card.reason saying which step failed. card.requery(sql=card.sql) tries again.
        """
        from .card import ask
        return ask(self, question, sql=sql, answer_in=answer_in, asked_in=asked_in, documentation=documentation, stats=stats,
                   chart_type=chart_type, size=size, max_words=max_words, model=model)

    def use(self, model=None, provider=None, key=None, effort=None):
        """Choose the model for this table only, in the same words as arrawi.use. Every ask on this table, and every
        requery or reword of its cards, then uses it, whatever arrawi.use says: two tables can work with two models.

            table.use(model="claude-opus-5-5")       this table's asks use this model
            table.use()                              back to whatever arrawi.use says

        Anything left out follows arrawi.use. Returns the settings an ask on this table would run with now."""
        from .model import chosen
        given = {k: v for k, v in (("model", model), ("provider", provider), ("key", key), ("effort", effort)) if v is not None}
        wanted = {**self.own_settings, **given} if given else {}
        chosen(wanted)                                           # checked first: a choice that is refused changes nothing
        self.own_settings = wanted
        return {k: v for k, v in chosen(wanted).items() if k != "function"}

    def close(self):
        """Let go of the table's data. A table holds its rows in a small database of its own; close() frees it.
        Cards made from the table keep their results, words and charts, and can still be reworded, redrawn and saved;
        only a new ask or requery needs an open table. Closing twice does nothing.

            table.close()
            with arrawi.Table("sales.csv") as table:     closes by itself at the end
                card = table.ask("...")
        """
        connection, self.connection, self.closed = self.connection, _Closed(), True
        if connection is not None and not isinstance(connection, _Closed):
            try:
                connection.close()
            except Exception:                                    # already gone: nothing left to free
                pass

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        self.close()
        return False

    def __repr__(self):
        documented = f", documentation for {sum(c in self.documentation for c in self.columns)} of {len(self.columns)} columns" \
            if self.documentation else ", documentation of what one row is" if self.row_line else ", no documentation"
        return f"<Table {self.name}: {self.rows:,} rows, {len(self.columns)} columns{documented}>"


class _Closed:
    """What a closed table has in place of its data: anything that reaches for the data is told so in plain words."""

    def __getattr__(self, name):
        raise ArrawiProblem("this table was closed with table.close(), so it has no data to read. "
                            "Load it again with arrawi.Table(...) to ask or requery.")


def _frame_fingerprint(frame):
    """A short mark of a DataFrame's content: its column names, their types and every row, in order.
    The same values under other column names, or in another row order, give another mark."""
    try:
        rows = pd.util.hash_pandas_object(frame, index=False)
    except TypeError:                                           # cells that are lists or dicts
        rows = pd.util.hash_pandas_object(frame.astype(str), index=False)
    mark = hashlib.sha256()
    mark.update(repr([(str(c), str(t)) for c, t in zip(frame.columns, frame.dtypes)]).encode("utf-8"))
    mark.update(rows.to_numpy().tobytes())
    return mark.hexdigest()[:16]


def _file_fingerprint(path):
    """A short mark of a file's content, read a piece at a time so a large file is never held in memory twice."""
    mark = hashlib.sha256()
    with open(path, "rb") as file:
        for piece in iter(lambda: file.read(1 << 20), b""):
            mark.update(piece)
    return mark.hexdigest()[:16]


_WITH_COMMAS = r"[-+]?[0-9]{1,3}(,[0-9]{3})+([.][0-9]+)?|[-+]?[0-9]+([.][0-9]+)?"
_ARABIC_DIGITS = "'٠١٢٣٤٥٦٧٨٩٬٫', '0123456789,.'"       # ١٢٣ is 123; ٬ separates thousands and ٫ is the decimal mark


EXACT_DIGITS = 15              # a number with more digits than this cannot be kept exactly as a decimal number


def _kept_as_text(documentation):
    """The columns the documentation says are text, identifiers or categories (dataType): they are never read as numbers."""
    return {str(column).lower() for column, entry in (documentation or {}).items()
            if words.data_type(entry.get("dataType")) == "text"}


def _numbers_in_text(connection, name, keep=()):
    """A text column whose every value is a number written with thousands commas ("440,000") or in Arabic digits ("١٢٣")
    becomes a number column. Left as text: a column with values that start with 0 (phone numbers, codes), a column the
    documentation calls text or an identifier, and a column with numbers too long to keep exactly (long identifiers)."""
    changed, long = [], []
    for column, kind, *_ in connection.execute(f'DESCRIBE "{name}"').fetchall():
        if kind != "VARCHAR" or str(column).lower() in keep:
            continue
        q = quote(column)
        value = f"translate(trim({q}), {_ARABIC_DIGITS})"
        other, commas, arabic, codes, digits = connection.execute(
            f"SELECT COUNT(*) FILTER (WHERE NOT regexp_full_match({value}, '{_WITH_COMMAS}')), COUNT(*) FILTER (WHERE contains({q}, ',')), "
            f"COUNT(*) FILTER (WHERE regexp_matches({q}, '[٠-٩]')), COUNT(*) FILTER (WHERE regexp_matches({value}, '^[-+]?0[0-9]')), "
            f"MAX(length(regexp_replace({value}, '[^0-9]', '', 'g'))) "
            f"FROM \"{name}\" WHERE {q} IS NOT NULL AND trim({q}) <> ''").fetchone()
        if other == 0 and codes == 0 and (commas > 0 or arabic > 0):
            if digits is not None and digits > EXACT_DIGITS:
                long.append(str(column))
                continue
            connection.execute(f"ALTER TABLE \"{name}\" ALTER {q} TYPE DOUBLE USING CAST(NULLIF(replace({value}, ',', ''), '') AS DOUBLE)")
            changed.append(str(column))
    if changed:
        print("Note: " + ", ".join(changed) + (" was" if len(changed) == 1 else " were") +
              " written as text (like 440,000 or ١٢٣), so " + ("it was" if len(changed) == 1 else "they were") + " read as numbers.")
    if long:
        print("Note: " + ", ".join(long) + (" has" if len(long) == 1 else " have") + f" numbers of more than {EXACT_DIGITS} digits, "
              "which cannot be kept exactly as numbers, so " + ("it is" if len(long) == 1 else "they are") + " kept as text (as identifiers are).")


_UNITS = words.UNIT_MARKS            # the list is in words.yaml
_NUMBER_PART = r"[-+]?[0-9][0-9,]*([.][0-9]+)?"


def _numbers_with_units(connection, name, keep=()):
    """A text column whose every value is a number with the same unit ("45%", "AED 1,200", "1200 درهم") becomes a number
    column (45, 1200). Returns {column: how it was written}, such as {"share": "{}%"}, so the unit is not lost.
    Only money and percent signs count as units: a code such as T-1001 stays text."""
    units = {}
    for column, kind, *_ in connection.execute(f'DESCRIBE "{name}"').fetchall():
        if kind != "VARCHAR" or str(column).lower() in keep:
            continue
        q = quote(column)
        value = f"translate(trim({q}), {_ARABIC_DIGITS})"
        where = f"FROM \"{name}\" WHERE {q} IS NOT NULL AND trim({q}) <> ''"
        found = connection.execute(f"SELECT DISTINCT trim(regexp_replace({value}, '{_NUMBER_PART}', '')) {where} LIMIT 3").fetchall()
        if len(found) != 1 or str(found[0][0]).lower() not in _UNITS:
            continue
        unit = str(found[0][0])
        literal = "'" + unit.replace("'", "''") + "'"
        number = f"trim(replace({value}, {literal}, ''))"
        other, first, digits = connection.execute(
            f"SELECT COUNT(*) FILTER (WHERE NOT regexp_full_match({number}, '{_WITH_COMMAS}')), "
            f"COUNT(*) FILTER (WHERE starts_with({value}, {literal})), "
            f"MAX(length(regexp_replace({number}, '[^0-9]', '', 'g'))) {where}").fetchone()
        if other:
            continue
        if digits is not None and digits > EXACT_DIGITS:        # too long to keep exactly as a number: left as written
            print(f"Note: {column} has numbers of more than {EXACT_DIGITS} digits, which cannot be kept exactly as numbers, so it is kept as text.")
            continue
        connection.execute(f"ALTER TABLE \"{name}\" ALTER {q} TYPE DOUBLE USING CAST(NULLIF(replace({number}, ',', ''), '') AS DOUBLE)")
        letters = unit[0].isalpha()
        units[str(column)] = (f"{unit} {{}}" if letters else f"{unit}{{}}") if first else (f"{{}} {unit}" if letters else f"{{}}{unit}")
    if units:
        print("Note: " + ", ".join(f"{c} (written like {u.format('1200' if '%' not in u and '٪' not in u else '45')})" for c, u in units.items())
              + (" was" if len(units) == 1 else " were") + " read as numbers. The unit is kept in table.units.")
    return units


_ALMOST_A_NUMBER = r"\(([1-9][0-9,.]*|0[.,][0-9]+)\)|[-+]?[0-9]+,[0-9]{1,2}"      # (500) for minus 500, and 1,5 for 1.5
MOST_DIGITS_OF_AN_AMOUNT = 11  # a longer number is a phone or an identity number


def _say_nearly_numbers(connection, name, keep=()):
    """One note about the text columns that are columns of numbers but for a few cells ("N/A", "(500)", "1,5"): no average
    of them can be taken, and nobody would see why. They stay as they are written: what those cells mean is yours to say."""
    found = []
    for column, kind, *_ in connection.execute(f'DESCRIBE "{name}"').fetchall():
        if not (kind == "VARCHAR" or kind.startswith("ENUM")) or str(column).lower() in keep:
            continue
        q = f"CAST({quote(column)} AS VARCHAR)"
        value = f"translate(trim({q}), {_ARABIC_DIGITS})"
        number = f"regexp_full_match({value}, '{_WITH_COMMAS}')"
        where = f"FROM \"{name}\" WHERE {q} IS NOT NULL AND trim({q}) <> ''"
        total, numbers, almost, codes = connection.execute(
            f"SELECT COUNT(*), COUNT(*) FILTER (WHERE {number}), COUNT(*) FILTER (WHERE NOT {number} AND regexp_full_match({value}, '{_ALMOST_A_NUMBER}')), "
            f"COUNT(*) FILTER (WHERE regexp_matches({value}, '^[-+(]*0[0-9]') OR ({number} AND length(regexp_replace({value}, '[.].*|[^0-9]', '', 'g')) "
            f"> {MOST_DIGITS_OF_AN_AMOUNT})) {where}").fetchone()
        count = total - numbers
        if codes or not count or not numbers + almost:       # 0501234567: a code, not a number
            continue
        few = numbers >= 9 * count and numbers >= 20
        others = [text for text, in connection.execute(f"SELECT trim({q}) {where} AND NOT {number} GROUP BY 1 ORDER BY COUNT(*) DESC, 1 LIMIT 50").fetchall()]
        if not few:                                          # then every other cell must be a number written another way, or say it is empty
            empty = [text for text in others if text.lower() in words.NO_VALUE]
            without = connection.execute(f"SELECT COUNT(*) {where} AND list_contains(?, trim({q}))", [empty]).fetchone()[0] if empty else 0
            if almost + without < count:
                continue
        shown = ", ".join(f'"{clip(text, 20)}"' for text in others[:3]) + (" ..." if len(others) > 3 else "")
        found.append(f"{column} ({count:,} of {total:,}: {shown})")
    if found:
        one = len(found) == 1
        print(f"Note: {', '.join(found[:5])}{f' and {len(found) - 5:,} more columns' if len(found) > 5 else ''} {'is' if one else 'are'} read as text, because "
              "those values are not written as numbers. If you want to average or add up the column, correct them or leave them empty, and load the data again.")


_ZONE_AT_END = r"\s*(Z|UTC|GMT|[+-][0-9]{2}(:?[0-9]{2})?)$"


def _plain_frame(frame):
    """A DataFrame as groupby, to_period and pd.cut leave it, made into plain columns: the names in its index become
    columns, a period becomes its first day (a quarter "2026Q1", a year 2026) and a band the text pandas shows for it."""
    index = frame.index
    named = [str(name) for name in index.names if name is not None]
    several = isinstance(index, pd.MultiIndex)
    if len(named) == index.nlevels:
        taken = {part.lower() for column in frame.columns for part in ([str(column)] + (list(map(str, column)) if isinstance(column, tuple) else []))}
        lower = [name.lower() for name in named]             # Price and price are one name in a query
        if len(set(lower)) == len(lower) and not taken & set(lower):
            frame = frame.reset_index()
            print(f"Note: {', '.join(named)} {'were' if several else 'was'} the index of the DataFrame, and {'are columns' if several else 'is a column'} here.")
        elif several or not any(str(column) == named[0] and frame.iloc[:, place].tolist() == index.tolist() for place, column in enumerate(frame.columns)):
            print(f"Note: the index of the DataFrame ({', '.join(named)}) is not used, because a column has the same name. To keep it, give it another "
                  "name first, for example table.rename_axis(" + (repr([f"group_{n}" for n in range(1, len(named) + 1)]) if several else repr(f"{named[0]}_group"))
                  + ").")
    elif len(frame) and (several or isinstance(index, (pd.DatetimeIndex, pd.PeriodIndex)) or all(isinstance(label, str) for label in index[:100])):
        print("Note: the names in the index of the DataFrame are not used, because "
              + ("some of them have no name. To keep them, name them first with table.rename_axis([...])." if named else
                 "the index has no name. To keep them, load table.reset_index()."))
    changed = {}
    for place, column in enumerate(frame.columns):
        values = frame.iloc[:, place]
        plain = _plain_values(values)
        if plain is not values:
            changed[column] = plain
    if changed:
        frame = frame.copy(deep=False)
        for column, plain in changed.items():
            frame[column] = plain
    return frame


def _plain_values(values):
    """One column without the kinds of value only pandas has (see _plain_frame), or the very same column. Each different
    value is worked out once."""
    dtype = values.dtype
    if isinstance(dtype, pd.CategoricalDtype):
        dtype = dtype.categories.dtype
    if not isinstance(dtype, (pd.IntervalDtype, pd.PeriodDtype)):
        return values
    places, different = pd.factorize(values)                 # -1 for an empty cell
    kind = "" if isinstance(dtype, pd.IntervalDtype) else pd.Series(different).astype(object).iloc[0].freqstr[:1] if len(different) else "D"
    if kind in ("", "Q"):
        plain = pd.Series([str(value) for value in different], dtype=object)
    elif kind in ("A", "Y"):
        plain = pd.Series([value.year for value in different], dtype="Int64")
    else:
        try:
            plain = pd.Series(pd.PeriodIndex(different).start_time)
        except (ValueError, OverflowError):                  # a month before 1677, in an older pandas
            plain = pd.Series([str(value) for value in different], dtype=object)
    return plain.reindex(places).set_axis(values.index)


def _unread_column(frame, problem):
    """Which column of a DataFrame the database cannot take, in one sentence."""
    for place, column in enumerate(frame.columns):
        with duckdb.connect() as alone:
            try:
                alone.register("_one", frame.iloc[:, [place]])
                alone.execute("SELECT * FROM _one").fetchall()
            except duckdb.Error:
                return (f"the column {column!r} holds a kind of value Arrawi cannot read ({frame.dtypes.iloc[place]}). Turn it into text, numbers or dates first, "
                        f"for example df[{column!r}] = df[{column!r}].astype(str).")
    return f"the DataFrame could not be read: {str(problem).splitlines()[0]}"


def _times_as_written(frame):
    """A DataFrame whose times carry a time zone, with the same clock times and no zone, so a day is the day the data says."""
    zoned = [c for c in frame.columns if isinstance(frame[c].dtype, pd.DatetimeTZDtype)]
    if not zoned:
        return frame
    frame = frame.copy(deep=False)
    for column in zoned:
        frame[column] = frame[column].dt.tz_localize(None)
    return frame


def _text_types(columns):
    return ", ".join("'" + str(c).replace("'", "''") + "': 'VARCHAR'" for c in columns)


def _times_without_zone(connection, name, csv_path=None, text=()):
    """Times that carry a time zone (10:30+04:00) are kept as written (10:30), so that a day is the day the file says
    on every computer. A database counts such times in the computer's own time zone, which moves sales near midnight
    to another day, differently on a laptop in Dubai and on a server elsewhere.
    When the file does not keep the written time (Parquet), times are kept in UTC, and the note says so."""
    zoned = [row[0] for row in connection.execute(f'DESCRIBE "{name}"').fetchall() if row[1] == "TIMESTAMP WITH TIME ZONE"]
    if not zoned:
        return
    as_written = False
    if csv_path is not None:
        quoted = csv_path.replace("'", "''")
        as_text = _text_types(list(zoned) + [c for c in text if c not in zoned])
        try:
            connection.execute(f"CREATE TABLE \"_as_text\" AS SELECT * FROM read_csv('{quoted}', types={{{as_text}}})")
            for column in zoned:
                q = quote(column)
                connection.execute(f"ALTER TABLE \"_as_text\" ALTER {q} TYPE TIMESTAMP "
                                   f"USING CAST(regexp_replace(trim({q}), '{_ZONE_AT_END}', '') AS TIMESTAMP)")
            connection.execute(f'DROP TABLE "{name}"')
            connection.execute(f'ALTER TABLE "_as_text" RENAME TO "{name}"')
            as_written = True
        except duckdb.Error:
            connection.execute('DROP TABLE IF EXISTS "_as_text"')
    if not as_written:
        for column in zoned:
            q = quote(column)
            connection.execute(f"ALTER TABLE \"{name}\" ALTER {q} TYPE TIMESTAMP USING timezone('UTC', {q})")
    print(f"Note: {', '.join(map(str, zoned))} {'has' if len(zoned) == 1 else 'have'} a time zone. Times are kept "
          + ("as written in the file (10:30+04:00 is read as 10:30)." if as_written else "in UTC."))


def _documentation_words(entry):
    """Everything the author wrote about one column, as a line of text, in full: the description and the notes as
    they are, any other field under its own name ("unit: AED"), all but the dataType (which is told as the column's
    kind). An order of categories (a list) is written with commas, and a record of values as "A: Active, C: Cancelled"."""
    words = []
    for key, value in entry.items():
        if key == "dataType" or value is None or (not isinstance(value, (list, tuple, dict)) and pd.isna(value)) or value == "" or value == [] or value == {}:
            continue
        if isinstance(value, dict):
            said = ", ".join(f"{k}: {v}" for k, v in value.items())
        else:
            said = ", ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value)
        words.append(said if key in ("description", "notes") else ("in order: " if key == "order" else f"{key}: ") + said)
    return " ".join(words)


def quote(name):
    """A column name written safely inside SQL, even when it holds quote marks."""
    return '"' + str(name).replace('"', '""') + '"'


def clip(text, most=LONGEST_VALUE):
    """Text cut to its first most characters, with ... when cut."""
    text = str(text)
    return text if len(text) <= most else text[:most].rstrip() + " ..."


def number_for_model(value):
    """A number as the model is sent it: whole numbers whole, large numbers to 2 decimal places, and small ones to
    6 digits that count, so 0.00042 stays 0.00042 and is not rounded to 0."""
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return str(number)
    if number.is_integer():
        return f"{number:.0f}"
    if abs(number) >= 10000:
        return f"{number:.2f}".rstrip("0").rstrip(".")
    return numpy.format_float_positional(number, precision=6, unique=True, fractional=False, trim="-")


def _year(value):
    """A year of the table's summary: 2018; the middle of two years keeps its half (2018.5)."""
    try:
        return number_for_model(value)
    except (TypeError, ValueError):
        return str(value)


def _number(value):
    """A number of the table's summary as the model reads it: 1,200; 48,250.5 (a large number keeps its fraction,
    to 2 places); 12.75; 0.00042."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return f"{number:,.0f}"
    if abs(number) >= 1000:
        return f"{number:,.2f}".rstrip("0").rstrip(".")
    if abs(number) >= 1:
        return f"{number:,.2f}"
    return numpy.format_float_positional(number, precision=4, unique=True, fractional=False, trim="-")     # 0.00042, not 0.00


def _as_number(value):
    """A value of the summary as a number: whole when it is whole, a Decimal left as the database gave it, and None
    when there is none (an empty column)."""
    if value is None:
        return None
    if isinstance(value, decimal.Decimal):
        return None if not value.is_finite() else int(value) if value == value.to_integral_value() else value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None if str(value).strip().lower() in ("none", "nan", "null", "") else value
    if number != number:
        return None
    return int(number) if number.is_integer() else number
