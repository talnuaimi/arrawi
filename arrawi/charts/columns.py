"""What kind of column each one is: C (categories), N (numbers) or T (time).

Identifiers are always C, even when they look like numbers or dates (a plot code such as 3451-13, a licence number).
Documentation, when given, decides first: {"column": {"dataType": "date", "order": ["Low", "High"]}}.
"""
import re

import pandas as pd

_ID_WORDS = re.compile(r"((^|[_\s])(id|code|no|num|number|licen[cs]e|plot|permit|phone|zip|postcode)$)|(^(id|code)[_\s])|(^(رقم|رمز|كود))", re.I)
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}(-\d{2})?([ T]\d{2}:\d{2}(:\d{2})?.*)?$")
_YEAR_WORDS = re.compile(r"(^|_|\b)(year|yr|سنة|السنة|عام|العام)(_|\b|$)", re.I)
_CLOCK_WORDS = re.compile(r"(^|_|\b)(hour|hr|month|mon|day|weekday|dow|week|quarter|qtr|minute|ساعة|الساعة|شهر|الشهر|يوم|اليوم|أسبوع|الأسبوع|ربع|الربع)(_of_\w+)?(_|\b|$)", re.I)
_DATE_TYPES = ("date", "time", "timestamp", "datetime", "تاريخ")
_TEXT_TYPES = ("text", "string", "varchar", "category", "categorical", "id", "identifier", "نص")
_NUMBER_TYPES = ("number", "numeric", "int", "integer", "float", "double", "decimal", "bigint", "رقمي")


def documented(documentation, column):
    """The documentation of one column as a dictionary, or {}."""
    if not documentation:
        return {}
    entry = documentation.get(column) if isinstance(documentation, dict) else None
    return entry if isinstance(entry, dict) else {}


def _looks_like_dates(values):
    text = values.dropna().astype(str)
    if len(text) == 0 or not text.str.match(_DATE_TEXT).all():
        return False
    parsed = pd.to_datetime(text, errors="coerce", format="mixed")
    if parsed.isna().any():                                         # 3451-13: month 13 is no month, so it is a code
        return False
    return bool(parsed.dt.year.between(1900, 2100).all())          # 1001-01 is a code, not January 1001


def is_year_column(name, values):
    if not pd.api.types.is_integer_dtype(values) and not (pd.api.types.is_float_dtype(values) and (values.dropna() % 1 == 0).all()):
        return False
    present = values.dropna()
    return bool(_YEAR_WORDS.search(str(name))) and len(present) > 0 and bool(present.between(1900, 2100).all())


def looks_like_years(values):
    """Two or more different whole numbers, every one from 1900 to 2100: years, whatever the column is called
    (a query may rename year to time or period)."""
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return False
    present = values.dropna()
    return (len(present) >= 2 and bool((present % 1 == 0).all()) and bool(present.between(1900, 2100).all())
            and not present.duplicated().any())


def is_clock_column(name, values):
    """Hour of the day, month number, day of the week and the like: whole numbers from 0 to 60 named for a part of time.
    They are drawn as categories in their own order (0, 1, 2 ... 23), not as a measurement."""
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return False
    present = values.dropna()
    return (bool(_CLOCK_WORDS.search(str(name))) and len(present) > 0 and bool((present % 1 == 0).all())
            and bool(present.between(0, 60).all()))


def column_type(table, column, documentation=None):
    """C, N or T for one column of a result table."""
    values = table[column]
    kind = str(documented(documentation, column).get("dataType", "")).strip().lower()
    if kind:
        if any(word in kind for word in _DATE_TYPES):
            return "T"
        if any(word == kind for word in _TEXT_TYPES):
            return "C"
        if any(word in kind for word in _NUMBER_TYPES) and pd.api.types.is_numeric_dtype(values):
            return "N"
    if pd.api.types.is_bool_dtype(values):
        return "C"
    if pd.api.types.is_datetime64_any_dtype(values):
        return "T"
    if pd.api.types.is_timedelta64_dtype(values):                   # a duration worked out from two dates is a number
        return "N"
    if pd.api.types.is_numeric_dtype(values):
        if is_year_column(column, values):
            return "T"
        if is_clock_column(column, values):
            return "C"
        if _ID_WORDS.search(str(column)):
            return "C"
        return "N"
    if _looks_like_dates(values):
        return "T"
    return "C"


def column_types(table, documentation=None):
    return {column: column_type(table, column, documentation) for column in table.columns}


def as_numbers(values):
    """A column as floats; durations become days."""
    if pd.api.types.is_timedelta64_dtype(values):
        return values.dt.total_seconds() / 86400
    return pd.to_numeric(values, errors="coerce").astype(float)


EARLIEST, LATEST = pd.Timestamp("1678-01-01"), pd.Timestamp("2262-04-11")


