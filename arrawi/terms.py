"""Your own terms: words of your trade and the Arabic you want for them, kept in a file of yours beside the data.

Arrawi's code holds no terms of its own. A term of property data ("off-plan" is على الخارطة) or of any other field is
yours to give: Table("sales.csv", terms="terms.csv"). The file (CSV or YAML) has one row for each term:

    english   the word or words as they appear in a question or in the data (off-plan)
    arabic    the Arabic to use, every time (على الخارطة)
    wrong     optional: Arabic renderings you have seen that are wrong, separated by ; (على الخريطة; على الخارج)
    note      optional: what the term means, in a few words, for the model (a home sold before it is built)

A term is only mentioned to the model when its English is in what the model is sent. A wrong rendering of two words
or more is put right by code; a single wrong word may be right elsewhere in the sentence, so the model is asked once
to write the text again and, if the word is still there, the card says so. This steadies the terms you list. It
cannot promise that every Arabic word is the best one: read the Arabic.
"""
import os
import re

import pandas as pd

from .checks import Check
from .problem import ArrawiProblem

_ARABIC_LETTER = "ء-ي"
_JOINED = "(?:و|ف)?(?:ب|ل|ك)?(?:ال|ل)?"                      # و, ب, ل and ال written onto the front of an Arabic word


