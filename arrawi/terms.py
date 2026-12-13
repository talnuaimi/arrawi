"""Arabic wording the model gets wrong often enough to be worth a rule. A short list, kept in one place.

Each term: the English as it appears in a question or in the data, the Arabic to use, and Arabic renderings seen in
live runs that are wrong. A term is only mentioned to the model when the English is in what it is sent. Code puts
right the wrong renderings it can be sure of (a whole phrase), and asks the model once to rewrite the rest.
This steadies a few known terms. It cannot promise that every Arabic word is the best one: read the Arabic.
"""
import re

TERMS = [
    {"english": re.compile(r"\boff[- ]?plan\b", re.I), "say": "off-plan", "arabic": "على الخارطة",
     "replace": {"على الخريطة": "على الخارطة", "على الخارج": "على الخارطة", "علي الخريطة": "على الخارطة", "علي الخارج": "على الخارطة",
                 "على المخطط": "على الخارطة", "خارج الخطة": "على الخارطة", "خارج المخطط": "على الخارطة",
                 "الخريطة": "الخارطة"},                 # the same word in another spelling: one spelling throughout
     "wrong": re.compile(r"(?<![ء-ي])(?:و|ب|ل|لل|بال|وال)?(?:ال)?(?:خريطة|خارج)(?![ء-ي])"),
     "note": "a home sold before it is built"},
    {"english": re.compile(r"\bflats?\b", re.I), "say": "flat, flats", "arabic": "شقة، شقق",
     "replace": {}, "wrong": re.compile(r"راكد|مسطح|مستوي|ثابتة"),
     "note": "a flat is a home (an apartment); \"flat sales\" are sales of flats (مبيعات الشقق), never sales that are not moving"},
]

ABOUT = ("نحو", "حوالي", "قرابة", "تقريبا", "تقريباً")


def terms_in(text):
    """The terms whose English is in the text (a question, a query, the data's own values, English words to translate)."""
    text = str(text or "")
    return [term for term in TERMS if term["english"].search(text)]


def glossary(text):
    """Lines for the model: the Arabic to use for each term found in the text. "" when there is none."""
    found = terms_in(text)
    if not found:
        return ""
    lines = [f"- {term['say']} ({term['note']}): {term['arabic']}" for term in found]
    return "\nArabic for terms in this data. Use exactly these words, every time:\n" + "\n".join(lines) + "\n"


def steady(arabic, english):
    """The Arabic words with the known wrong renderings of the terms in the English put right."""
    for term in terms_in(english):
        for wrong, right in term["replace"].items():
            arabic = arabic.replace(wrong, right)
    return arabic


def term_problems(arabic, english):
    """What to tell the model when the Arabic still uses a wrong word for a term that is in the English."""
    problems = []
    for term in terms_in(english):
        found = term["wrong"].search(arabic or "")
        if found:
            problems.append(f"Arabic wording: \"{found.group(0)}\" is not the word for {term['say']} ({term['note']}). Write {term['arabic']}.")
    return problems
