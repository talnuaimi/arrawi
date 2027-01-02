"""Where each number in a card's words comes from, for the reader: point at a number to see its row and column.

This only looks: it matches the numbers already written against the result, after the card is made. It changes
nothing that is sent to the model and nothing about how a card is checked. The numbers the card's own check could not
find in the result are "not checked" (said in a grey line under the words); every other number is tied to the cells
it matches, worked out from cells (a total, a share, a difference), or, when the matching cannot show which cells,
simply "checked".
"""
import html
import json
import re
import uuid

import numpy as np
import pandas as pd

from .kinds import written_like_a_year
from .checks import FREE_NUMBERS, PAIRED_ROWS, TEXT_SAYS, _named_share, code_of, compared_rows, numbers_in

ROWS_SHOWN = 50            # rows of the result shown under the words for the marks: a longer result is cut, the words still say the row
ROWS_READ_FOR_NAMES = 5000  # rows of a text column read for numbers inside its values ("Route 66")
MOST_PAIRS = 60            # differences and shares are looked for between the first rows only (a long result would be slow)

WORDS = {
    "en": {"cell": "Matches row {row}, {column}.", "total": "Worked out: the total of {column}, all {rows} rows.",
           "share": "Worked out: \u2066{a} ÷ the total {total}\u2069 of {column}.", "change": "Worked out: \u2066({hi} − {lo}) ÷ {b}\u2069, {column}.",
           "difference": "Worked out: \u2066{a} − {b}\u2069, {column}.", "sum": "Worked out: \u2066{a} + {b}\u2069, {column}.", "rows": "The number of rows in the result.", "table_rows": "The number of rows in the table.",
           "several": "Could come from more than one place: {options}", "or": " or ",
           "checked": "Checked: it follows from the result or from facts about the data.",
           "not_checked": "Review {n}: this value could not be matched to the result.", "result": "The result the words come from",
           "as_fraction": "{column} is kept as a fraction in this result: {raw} × 100 = {shown}%.",
           "in_full": "{column} is kept in {scale} in the data: {raw} there is {shown} here.",
           "first_rows": "The first {shown} of {total} rows."},
    "ar": {"cell": "يطابق الصف {row}، {column}.", "total": "محسوب: مجموع {column}، كل الصفوف ({rows}).",
           "share": "محسوب: \u2066{a} ÷ {total}\u2069، و{total} مجموع {column}.", "change": "محسوب: \u2066({hi} − {lo}) ÷ {b}\u2069، {column}.",
           "difference": "محسوب: \u2066{a} − {b}\u2069، {column}.", "sum": "محسوب: \u2066{a} + {b}\u2069، {column}.", "rows": "عدد صفوف النتيجة.", "table_rows": "عدد صفوف الجدول.",
           "several": "قد يأتي من أكثر من موضع: {options}", "or": " أو ",
           "checked": "تُحقّق منه: يأتي من النتيجة أو من معلومات عن البيانات.",
           "not_checked": "راجع {n}: تعذّرت مطابقة هذه القيمة مع نتيجة الحساب.",
           "numbers": "راجع {numbers}: تعذّرت مطابقة هذه القيمة مع نتيجة الحساب.", "numbers_many": "راجع {numbers}: تعذّرت مطابقة هذه القيم مع نتيجة الحساب.",
           "percent_unread": "راجع تنسيق النسبة المئوية ({numbers}): تعذّر تحديد كيف تمثّل هذه النتيجة نسبة مئوية.",
           "currency": "راجع العملة {numbers}: لا تذكرها البيانات.",
           "chart_measure": "راجع الرسم: يعرض الآن {now}، والنص كُتب عندما كان يعرض {before}.",
           "averaging_rule": "راجع طريقة حساب المتوسط في {name}: يقسم الحساب على كل الصفوف التي يأخذها، ومنها {empty} من {rows} لا تتوفر فيها قيمة للعمود {column}.",
           "limit_in_full": "راجع الحد {limit}: يقارن به الاستعلام العمود {column}، وأرقام هذا العمود محفوظة بالآلاف أو الملايين، فالحد الصحيح {right}. قد تكون بعض الصفوف ناقصة.",
           "unit_unread": "راجع مقياس {name}: يذكر توثيق العمود {column} الآلاف أو الملايين، ولم يتضح إن كانت أرقامه محفوظة بها. الأرقام معروضة كما هي. اكتب في التوثيق «بآلاف الدراهم» أو «بالدرهم».",
           "scale_unread": "راجع مقياس {name}: حُسب من {column}، وهو محفوظ بالآلاف أو الملايين، بطريقة لا يستطيع أراوي تتبعها. الأرقام معروضة كما أعطاها الاستعلام.",
           "averaging_maybe": "راجع طريقة حساب المتوسط في {name}: يقسم الحساب على كل الصفوف التي يأخذها، سواء توفرت فيها قيمة للعمود {column} أم لا.",
           "point_scale": "النص يذكر {said} نقطة مئوية، والقيمة المحسوبة {value} نقطة مئوية ({column}).",
           "text_says": "النص يذكر {said}، والقيمة المحسوبة {calculated} ({column}).",
           "percentage_points": "راجع {said}: العمود {column} فرق بين نسبتين مئويتين، فهو {value} نقطة مئوية وليس {said}.",
           "result": "النتيجة التي جاءت منها الأرقام",
           "as_fraction": "العمود {column} محفوظ ككسر في هذه النتيجة: \u2066{raw} × 100 = {shown}%\u2069.",
           "in_full": "العمود {column} محفوظ في البيانات {scale}: \u2066{raw}\u2069 هناك هي \u2066{shown}\u2069 هنا.",
           "first_rows": "أول {shown} من {total} صفًا."},
}


