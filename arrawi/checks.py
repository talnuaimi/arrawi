"""Checks code makes on what the model writes: the language of a question, and every number in an answer."""
import math
import re

import numpy as np
import pandas as pd

from .charts.language import ARABIC_LETTERS, normalise_digits
from . import words
from .markup import plain

_LATIN = re.compile(r"[A-Za-z]")
_NUMBER = re.compile(r"(?:(?<![A-Za-z0-9_.,])|" + "|".join(f"(?<={code})" for code in words.CURRENCY_CODES) + r")"
                     r"(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+(?![A-Za-z0-9]))?)"
                     r"(\s?(?:" + words.PERCENT + r"))?(?:\s?(" + words.SCALE + r")(?![A-Za-z]))?", re.I)
PAIRED_ROWS = 12          # comparisons are checked between the first 12 rows (and the last 3) of a long result
TEXT_ROWS_READ = 500       # the text values of a column that are read for the numbers written inside them
FREE_NUMBERS = 10          # whole numbers up to this may count rows ("the top 3", "2 of the 5 areas") without being in the result


# The lines about a card's numbers. Each says what to look at and why, in one sentence, and no more than is known.
PERCENT_UNREAD = "Review percentage format for '{column}': Arrawi could not determine how this result represents a percentage ({numbers})."
TEXT_SAYS = "Text says {said}; the calculated value is {calculated} ({column})."
AVERAGING_RULE = ("Review averaging rule for '{name}': the calculation divides by every row it takes, including rows with no {column} "
                  "({empty} of the {rows} rows it takes). AVG({column}) would take only the rows that have one.")
LIMIT_IN_FULL = ("Review the limit {limit}: the query compares {column} with it, and {column} is kept in {scale}, so the limit should be {right}. "
                 "Rows may be missing.")
UNIT_UNREAD = ("Review the scale of {name}: the documentation of {column} mentions thousands or millions, and Arrawi could not tell whether its "
               "numbers are kept in them. They are shown as they are. Write \"in thousands of AED\", or \"in AED\" with no scale.")
SCALE_UNREAD = ("Review the scale of {name}: it is worked out from {column}, which is kept in thousands or millions, in a way Arrawi "
                "cannot follow. Its numbers are shown as the query gave them.")
AVERAGING_MAYBE = ("Review averaging rule for '{name}': the calculation divides by every row it takes, with or without a {column}. "
                   "If any of those rows has none, AVG({column}) would give a different answer.")
POINT_SCALE = "Text says {said} percentage points; the calculated value is {calculated} percentage points ({column})."
POINT_CHANGE = ("Review {said}: '{column}' is one percentage taken from another, so it is {value} percentage points, "
                "not {said}.")
NOT_MATCHED = ("Review {numbers}: this value could not be matched to the result.", "Review {numbers}: these values could not be matched to the result.")
NOT_FOUND = "Numbers not found in the result: "           # how the check on a card's numbers begins, wherever it is read again
TOO_MANY = "Too many words"
NO_TEXT = "The text is empty: the answer has to be said in the text, not only in the title."


class Check(str):
    """One line of card.checks. It reads as the sentence it is, and it carries a short code that says what kind of
    check it is (check.code), so no step has to recognise a check by its wording: the wording can change, or be
    written in another language, and the steps that look for "the numbers check" still find it."""

    def __new__(cls, code, text, items=None):
        line = super().__new__(cls, text)
        line.code = code
        line.items = list(items) if items is not None else None      # what the line lists (the numbers not found), as written
        return line

    def __reduce__(self):                                   # so a card and its checks can be copied and pickled
        return (Check, (self.code, str(self), self.items))


# The codes, each with how its line begins. The beginnings are used only to give a code to a line read from a file
# saved before lines carried codes.
CODES = {"numbers": "Numbers not found", "length": TOO_MANY, "language": "The text is not in", "ending": "Last sentence",
         "currency": "Currency not in the data", "wording": "Arabic wording", "percent_unread": ("A percentage could not be confirmed", "Review percentage format"),
         "averaging_rule": "Review averaging rule", "scale_unread": "Review the scale", "chart_measure": "Review the chart", "empty": "The text is empty",
         "chart": ("The chart ", "No chart", "Not drawn as parts of a whole"), "data": "The data is not the data", "documentation": "The table's documentation was not sent", "no_rows": "the query returned no rows"}
