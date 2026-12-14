"""Numbers, dates and words in English and Arabic. The only place numbers become text.

Digits are always 1, 2, 3 in both languages. Arabic charts use Arabic month names and Arabic scale words
(ألف, مليون, مليار) instead of k, M, B.
"""
import math
import numbers
import re

import pandas as pd

from .. import words

ARABIC_LETTERS = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪", "01234567890123456789.,%")
RLM = "‏"

MONTHS = words.MONTHS                # the lists are in words.yaml
SHORT_MONTHS = {"en": [m[:3] for m in MONTHS["en"]], "ar": MONTHS["ar"]}
DAYS = {"en": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
        "ar": ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]}

# The words a chart writes itself. Everything else comes from the data or from you.
WORDS = {
    "en": {"missing": "Missing", "other": "Other", "other_rest": "All the rest", "top": "Top {shown} of {total} shown.", "hidden_other": "The other {hidden} are not shown.",
           "sample": "A random {shown:,} of {total:,} points shown.", "sample_highlight": "{shown:,} of {total:,} points shown: every highlighted point and a random sample of the others.", "dropped": "{count:,} row{s} with an empty value left out.",
           "correlation": "Pearson correlation r = {r}, from {count:,} rows.", "no_correlation": "{count:,} rows. One column never changes, so there is no correlation.", "few_rows": "{count:,} row{s}: too few for a correlation.",
           "to": "to", "days": "{n:,} days", "day": "1 day", "gap": "Gaps in the line are periods with no value.",
           "panels_top": "The {shown} largest of {total} panels shown.", "bins": "Each bar counts the rows in a band {width} wide.",
           "pie_sum": "The slices add up to {total}.", "names_shown": "Names on the {shown} largest points.", "rows_shown": "First {shown} of {total} rows shown.",
           "thousand": "K", "million": "M", "billion": "B", "log": "Log scale.",
           "average": "Average {value}", "largest": "Largest: {name} {value}", "note_average": "Under each panel name: the average of {column}.",
           "note_latest": "Under each panel name: the latest value.", "note_largest": "Under each panel name: the largest bar."},
    "ar": {"missing": "مفقود", "other": "أخرى", "other_rest": "كل الباقي", "top": "يظهر أعلى {shown} من {total}.", "hidden_other": "لا يظهر الباقي ({hidden}).",
           "sample": "تظهر عينة عشوائية من {shown:,} نقطة من أصل {total:,}.", "sample_highlight": "تظهر {shown:,} نقطة من أصل {total:,}: كل النقاط المميزة وعينة عشوائية من البقية.", "dropped": "تُرك {count:,} صف بلا قيمة.",
           "correlation": "معامل ارتباط بيرسون r = {r}، وعدد الصفوف {count:,}.", "no_correlation": "عدد الصفوف {count:,}. أحد العمودين لا يتغير، فلا يوجد ارتباط.", "few_rows": "عدد الصفوف {count:,}: لا يكفي لحساب الارتباط.",
           "to": "إلى", "days": "{n:,} يومًا", "day": "يوم واحد", "gap": "الفجوات في الخط فترات بلا قيمة.",
           "panels_top": "تظهر أكبر {shown} لوحات من {total}.", "bins": "كل عمود يعدّ الصفوف في نطاق عرضه {width}.",
           "pie_sum": "مجموع الشرائح {total}.", "names_shown": "الأسماء على أكبر {shown} نقاط.", "rows_shown": "تظهر أول {shown} من الصفوف، من أصل {total}.",
           "thousand": "ألف", "million": "مليون", "billion": "مليار", "log": "مقياس لوغاريتمي.",
           "average": "المتوسط {value}", "largest": "الأكبر: {name} {value}", "note_average": "تحت اسم كل لوحة: متوسط {column}.",
           "note_latest": "تحت اسم كل لوحة: آخر قيمة.", "note_largest": "تحت اسم كل لوحة: أكبر قيمة."},
}


def words(lang):
    return WORDS["ar" if lang == "ar" else "en"]


def has_arabic(text):
    return bool(ARABIC_LETTERS.search(str(text)))


def normalise_digits(text):
    """Arabic-Indic digits and separators from a model or a file, written as 1, 2, 3."""
    return str(text).translate(_ARABIC_DIGITS)


def shown(text):
    """Text as it goes into a chart. Text with Arabic letters starts with a right-to-left mark, so a number or a
    Latin word inside it sits on the correct side in any browser, whatever the chart's language."""
    text = "" if text is None else str(text)
    return RLM + text + RLM if has_arabic(text) else text


def plain(text):
    return str(text).replace(RLM, "")


# ----------------------------------------------------------------------------------------------------------------------
# Numbers
# ----------------------------------------------------------------------------------------------------------------------
def _unit_parts(unit):
    if unit is None:
        return "", ""
    unit = str(unit)
    if unit.count("{}") != 1:
        from .plan import ChartProblem
        raise ChartProblem(f"unit='{unit}' needs exactly one {{}} where the number goes, for example '{{}}%' or 'AED {{}}'.")
    return tuple(unit.split("{}"))