SCALE_NAMES = {"en": {1e3: "thousands", 1e6: "millions", 1e9: "billions", 1e12: "trillions"},
               "ar": {1e3: "بالآلاف", 1e6: "بالملايين", 1e9: "بالمليارات", 1e12: "بالتريليونات"}}


def not_checked(card):
    """The numbers the card's own check could not find in the result, as written: the same list as card.checks."""
    found = []
    for check in card.checks or []:
        if code_of(check) in ("numbers", "percent_unread"):
            listed = getattr(check, "items", None)             # a line read from a saved card lists them after its colon
            found += listed if listed is not None else [n.strip() for n in check.partition(": ")[2].rstrip(".").split(", ") if n.strip()]
    return list(dict.fromkeys(found))


LTR, END, NAME = "\u2066", "\u2069", "\u2068"     # a worked-out sum reads left to right, and a column name keeps its own direction, in either language


def _plain_numbers(*values):
    """Numbers for one label, each with the same number of decimal places (as few as show them, at most 4)."""
    def places(value):
        text = f"{abs(value):.4f}".rstrip("0")
        return len(text.split(".")[1]) if "." in text else 0
    finite = [v for v in values if np.isfinite(v)]
    decimals = max((places(v) for v in finite), default=0)
    return [f"{v:,.{decimals}f}" if np.isfinite(v) else str(v) for v in values]


def _plain_number(value):
    return _plain_numbers(value)[0]


def _name(column):
    return f"{NAME}{column}{END}"


def _numeric(result):
    """[(position, name, numbers as floats)] for every number column; by position, so two columns of one name both count."""
    out = []
    for position in range(result.shape[1]):
        series = result.iloc[:, position]
        if pd.api.types.is_bool_dtype(series):
            continue
        if not pd.api.types.is_numeric_dtype(series):
            if series.dtype != object or not len(series.dropna()):
                continue
            converted = pd.to_numeric(series, errors="coerce")          # numbers kept as objects, such as Decimal
            if converted.notna().sum() != series.notna().sum():
                continue
            series = converted
        numbers = pd.to_numeric(series, errors="coerce").astype("float64")
        out.append((position, str(result.columns[position]), numbers.where(np.isfinite(numbers))))
    return out