WORD_CODES = ("numbers", "percent_unread", "percentage_points", "length", "language", "ending", "currency", "wording", "empty", "chart_measure")     # the checks on a card's words
NO_ROWS_CODES = ("no_match", "no_rows")                                               # a query that found nothing


def not_matched(missing):
    """The check line for numbers of a text that nothing in the result accounts for (as written)."""
    missing = list(dict.fromkeys(missing))
    return Check("numbers", NOT_MATCHED[len(missing) > 1].format(numbers=", ".join(missing)), missing)


def code_of(line):
    """The code of a check line, or None for a line that is only a note."""
    code = getattr(line, "code", None)
    if code is None:
        code = next((code for code, begins in CODES.items() if str(line).startswith(begins)), None)
    return None if code == NOTE else code


NOTE = "note"                                              # the code of a line that is only a note: said, and nothing looks for it


def with_codes(lines):
    """Every line of a card's checks as a Check, so line.code is always there: a line that came as plain text gets the
    code its beginning gives it, or "note"."""
    return [line if isinstance(line, Check) else Check(code_of(line) or NOTE, str(line)) for line in lines]


def coded(lines, codes=None, items=None):
    """Check lines read from a saved card, each with its code and what it lists again."""
    codes = list(codes or []) + [None] * len(lines)
    items = list(items or []) + [None] * len(lines)
    return [Check(code or code_of(line), line, listed) if (code or code_of(line)) else line for line, code, listed in zip(lines, codes, items)]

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


_SENTENCE_END = re.compile(r"[.!?؟](?=\s|$)|\n")
# Words that say a number is the size of a fall, a loss or a gap: "fell by 120" may be written for -120.
_DOWN_WORDS = words.FALL                 # the list is in words.yaml


def sentences(text):
    """The sentences of a piece of text, as written (digits made 1, 2, 3)."""
    text = normalise_digits(plain(text)).replace("\u2212", "-")
    parts, at = [], 0
    for match in _SENTENCE_END.finditer(text):
        parts.append(text[at:match.end()])
        at = match.end()
    parts.append(text[at:])
    return [part.strip() for part in parts if part.strip()]


_LAST_WORD = re.compile(r"(?:(?:([^\W_]+)\s+)?([^\W_]+)\s+)?([^\W_]+)[\s:(]*$")   # the word before the number, and the two before that


def _one_spelling(text):
    """Arabic with no vowel marks and one spelling of its last letter, for the words read and the words listed alike."""
    return re.sub(r"[\u064B-\u0652\u0640]", "", str(text)).replace("ى", "ي").lower()


_DATE_WORDS = {lang: {_one_spelling(w) for w in listed} | {_one_spelling(month) for month in words.MONTHS[lang]}
               for lang, listed in words.YEAR_CONTEXT.items()}
_DATE_WORDS["en"].add("sept")
_AFTER_A_DATE_WORD = {_one_spelling(w) for w in words.YEAR_CONTEXT_AFTER}
_OF = {_one_spelling(w) for w in words.YEAR_PART_OF}
_PARTS = {_one_spelling(w) for w in words.YEAR_PARTS}
_WHICH_PART = {_one_spelling(w) for w in words.YEAR_PART_ORDER}
_JOINS_YEARS = re.compile(r"^\s*(?:[-–—,،/]|(?:[,،]\s*)?(?:" + "|".join(sorted((re.escape(w) for w in words.BETWEEN_YEARS), key=len, reverse=True))
                          + r"))\s*$", re.I)


def _said_as_a_date(before):
    """The words just before a number make it a date: "in 2018", "in March 2018", "the end of 2018", "خلال عام 2018"."""
    found = _LAST_WORD.search(_one_spelling(before))
    if not found:
        return False
    third, earlier, word = found.group(1) or "", found.group(2) or "", found.group(3)
    if word in _DATE_WORDS["en"] or (word == "of" and earlier in words.YEAR_CONTEXT_OF):
        return True
    if word in _AFTER_A_DATE_WORD and _a_date_word(earlier):
        return True                                          # "in late 2018", never "ran late 2019 times"
    if word in _OF and (earlier in _PARTS and _bare(third) & _WHICH_PART       # "the first quarter of 2018",
                        or _bare(earlier) & _WHICH_PART and _bare(third) & _PARTS):   # "الربع الأول من 2018"; never "a quarter of 2018 units"
        return True
    return _a_date_word(word)


