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


_MONEY = r"(?:(?<![^\W\d_])[بل]?(?:ال)?(?:" + _one_of([w for w in words.MONEY if re.match(r"\w", w)]) + r")(?![^\W\d_])|(?:US\s?)?(?:" + \
    _one_of([w for w in words.MONEY if not re.match(r"\w", w)] or ["$"]) + "))"
_L, _ANY = f"(?P<scale>{_one_of(_LONG)})", f"(?P<scale>{_one_of({**_LONG, **_SHORT})})"
_LISTS = {name: {str(w).lower() for w in listed} for name, listed in words.WORDS["numbers"]["kept_in"].items() if isinstance(listed, list)}
_THINGS = _one_of(words.WORDS["numbers"]["kept_in"]["things"])
_OF = r"(?:(?-i:[A-Z][A-Za-z.]*)\s+)?"                    # one capitalised word before the currency: thousand US dollars
_START, _STOP = r"(?:^|[,;:.()\[\]/–—-])\s*", r"(?=\s*(?:$|[,;:.()\[\]/–—-]))"
_AR = f"(?P<scale>{_one_of(_ARABIC)})"
_SAID = [re.compile(pattern, re.I) for pattern in (
    rf"\bin\s+(?:{_MONEY}\s*)?{_L}(?:{_STOP}|(?=\s+(?:of\s+)?(?:{_OF}{_MONEY}|(?:{_THINGS})\b)))",     # in thousands; in thousands of AED; in AED millions
    rf"{_MONEY}\s*[(\[]?\s*{_ANY}(?![\w])(?!\s*[\d:=])",                                              # AED thousands, AED (millions), AED '000, $m
    rf"(?<![\w']){_ANY}\s+(?:of\s+)?{_OF}{_MONEY}",                                                                 # thousand AED, mn USD
    rf"{_START}{_L}(?:\s+(?:of\s+)?(?:{_OF}{_MONEY}|(?:{_THINGS})\b))?(?:{_STOP}|(?=\s+(?:per|a)\s))",                            # (thousands), unit: millions of dirhams
    rf"(?<![\u0621-\u064A])ب(?:ال)?{_AR}(?:{_STOP}|(?=\s+(?:من\s+)?(?:{_MONEY}|(?:{_THINGS})(?![^\W\d_]))))",                 # بآلاف الدراهم، بالمليون
    rf"{_START}(?:ال)?{_AR}(?:\s+(?:{_MONEY}|(?:{_THINGS}))(?![^\W\d_])|{_STOP})",
    r"\(\s*(?P<scale>'?000)\s*\)",                                                                     # Population (000)
    rf"(?<![^\W\d_])(?-i:{_one_of(words.CURRENCY_CODES)})(?-i:(?P<scale>m|mn|bn|k))(?![^\W\d_])",   # AEDm                                             # (ألف درهم)
)]
_ANY_SCALE = re.compile(rf"(?<![\w']){_one_of(_LONG)}(?!\w)|(?<![\u0621-\u064A])(?:ب)?(?:ال)?(?:{_one_of(_ARABIC)})(?![\u0621-\u064A])", re.I)
_IN_FIGURES = re.compile(r"(?<![\d.,])1,?000(?:,?000)*(?![\d.,])")      # "multiply by 1000": a scale, told in words of its own
_ARABIC_MONEY = _one_of([w for w in words.MONEY if re.search("[\u0621-\u064A]", w)])
_FIGURES_AS_A_SCALE = re.compile(rf"(?:(?<![^\W\d_])(?:{_one_of(words.WORDS['numbers']['kept_in']['figures_after'])})\s*|(?:^|[;:(]|(?<!\d )(?<![^\W\d_])in\s|,(?=\s*1,?000\s*{_MONEY}))\s*)1,?000(?:,?000)*(?![\d.,])(?:\s*{_MONEY}|\s*(?:$|[,;:.)]))", re.I)
_COUNTS = re.compile(rf"\s*(?:the\s+|total\s+)?(?:{_one_of(_LISTS['counts'])})(?![^\W\d_])", re.I)
_BARE_MONEY = re.compile(rf"(?:^|\bin\s+|\bب(?:ال)?){_MONEY}{_STOP}|(?<![^\W\d_])بال(?:{_ARABIC_MONEY})", re.I)
_BREAK = re.compile(r"[,;:.()\[\]؛،–—]")
_IN_A_UNIT = re.compile(rf"(?<![^\W\d_])(?:of\s+)?(?:{_one_of({**_LONG, **_SHORT, **{str(w).lower(): 1 for w in words.SCALES}})})(?![^\W\d_])(?:\s+of(?!\w))?", re.I)


