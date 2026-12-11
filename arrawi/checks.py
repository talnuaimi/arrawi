"""Checks code makes on what the model writes: the language of a question, and every number in an answer."""
import math
import re

import numpy as np
import pandas as pd

from .charts.language import ARABIC_LETTERS, normalise_digits
from .markup import plain

_LATIN = re.compile(r"[A-Za-z]")
_SCALES = {"k": 1e3, "thousand": 1e3, "ألف": 1e3, "آلاف": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "millions": 1e6, "مليون": 1e6,
           "ملايين": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "billions": 1e9, "مليار": 1e9, "مليارات": 1e9}
_NUMBER = re.compile(r"(?:(?<![A-Za-z0-9_.,])|(?<=AED)|(?<=SAR)|(?<=QAR)|(?<=KWD)|(?<=BHD)|(?<=OMR)|(?<=EGP)|(?<=USD)|(?<=EUR)|(?<=GBP))(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+(?![A-Za-z0-9]))?)(\s?(?:%|٪|percent\b|per cent\b|بالمئة|بالمائة|في المئة|في المائة))?(?:\s?(k|m|mn|b|bn|thousand|millions?|billions?|"
                     r"ألف|آلاف|مليون|ملايين|مليار|مليارات)(?![A-Za-z]))?", re.I)
PAIRED_ROWS = 12          # comparisons are checked between the first 12 rows (and the last 3) of a long result
FREE_NUMBERS = 10          # whole numbers up to this may count rows ("the top 3", "2 of the 5 areas") without being in the result
_SHARE_NAMES = ("percent", "pct", "share", "rate", "ratio", "growth", "change", "%", "٪", "نسبة", "حصة", "معدل", "تغير")


_WORD = re.compile(r"[^\W\d_]+")


def language_of(text, names=()):
    """'ar' or 'en': the language of the sentence, not of the names in it.

    names: column names and the data's own text values (place names and the like); they are taken out before counting.
    Then words are counted: an Arabic word counts 1, an English word 1, a capitalised English word 0.5 (most likely a name),
    single letters and digits nothing. The language with more wins; a tie goes to the first word."""
    text = str(text)
    for name in sorted({str(n) for n in names if n is not None and len(str(n)) > 1}, key=len, reverse=True):
        if name in text:
            text = text.replace(name, " ")
    text = re.sub(r"(['\"«“]).*?(['\"»”])", " ", text)
    words = [w for w in _WORD.findall(text) if len(w) > 1]
    arabic = [w for w in words if ARABIC_LETTERS.search(w)]
    latin = [w for w in words if _LATIN.search(w) and not ARABIC_LETTERS.search(w)]
    if not arabic and not latin:
        return None
    latin_score = sum(0.5 if w[0].isupper() else 1 for w in latin)
    if len(arabic) != latin_score:
        return "ar" if len(arabic) > latin_score else "en"
    first = next(w for w in words if w in arabic or w in latin)
    return "ar" if first in arabic else "en"


def numbers_in(text):
    """[(as written, value, tolerance, is a percentage)] for every number in a piece of text."""
    found = []
    for match in _NUMBER.finditer(normalise_digits(plain(text)).replace("\u2212", "-")):      # the minus sign − reads as -
        written, percent, scale = match.group(1), match.group(2), match.group(3)
        value = float(written.replace(",", ""))
        factor = _SCALES.get((scale or "").lower(), 1)
        if "e" in written.lower():                           # 1.2e9: right to the digits that are written
            digits = written.lower().split("e")[0].lstrip("-")
            decimals = len(digits.split(".")[1]) if "." in digits else 0
            found.append((match.group(0).strip(), value * factor, abs(value) * factor * 0.5 * 10 ** -decimals / max(abs(float(digits)), 1e-12) + 1e-300,
                          bool(percent)))
            continue
        decimals = len(written.split(".")[1]) if "." in written else 0
        tolerance = 0.5 * 10 ** -decimals
        if value == 0:                                       # 0 stands for nothing: a small number rounded away is not 0
            tolerance = 0.0
        elif not decimals:
            digits = written.replace(",", "").lstrip("-")
            zeros = len(digits) - len(digits.rstrip("0"))
            if 1 <= zeros < len(digits):                   # a rounded number: 1,400 for 1,408, 500 for 493, 580 million for 579.2 million
                tolerance = min(0.5 * 10 ** zeros, max(0.5, abs(float(digits)) * 0.02))
            elif scale:
                tolerance = max(tolerance, abs(float(digits)) * 0.005)
        found.append((match.group(0).strip(), value * factor, tolerance * factor * 1.0001 + 1e-9 if value else 0.0, bool(percent)))
    return found


def _numeric_columns(frame):
    return [frame.iloc[:, c].astype(float).dropna().to_numpy() for c in range(frame.shape[1])
            if pd.api.types.is_numeric_dtype(frame.iloc[:, c]) and not pd.api.types.is_bool_dtype(frame.iloc[:, c])]


def _compared_pairs(column):
    """The pairs of rows an answer compares: each of the first three rows and the last row with every other row,
    and each row with the next one. Not every pair: that would allow almost any number."""
    count = len(column)
    pairs = {(i, j) for i in [0, 1, 2, count - 1] if i < count for j in range(count) if i != j}
    pairs |= {(i, i + 1) for i in range(count - 1)}
    pairs |= {(j, i) for i, j in pairs}
    first, second = zip(*sorted(pairs))
    return column[list(first)], column[list(second)]


def _finite(parts):
    """The allowed numbers, in order, each with the sign it has in the result."""
    allowed = np.concatenate(parts) if parts else np.array([])
    return np.unique(allowed[np.isfinite(allowed)])