def _bare(word):
    """An Arabic word as it is, and without what is joined in front of it: وفي, لعام, بالعام, للعام. Never a word
    that only holds the letters of one: كافي is not في."""
    first = re.sub(r"^[وف]", "", word)
    forms = {word, first, re.sub(r"^[بلك]", "", first)}
    return forms | {re.sub(r"^ال", "", form) for form in forms} | {re.sub(r"^لل", "", form) for form in forms}


def _a_date_word(word):
    return bool(word) and (word in _DATE_WORDS["en"] or bool(_bare(word) & _DATE_WORDS["ar"]))


def _like_a_year(number):
    from .kinds import written_like_a_year
    return written_like_a_year(number["digits"], percent=number["percent"]) and number["written"] == number["digits"]


def _held_values(result):
    """The numbers the result itself holds: its cells, the parts of its dates and the numbers inside its names."""
    found = set()
    for column in range(result.shape[1]):
        series = result.iloc[:, column]
        if pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_numeric_dtype(series):
            found.update(float(v) for v in series.dropna() if math.isfinite(float(v)))
        elif pd.api.types.is_datetime64_any_dtype(series):
            found.update(float(stamp.year) for stamp in series.dropna())
        else:
            for item in series.dropna().astype(str).head(500):
                found.update(float(v) for _, v, _, _ in numbers_in(item))
                stamp = pd.to_datetime(item, errors="coerce") if re.match(r"^\d{4}-\d{2}", item) else None
                if stamp is not None and not pd.isna(stamp):
                    found.add(float(stamp.year))
    return found


def _years_said(numbers, years):
    """The positions, in numbers (from _numbers_at), of the numbers that are years the data covers and are said as
    dates. years: the years themselves, as whole numbers. Such a number is written as a year is written (four digits,
    no separator, no % and no scale word), is one of the years exactly (2020 is never a rounded 2,019), and either
    follows a date word ("in 2018") or is joined to another such year: a later one ("2017 to 2019", "2017, 2018 and
    2019"), or one that is itself said as a date ("in 2019 and 2017").
    "AED 2018", "2018 units" and "2,018" are quantities and are checked as quantities."""
    from .kinds import written_like_a_year
    could = [not n["scale"] and written_like_a_year(n["digits"], percent=n["percent"]) and n["written"] == n["digits"]
             and int(n["digits"]) in years for n in numbers]
    said = {i for i, n in enumerate(numbers) if could[i] and _said_as_a_date(n["before"])}
    for i in range(1, len(numbers)):                         # a period needs no word before it: "by group, 2017 to 2019"
        if could[i] and could[i - 1] and numbers[i]["joined"] and int(numbers[i - 1]["digits"]) < int(numbers[i]["digits"]):
            said |= {i, i - 1}
    changed = True
    while changed:                                           # a year joined to a year said as a date, in either direction
        changed = False
        for i in range(1, len(numbers)):
            if could[i] and could[i - 1] and numbers[i]["joined"] and (i in said) != (i - 1 in said):
                said |= {i, i - 1}
                changed = True
    return said


def _numbers_at(text):
    """Every number in a piece of text, with what the check needs to know about it: as written, its digits, its value,
    how far a rounded number may be from the result, whether it is a percentage, its scale word and its sentence."""
    text = normalise_digits(plain(text)).replace("\u2212", "-")      # the minus sign − reads as -
    found = []
    for match in _NUMBER.finditer(text):
        written, percent, scale = match.group(1), match.group(2), match.group(3)
        begin = max((m.end() for m in _SENTENCE_END.finditer(text, 0, match.start())), default=0)
        close = _SENTENCE_END.search(text, match.end())
        entry = {"written": match.group(0).strip(), "digits": written, "percent": bool(percent), "scale": scale,
                 "sentence": text[begin:close.end() if close else len(text)], "before": text[begin:match.start(1)],
                 "joined": bool(found) and _JOINS_YEARS.match(text[found[-1]["end"]:match.start(1)]) is not None, "end": match.end()}
        value = float(written.replace(",", ""))
        factor = words.SCALES.get((scale or "").lower(), 1)
        if "e" in written.lower():                           # 1.2e9: right to the digits that are written
            digits = written.lower().split("e")[0].lstrip("-")
            decimals = len(digits.split(".")[1]) if "." in digits else 0
            found.append({**entry, "value": value * factor,
                          "tolerance": abs(value) * factor * 0.5 * 10 ** -decimals / max(abs(float(digits)), 1e-12) + 1e-300})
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
        found.append({**entry, "value": value * factor, "tolerance": tolerance * factor * 1.0001 + 1e-9 if value else 0.0})
    return found