def _plain(text):
    text = re.sub("[أإآ]", "ا", str(text or "").replace("\u2019", "'").replace("\u2018", "'"))
    return re.sub(r"[\u064B-\u0652\u0640]", "", text)


def _size(scale):
    scale = scale.lower()
    return _LONG.get(scale) or _SHORT.get(scale) or _ARABIC.get(scale)


def _clause(text, match):
    """(the words before a scale in its own part of the sentence, that whole part)."""
    start = max((found.end() for found in _BREAK.finditer(text, 0, match.start("scale")) if found.end() <= match.start("scale")), default=0)
    stop = _BREAK.search(text, match.end("scale"))
    return text[start:match.start("scale")], text[start:stop.start() if stop else len(text)]


def _words(text):
    return [w.lower() for w in re.findall(r"[^\W_]+", text)]


def said(text):
    """What read() finds, without whether something was left unread."""
    return read(text)[0]


def read(text):
    """(what one number in the column stands for, whether a scale is mentioned that could not be read), by what is written
    about the column: 1000 for "in thousands of AED". 1 when it names a currency and no scale, None when nothing is said or it cannot be told: two scales, or a scale
    word in a sentence about something else ("projects above one million dirhams", "in AED, not in thousands")."""
    text = _plain(text)
    found, settled = set(), set()                            # settled: the scale words that are known not to be the column's own
    counts = _COUNTS.match(text)
    for pattern in _SAID:
        for match in pattern.finditer(text):
            size = _size(match.group("scale"))
            lead, clause = _clause(text, match)
            before = _words(lead)[-1:]
            if before and (before[0][-1].isdigit() or before[0] in _NOT_AFTER):
                settled.add(match.start("scale"))
                continue                                     # "per thousand", "one million dirhams", "5 million AED"
            if _words(text[:match.start()])[-1:] in (["per"], ["لكل"]) or re.search(r"/\s*$", text[:match.start()]) or match.group(0).startswith("/"):
                settled.add(match.start("scale"))
                continue                                     # "tax per AED thousand of value", "tCO2e/$M"
            if set([word for word in _words(text[match.end("scale"):])[:2] if word != "of"][:1]) & _LISTS["not_before"]:
                settled.add(match.start("scale"))
                continue
            if _LISTS["denied_by"] & set(_words(lead)):
                settled.add(match.start("scale"))
                continue
            if counts and re.search(_MONEY, clause, re.I):   # the number of deals worth millions is a number of deals
                settled.add(match.start("scale"))
                continue
            if any(not (money.start() <= match.end() and money.end() >= match.start()) and re.sub(r"\bin\b", "", clause, flags=re.I).strip(" '").lower() not in _SIZES_SAID
                   for money in _BARE_MONEY.finditer(text)) and _BREAK.search(text):
                continue                                     # "Price in AED, usually in millions": two things are said
            found.add(size)
    if found:
        return (found.pop(), False) if len(found) == 1 else (None, True)
    if _FIGURES_AS_A_SCALE.search(text):
        return None, True
    plain, money = _BARE_MONEY.search(text), re.search(_MONEY, text, re.I)
    for match in () if plain else _ANY_SCALE.finditer(text):  # "Price in AED. Some homes cost millions": the unit is said
        if not money and not re.search(r"(?:^|[,;:.()\[\]]|\bin|\bب(?:ال)?)\s*$", text[:match.start()], re.I) and not re.match(r"ب", match.group(0)):
            continue                                         # "visits to a site with thousands of pages"
        before, lead = _words(text[:match.start()])[-1:], text[:match.start()][-60:]
        if not (settled & set(range(match.start(), match.end())) or counts or before and (before[0][-1].isdigit() or before[0] in _NOT_AFTER)
                or _LISTS["denied_by"] & set(_words(re.split(_BREAK, lead)[-1])) or _words(text[match.end():])[:1] and _words(text[match.end():])[0] in _LISTS["not_before"]):
            return None, True
    if _ANY_SCALE.search(text) or _IN_FIGURES.search(text):
        return None, False
    return (1.0 if re.search(_MONEY, text, re.I) else None), False


_SIZES_SAID = {*_LONG, *_SHORT, *_ARABIC}