def _is_share(name, column):
    """A result column whose numbers may be written with a % sign: its name says so (share, percent, rate ...),
    or its numbers are fractions no larger than 100. A column of counts or prices is not a percentage."""
    if any(word in str(name).lower() for word in _SHARE_NAMES):
        return True
    return len(column) > 0 and bool(np.all(np.abs(column) <= 100)) and bool(np.any(column != np.round(column)))


def sources(result, extra=(), asked=(), totals=()):
    """Every number an answer may use, in two lists: (plain numbers, percentages).

    Plain: the result's numbers, totals, averages, medians, row counts, the dates' parts, numbers inside names,
    differences between rows of the same column, and differences and ratios between columns of the same row.
    Percentages: the result's own numbers (a column may already be a percentage), shares of a column's total,
    percentage differences between rows of the same column, and one number as a percentage of another in the same column or the same row.
    Numbers are compared within a column (between rows) and within a row (between columns), never between a cell of one
    row and a cell of another column in another row.

    extra (row counts, the years the data covers) are plain numbers only: a count of rows is never a percentage.
    asked (numbers the question and the query share) may be either.

    This is a check that each number can be found, not that it is said of the right thing: "A sold 40" passes when
    40 is B's number. It catches numbers that come from nowhere."""
    values, shares = [], []
    for column in range(result.shape[1]):
        series = result.iloc[:, column]
        if pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_numeric_dtype(series):
            numbers = [float(v) for v in series.dropna() if math.isfinite(float(v))]
            values.extend(numbers)
            if _is_share(result.columns[column], np.array(numbers, dtype=float)):
                shares.extend(numbers)
        elif pd.api.types.is_datetime64_any_dtype(series):
            for stamp in series.dropna():
                values.extend([stamp.year, stamp.month, stamp.day])
        else:
            for item in series.dropna().astype(str).head(500):
                values.extend(v for _, v, _, _ in numbers_in(item))
                stamp = pd.to_datetime(item, errors="coerce") if re.match(r"^\d{4}-\d{2}", item) else None
                if stamp is not None and not pd.isna(stamp):
                    values.extend([stamp.year, stamp.month, stamp.day])
    base = np.array(values, dtype=float)
    plain = [base, np.array([len(result)], dtype=float)]
    percent = [np.array(shares, dtype=float), base[np.abs(base) <= 1.5] * 100]     # shares kept as 0.45 may be written 45%
    for column in _numeric_columns(result):
        if len(column):
            total = column.sum()
            plain.append(np.array([total, column.mean(), len(column), np.median(column)]))
            if total:
                percent.append(column / total * 100)
    # Comparisons between the rows an answer talks about (the first and last rows of a long result, every row of a short one)
    head = result if len(result) <= PAIRED_ROWS else pd.concat([result.head(PAIRED_ROWS), result.tail(3)])
    columns = _numeric_columns(head)
    with np.errstate(divide="ignore", invalid="ignore"):
        for column in columns:                                         # within a column, between rows that are compared
            if len(column) > 1:
                a, b = _compared_pairs(column)
                plain += [a - b, a / b]                                 # "120 more", "twice as many"
                percent += [(a - b) / np.abs(b) * 100, a / b * 100]
        if len(columns) > 1:                                           # within a row, between columns
            rows = head[[c for c in head.columns if pd.api.types.is_numeric_dtype(head[c]) and not pd.api.types.is_bool_dtype(head[c])]] \
                if len(set(head.columns)) == len(head.columns) else None
            if rows is not None:
                for _, row in rows.astype(float).iterrows():
                    cells = row.dropna().to_numpy()
                    a, b = np.meshgrid(cells, cells)
                    plain += [(a - b).ravel(), (a / b).ravel()]          # "AED 2.2 million per flat"
                    percent += [((a - b) / np.abs(b) * 100).ravel(), (a / b * 100).ravel()]   # "sold 41% of those listed"
    given = np.array([float(v) for v in extra if v is not None], dtype=float)
    wanted = np.array([float(v) for v in asked if v is not None], dtype=float)
    whole = np.array([float(v) for v in totals if v], dtype=float)
    if 0 < len(base) <= 20 and len(whole):                             # "2,583 of the 10,000 books, about 26%": a short result
        percent.append((base[:, None] / whole[None, :] * 100).ravel())   # as a share of the rows the writer was told of
    return _finite(plain + [given, wanted]), _finite(percent + [wanted])


def unsourced_numbers(text, result, extra=(), counts=(), totals=()):
    """The numbers in the text that do not come from the result, as written.

    extra: other numbers the text may use (row counts of the table, the years the data covers).
    counts: small whole numbers the question or the query asked for ("top 5"), allowed as counts.
    totals: row counts the writer was told (rows in the table); a short result may be written as a share of them.
    A number written with a minus sign must be below zero in the result; a number written without one may be
    the size of a fall ("fell by 120" for -120)."""
    lists = None
    missing = []
    free = {float(n) for n in range(1, min(FREE_NUMBERS, len(result)) + 1)} | {float(c) for c in counts if 0 < c <= FREE_NUMBERS}
    for written, value, tolerance, is_percent in numbers_in(text):
        if value in free and not is_percent and "." not in written:
            continue
        if lists is None:
            signed = sources(result, extra, counts, totals)
            lists = [(allowed, np.unique(np.abs(allowed))) for allowed in signed]
        signed, sizes = lists[1] if is_percent else lists[0]
        allowed = signed if written.lstrip().startswith("-") else sizes
        if len(allowed) == 0:
            missing.append(written)
            continue
        position = np.searchsorted(allowed, value)
        near = allowed[max(0, position - 1): position + 1]
        if not len(near) or np.min(np.abs(near - value)) > tolerance:
            missing.append(written)
    return missing