def numbers_in(text):
    """[(as written, value, tolerance, is a percentage)] for every number in a piece of text."""
    return [(n["written"], n["value"], n["tolerance"], n["percent"]) for n in _numbers_at(text)]


def quantities(text):
    """The numbers of a text as a sorted list of (value, is a percentage), repeats kept: two texts that say the same
    numbers, in any language and any order, give the same list. "2.1 million" and "2.1 مليون" are the same quantity;
    "2.1" and "21 million" are not."""
    return sorted((_whole_as_written(n) if _whole_as_written(n) is not None else float(f"{n['value']:.12g}"), n["percent"])
                  for n in _numbers_at(text))


def _whole_as_written(number):
    """A whole number written in full ("1,234,567,890,123"), exactly; None for any other number. A long account
    number or count that differs in its last digit is a different number."""
    digits = number["digits"].replace(",", "")
    if number["scale"] or not digits.lstrip("-").isdigit():
        return None
    return int(digits)


def _numeric_columns(frame):
    return [frame.iloc[:, c].astype(float).dropna().to_numpy() for c in range(frame.shape[1])
            if pd.api.types.is_numeric_dtype(frame.iloc[:, c]) and not pd.api.types.is_bool_dtype(frame.iloc[:, c])]


def _compared_pairs(column):
    """The pairs of rows an answer compares: each of the first three rows and the last row with every other row,
    and each row with the next one. Not every pair: that would allow almost any number."""
    first, second = zip(*compared_rows(len(column)))
    return column[list(first)], column[list(second)]


def compared_rows(count):
    """The pairs of row positions an answer compares, in order: the one rule, used by the check and by the marks
    that show where a number came from."""
    pairs = {(i, j) for i in [0, 1, 2, count - 1] if 0 <= i < count for j in range(count) if i != j}
    pairs |= {(i, i + 1) for i in range(count - 1)}
    pairs |= {(j, i) for i, j in pairs}
    return sorted(pairs)


def _first_rows_together(column):
    """The first two rows added, the first three, and so on, in the order of the result: "the top two together".
    Never every row (that is the total), and no further than the rows an answer compares."""
    return np.cumsum(column[:PAIRED_ROWS])[1:len(column) - 1]


def _finite(parts):
    """The allowed numbers, in order, each with the sign it has in the result."""
    allowed = np.concatenate(parts) if parts else np.array([])
    return np.unique(allowed[np.isfinite(allowed)])


def _named_share(name):
    """A column whose name says its numbers are shares or percentages."""
    return words.column_says(name, "share")


