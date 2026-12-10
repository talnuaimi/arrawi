"""A result table written into a saved file and read back the same: every number in full, times to their smallest
part, and each column of the kind it was (whole number, decimal number, yes/no, date, time, length of time, text)."""
import datetime
import math

import pandas as pd


def _kind(series):
    if pd.api.types.is_bool_dtype(series):
        return "bool"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_timedelta64_dtype(series):
        return "duration"
    if pd.api.types.is_integer_dtype(series):
        return "int"
    if pd.api.types.is_numeric_dtype(series):
        return "float"
    present = [v for v in series if v is not None and v is not pd.NA and not (isinstance(v, float) and math.isnan(v))]
    first = present[0] if present else None
    if present and all(isinstance(v, int) and not isinstance(v, bool) for v in present):
        return "int"                                         # whole numbers too large for a number column, kept as they are
    if isinstance(first, datetime.date) and not isinstance(first, datetime.datetime):
        return "date"
    return "text"


def _cell(value, kind):
    if value is None or value is pd.NaT or (not isinstance(value, (str, list, dict, tuple)) and pd.isna(value)):
        return None
    if kind == "bool":
        return bool(value)
    if kind == "int":
        return int(value)
    if kind == "float":
        return float(value)                                  # written in full: 1.234e-11 stays 1.234e-11
    if kind == "datetime":
        return pd.Timestamp(value).isoformat()               # down to the nanosecond when the time has one
    if kind == "duration":
        return int(pd.Timedelta(value).value)                # whole nanoseconds, so no length of time is rounded
    if kind == "date":
        return value.isoformat() if isinstance(value, datetime.date) else str(value)
    if isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


def table_to_saved(frame):
    """{"columns": [...], "types": [...], "data": [[...], ...]}: plain values that JSON keeps exactly."""
    kinds = [_kind(frame.iloc[:, i]) for i in range(frame.shape[1])]
    columns = [[_cell(v, kind) for v in frame.iloc[:, i].tolist()] for i, kind in enumerate(kinds)]
    return {"columns": [str(c) for c in frame.columns], "types": kinds, "data": [list(row) for row in zip(*columns)]}


EXACT = 2 ** 53           # whole numbers up to this size are exact as decimal numbers; larger ones are not


def whole_numbers(values):
    """A column of whole numbers, some perhaps missing, with every number exactly as given. Python reads a column
    with a gap as decimal numbers, and that changes whole numbers above 9,007,199,254,740,992; a number above
    9,223,372,036,854,775,807 does not fit the usual whole-number column at all. Each gets a column that holds it."""
    present = [v for v in values if v is not None and v is not pd.NA and not (isinstance(v, float) and math.isnan(v))]
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in present):
        present = [int(v) for v in present]
        values = [None if v is None or v is pd.NA or (isinstance(v, float) and math.isnan(v)) else int(v) for v in values]
    low, high = (min(present), max(present)) if present else (0, 0)
    gaps = len(present) < len(values)
    if not gaps:
        if -2 ** 63 <= low and high < 2 ** 63:
            return pd.Series(values, dtype="int64")
        if 0 <= low and high < 2 ** 64:
            return pd.Series(values, dtype="uint64")
    elif max(abs(low), abs(high)) <= EXACT:
        return pd.Series(values, dtype="float64")            # as a column with a gap has always been read; nothing is lost
    elif -2 ** 63 <= low and high < 2 ** 63:
        return pd.Series(values, dtype="Int64")
    elif 0 <= low and high < 2 ** 64:
        return pd.Series(values, dtype="UInt64")
    return pd.Series(values, dtype=object)                   # beyond every number column: kept as exact whole numbers


def table_from_saved(saved):
    """The table as it was saved. A file from before the kinds were saved is read as it always was."""
    kinds = saved.get("types")
    if not kinds:
        return pd.DataFrame(**{k: v for k, v in saved.items() if k in ("columns", "data", "index")})
    names, rows = list(saved["columns"]), saved["data"]
    if len(kinds) != len(names) or any(len(row) != len(names) for row in rows):
        raise ValueError("the saved table's columns, kinds and rows do not agree.")
    columns = []
    for position, kind in enumerate(kinds):
        cells = [row[position] for row in rows]
        try:
            if kind == "int":
                values = whole_numbers(cells)
            elif kind == "datetime":
                values = pd.to_datetime(pd.Series(cells, dtype=object), format="ISO8601")
            elif kind == "duration":
                values = pd.to_timedelta(pd.Series([pd.NaT if v is None else pd.Timedelta(int(v), unit="ns") for v in cells], dtype=object))
            elif kind == "timedelta":                        # files from before lengths of time were saved as nanoseconds
                values = pd.to_timedelta(pd.Series(cells, dtype="float64"), unit="s")
            elif kind == "float":
                values = pd.Series(cells, dtype="float64")
            elif kind == "bool" and all(v is not None for v in cells):
                values = pd.Series(cells, dtype=bool)
            elif kind == "date":
                values = pd.Series([datetime.date.fromisoformat(v) if isinstance(v, str) else v for v in cells], dtype=object)
            else:
                values = pd.Series(cells, dtype=object if kind == "bool" else None)
        except (TypeError, ValueError, OverflowError):
            values = pd.Series(cells, dtype=object)          # a cell that does not read back stays as it was written
        columns.append(values)
    frame = pd.concat(columns, axis=1) if columns else pd.DataFrame(index=range(len(rows)))
    frame.columns = names
    return frame


def documentation_of(documentation, columns):
    """The documentation of the columns a chart uses, to save with it (the order of ordered categories lives there)."""
    if not documentation:
        return {}
    return {str(c): documentation[c] for c in columns if c in documentation}