MOST_TOLD_APART = 40      # a chart with up to this many different numbers gets enough decimal places to tell them apart


class NumberFormat:
    """One way of writing every number of one chart, so the labels of a chart agree with each other.

    short: True writes large numbers short (1.2M, and 450K from 100,000 up); "always" writes them short from 1,000 up
    (19.6K); False writes every number in full."""

    def __init__(self, values, lang="en", unit=None, decimals=None, short=True, thousand="K"):
        values = [float(v) for v in values if v is not None and not (isinstance(v, float) and math.isnan(v)) and math.isfinite(float(v))]
        self.lang = lang
        self.before, self.after = _unit_parts(unit)
        biggest = max((abs(v) for v in values), default=0)
        self.factor, self.scale_word = 1, ""
        self.thousands_from = 1e3 if short == "always" else 1e5
        self.scale_words = dict(words(lang))                      # in English the thousands letter is the style file's: K or k
        if lang != "ar" and str(thousand) in ("K", "k"):
            self.scale_words["thousand"] = str(thousand)
        if short:
            for factor, key in ((1e9, "billion"), (1e6, "million"), (1e3 if short == "always" else 1e5, "thousand")):
                if biggest >= factor:
                    self.factor = 1e3 if key == "thousand" else factor
                    self.scale_word = self.scale_words[key]
                    break
        scaled = [v / self.factor for v in values]
        if decimals is not None:
            self.decimals = int(decimals)
        elif all(abs(v - round(v)) < 1e-9 for v in scaled):
            self.decimals = 0                                       # counts and sums of whole numbers: never "3.0"
        else:
            top = max((abs(v) for v in scaled), default=0)
            smallest = min((abs(v) for v in scaled if v != 0), default=1)
            if top >= 100:
                self.decimals = 0
            elif top >= 1:
                self.decimals = 1
            else:                                                   # tiny numbers: enough places to tell them apart
                self.decimals = min(6, max(2, 1 - math.floor(math.log10(smallest))))
            # a number too small for the scale is written in full (see text), so it is not one that needs another place
            different = sorted({v for v in scaled if round(v, self.decimals) != 0})
            if self.factor != 1 and 1 < len(different) <= MOST_TOLD_APART:
                # short numbers that would read the same (1,532,400 and 1,451,800 both 1.5M) get one more place, for all of them
                usual = self.decimals
                while self.decimals < 3 and len({f"{v:.{self.decimals}f}" for v in different}) < len(different):
                    self.decimals += 1
                if len({f"{v:.{self.decimals}f}" for v in different}) < len(different):
                    self.decimals = usual                           # too close to tell apart in 3 places: leave them as they were

    def scale_suffix(self):
        if not self.scale_word:
            return ""
        return self.scale_word if self.lang != "ar" else " " + self.scale_word

    def text(self, value, with_unit=True):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return "–"
        scaled = float(value) / self.factor
        written = f"{scaled:,.{self.decimals}f}"                   # every number of a chart with the same places: 1.50M beside 1.53M
        if self.factor == 1 and not self.decimals and isinstance(value, numbers.Integral) and not isinstance(value, bool):
            written = f"{int(value):,}"                            # a whole number written in full keeps every digit, however long
        if self.factor != 1 and round(scaled, self.decimals) == 0:
            # Too small for the chart's scale: 1 beside 19.6K is written 1, never 0K, and nothing is written 0.0K.
            number = float(value)
            written = "0" if number == 0 else f"{number:,.0f}" if abs(number) >= 1 and number == round(number) else f"{number:,.3g}"
            if with_unit:
                written = f"{self.before}{written}{self.after}"
            return shown(written) if self.lang == "ar" or has_arabic(written) else written
        if written in ("-0", "-0.0") or re.fullmatch(r"-0\.0+", written):
            written = written[1:]
        written += self.scale_suffix()
        if with_unit:
            written = f"{self.before}{written}{self.after}"
        return shown(written) if self.lang == "ar" or has_arabic(written) else written

    def axis_expression(self, unit_on_top_only=True, log=False):
        """A Vega expression that writes the numbers along an axis in the same way, with the unit on the top number only.
        On a log axis the numbers are far apart in size, so each is written at its own scale: 700K and 20M, never 0M."""
        d = self.decimals
        number = f"format(datum.value / {self.factor:g}, ',.{d}~f')" if d else f"format(datum.value / {self.factor:g}, ',.0f')"
        if log:
            w, gap = self.scale_words, ("" if self.lang != "ar" else " ")
            plain = "format(datum.value, ',.3~r')"
            if self.factor != 1:
                steps = "".join(f"datum.value >= {limit:g} ? format(datum.value / {by:g}, ',.3~r') + '{gap}{w[key]}' : "
                                for limit, by, key in ((1e9, 1e9, "billion"), (1e6, 1e6, "million"), (self.thousands_from, 1e3, "thousand")))
                plain = f"({steps}{plain})"
            before = self.before.replace("\\", "").replace("'", "\\'")
            after = self.after.replace("\\", "").replace("'", "\\'")
            text = plain
            if before or after:
                text = f"(datum.index == 1 ? '{before}' : '') + {plain} + (datum.index == 1 ? '{after}' : '')"
            return f"'{RLM}' + {text}" if self.lang == "ar" and (self.factor != 1 or has_arabic(after) or has_arabic(before)) else text
        before = self.before.replace("\\", "").replace("'", "\\'")
        after = self.after.replace("\\", "").replace("'", "\\'")
        suffix = self.scale_suffix().replace("'", "\\'")
        if self.lang == "ar":                                       # Arabic: the scale word and the unit on the top number only
            text = f"{number} + (datum.index == 1 ? '{suffix}{after}' : '')"
            if before:
                text = f"(datum.index == 1 ? '{before}' : '') + " + text
            return f"'{RLM}' + {text}" if (has_arabic(suffix) or has_arabic(after) or has_arabic(before)) else text
        text = f"{number} + '{suffix}'"
        if before or after:
            text = f"(datum.index == 1 ? '{before}' : '') + {text} + (datum.index == 1 ? '{after}' : '')"
        return text