def sources(result, extra=(), asked=(), totals=(), percent_columns=None, percent_points=(), extra_percent=(), percent_fractions=(), sample=False, dates=True, codes=()):
    """Every number an answer may use, in two lists: (plain numbers, percentages).

    Plain: the result's numbers, totals, averages, medians, row counts, the dates' parts, numbers inside names,
    differences between rows of the same column, differences and ratios between columns of the same row,
    and the rows of the table the query left out.
    Percentages: the result's own numbers (a column may already be a percentage), two of them added, shares of a column's total,
    percentage differences between rows of the same column, and one number as a percentage of another in the same column or the same row.
    Numbers are compared within a column (between rows) and within a row (between columns), never between a cell of one
    row and a cell of another column in another row.

    extra (row counts, the years the data covers) are plain numbers only: a count of rows is never a percentage.
    extra_percent are percentages only: "40%" said before may be said again as 40%, never as a plain 40.
    asked (numbers the question and the query share) may be either.
    percent_columns: the positions of the result's columns whose own numbers may be written with a % sign (see
    steps.percent_columns). Left out, only a column whose name says so (share, percent, rate ...) counts: a column is
    never taken for a percentage because its numbers happen to be small. A temperature of 21.0 is not 21%.
    percent_points: those of them whose numbers are percentages already, as the file writes them ("0.4%"): 0.4 there
    is 0.4%, never 40%. percent_fractions: those that are fractions for certain (a percentage divided by 100, one rate
    divided by another): 0.5 there is 50%, never 0.5%. Any other percentage column may be either, so 0.45 may be
    written 45% or 0.45%.

    This is a check that each number can be found, not that it is said of the right thing: "A sold 40" passes when
    40 is B's number. It catches numbers that come from nowhere."""
    values, shares, fractions, certain = [], [], [], []
    percent_points, percent_fractions = set(percent_points), set(percent_fractions)
    if percent_columns is None:
        percent_columns = {c for c in range(result.shape[1]) if _named_share(result.columns[c])}
    for column in range(result.shape[1]):
        series = result.iloc[:, column]
        if pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_numeric_dtype(series):
            numbers = [float(v) for v in series.dropna() if math.isfinite(float(v))]
            values.extend(numbers)
            if column in percent_fractions:
                certain.extend(numbers)
            elif column in percent_columns:
                shares.extend(numbers)
                fractions.extend([] if column in percent_points else numbers)
        elif pd.api.types.is_datetime64_any_dtype(series):
            for stamp in (series.dropna() if dates else ()):
                values.extend([stamp.year, stamp.month, stamp.day])
        else:
            code = _a_code_column(result, column, codes)
            for item in series.dropna().astype(str).head(TEXT_ROWS_READ):
                for number in _numbers_at(item):             # a number kept as text ("1,204 units", a label the query builds) is
                    if not code or _an_amount(number):       # a number of the data; the digits of a code kept as text are a
                        values.append(number["value"])       # name, said as they are (_in_text_values)
                stamp = pd.to_datetime(item, errors="coerce") if dates and _DATE_TEXT.match(item) else None
                if stamp is not None and not pd.isna(stamp):
                    values.extend([stamp.year, stamp.month, stamp.day])
    base = np.array(values, dtype=float)
    plain = [base] + ([] if sample else [np.array([len(result)], dtype=float)])   # the rows kept of a longer result are no count of the data
    shares, fractions = np.array(shares, dtype=float), np.array(fractions, dtype=float)
    certain = np.array(certain, dtype=float)
    percent = [shares, fractions[np.abs(fractions) <= 1.5] * 100, certain * 100]   # shares kept as 0.45 may be written 45%
    for column in ([] if sample else _numeric_columns(result)):      # some rows of a longer result add up to nothing
        if len(column):
            total = column.sum()
            plain.append(np.array([total, column.mean(), len(column), np.median(column)]))
            if total and math.isfinite(total):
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
        for position in sorted(percent_columns):                       # two shares added: "26.1% and 19.9%, together 46.0%"
            series = head.iloc[:, position]
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series) and series.notna().sum() > 1:
                a, b = _compared_pairs(series.dropna().to_numpy(dtype=float))
                both = a + b
                if position in percent_fractions:
                    percent += [both * 100]
                else:
                    percent += [both] + ([] if position in percent_points else [both[np.abs(both) <= 1.5] * 100])
        for column in ([] if sample else _numeric_columns(result)):    # the first rows taken together, and the rest
            if len(column) > 1:
                total, top = column.sum(), _first_rows_together(column)
                plain += [top, total - top, total - column]             # "the top two together hold 3,761,907"; "the others hold ..."
                if total and math.isfinite(total):
                    percent += [top / total * 100, (total - top) / total * 100, (total - column) / total * 100]   # "46% of all"
        for position in sorted(percent_columns):                       # shares: the first rows together, and what is left of the whole
            series = result.iloc[:, position]
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series) and series.notna().sum() > 0:
                share = series.dropna().to_numpy(dtype=float)
                top = _first_rows_together(share)
                points = position in percent_points
                if position in percent_fractions:
                    percent += [(1 - share) * 100, (1 - top) * 100, top * 100]
                    continue
                for parts in (share, top):                             # "the other 28%"
                    percent += [100 - parts] if points else [100 - parts[np.abs(parts) > 1.5], (1 - parts[np.abs(parts) <= 1.5]) * 100]
                percent += [top] + ([] if points else [top[np.abs(top) <= 1.5] * 100])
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
        counted = base[(base >= 1) & (base == np.round(base))]         # as a share of the rows the writer was told of:
        percent.append((counted[:, None] / whole[None, :] * 100).ravel())   # only a count of rows can be a share of the rows
    if (len(shares) or len(certain)) and len(whole):                   # "21 of the 163 countries": a share of the rows, as a count
        as_fraction = np.concatenate([np.where(np.abs(fractions) <= 1.5, fractions, fractions / 100),
                                      np.setdiff1d(shares, fractions) / 100, certain])
        counts = np.round(as_fraction[:, None] * whole[None, :]).ravel()
        plain.append(counts[np.abs(counts) >= 1])                      # never 0: a tiny share is not "none"
    if len(whole) > 1:                                                 # "102 books are left out": the rows of the table
        plain.append(np.abs(whole[:, None] - whole[None, :]).ravel())  # that did not pass the query's filters
    return _finite(plain + [given, wanted]), _finite(percent + [wanted, np.array([float(v) for v in extra_percent if v is not None], dtype=float)])