def _ties(result, value, tolerance, percent, words, shares=(), points=(), fractions=(), counts=None, names=(), size=..., whole=None):
    """[(words, [(row, column position), ...])] for one number: the plainest source found, in this order: one cell,
    the row count of the result, a total, a share of a total, a change or a difference between rows the card's check
    compares, and last a count of rows the card knows of.
    A plainer source found stops the search, so a coincidence between two far rows never hides the cell itself.
    shares, points: the positions of the columns the card's own check takes for percentages, and those of them that
    are percentages as written (steps.percent_columns, steps.percent_points). A percentage is tied to a cell only in
    such a column: the label follows the same rule as the check, so 40% is never "the cell 40.0 of temperature".
    names: the positions of the columns that are names written in digits (an identifier of the table, taken as it
    is). Such a column holds no measurement, so no number is said to come from it, as a cell, a total or a
    difference: "20,000 rows" is not "the cell 19,603 of id". A number that is one of its identifiers ("order 1042")
    is left as checked, with no calculation looked for.
    size: the number of rows of the whole result (not len(result) when a long result was cut for drawing), or None
    when no count is to be claimed: a cut result that could not be counted, a number a name in the result holds. whole: for a cut result, {column: its total over every row} or None: the
    kept rows are a sample, so no total and no share is worked out from them.
    counts: {a count of rows: its words}: the last resort, given only for a number that the card's check accepts
    as a count of rows and as nothing else (see _row_counts)."""
    everything = _numeric(result)
    columns = [entry for entry in everything if entry[0] not in names]
    count = None if percent or value != round(value) else (counts or {}).get(int(value))
    found = []
    for position, name, numbers in columns:                     # one cell (a percentage may already be in a column, as 24.3 or 0.243)
        values = numbers.to_numpy()
        if percent:
            if position not in shares:
                continue
            if position in fractions:                           # a fraction for certain: 0.5 is 50%, never 0.5%
                near = np.abs(values * 100 - value) <= tolerance
            else:
                near = np.abs(values - value) <= tolerance
                if position not in points:
                    near = near | ((np.abs(values) <= 1.5) & (np.abs(values * 100 - value) <= tolerance))
        else:
            near = np.abs(values - value) <= tolerance
        for row in np.flatnonzero(near)[:3]:
            found.append((words["cell"].format(row=row + 1, column=_name(name)), [(int(row), position)]))
    if found:
        return found
    size = len(result) if size is ... else size
    if not percent and size is not None and size == value:
        return [(words["rows"], [])]
    if not percent and any((numbers.to_numpy() == value).any() for position, _, numbers in everything if position in names):
        return []                                               # the identifier itself, said in the words ("order 1042"): no sum to look for
    for position, name, numbers in columns:
        total = float(numbers.sum()) if whole is None else whole.get(name)
        if total is None:                                       # a sample of a long result: its sum is no total
            continue
        if not percent and (size or 0) > 1 and abs(total - value) <= tolerance:
            return [(words["total"].format(column=_name(name), rows=f"{size:,}"),
                     [(r, position) for r in range(len(result))] if whole is None else [])]
        if percent and total:
            for row in np.flatnonzero(np.abs(numbers.to_numpy() / total * 100 - value) <= tolerance)[:3]:
                found.append((words["share"].format(**dict(zip(("a", "total"), _plain_numbers(float(numbers.iloc[row]), total))),
                                                    column=_name(name)), [(int(row), position)]))
    if found:
        return found
    rows = list(range(len(result))) if len(result) <= PAIRED_ROWS else list(range(PAIRED_ROWS)) + list(range(len(result) - 3, len(result)))
    for position, name, numbers in columns:
        values = numbers.to_numpy()
        for a_row, b_row in _pairs(rows):
            a, b = values[a_row], values[b_row]
            if not (np.isfinite(a) and np.isfinite(b)) or not b:
                continue
            if percent and abs(abs(a - b) / abs(b) * 100 - value) <= tolerance:
                found.append((words["change"].format(**dict(zip(("hi", "lo", "b"), _plain_numbers(max(a, b), min(a, b), b))),
                                                     column=_name(name)), [(a_row, position), (b_row, position)]))
            if percent and a_row < b_row and position in shares and \
                    min(abs(a + b - value), abs((a + b) * 100 - value) if abs(a + b) <= 1.5 and position not in points else np.inf) <= tolerance:
                found.append((words["sum"].format(**dict(zip(("a", "b"), _plain_numbers(a, b))), column=_name(name)),
                              [(a_row, position), (b_row, position)]))
            if not percent and a > b and abs((a - b) - value) <= tolerance:
                found.append((words["difference"].format(**dict(zip(("a", "b"), _plain_numbers(a, b))), column=_name(name)),
                              [(a_row, position), (b_row, position)]))
    if not found and count is not None:
        return [(count, [])]
    return found