def log_ticks(low, high, most):
    """Round numbers along a log axis (1, 2, 5, 10, 20 ...), few enough to be read. None when the span is too narrow for them."""
    if not (low > 0 and high > low):
        return None
    first, last = math.floor(math.log10(low)), math.ceil(math.log10(high))
    for steps in ((1, 2, 5), (1, 3), (1,)):
        ticks = [m * 10.0 ** e for e in range(first, last + 1) for m in steps if low <= m * 10.0 ** e <= high]
        if 2 <= len(ticks) <= most:
            return ticks
    powers = [10.0 ** e for e in range(first, last + 1) if low <= 10.0 ** e <= high]
    if len(powers) > most:
        return powers[::math.ceil(len(powers) / max(most, 2))]
    return None


def vega_number_locale():
    return {"decimal": ".", "thousands": ",", "grouping": [3], "currency": ["", ""]}


def vega_time_locale(lang):
    lang = "ar" if lang == "ar" else "en"
    return {"dateTime": "%x, %X", "date": "%-m/%-d/%Y", "time": "%-I:%M:%S %p", "periods": ["AM", "PM"] if lang == "en" else ["ص", "م"],
            "days": DAYS[lang], "shortDays": [d[:3] for d in DAYS[lang]] if lang == "en" else DAYS[lang],
            "months": MONTHS[lang], "shortMonths": SHORT_MONTHS[lang]}


# ----------------------------------------------------------------------------------------------------------------------
# Dates
# ----------------------------------------------------------------------------------------------------------------------
GRAINS = ["hour", "day", "week", "month", "quarter", "year"]


def grain_of(dates):
    """The step between dates: hour, day, week, month, quarter or year."""
    dates = pd.Series(pd.to_datetime(dates)).dropna().drop_duplicates().sort_values()
    if len(dates) < 2:
        if len(dates) and (dates.dt.hour != 0).any():
            return "hour"
        if len(dates) and (dates.dt.day == 1).all() and (dates.dt.month == 1).all():
            return "year"
        if len(dates) and (dates.dt.day == 1).all():
            return "month"
        return "day"
    if (dates.dt.hour != 0).any() or (dates.dt.minute != 0).any():
        return "hour"
    if (dates.dt.day == 1).all():
        if (dates.dt.month == 1).all():
            return "year"
        if dates.dt.month.isin([1, 4, 7, 10]).all() and (dates.diff().dropna().dt.days >= 89).all():
            return "quarter"
        return "month"
    step = dates.diff().dropna().dt.days.min()
    if step >= 7 and (dates.diff().dropna().dt.days % 7 == 0).all():
        return "week"
    return "day"


FREQUENCY = {"hour": "h", "day": "D", "week": "7D", "month": "MS", "quarter": "QS", "year": "YS"}


def date_text(value, grain, lang="en", with_year=True):
    """One date written for a reader, in the chart's language."""
    if value is None or pd.isna(value):
        return "–"
    when = pd.Timestamp(value)
    month = SHORT_MONTHS["ar" if lang == "ar" else "en"][when.month - 1]
    if grain == "year":
        text = f"{when.year}"
    elif grain == "quarter":
        text = f"Q{(when.month - 1) // 3 + 1} {when.year}" if lang != "ar" else f"الربع {(when.month - 1) // 3 + 1} {when.year}"
    elif grain == "month":
        text = f"{month} {when.year}" if with_year else month
    elif grain == "hour":
        text = f"{when.day} {month} {when.hour:02d}:{when.minute:02d}"
    else:
        text = f"{when.day} {month} {when.year}" if with_year else f"{when.day} {month}"
    return shown(text) if lang == "ar" else text


def vega_date_format(grain, span_years):
    """d3 time format for a time axis."""
    if grain == "year":
        return "%Y"
    if grain in ("month", "quarter"):
        return "%b %Y"
    if grain == "hour":
        return "%-d %b %H:%M"
    return "%-d %b %Y" if span_years >= 1 else "%-d %b"