BIG = 2 ** 53                # from here on a whole number is compared digit for digit: a float would lose its last digits


def _whole_and_big(value):
    return isinstance(value, (int, np.integer)) and not isinstance(value, bool) and abs(int(value)) >= BIG


def _a_code_column(result, column, codes=()):
    """A text column of the result that is an identifier: by its own name (id, code, ref), or because it is such a
    column of the table under another name (codes: those positions, see steps._years_and_names)."""
    series = result.iloc[:, column]
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
        return False
    return column in codes or words.column_says(str(result.columns[column]), "identifier")


def _in_text_values(result, codes=()):
    """The whole numbers written in the text values of an identifier column (see _a_code_column), each as it is."""
    found = set()
    for column in range(result.shape[1]):
        series = result.iloc[:, column]
        if not _a_code_column(result, column, codes):
            continue
        for item in series.dropna().astype(str).head(TEXT_ROWS_READ):
            found.update(number["value"] for number in _numbers_at(item) if not _an_amount(number))
    return found


_DATE_TEXT = re.compile(r"^\d{4}-\d{2}")


def _an_amount(number):
    """A number inside a text value that is written as an amount: with a separator, a decimal point, a % sign or a scale word."""
    return bool(number["percent"] or number["scale"] or "," in number["written"] or "." in number["written"])


def _time_values(result, positions=()):
    """(the result's columns of time, the years and parts of dates they hold). positions: its columns of years. A
    column of dates, and a text column that writes dates (2019-03-01), are found here."""
    found, values = set(positions), set()
    for column in range(result.shape[1]):
        series = result.iloc[:, column]
        if column in found:
            values.update(float(v) for v in pd.to_numeric(series, errors="coerce").dropna())
        elif pd.api.types.is_datetime64_any_dtype(series):
            found.add(column)
            for stamp in series.dropna():
                values.update([stamp.year, stamp.month, stamp.day])
        elif not pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            for item in series.dropna().astype(str).head(TEXT_ROWS_READ):
                stamp = pd.to_datetime(item, errors="coerce") if _DATE_TEXT.match(item) else None
                if stamp is not None and not pd.isna(stamp):
                    found.add(column)
                    values.update([stamp.year, stamp.month, stamp.day])
    return found, values


def _exact_whole(result, extra=()):
    """The very large whole numbers (2**53 and beyond) the text may use, each exactly: cells, a whole-number
    column's total, and the facts given. Smaller numbers are compared the usual way."""
    found = set()
    for column in range(result.shape[1]):
        series = result.iloc[:, column]
        if pd.api.types.is_bool_dtype(series):
            continue
        cells = []
        for value in series.dropna().tolist():
            try:
                if isinstance(value, (bool, str)) or value != value or value in (float("inf"), float("-inf")):
                    continue
                if int(value) == value:
                    cells.append(int(value))
            except (TypeError, ValueError, OverflowError, ArithmeticError):
                continue
        found.update(cells)
        if cells and len(cells) == series.notna().sum() and not pd.api.types.is_float_dtype(series):
            found.add(sum(cells))
    for value in extra:
        if isinstance(value, (int, np.integer)) and not isinstance(value, bool):
            found.add(int(value))
    return {value for value in found if abs(value) >= BIG}


def _near(allowed, value, tolerance):
    if len(allowed) == 0:
        return False
    position = np.searchsorted(allowed, value)
    near = allowed[max(0, position - 1): position + 1]
    return bool(len(near)) and float(np.min(np.abs(near - value))) <= tolerance