def _in_full(card):
    """The result with a column kept in thousands multiplied out (quantity.in_full)."""
    try:
        from .quantity import in_full
        return in_full(card)
    except Exception:
        return card.result


def _sizes(card):
    try:
        from .quantity import times_of
        return times_of(card)
    except Exception:
        return {}


def _whole_size(card):
    """(the number of rows of the whole result, {column: its total over every row} or None). A long result is cut
    for drawing: its count and totals are those the database worked out over every row (a count with no totals when
    it has no number column), and None with no totals when it could not be counted."""
    facts = getattr(card, "facts", None) or {}
    if not facts.get("result_cut"):
        return len(card.result), None
    whole, rows = facts.get("whole_result"), facts.get("rows_before_cut")
    if not isinstance(whole, dict) or not isinstance(rows, int) or isinstance(rows, bool):
        return None, {}
    sizes = _sizes(card)
    return rows, {str(column): float(figures["total"]) * sizes.get(str(column), 1) for column, figures in whole.items()
                  if isinstance(figures, dict) and isinstance(figures.get("total"), (int, float))}


def _row_counts(card, words, numbers):
    """{a count of rows: the words for it}, the last resort for a number nothing in the result accounts for: the rows
    of the table. Only for a number that the card's own check accepts as a count of rows and as nothing else: "the
    top two averaged 100" in a table of 100 rows is an average, so it is left as checked."""
    facts = getattr(card, "facts", None) or {}
    number = facts.get("rows_in_table")
    if not isinstance(number, (int, np.integer)) or isinstance(number, bool) or number <= 0 or number in _written_in_query(card):
        return {}
    try:
        from .steps import missing_numbers
        only = any(value == number and missing_numbers(written, card, counts=False) for written, value, _, percent in numbers if not percent)
    except Exception:
        only = False
    return {int(number): words["table_rows"]} if only else {}


def _written_in_query(card):
    return {int(n) for n in re.findall(r"\d{1,15}", str(getattr(card, "sql", None) or ""))}


def _written_in_names(card):
    """The whole numbers written inside the text values of the card's result ("Route 66")."""
    found = set()
    for position in range(card.result.shape[1]):
        series = card.result.iloc[:, position]
        if series.dtype == object or pd.api.types.is_string_dtype(series):
            for value in series.dropna().head(ROWS_READ_FOR_NAMES):
                if isinstance(value, str):
                    found.update(int(n) for n in re.findall(r"\d{1,15}", value))
    return found


def _name_columns(card, result):
    """The positions of the result's columns that are names written in digits: an identifier of the table that the
    query takes as it is (kept with the card when its result is made, see steps.told)."""
    try:
        from .steps import told
        kept = told(card).get("name_columns")
    except Exception:
        return set()
    kept = {str(name) for name in kept} if isinstance(kept, (list, tuple)) else set()
    return {position for position, column in enumerate(result.columns) if str(column) in kept and list(result.columns).count(column) == 1}


def _is_year(written, value, percent):
    return written_like_a_year(written, value, percent)


def _pairs(rows):
    """The pairs of rows the card's own check compares: the first three rows and the last with every other, and each row with the next."""
    return [(rows[i], rows[j]) for i, j in compared_rows(len(rows))]


