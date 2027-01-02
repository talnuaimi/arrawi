"""Numbers a table keeps in thousands, millions or billions: what the words about a column say, and the number in full.

"Total paid, in thousands of AED" beside 212,400 means 212,400,000 AED. The result itself stays as the query gave it
(card.result). Everything a person or a model reads of it (the words, the check on them, the chart, the table under
the words) takes the numbers in full from quantity.in_full, so no number is ever shown with its "thousand" lost or
written twice. Nothing here knows a column or a dataset: it reads the scale words and the currencies of words.yaml.
"""
import re

from . import words

_LONG = {str(w).lower(): float(size) for size, listed in words.WORDS["numbers"]["kept_in"]["words"].items() for w in listed}
_SHORT = {str(w).lower(): float(size) for size, listed in words.WORDS["numbers"]["kept_in"]["beside_a_currency"].items() for w in listed}
_ARABIC = {str(w): float(size) for size, listed in words.WORDS["numbers"]["kept_in"]["arabic"].items() for w in listed}
_NOT_AFTER = {str(w).lower() for w in words.WORDS["numbers"]["kept_in"]["not_after"]}
SIZES = (1.0, 1e3, 1e6, 1e9, 1e12)


def _one_of(listed):
    return "|".join(re.escape(w) for w in sorted(listed, key=len, reverse=True))


_MONEY = r"(?:(?<![^\W\d_])[بل]?(?:ال)?(?:" + _one_of([w for w in words.MONEY if re.match(r"\w", w)]) + r")(?![^\W\d_])|(?:" + \
    _one_of([w for w in words.MONEY if not re.match(r"\w", w)] or ["$"]) + "))"
_L, _ANY = f"(?P<scale>{_one_of(_LONG)})", f"(?P<scale>{_one_of({**_LONG, **_SHORT})})"
_THINGS = _one_of(words.WORDS["numbers"]["kept_in"]["things"])
_START, _STOP = r"(?:^|[,;:.()\[\]/–—-])\s*", r"(?=\s*(?:$|[,;:.()\[\]/–—-]))"
_AR = f"(?P<scale>{_one_of(_ARABIC)})"
_SAID = [re.compile(pattern, re.I) for pattern in (
    rf"\bin\s+(?:{_MONEY}\s*)?{_L}(?:{_STOP}|(?=\s+(?:of\s+)?(?:{_MONEY}|(?:{_THINGS})\b)))",     # in thousands; in thousands of AED; in AED millions
    rf"{_MONEY}\s*[(\[]?\s*{_ANY}(?![\w])(?!\s*\d)",                                              # AED thousands, AED (millions), AED '000, $m
    rf"(?<![\w']){_ANY}\s+{_MONEY}",                                                                 # thousand AED, mn USD
    rf"{_START}{_L}(?:\s+of\s+(?:{_MONEY}|(?:{_THINGS})\b)|{_STOP})",                            # (thousands), unit: millions of dirhams
    rf"(?<![\u0621-\u064A])ب(?:ال)?{_AR}(?:{_STOP}|(?=\s+(?:من\s+)?{_MONEY}))",                 # بآلاف الدراهم، بالمليون
    rf"{_START}(?:ال)?{_AR}(?:\s+{_MONEY}|{_STOP})",                                               # (ألف درهم)
)]
_ANY_SCALE = re.compile(rf"(?<![\w']){_one_of(_LONG)}(?!\w)|(?<![\u0621-\u064A])(?:ب)?(?:ال)?(?:{_one_of(_ARABIC)})(?![\u0621-\u064A])", re.I)
_IN_A_UNIT = re.compile(rf"(?<![^\W\d_])(?:of\s+)?(?:{_one_of({**_LONG, **_SHORT, **{str(w).lower(): 1 for w in words.SCALES}})})(?![^\W\d_])(?:\s+of(?!\w))?", re.I)


def _plain(text):
    text = re.sub("[أإآ]", "ا", str(text or "").replace("\u2019", "'").replace("\u2018", "'"))
    return re.sub(r"[\u064B-\u0652\u0640]", "", text)


def _size(scale):
    scale = scale.lower()
    return _LONG.get(scale) or _SHORT.get(scale) or _ARABIC.get(scale)


def said(text):
    """What one number in the column stands for, by what is written about the column: 1000 for "in thousands of AED".
    1 when it names a currency and no scale, None when nothing is said or it cannot be told: two scales, or a scale
    word in a sentence about something else ("projects above one million dirhams")."""
    text = _plain(text)
    found = set()
    for pattern in _SAID:
        for match in pattern.finditer(text):
            before = re.findall(r"[^\W_]+", text[:match.start("scale")])[-1:]
            if before and (before[0][-1].isdigit() or before[0].lower() in _NOT_AFTER):
                continue                                     # "per thousand", "one million dirhams", "5 million AED"
            found.add(_size(match.group("scale")))
    if found:
        return found.pop() if len(found) == 1 else None
    if _ANY_SCALE.search(text):
        return None
    return 1.0 if re.search(_MONEY, text, re.I) else None


def named(name):
    """The scale a column's own name gives: revenue_millions, "GDP (bn USD)", population_thousands. None for none."""
    if re.search("[\u0621-\u064A]", str(name)):
        size = said(str(name).replace("_", " "))
        return size if size != 1 else None
    parts = words.words_of(name)
    for place, part in enumerate(parts):
        size = _LONG.get(part)
        if size is None:
            continue
        before, after = parts[place - 1] if place else "", parts[place + 1] if place + 1 < len(parts) else ""
        if before.isdigit() or before in _NOT_AFTER or after.isdigit() or not before:
            continue
        if not after or re.fullmatch(_MONEY, after, re.I) or re.fullmatch(_MONEY, before, re.I):
            return size
    return None


def of_column(table, column):
    """What one number of a table's column stands for, by its documentation or its name. None: not said."""
    from .table import _documentation_words
    entry = (getattr(table, "documentation", None) or {}).get(column)
    about = _documentation_words(entry) if isinstance(entry, dict) else str(entry or "")
    size = said(about)
    if size is not None and size != 1:
        return size
    if size is None and about and _ANY_SCALE.search(_plain(about)):
        return None                                          # a scale is mentioned, and what it says cannot be told
    return named(column) or size or (1.0 if words.words_of(column) and re.search(_MONEY, " ".join(words.words_of(column)), re.I) else None)


def without(unit):
    """A unit without its scale word: "{} thousand AED" is "{} AED". None when nothing but the number is left."""
    if not isinstance(unit, str) or unit.count("{}") != 1:
        return unit
    before, after = (re.sub(r"\s+", " ", _IN_A_UNIT.sub(" ", part)) for part in unit.split("{}"))
    after = after.rstrip() if after.strip() else ""
    before = before.lstrip() if before.strip() else ""
    bare = f"{before}{{}}{after}"
    return bare if bare != "{}" else None


def has_scale(unit):
    return isinstance(unit, str) and without(unit) != unit


def mentioned(text):
    """Whether the words say a scale of their own somewhere ("Revenue in thousands of AED")."""
    return (said(text) or 1) != 1


def beside_money(text, written):
    """Whether a number as written in a text has a currency right beside it."""
    number = re.escape(written)
    return re.search(rf"{_MONEY}\s*(?<![\d.,]){number}(?![\d])|(?<![\d.,]){number}\s*{_MONEY}", _plain(text), re.I) is not None


def in_words(size):
    return {1e3: "thousands", 1e6: "millions", 1e9: "billions", 1e12: "trillions"}.get(size, "")