def unsourced_numbers(text, result, extra=(), counts=(), totals=(), percent_columns=None, percent_points=(), extra_percent=(), percent_fractions=(),
                      years=(), exact=(), sample=False, year_columns=(), codes=()):
    """The numbers in the text that do not come from the result, as written.

    extra: other numbers the text may use (row counts of the table, numbers the query writes).
    years: the years the rows of the answer cover; only a number said as a date may be one of them (_years_said).
    exact: numbers the text may repeat as they are and in no rounded form: a year the query names, an identifier.
    sample: the result is some rows of a longer one, so nothing added up or averaged over its rows is a number of
    the data (the figures of the whole result are in extra).

    year_columns: the positions of the result's columns of years. A number written as a year is written (2020) is
    never a rounded value of a column of years or dates: it is one of that column's values exactly, or a number the
    rest of the result accounts for. 2020 is not 2019 said loosely, in any wording, whether or not the years the
    rows cover could be worked out. A total of the other columns may still be 2000 ("came to 2000 overall").
    Where the years the rows cover are known (years), a number said as a date ("in 2020") is stricter still: a
    year of the rows, a value the result holds or a number given, exactly, and never a worked-out number: a total
    of 2,019 is not "in 2020".
    The digits of a code kept as text (a text column named as an identifier: id, code, ref) are a name: said as
    they are, never rounded. Any other number kept as text ("1,204 units", a label the query builds) is a number
    like any other.
    counts: small whole numbers the question or the query asked for ("top 5"), allowed as counts.
    totals: row counts the writer was told (rows in the table); a short result may be written as a share of them.
    percent_columns: the result columns whose numbers may be written with a % sign (see sources).

    Sign: a number written with a minus sign must be below zero in the result. A number written without one must be
    above zero in the result, unless its sentence says in words that it is a fall, a loss or a gap: "fell by 120"
    and "a loss of 120" may be written for -120; "Profit was 120" may not.
    Very large whole numbers (2**53 and beyond) written in full are compared digit for digit."""
    lists = whole_numbers = held = time = timeless = None
    missing = []
    in_names = _in_text_values(result, set(codes))
    free = {float(n) for n in range(1, min(FREE_NUMBERS, len(result)) + 1)} | {float(c) for c in counts if 0 < c <= FREE_NUMBERS}
    numbers = _numbers_at(text)
    dates = _years_said(numbers, set(years)) if years else set()
    exact_values = {v for v in exact if not _whole_and_big(v)} | in_names   # a very large whole number is never compared as a float
    exact_whole = {int(v) for v in exact if _whole_and_big(v)}
    for position, number in enumerate(numbers):
        written, value, tolerance, is_percent = number["written"], number["value"], number["tolerance"], number["percent"]
        if value in free and not is_percent and "." not in written:
            continue
        whole = number["digits"].replace(",", "").lstrip("-")
        big = whole.isdigit() and int(whole) >= BIG and not number["scale"]
        if position in dates or (not is_percent and (int(whole) in exact_whole if big else value in exact_values)):
            continue
        if years and not is_percent and not number["scale"] and _like_a_year(number) and _said_as_a_date(number["before"]):
            if held is None:
                held = _held_values(result) | {float(n) for n in list(extra) + list(counts) if isinstance(n, (int, float)) and not isinstance(n, bool)}
            if value not in held:
                missing.append(written)
            continue
        minus = written.lstrip().startswith("-")
        down = minus or bool(_DOWN_WORDS.search(number["sentence"]))
        digits = number["digits"].replace(",", "").lstrip("-")
        if not math.isfinite(value):                         # 1e309 is no number a result holds
            missing.append(written)
            continue
        if digits.isdigit() and int(digits) >= BIG and not digits.endswith("0") and not is_percent and not number["scale"]:
            if whole_numbers is None:
                whole_numbers = _exact_whole(result, list(extra) + list(counts) + list(exact_whole))
            whole = int(digits)
            if not (-whole in whole_numbers if minus else whole in whole_numbers or (down and -whole in whole_numbers)):
                missing.append(written)
            continue
        if not is_percent and not number["scale"] and _like_a_year(number):
            if time is None:
                time = _time_values(result, year_columns)
            if time[0]:                                      # never a year or a date said loosely
                if value in time[1]:
                    continue
                if timeless is None:
                    rest = result.copy()
                    for column in time[0]:
                        rest.isetitem(column, pd.Series([None] * len(rest), index=rest.index, dtype=object))
                    signed = sources(rest, extra, counts, totals, percent_columns, percent_points, extra_percent, percent_fractions, sample, dates=False, codes=codes)
                    timeless = [(allowed, np.unique(np.abs(allowed))) for allowed in signed]
                signed, sizes = timeless[0]
                if not (_near(signed, value, tolerance) or (not minus and down and _near(sizes, value, tolerance))):
                    missing.append(written)
                continue
        if lists is None:
            signed = sources(result, extra, counts, totals, percent_columns, percent_points, extra_percent, percent_fractions, sample, codes=codes)
            lists = [(allowed, np.unique(np.abs(allowed))) for allowed in signed]
        signed, sizes = lists[1] if is_percent else lists[0]
        if minus:
            found = _near(signed, value, tolerance)
        else:
            found = _near(signed, value, tolerance) or (down and _near(sizes, value, tolerance))
        if not found:
            missing.append(written)
    return missing