def sources(card):
    """Every number in card.text, in order: {"written", "kind", "say", "cells"}. kind is "tied" (one or more possible
    sources, said in words), "checked" (the check found it, the matching cannot show the cells), "not_checked", or
    "free" (a small count such as "the top 3", left plain). cells are (row, column position) pairs.
    Never fails: a result the matching cannot read leaves the numbers "checked" or "not checked" as the card's check says."""
    if card.result is None or not card.text:
        return []
    words = WORDS["ar" if card.lang == "ar" else "en"]
    unchecked = set(not_checked(card))
    result = _in_full(card).reset_index(drop=True)
    small = min(FREE_NUMBERS, len(result))
    try:                                                    # the same columns the card's check takes for percentages
        from .steps import percent_columns, percent_fractions, percent_points
        shares, points, fractions = percent_columns(card), percent_points(card), percent_fractions(card)
    except Exception:                                       # a card with no query to read: as the check does then, by name
        shares, points, fractions = {c for c in range(result.shape[1]) if _named_share(result.columns[c])}, set(), set()
    numbers = numbers_in(card.text)
    counts, names, in_names = _row_counts(card, words, numbers), _name_columns(card, result), _written_in_names(card)
    size, whole = _whole_size(card)
    out = []
    for written, value, tolerance, percent in numbers:
        if written in unchecked:
            out.append({"written": written, "kind": "not_checked", "say": words["not_checked"].format(n=f"{LTR}{written}{END}"), "cells": []})
            continue
        if not percent and "." not in written and value == round(value) and 1 <= value <= small:
            out.append({"written": written, "kind": "free", "say": "", "cells": []})
            continue
        try:
            ties = _ties(result, value, tolerance, percent, words, shares, points, fractions, counts, names,
                         None if value in in_names else size, whole)
        except Exception:                                   # the marks are a help for the reader: they never stop a card showing
            ties = []
        if _is_year(written, value, percent):               # a year is marked only when it is a value in the result;
            ties = [t for t in ties if t[0].startswith(words["cell"].split("{")[0])]
            if not ties:                                    # the period the data covers is left plain
                out.append({"written": written, "kind": "free", "say": "", "cells": []})
                continue
        if not ties:
            out.append({"written": written, "kind": "checked", "say": words["checked"], "cells": []})
        elif len(ties) == 1:
            out.append({"written": written, "kind": "tied", "say": ties[0][0], "cells": ties[0][1]})
        else:
            options = words["or"].join(t[0].rstrip(".") for t in ties[:3])
            out.append({"written": written, "kind": "tied", "say": words["several"].format(options=options) + ".",
                        "cells": [cell for t in ties[:3] for cell in t[1]]})
    return out


def _attribute(text):
    """Text for an HTML attribute, in plain ASCII: a page shown without its character set still reads ÷ and − and Arabic."""
    return html.escape(text, quote=True).encode("ascii", "xmlcharrefreplace").decode("ascii")


def marked(text_html, card, key, author=False):
    """The card's words as HTML (from markup.inline), with each traced number wrapped so a reader can point at it.
    A number that could not be traced is left as plain words, except for the author (the notebook view), who can point at it."""
    found = sources(card)
    if not found:
        return text_html
    out, at = [], 0
    for entry in found:
        if entry["kind"] == "free" or (entry["kind"] == "not_checked" and not author):
            continue
        where, length = _find_in_text(text_html, entry["written"], at)
        if where < 0:
            continue
        cells = json.dumps([[int(r), int(c)] for r, c in entry["cells"][:ROWS_SHOWN * 3] if r < ROWS_SHOWN])
        look = "ar-n-checked" if entry["kind"] != "not_checked" else "ar-n-unchecked"
        say = _attribute(entry["say"])
        out.append(text_html[at:where])
        out.append(f"<span class='ar-n {look}' tabindex='0' role='button' data-card='{key}' data-cells='{cells}' "
                   f"title='{say}' aria-label='{_attribute(entry['written'])}. {say}'>{text_html[where:where + length]}</span>")
        at = where + length
    out.append(text_html[at:])
    return "".join(out)


_ARABIC_INDIC = str.maketrans("0123456789,.", "٠١٢٣٤٥٦٧٨٩٬٫")
_LEADING = re.compile(r"-?[\d.,]+(?:[eE][-+]?\d+)?")


def _spellings(written):
    """The ways the number may stand in the HTML: as the check read it, with the minus sign −, in Arabic-Indic digits,
    and its digits alone (an Arabic scale word such as مليون sits outside the number's own isolate)."""
    out = [written]
    digits = _LEADING.match(written)
    for form in [written] + ([digits.group(0)] if digits and digits.group(0) != written else []):
        out += [form, form.replace("-", "\u2212", 1) if form.startswith("-") else form]
        out += [variant.translate(_ARABIC_INDIC) for variant in out[-2:]]
    return list(dict.fromkeys(out))


def _find_in_text(text_html, written, start):
    """(where, length) of the number in the HTML, outside tags, not inside a longer number or a word such as Q3; (-1, 0)
    if not there. The earliest of its spellings wins, so the numbers are wrapped in the order they are written."""
    best = (-1, 0)
    for form in _spellings(written):
        for match in re.finditer(re.escape(form), text_html[start:]):
            where = start + match.start()
            if best[0] >= 0 and where >= best[0]:
                break
            before, after = text_html[:where], text_html[where + len(form):]
            if before.rfind("<") > before.rfind(">"):
                continue
            if before and (before[-1].isalnum() or before[-1] in "_.,٫٬") and not re.search(r"(AED|SAR|QAR|KWD|BHD|OMR|EGP|USD|EUR|GBP)$", before):
                continue
            if after and (after[0].isdigit() or (after[0] in ".,٫٬" and after[1:2].isdigit())):
                continue
            best = (where, len(form))
            break
    return best