def named(name, divided=False):
    """The scale a column's own name gives: revenue_millions, "GDP (bn USD)", population_thousands. None for none.
    divided: also by a last letter (cost_k), for a column a query divides by 1000."""
    spaced = str(name).replace("_", " ")
    parts = [part for part in words.words_of(name) if part != "in"]
    if divided and len(parts) > 1 and parts[-1] in _SHORT:
        return _SHORT[parts[-1]]
    if _LISTS["not_in_a_name"] & {_plain(part) for part in parts}:
        return None
    if re.search("[\u0621-\u064A]", spaced):
        size = said(spaced) or next((_ARABIC[w] for w in _plain(spaced).split() if w in _ARABIC), None)
        return size if size != 1 else None
    size = said(re.sub(r"\s(?:19|20)\d\d$", "", spaced))
    if size not in (None, 1) and re.search(_MONEY + r"|[(,]", spaced, re.I):
        return size
    for place, part in enumerate(parts):
        size = _LONG.get(part)
        if size is None:
            continue
        before, after = parts[place - 1] if place else "", parts[place + 1] if place + 1 < len(parts) else ""
        if not (before in _LISTS["measures"] or re.fullmatch(_MONEY, before, re.I) or re.fullmatch(_THINGS, before, re.I)):
            continue
        if not after or re.fullmatch(r"(?:19|20)\d\d", after) or re.fullmatch(_MONEY, after, re.I) or re.fullmatch(_THINGS, after, re.I):
            return size
    return None


def unread(table, column):
    """Whether a column's documentation mentions thousands or millions in a way that could not be read."""
    from .table import _documentation_words
    entry = (getattr(table, "documentation", None) or {}).get(column)
    return of_column(table, column) is None and read(_documentation_words(entry) if isinstance(entry, dict) else str(entry or ""))[1]


def in_base_words(text):
    """"Revenue in thousands of AED" is "Revenue in AED": for a heading above numbers that are shown in full."""
    many = _one_of([w for w in _LONG if w.endswith("s")])
    text = re.sub(rf"(\bin\s+)(?:{many})\s+(?:of\s+)?(?={_OF}{_MONEY})", r"\1", text, flags=re.I)         # never "over two billion dirhams"
    text = re.sub(rf"(\bin\s+{_MONEY}|[(,]\s*{_MONEY})\s+(?:{many})(?!\w)", r"\1", text, flags=re.I)
    many = "|".join(w for w in ("\u0622\u0644\u0627\u0641", "\u0627\u0644\u0627\u0641", "\u0645\u0644\u0627\u064a\u064a\u0646", "\u0645\u0644\u064a\u0627\u0631\u0627\u062a"))
    return re.sub(rf"(?<![\u0621-\u064A])\u0628(?:{many})\s+(?={_MONEY})", "\u0628", text)


def counts(table, column):
    """Whether a column's documentation opens by saying it counts something: "Number of tickets"."""
    from .table import _documentation_words
    entry = (getattr(table, "documentation", None) or {}).get(column)
    about = _plain(_documentation_words(entry) if isinstance(entry, dict) else str(entry or ""))
    return _COUNTS.match(about) is not None and not re.search(_MONEY, about, re.I)


def plainly_described(table, column):
    """Whether a column's documentation tells what it holds and no scale: its numbers are as they are written."""
    from .table import _documentation_words
    entry = (getattr(table, "documentation", None) or {}).get(column)
    about = _plain(_documentation_words(entry) if isinstance(entry, dict) else str(entry or ""))
    return bool(about.strip()) and not _ANY_SCALE.search(about) and not _IN_FIGURES.search(about) and of_column(table, column) is None


def of_column(table, column):
    """What one number of a table's column stands for, by its documentation or its name. None: not said."""
    from .table import _documentation_words
    entry = (getattr(table, "documentation", None) or {}).get(column)
    about = _documentation_words(entry) if isinstance(entry, dict) else str(entry or "")
    size = said(about)
    if size is not None and size != 1:
        return size
    if size is None and about and (_ANY_SCALE.search(_plain(about)) or _IN_FIGURES.search(_plain(about))):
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


def beside_money(text, written):
    """Whether a number as written in a text has a currency right beside it."""
    number = re.escape(written)
    return re.search(rf"{_MONEY}\s*(?<![\d.,]){number}(?![\d])|(?<![\d.,]){number}\s*{_MONEY}", _plain(text), re.I) is not None


def in_words(size):
    return {1e3: "thousands", 1e6: "millions", 1e9: "billions", 1e12: "trillions"}.get(size, "")