# Money. A word or code and the currencies it may stand for: one word can be the money of several countries.
_MONEY = words.MONEY                     # the list is in words.yaml
_MONEY_WORD = re.compile(r"[$€£]|[^\W\d_]+")


def currencies_in(text):
    """{as written: the currencies it may stand for} for every money word, code or sign in a piece of text.
    Names such as price_aed are read too. An Arabic word may carry ال or a joined و, ب or ل."""
    found = {}
    for word in _MONEY_WORD.findall(str(text or "").replace("_", " ")):
        key = word.lower()
        forms = [key]
        if ARABIC_LETTERS.search(key):                       # an Arabic word may carry a joined و, ب, ل or ال in front, and the
            bare = re.sub(r"^(?:و|ف)?(?:ب|ل|ك)?(?:ال|ل)?", "", key)       # a case or dual ending behind (words.yaml, money_endings)
            forms += [bare] + [form[:-len(ending)] for form in (key, bare) for ending in words.MONEY_ENDINGS if form.endswith(ending)]
        for form in forms:
            if form in _MONEY:
                found[word] = _MONEY[form]
                break
    if any(len(codes) > 1 for codes in found.values()):      # "UAE dirhams": whose they are is said beside them
        beside = re.findall(r"[^\W\d_]+", str(text).lower())
        for word in [word for word, codes in found.items() if len(codes) > 1]:
            places = {near for at, one in enumerate(beside) if one == word.lower() for near in beside[max(at - 1, 0):at] + beside[at + 1:at + 2]}
            own = {code for code in found[word] if places & {form for name in words.WORDS["money_of"].get(code, ()) for form in (str(name), "ال" + str(name))}}
            found[word] = own or found[word]
    return found


def money_said(sentence):
    """[(a number as _numbers_at gives it, {money word: the currencies it may stand for})]: the amounts of one sentence with
    the currency each is written with. Where the currency stands apart from every number, and the sentence has one amount
    and one currency, they belong together ("the price in GBP was 70")."""
    text = normalise_digits(plain(sentence)).replace("\u2212", "-")
    everything = currencies_in(text)
    if not everything:
        return []
    numbers, found = _numbers_at(sentence), []
    for number in numbers:
        near = " ".join(re.findall(r"\S+\s*$", number["before"]) + re.findall(r"^\s*\S+", text[number["end"]:]))
        money = currencies_in(near)
        if money:
            found.append((number, money))
    if found:
        return found
    amounts = [n for n in numbers if not n["percent"] and not re.fullmatch(r"(19|20)\d\d", n["written"])]
    if len(amounts) != 1 or not set.intersection(*map(set, everything.values())):
        return []
    begin, end = len(amounts[0]["before"]), amounts[0]["end"]
    word = "|".join(map(re.escape, everything))
    joined = re.search(rf"(?:{word})(?:\s+[^\W\d_]+){{0,2}}\s*$", text[:begin]) or re.match(rf"\s*[^\W\d_]{{1,2}}\s+(?:{word})(?!\w)", text[end:])
    return [(amounts[0], everything)] if joined else []      # "70 in GBP". Further apart they may be two things: "its budget is in GBP and the fee is 70"


def unsourced_currencies(text, data_says):
    """The money words in the text that name a currency the data does not: (as written in the text, the data's currencies).

    data_says: everything the data says about itself, as text (column names, documentation, units, the question).
    When that names no currency at all, every currency in the text is one the data does not give."""
    known = set().union(*currencies_in(data_says).values()) if currencies_in(data_says) else set()
    return [word for word, codes in currencies_in(plain(text)).items() if not codes & known], known