REVIEW_CODES = ("numbers", "percent_unread", "percentage_points", "averaging_rule", "scale_unread", "chart_measure", "currency")
_TEXT_SAYS = re.compile(re.escape(TEXT_SAYS).replace(r"\{said\}", "(?P<said>.+?)").replace(r"\{calculated\}", "(?P<calculated>.+?)")
                        .replace(r"\{column\}", "(?P<column>.+)") + "$")   # the checks said under the words, in the author's view


def review_lines(card):
    """The grey lines under the words, for the author: one short sentence for each thing about the card's numbers that
    needs a look, the very sentences of card.checks. In Arabic the same sentences are written from the same record
    (the check's code and what it lists). [] when there is nothing to review."""
    lines = []
    arabic = WORDS["ar"] if card.lang == "ar" else None
    for check in card.checks or []:
        code = code_of(check)
        if code not in REVIEW_CODES:
            continue
        listed = getattr(check, "items", None)
        if arabic and code == "averaging_rule" and listed and len(listed) == 2:
            name, column = (f"<bdi dir='ltr'>{html.escape(str(v))}</bdi>" for v in listed)
            lines.append(arabic["averaging_maybe"].format(name=name, column=column))
        elif arabic and code == "percentage_points" and listed and len(listed) == 3 and str(check).startswith("Text says"):
            said, column, value = (f"<bdi dir='ltr'>{html.escape(str(v))}</bdi>" for v in listed)
            lines.append(arabic["point_scale"].format(said=said, column=column, value=value))
        elif arabic and code == "chart_measure" and listed and len(listed) == 2:
            now, before = ("، ".join(f"<bdi dir='ltr'>{html.escape(str(c))}</bdi>" for c in columns) for columns in listed)
            lines.append(arabic["chart_measure"].format(now=now, before=before))
        elif arabic and code == "scale_unread" and listed and len(listed) == 4:
            column, limit, _, right = (f"<bdi dir='ltr'>{html.escape(str(v))}</bdi>" for v in listed)
            lines.append(arabic["limit_in_full"].format(column=column, limit=limit, right=right))
        elif arabic and code == "scale_unread" and listed and len(listed) in (2, 3):
            name, column = (f"<bdi dir='ltr'>{html.escape(str(v))}</bdi>" for v in listed[:2])
            lines.append(arabic["scale_unread" if len(listed) == 2 else "unit_unread"].format(name=name, column=column))
        elif arabic and code == "averaging_rule" and listed and len(listed) == 4:
            name, column, empty, rows = (f"<bdi dir='ltr'>{html.escape(str(v) if isinstance(v, str) else f'{v:,}')}</bdi>" for v in listed)
            lines.append(arabic["averaging_rule"].format(name=name, column=column, empty=empty, rows=rows))
        elif arabic and code == "percentage_points" and listed and len(listed) == 3:
            said, column, value = (f"<bdi dir='ltr'>{html.escape(str(v))}</bdi>" for v in listed)
            lines.append(arabic["percentage_points"].format(said=said, column=column, value=value))
        elif arabic and code == "numbers" and _TEXT_SAYS.match(str(check)):      # the one sentence, from its own parts
            parts = {k: f"<bdi dir='ltr'>{html.escape(v)}</bdi>" for k, v in _TEXT_SAYS.match(str(check)).groupdict().items()}
            lines.append(arabic["text_says"].format(**parts))
        elif arabic and (code in ("numbers", "percent_unread") or code == "currency" and listed):
            numbers = listed if listed is not None else [n.strip() for n in check.partition(": ")[2].rstrip(".").split(", ") if n.strip()]
            shown = "، ".join(f"<bdi dir='ltr'>{html.escape(str(n))}</bdi>" for n in numbers)
            lines.append(arabic["numbers_many" if code == "numbers" and len(numbers) > 1 else code].format(numbers=shown))
        else:
            lines.append(html.escape(str(check)))
    return lines


