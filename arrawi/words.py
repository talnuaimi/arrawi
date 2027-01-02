"""The word lists in words.yaml, read once, and the few ways the code asks about them.

Every list of words Arrawi's code recognises lives in words.yaml beside this file. No other module spells a list out.
"""
import os
import re

import yaml

with open(os.path.join(os.path.dirname(__file__), "words.yaml"), encoding="utf-8") as _file:
    WORDS = yaml.safe_load(_file)

_ARABIC = re.compile(r"[؀-ۿ]")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_SPLIT = re.compile(r"[\W_]+|(?<=\D)(?=\d)|(?<=\d)(?=\D)")


def words_of(name):
    """The words of a column name, lower case: sale_year, "Sale Year" and saleYear are all (sale, year)."""
    return [w for w in _SPLIT.split(_CAMEL.sub("_", str(name)).lower()) if w]


def _has(name, listed):
    found = words_of(name)
    plain = " ".join(found)
    for word in listed:
        word = str(word).lower()
        if not re.search(r"\w", word):                       # a sign such as %
            if word in str(name):
                return True
        elif " " in word:                                    # more than one word: خط العرض
            if word in plain:
                return True
        elif word in found or (not _ARABIC.search(word) and word + "s" in found):
            return True
    return False


def column_says(name, what):
    """Whether a column's name holds one of the words listed under column_names: what (year, share, latitude ...)."""
    listed = WORDS["column_names"][what]
    if what == "identifier":
        found = words_of(name)
        return bool(found) and (found[-1] in listed["last_word"] or (len(found) > 1 and found[0] in listed["first_word"]))
    return _has(name, listed)


def data_type(written):
    """What a documentation dataType says: date, text, number, year, percentage, latitude, longitude, country or city.
    None when it says nothing Arrawi knows. "date" and "number" are also read inside longer words (timestamp, bigint)."""
    written = str(written or "").strip().lower()
    if not written:
        return None
    types = WORDS["data_types"]
    for kind in ("year", "percentage", "latitude", "longitude", "country", "city", "text"):
        if written in [str(w).lower() for w in types[kind]]:
            return kind
    for kind in ("date", "number"):
        if any(str(w).lower() in written for w in types[kind]):
            return kind
    return None


def _alternatives(words):
    return "|".join(re.escape(str(w)) for w in sorted({str(w) for w in words}, key=len, reverse=True))


# Money ---------------------------------------------------------------------------------------------------------------
MONEY_ENDINGS = tuple(str(ending) for ending in WORDS["money_endings"])
MONEY_IN_TRANSLATION = {str(word).lower(): set(line["currencies"]) for line in WORDS["money_in_translation"] for word in line["words"]}
MONEY = {str(word).lower(): set(line["currencies"]) for line in WORDS["money"] for word in line["words"]}
CURRENCY_CODES = sorted({str(w).upper() for line in WORDS["money"] for w in line["words"] if re.fullmatch(r"[A-Za-z]{3}", str(w))})
UNIT_MARKS = tuple(str(w).lower() for w in WORDS["unit_marks"])

NO_VALUE = {str(word).lower() for word in WORDS["no_value_words"]}

# Numbers -------------------------------------------------------------------------------------------------------------
SCALES = {str(word).lower(): float(size) for size, words in WORDS["numbers"]["scales"].items() for word in words}
SCALE_WORDS = {float(size): dict(names) for size, names in WORDS["numbers"]["scale_names"].items()}      # how each is written
PERCENT = _alternatives(w for w in WORDS["numbers"]["percent_signs"] if not re.fullmatch(r"[A-Za-z ]+", str(w))) + "|" + \
    "|".join(re.escape(w) + r"\b" for w in WORDS["numbers"]["percent_signs"] if re.fullmatch(r"[A-Za-z ]+", str(w)))
SCALE = "|".join(re.escape(w) for w in sorted(SCALES, key=len, reverse=True))
CODE = "|".join(CURRENCY_CODES)                              # AED|EUR|...: a code may sit against a number (AED1,200)
ABOUT_EN = _alternatives(WORDS["numbers"]["about_before_a_number"]["en"])
ABOUT_AR = _alternatives(WORDS["numbers"]["about_before_a_number"]["ar"])
YEAR_CONTEXT = {lang: [str(w).lower() for w in listed] for lang, listed in WORDS["numbers"]["year_context"].items()}
YEAR_CONTEXT_OF = {str(w).lower() for w in WORDS["numbers"]["year_context_of"]}
YEAR_CONTEXT_AFTER, YEAR_PART_OF, YEAR_PARTS, YEAR_PART_ORDER = ([str(w).lower() for w in WORDS["numbers"][key]]
                                                                for key in ("year_context_after", "year_part_of", "year_parts", "year_part_order"))
BETWEEN_YEARS = {str(w).lower() for listed in WORDS["numbers"]["between_years"].values() for w in listed}
IDENTIFIER_TYPES = {str(w).lower() for w in WORDS["numbers"]["identifier_types"]}
BEFORE_A_YEAR = {str(w).lower() for words in WORDS["numbers"]["before_a_year"].values() for w in words}


def _fall_pattern():
    english = "|".join(re.escape(w[:-1]) + r"\w*" if w.endswith("*") else re.escape(w) for w in map(str, WORDS["fall_words"]["en"]))
    return re.compile(r"\b(?:" + english + r")\b|" + _alternatives(WORDS["fall_words"]["ar"]), re.I)


FALL = _fall_pattern()

# The calendar --------------------------------------------------------------------------------------------------------
MONTHS = {"en": list(WORDS["months"]["en"]), "ar": list(WORDS["months"]["ar"])}
MONTH_NAMES = {str(m) for names in WORDS["months"].values() for m in names} | {"Sept"}
LAST_CATEGORIES = tuple(str(w).lower() for w in WORDS["last_categories"])
LANGUAGE_NAMES = dict(WORDS["languages"])


def _spelled_one_way(name):
    name = str(name).strip().lower()
    for letter in "أإآ":
        name = name.replace(letter, "ا")
    return name


CALENDARS = [[_spelled_one_way(n) for n in names] for names in list(WORDS["days"].values()) + list(WORDS["months"].values())]