def clean_dates(table):
    """Date columns as Arrawi can draw them. A date column that came back as plain objects (a DATE with an empty cell)
    becomes dates again, and a date outside the years 1678 to 2262 (such as a mistyped 0067) becomes empty, so it is
    left out with a note instead of breaking the chart. Returns the table and how many dates were outside."""
    import datetime
    outside, changed = 0, {}
    for column in table.columns:
        values = table[column]
        if pd.api.types.is_datetime64_any_dtype(values):
            fixed = values.dt.tz_localize(None) if getattr(values.dt, "tz", None) is not None else values
        elif values.dtype == object:
            known = values.dropna()
            if known.empty or not all(isinstance(v, (datetime.date, pd.Timestamp)) for v in known):
                continue
            plain = [None if v is None or (isinstance(v, float) and pd.isna(v)) else
                     (v.isoformat() if isinstance(v, datetime.date) else str(v)) for v in values]
            fixed = pd.to_datetime(pd.Series(plain, index=values.index, dtype=object), errors="coerce", format="ISO8601")
            outside += int(fixed.isna().sum() - values.isna().sum())
            changed[column] = fixed
            values = fixed
        else:
            continue
        try:
            far = (fixed < EARLIEST) | (fixed > LATEST)
        except (OverflowError, ValueError, TypeError):
            continue
        if far.any():
            outside += int(far.sum())
            changed[column] = fixed.mask(far)
    if not changed:
        return table, 0
    table = table.copy()
    for column, fixed in changed.items():
        table[column] = fixed
    return table, outside


def as_dates(column, values):
    """A time column as timestamps. Whole years become 1 January of that year."""
    if pd.api.types.is_numeric_dtype(values):
        return pd.to_datetime(values.astype("Int64").astype(str).where(values.notna()), format="%Y", errors="coerce")
    if pd.api.types.is_datetime64_any_dtype(values):
        return pd.to_datetime(values).dt.tz_localize(None) if getattr(values.dt, "tz", None) is not None else pd.to_datetime(values)
    return pd.to_datetime(values.astype(str).where(values.notna()), errors="coerce", format="mixed")


def label_text(value):
    """A category written as text: whole numbers without .0, and no thousands comma (licence 1234567 stays 1234567)."""
    if value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NA:
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d") if value == value.normalize() else value.strftime("%Y-%m-%d %H:%M")
    return str(value)


_LEADING_NUMBER = re.compile(r"^\s*[<>≤≥]?\s*(-?\d+(?:[.,]\d+)?)")


_CODE = re.compile(r"^\d{4,}([-/]\d+)?$")
_LAST_WORDS = ("other", "others", "unknown", "missing", "none", "أخرى", "غير معروف", "مفقود")


# Names that have an order of their own. The week starts on Monday.
_CALENDARS = [
    ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
    ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    ["الاثنين", "الثلاثاء", "الاربعاء", "الخميس", "الجمعة", "السبت", "الاحد"],
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"],
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
    ["يناير", "فبراير", "مارس", "ابريل", "مايو", "يونيو", "يوليو", "اغسطس", "سبتمبر", "اكتوبر", "نوفمبر", "ديسمبر"],
    ["كانون الثاني", "شباط", "اذار", "نيسان", "ايار", "حزيران", "تموز", "اب", "ايلول", "تشرين الاول", "تشرين الثاني", "كانون الاول"],
]


def _calendar_key(name):
    """A name as the calendars spell it: lower case, and the Arabic alef and its hamza forms written one way."""
    name = str(name).strip().lower().rstrip(".")
    for letter in "أإآ":
        name = name.replace(letter, "ا")
    return name.replace("يوم ", "", 1)


def calendar_order(names):
    """Days of the week or months in their own order (Monday to Sunday, January to December), in English or Arabic.
    None when the names are not all days or all months."""
    keys = [_calendar_key(n) for n in names]
    if len(set(keys)) < 2:
        return None
    for calendar in _CALENDARS:
        if all(key in calendar for key in keys):
            return [name for _, name in sorted(zip(keys, names), key=lambda pair: calendar.index(pair[0]))]
    return None


def natural_order(names):
    """An order for categories that have one: days of the week and months by the calendar; ranges or counts ("0-10",
    "10-20", "Studio", "1 bedroom", "4+ bedrooms") by their leading number. One name without a number (Studio) goes first; Other, Unknown and Missing go last.
    None when the names are not like that, or are codes such as 3451013 or 3451-13."""
    names = [str(n) for n in names]
    if len(names) < 2 or all(_CODE.match(n.strip()) for n in names):
        return None
    by_calendar = calendar_order(names)
    if by_calendar:
        return by_calendar
    numbered, first, last = [], [], []
    for name in names:
        found = _LEADING_NUMBER.match(name)
        if found:
            numbered.append((float(found.group(1).replace(",", "")), name))
        elif name.strip().lower() in _LAST_WORDS:
            last.append(name)
        else:
            first.append(name)
    if len(first) > 1 or len(numbered) < 2:
        return None
    return first + [name for _, name in sorted(numbered, key=lambda pair: pair[0])] + last