def result_table(card, key):
    """The result under the words, closed, with each cell named by row and column position so a pointed-at number can mark it."""
    found = sources(card) if card.result is not None else []
    if not any(s["cells"] for s in found):
        return ""
    words = WORDS["ar" if card.lang == "ar" else "en"]
    result = _in_full(card).reset_index(drop=True)
    shown = result.head(ROWS_SHOWN)
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in shown.columns)

    decimals = {}                                           # one number of decimal places for each column, as on a chart
    for position in range(shown.shape[1]):
        series = shown.iloc[:, position]
        if pd.api.types.is_float_dtype(series):
            sample = _plain_numbers(*[float(v) for v in series.dropna()]) if series.notna().any() else ["0"]
            decimals[position] = len(sample[0].split(".")[1]) if "." in sample[0] else 0

    from .kinds import of_result
    held = of_result(card)
    names = {position: held.get(str(c)) if list(shown.columns).count(c) == 1 else None for position, c in enumerate(shown.columns)}

    def cell(value, position):
        if value is None or (isinstance(value, float) and value != value) or value is pd.NaT or value is pd.NA:
            return ""
        if isinstance(value, (bool, np.bool_)):
            return str(value)
        if names[position] in ("year", "identifier") and isinstance(value, (int, float, np.integer, np.floating)) and float(value).is_integer():
            return str(int(value))                          # a year or an identifier is a name: 1955, not 1,955.00
        if isinstance(value, (int, np.integer)):
            return f"{int(value):,}"
        if isinstance(value, (float, np.floating)):
            return f"{float(value):,.{decimals.get(position, 2)}f}" if np.isfinite(value) else str(value)
        if hasattr(value, "strftime"):
            return str(value)[:10] if str(value).endswith("00:00:00") else str(value)
        return str(value)
    rows = "".join("<tr><td class='ar-r'>" + str(r + 1) + "</td>" + "".join(
        f"<td data-cell='{key}|{r}|{c}'>{html.escape(cell(v, c))}</td>" for c, v in enumerate(row)) + "</tr>"
        for r, row in enumerate(shown.itertuples(index=False, name=None)))   # column by column: a whole number stays whole
    more = f"<p class='ar-note'>{words['first_rows'].format(shown=ROWS_SHOWN, total=f'{len(result):,}')}</p>" if len(result) > ROWS_SHOWN else ""
    from .steps import percent_fractions                    # a fraction under words that give a percentage: say how one is the other
    for position in sorted(percent_fractions(card)) if hasattr(card, "source") else ():
        present = pd.to_numeric(shown.iloc[:, position], errors="coerce").dropna()
        if len(present):
            raw = float(present.iloc[0])
            more += "<p class='ar-note'>" + words["as_fraction"].format(
                column=f"<bdi dir='ltr'>{html.escape(str(shown.columns[position]))}</bdi>", raw=html.escape(cell(raw, position)),
                shown=html.escape(_plain_numbers(float(f"{raw * 100:.12g}"))[0])) + "</p>"
    sizes = _sizes(card)
    for position, name in enumerate(str(c) for c in shown.columns):
        present = pd.to_numeric(card.result.iloc[:, position], errors="coerce").dropna() if name in sizes else []
        if len(present):
            more += "<p class='ar-note'>" + words["in_full"].format(
                column=f"<bdi dir='ltr'>{html.escape(name)}</bdi>", scale=SCALE_NAMES["ar" if card.lang == "ar" else "en"][sizes[name]],
                raw=_plain_number(float(present.iloc[0])), shown=_plain_number(float(f"{float(present.iloc[0]) * sizes[name]:.15g}"))) + "</p>"
    return (f"<details class='ar-sources' data-card='{key}'><summary>{html.escape(words['result'])}</summary>"
            f"<table dir='ltr'><tr><th></th>{head}</tr>{rows}</table>{more}</details>")


def new_key():
    """A name for one card on one page, never shared with another card or another showing of the same card."""
    return "c" + uuid.uuid4().hex[:12]