def read_terms(terms):
    """Terms as a list of {"english", "arabic", "wrong": [..], "note"}, from a CSV or YAML file, a DataFrame or a list of dicts."""
    if terms is None:
        return []
    if isinstance(terms, (str, os.PathLike)):
        if not os.path.exists(terms):
            raise ArrawiProblem(f"there is no terms file at {terms}.")
        if str(terms).lower().endswith((".yaml", ".yml")):
            import yaml
            with open(terms, encoding="utf-8") as file:
                terms = yaml.safe_load(file) or []
        else:
            terms = pd.read_csv(terms, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if isinstance(terms, pd.DataFrame):
        terms = terms.rename(columns=lambda c: str(c).strip().lower()).to_dict("records")
    if not isinstance(terms, (list, tuple)) or not all(isinstance(term, dict) for term in terms):
        raise ArrawiProblem("terms= takes a CSV or YAML file, a DataFrame or a list of dicts with english and arabic (and, if you like, wrong and note).")
    read = []
    for term in terms:
        term = {str(k).strip().lower(): (None if _empty(v) else v) for k, v in term.items()}     # an empty cell of a table is nothing
        english, arabic = str(term.get("english") or "").strip(), str(term.get("arabic") or "").strip()
        if not english or not arabic:
            raise ArrawiProblem("each term needs its english and its arabic. This one does not have both: " + str(dict(term)))
        wrong = term.get("wrong") or []
        if isinstance(wrong, str):
            wrong = re.split(r"[;؛|]", wrong)
        if not isinstance(wrong, (list, tuple)):
            raise ArrawiProblem(f"the wrong words of the term {english!r} are text (several split by ;) or a list, not {wrong!r}.")
        read.append({"english": english, "arabic": arabic, "wrong": [str(w).strip() for w in wrong if not _empty(w) and str(w).strip()],
                     "note": str(term.get("note") or "").strip()})
    return read


def place_terms(card):
    """The Arabic names of the cities and countries in a card's result, as terms: a column that holds cities or countries
    (by your documentation, its name, or most of its values) with names in English that Arrawi's own lists know. Names two
    cities share are left as they are, and so is any name that is not in the lists."""
    from .charts.places import country_name, country_of, find_city, share_found
    from .kinds import of_result
    result = getattr(card, "result", None)
    if result is None:
        return []
    held, found = of_result(card), {}
    for position, column in enumerate(result.columns):
        kind = held.get(str(column))
        values = result.iloc[:, position]
        if kind not in ("city", "country") or pd.api.types.is_numeric_dtype(values):
            continue
        names = [v for v in dict.fromkeys(values.dropna().tolist()) if isinstance(v, str) and re.search("[A-Za-z]{3}", v)][:MOST_PLACES]
        if not names or share_found(names)[0 if kind == "city" else 1] < 0.5:
            continue
        for name in names:
            if kind == "country":
                arabic = country_name(country_of(name), "ar") if country_of(name) else None
            else:
                city, same_name = find_city(name)
                arabic = city.name_ar if city is not None and same_name == 1 else None
            if arabic and re.search(f"[{_ARABIC_LETTER}]", arabic):
                found.setdefault(name, {"english": name, "arabic": arabic, "wrong": [], "note": "", "place": True})
    return list(found.values())


MOST_PLACES = 300


def mixed_words(text):
    """Words written half in one alphabet and half in the other (الفujيرة). A Latin name with و or ال written onto its front is not one."""
    return [word for word in dict.fromkeys(re.findall(r"[^\W\d_]+", str(text or ""))) if re.search(f"[A-Za-z][{_ARABIC_LETTER}]", word)
            or re.search(f"[{_ARABIC_LETTER}][A-Za-z]", word) and not re.fullmatch(f"{_JOINED}\u0640?[A-Za-z]+", word)]


def _empty(value):
    """An empty cell as a table gives it: None, NaN or pandas' own missing value."""
    if value is None or isinstance(value, (list, tuple, dict, str)):
        return value is None
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _in_english(term):
    """The term as a whole word or words: a hyphen or a space between its words is the same, and a plural s is allowed."""
    parts = [re.escape(part) for part in re.split(r"[-\s]+", term["english"]) if part]
    return re.compile(r"(?<![\w-])" + r"[-\s]?".join(parts) + r"s?(?![\w-])", re.I)


def terms_in(text, terms):
    """The terms whose English is in the text (a question, a query, the data's own values, English words to translate)."""
    text = str(text or "")
    return [term for term in terms or () if _in_english(term).search(text)]


def glossary(text, terms):
    """Lines for the model: the Arabic to use for each term found in the text. "" when there is none."""
    found = terms_in(text, terms)
    if not found:
        return ""
    lines = [f"- {term['english']}" + (f" ({term['note']})" if term["note"] else "") + f": {term['arabic']}" for term in found]
    return "\nArabic for terms in this data. Use exactly these words, every time:\n" + "\n".join(lines) + "\n"


def steady(arabic, english, terms):
    """The Arabic words with the wrong renderings of two words or more put right, for the terms in the English."""
    for term in terms_in(english, terms):
        for wrong in term["wrong"]:
            if " " in wrong:
                arabic = arabic.replace(wrong, term["arabic"])
    for term in sorted((term for term in terms or () if term.get("place")), key=lambda term: -len(term["english"])):
        name = re.compile(rf"(?<![A-Za-z\d])(?<![A-Za-z][ -])({_JOINED}\u0640?)(?<![A-Za-z]){re.escape(term['english'])}(?![A-Za-z\d]|[-'’.][A-Za-z]|\s+[A-Za-z])", re.I)
        arabic = name.sub(lambda found: _joined(found.group(1), term["arabic"]), arabic or "")      # a place left in English, not "Dubai Mall"
    return arabic


def _joined(front, name):
    """و, ب or ل written onto the front of a name: ل and الشارقة are للشارقة."""
    front = front.rstrip("\u0640")                           # the line that joins ب to a name in Latin letters
    front = re.sub("ال$", "", front) if name.startswith("ال") else front
    return front[:-1] + "لل" + name[2:] if front.endswith("ل") and name.startswith("ال") else front + name


def term_problems(arabic, english, terms):
    """What to tell the model when the Arabic still uses a wrong word for a term that is in the English."""
    problems = [Check("wording", f"Arabic wording: \"{word}\" is written in two alphabets. Write it in Arabic letters.") for word in mixed_words(arabic)]
    for term in terms_in(english, terms):
        for wrong in term["wrong"]:
            found = re.search(f"(?<![{_ARABIC_LETTER}]){_JOINED}{re.escape(wrong)}(?![{_ARABIC_LETTER}])", arabic or "")
            if found:
                problems.append(Check("wording", f"Arabic wording: \"{found.group(0)}\" is not the word for {term['english']}"
                                + (f" ({term['note']})" if term["note"] else "") + f". Write {term['arabic']}."))
                break
    return problems