CSS = """
.ar-n { border-radius: 2px; padding: 0 1px; unicode-bidi: isolate; cursor: pointer; }
.ar-n-checked { text-decoration: underline dotted #8F9894 1.5px; text-underline-offset: 4px; text-decoration-skip-ink: none; }
.ar-n-unchecked { text-decoration: none; cursor: default; }
.ar-n:focus-visible { outline: 2px solid #1A1A1A; outline-offset: 2px; }
.ar-n.ar-on { background: #E6EBE9; }
.ar-n-tip { position: absolute; z-index: 1000; font-family: 'IBM Plex Sans Arabic', system-ui, -apple-system, 'Segoe UI', sans-serif; max-width: 340px; background: #1A1A1A; color: #FFFFFF; font-size: 13px; line-height: 1.45;
            padding: 6px 9px; border-radius: 4px; pointer-events: none; }
.ar-sources summary { font-size: 13px; cursor: pointer; }
.ar-sources table { border-collapse: collapse; font-size: 12px; margin-top: 6px; }
.ar-sources td, .ar-sources th { border-bottom: 1px solid #E9EEEC; padding: 2px 8px; text-align: right; }
.ar-sources td.ar-r { color: #8F9894; }
.ar-sources td.ar-cell-on { background: #E6EBE9; font-weight: 700; box-shadow: inset 3px 0 0 #1A1A1A; }
@media print { .ar-n-checked { text-decoration: none; } .ar-sources, .ar-n-tip { display: none; } }
"""

# Small and optional: without it (a viewer that does not run scripts) the label still shows as the number's own tooltip.
SCRIPT = """<script>(function(){
if (window.__arrawiNumbers) return; window.__arrawiNumbers = true;
let kept = null, tip = null;
function box(el){ return document.querySelector('.ar-sources[data-card="' + el.dataset.card + '"]'); }
function cells(el){ try { return JSON.parse(el.dataset.cells || '[]'); } catch (e) { return []; } }
function clear(){ document.querySelectorAll('.ar-n.ar-on').forEach(s=>s.classList.remove('ar-on'));
  document.querySelectorAll('td.ar-cell-on').forEach(t=>t.classList.remove('ar-cell-on')); if (tip) { tip.remove(); tip = null; } }
function unpin(){ kept = null; clear(); }
function show(el){ clear(); el.classList.add('ar-on');
  const lang = (el.closest('[lang]') || document.documentElement).getAttribute('lang') || 'en';
  tip = document.createElement('div'); tip.className = 'ar-n-tip'; tip.textContent = el.dataset.say;
  tip.lang = lang; tip.dir = lang === 'ar' ? 'rtl' : 'ltr'; tip.style.fontFamily = getComputedStyle(el).fontFamily;
  document.body.appendChild(tip); const a = el.getBoundingClientRect();
  tip.style.top = (window.scrollY + a.bottom + 6) + 'px';
  tip.style.left = Math.max(8, Math.min(window.scrollX + a.left, window.scrollX + document.documentElement.clientWidth - tip.offsetWidth - 8)) + 'px';
  const b = box(el); if (!b) return;
  cells(el).forEach(([r, c]) => { const td = b.querySelector('td[data-cell="' + el.dataset.card + '|' + r + '|' + c + '"]'); if (td) td.classList.add('ar-cell-on'); }); }
function ready(){ document.querySelectorAll('.ar-n').forEach(el => { if (el.dataset.ready) return; el.dataset.ready = 1;
  el.dataset.say = el.getAttribute('title') || ''; el.removeAttribute('title');
  el.addEventListener('mouseenter', ()=>{ if (!kept) show(el); }); el.addEventListener('mouseleave', ()=>{ if (!kept) clear(); });
  el.addEventListener('focus', ()=>{ if (!kept) show(el); }); el.addEventListener('blur', ()=>{ if (!kept) clear(); });
  const keep = ()=>{ if (kept === el) { unpin(); return; } kept = el; show(el);
      const b = box(el); if (b && cells(el).length) b.open = true; };
  el.addEventListener('click', keep);
  el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); keep(); } }); }); }
// a pinned number lets go when the reader clicks or taps anywhere else (the result table it marks excepted) or presses Esc
document.addEventListener('click', e => { if (kept && !e.target.closest('.ar-n') && !e.target.closest('.ar-sources')) unpin(); }, true);
document.addEventListener('keydown', e => { if (kept && (e.key === 'Escape' || e.key === 'Esc')) unpin(); });
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready); else ready();
new MutationObserver(ready).observe(document.documentElement, {childList: true, subtree: true});
})();</script>"""
