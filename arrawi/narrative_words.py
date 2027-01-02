"""narrative.reword(): the words of a narrative's cards smoothed into one text by the model.

Words only: queries and results stay as they are. Each card's new words are checked against that card's
result, like the card's own words. In the opening and the closing, every sentence that has numbers must take all of
them from one card: a sentence cannot put a number from one card beside a number from another. A card whose new
words fail the checks keeps its own words, and the narrative says so in its changes. Your own words (TextCards) are
given back as you wrote them, unless the narrative is put into another language; then the title, the subtitle and
your own words must come back in that language, with the same numbers they went in with. On the page of words
only a card's title is not shown, so a new text must hold the numbers of its new title; a card whose new text
leaves one to the title keeps its own words.

What the checks cannot do: they hold each number to the result it came from, and stop numbers being added or mixed
between cards. They do not read the sentence. A right number can still be put in a sentence that says the wrong
thing about it, and a translation can choose a poor word. Read the new words before you publish them.
"""
import copy
import re

import pandas as pd

from . import card_chart, markup, quantity
from .card import Card
from .checks import WORD_CODES, Check, code_of, currencies_in, language_of, money_said, numbers_in, quantities, _DOWN_WORDS, _numbers_at, sentences, unsourced_currencies
from .dashboard import TextCard
from .model import ArrawiProblem, call
from .narrative_edit import carried_notices, check_sentence, money_apart
from .prompts import LANGUAGE_NAMES
from .steps import NOT_FOUND, TOO_MANY, number_problems, _is_text, _names_in, _unmarked, _with_separators, _without_about, as_sent, data_says, english_of, missing_numbers, money_problems, one_scale, point_problems, terms_of, word_problems
from .kinds import of_result, written_like_a_year
from .terms import glossary, steady, term_problems
from .words import MONEY_IN_TRANSLATION
from .table import LONGEST_NOTE, clip, number_for_model

OPENING_WORDS = 50
CLOSING_WORDS = 50
LINK_WORDS = 15            # room in each card's text for a link to the card before
ROWS_PER_CARD = 30         # rows of each card's result the model sees: the first 15 and the last 15

NARRATOR = """You edit a data narrative made with Arrawi. It is a list of items in reading order: cards (each with its
own words and the result its numbers come from) and the author's own words. You write in {language}.

Make the items read as one text:
- title and subtitle (the first two fields): the narrative's own title and subtitle{translate_title}.
- opening: one short paragraph, at most {opening_words} words, that says what the narrative looks at and what it finds.
  Begin with the subject itself. Never begin by naming the text ("this narrative", "this report", or the same in Arabic).
  If the first item is the author's own words, they are the opening: give an empty opening.
- closing: one short paragraph, at most {closing_words} words, that draws the findings together. No new findings.
  If the last item is the author's own words, they are the closing: give an empty closing.
  When the author asks for a shorter text, give an empty opening and an empty closing unless the author asks for them.
- items: one entry for every item, in the same order.
  - For a card: title is its finding as a headline (at most the words given for it); subtitle is what is measured;
    text says the finding in at most the words given for it, links to the item before where that helps, and does not
    repeat what an earlier item already said. Do not make a text longer than it is now, except for a link.
  - For the author's own words: give back title and subtitle empty and the text exactly as written{translate_own}.
- Use only numbers that are in a card's words or its result, or that follow from one card's result (a difference, a
  share, a total). Code checks every number, card by card.
- In the opening and the closing, a sentence may use the numbers of one card only. Never put a number from one card
  beside a number from another in the same sentence, and never work out a new number from two cards.
- Keep every number as the card wrote it: the same digits, the same commas (1,865, never 1865), the same % and
  currency. Say "about" (نحو، حوالي) only before a rounded number, never before one written out in full.
- A title, a subtitle or the author's own words put into another language keep exactly the numbers they had.
- Use one word for one thing: the same Arabic word for the same category in every item.
- The name of a place, a person, a branch or a company stays exactly as the card or its result writes it, in the same
  letters, in a translation as well. Never respell it in another alphabet yourself. Only where the message gives the
  Arabic for a name, use that Arabic.
- Never add a claim the cards do not support: no causes, no forecasts, no advice.
- Always write digits as 1, 2, 3, never as ١ ٢ ٣. Plain words: no marks such as ** or ==.
- Do not mention cards, charts, queries, tables or columns. Write for a reader who sees only the page.
- Arabic is Modern Standard Arabic.
- The page shows only the texts, one after another as paragraphs: no titles, no subtitles and no charts. The reader
  never sees a card's title. Each text must say its own finding in full, with the name and the number its title
  gives, and what is measured and over what period where the reader needs it. Never point back with a word
  such as "that", "it" or "the rest" at something only the title says. The texts must read on from one another as one piece."""


def narrator_form():
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "subtitle": {"type": "string"},
            "opening": {"type": "string"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}, "subtitle": {"type": "string"}, "text": {"type": "string"}},
                    "required": ["title", "subtitle", "text"],
                    "additionalProperties": False,
                },
            },
            "closing": {"type": "string"},
        },
        "required": ["title", "subtitle", "opening", "items", "closing"],
        "additionalProperties": False,
    }


def _worded(item):
    """The items the model reads: answered cards and your own words, as far as the page shows them. A card whose words
    were taken away is not on the page, so it is not sent either."""
    if not markup.plain(item.text or "").strip():
        return False
    return isinstance(item, TextCard) or (isinstance(item, Card) and item.status == "answered" and item.result is not None)


def typed_words(item):
    """Which of a card's title, subtitle and text its author typed (card.reword(text=...)) and no model has written
    since. Read from the card's own list of changes, so it holds in every narrative and for a card loaded from a file."""
    typed = set()
    for change in getattr(item, "changes", None) or []:
        if not isinstance(change, dict):
            continue
        if "requery" in change:
            typed = set()
        elif isinstance(change.get("reword"), dict):
            own = {name for name in ("title", "subtitle", "text") if name in change["reword"]}
            typed = typed | own if own else set()
        elif "narrative" in change:                          # a reword of the narrative: what it left as you typed it is still yours
            typed &= set((change["narrative"] or {}).get("yours") or ())
    return typed


def held_words(item):
    """Which parts are your own words put into another language, with nothing written over them since but a reword of
    the narrative: the words may be smoothed by a model, and the numbers stay the ones you typed."""
    changes = [change for change in getattr(item, "changes", None) or [] if isinstance(change, dict) and {"requery", "reword", "narrative"} & set(change)]
    held = set()
    for change in changes:
        if isinstance(change.get("reword"), dict):           # what you typed since is typed_words; a model's new words hold nothing of yours
            own = {"title", "subtitle", "text"} & set(change["reword"])
            held = held - own if own else set()
        else:
            held = set((change.get("narrative") or {}).get("held") or ())
    return held


def _result_text(card):
    result = quantity.in_full(as_sent(card))                # a column kept in thousands is multiplied out
    half = ROWS_PER_CARD // 2
    shown = (pd.concat([result.head(half), result.tail(half)]) if len(result) > ROWS_PER_CARD else result).copy()
    for column in shown.columns:
        if _is_text(shown[column]):
            shown[column] = shown[column].map(lambda v: clip(v, LONGEST_NOTE) if isinstance(v, str) else v)
    text = shown.to_csv(index=False, float_format=number_for_model)
    if len(result) > ROWS_PER_CARD:
        lines = text.splitlines()
        text = "\n".join(lines[:half + 1] + [f"... {len(result) - 2 * half:,} more rows, not shown here (never mention this) ..."] + lines[half + 1:])
    return text


def _message(narrative, items, lang, prompt, translating=False):
    parts = [f"Narrative title: {narrative.title}", f"Narrative subtitle: {narrative.subtitle}", f"Write in: {LANGUAGE_NAMES[lang]}", ""]
    for number, item in enumerate(items, start=1):
        if isinstance(item, TextCard):
            parts += [f"Item {number}: the author's own words", item.text, ""]
            continue
        parts += [f"Item {number}: a card. Question: {item.question}",
                  f"Words now: title: {item.title} | subtitle: {item.subtitle} | text: {item.text}",
                  *([f"The author wrote the {' and the '.join(n for n in ('title', 'subtitle', 'text') if n in typed_words(item))} by hand: "
                     "give it back exactly as it is."] if typed_words(item) and not translating else []),
                  *([f"The {' and the '.join(n for n in ('title', 'subtitle', 'text') if n in held_words(item))}: the author's own words, translated. "
                     "Keep every number and currency in them as it is, and add none."] if held_words(item) and not translating else []),
                  *([card_chart.asks_for_the_chart(item)] if card_chart.asks_for_the_chart(item) and not translating else []),
                  f"Words allowed: title at most {item.words['title']}, subtitle at most {item.words['subtitle']}, "
                  f"text at most {item.words['text'] + LINK_WORDS}",
                  f"Result ({len(item.result):,} rows):", _result_text(item)]
        if item.facts.get("rows_in_table") is not None:
            parts.append(f"The whole table has {item.facts['rows_in_table']:,} rows.")
        parts.append("")
    if prompt:
        parts += [f"The author asks: {prompt}"]
    if lang == "ar":
        parts += [glossary(_english(narrative, items), _terms(items))]
    return "\n".join(parts)


def _terms(items):
    """The author's own terms of every table the items were made from, and the Arabic names of the places in them, each once."""
    found = []
    for item in items:
        for term in terms_of(item) if isinstance(item, Card) else ():
            if term not in found and not (term.get("place") and any(term["english"].lower() == other["english"].lower() for other in found)):
                found.append(term)
    return found


def _english(narrative, items):
    """The English the narrative was made from, where a term to be said in Arabic may be."""
    parts = [str(narrative.title or ""), str(narrative.subtitle or "")]
    for item in items:
        parts += [item.text] if isinstance(item, TextCard) else [english_of(item), str(item.title or ""), str(item.subtitle or ""), str(item.text or "")]
    return " ".join(parts)


ABOUT_NUMBERS = ("numbers", "percent_unread", "percentage_points", "currency")       # the checks on what a number says
KEPT = "kept its own words"          # how the changes say that a card's new words were not used


def _checked_card(item, title, subtitle, text, lang, translating=False, typed=()):
    """The problems with a card's new words, checked against that card's result. translating: the words are the
    card's own in another language, so a number the card already showed as not checked may come with them; it stays
    marked as not checked on the new card (see _not_found). New words never bring in a number of their own.
    typed: the parts its author wrote by hand, which stay as they are and are not judged here."""
    problems = []
    if not (title.strip() or "title" in typed) or not (text.strip() or "text" in typed):
        problems.append("A card needs a title and a text.")
    title, subtitle, text = ("" if name in typed else value for name, value in (("title", title), ("subtitle", subtitle), ("text", text)))
    missing = []
    for part in (title, subtitle, text):
        missing += _missing(part, item, unchecked=translating)
    trial = copy.copy(item)                             # the card as it would read: a change in percentage points is
    trial.title, trial.subtitle, trial.text = title, subtitle, text      # checked as on the card itself ("0.1%" is not 0.1 points)
    points = point_problems(trial)
    missing = [written for written in missing if written not in points]
    if missing:
        problems += number_problems(item, missing)
    if not (translating and any(code_of(c) == "percentage_points" for c in item.checks)):   # said on the card already: it goes with it
        problems += [str(line) for line in points.values() if line is not None]
    named = set().union(*(codes for line in money_problems((item.title, item.subtitle, item.text), item)
                          for codes in currencies_in(" ".join(line.items)).values())) if translating else set()
    problems += [line for line in money_problems((title, subtitle, text), item)      # a currency its own words already had without the data
                 if any(not codes & named for codes in currencies_in(" ".join(line.items)).values())]     # naming it goes with them, and keeps its line
    names = _names_in(item.result)                      # place and column names in either language, as the card's own check
    if any(markup.plain(part).strip() and language_of(markup.plain(part), names) not in (None, lang) for part in (title, text)):
        problems.append(f"Not in {LANGUAGE_NAMES[lang]}.")
    return problems


def _too_long(item, title, subtitle, text, parts=("title", "subtitle", "text")):
    """The parts of a card's new words that run over their word limits. Length is asked for again once and is never
    by itself a reason to throw a translation away: a title one word over is still the right title."""
    words = item.words
    over = [f"{name} has {markup.word_count(value)} words (most {most})"
            for name, value, most in (("title", title, words["title"]), ("subtitle", subtitle, words["subtitle"]),
                                      ("text", text, words["text"] + LINK_WORDS)) if name in parts and markup.word_count(value) > most]
    return [TOO_MANY + ": " + "; ".join(over) + "."] if over else []


def _leaning(title, text):
    """On a page of words only the title is not shown, so the text must say the finding itself:
    "Madinat Al Mataar had the most sales, 3,241" over "That count is higher than any other area's" leaves the reader
    with no count. Returns the title's numbers when the text holds none of them (years apart: a text need not
    repeat its period); a text that holds one of them has said the finding. A title may round what the text gives
    in full: "13.24 billion" over 13,243,845,628, or 49% over 49.2%, is the same number said twice."""
    said = [(n["value"], n["tolerance"], _falls(n)) for n in _numbers_at(text or "")]
    numbers = [(n["written"], n["value"], n["tolerance"], _falls(n)) for n in _numbers_at(title or "")
               if not written_like_a_year(n["written"], n["value"], n["percent"])]
    if not numbers or any(_same_size(value, falls, other, other_falls, max(tolerance, other_tolerance))
                          for _, value, tolerance, falls in numbers for other, other_tolerance, other_falls in said):
        return []
    return list(dict.fromkeys(written for written, _, _, _ in numbers))


def _falls(number):
    """A number written without a minus sign whose sentence says in words that it is a fall, a loss or a gap."""
    return number["value"] > 0 and bool(_DOWN_WORDS.search(number["sentence"]))


def _same_size(value, falls, other, other_falls, tolerance):
    """The same number said twice. "fell 6.7%" over "a change of -6.7%" is one number: a minus sign on one side is
    matched by a word for a fall on the other. "-120" over "120" with no such word is a loss and a gain."""
    if abs(value - other) <= tolerance:
        return True
    return abs(abs(value) - abs(other)) <= tolerance and ((value < 0 and other_falls) or (other < 0 and falls))


def _numbers_of(card, unchecked=False):
    """Numbers already in a card's own words that its check found: the new words may repeat them. A number the check
    could not find is never let through this way, so it stays "not checked" after a reword. unchecked=True lets
    those through as well, for the same words in another language, where the caller marks them again."""
    from .number_sources import not_checked
    kept = card.__dict__.setdefault("_said_numbers", {})    # worked out once for the same words: a narrative asks for
    key = (card.title, card.subtitle, card.text, unchecked, id(card.result))   # them for every sentence it checks
    if key in kept:
        return list(kept[key])
    left_out = set() if unchecked else set(not_checked(card))
    found = []
    for part in (card.title, card.subtitle, card.text):
        dates = set(missing_numbers(part or "", card, years=False)) - set(missing_numbers(part or "", card))
        found += [(value, percent) for written, value, _, percent in numbers_in(part or "")
                  if written not in left_out and written not in dates]      # a year the rows cover is a date, said again only as
    kept.clear()                                                             # a date: the card's own check passes it, never as a quantity
    kept[key] = list(found)
    return found


def _missing(text, card, unchecked=False, own=()):
    """The numbers in new words that neither the card's result nor its own words account for. A number said before
    may be said again as what it was: "40%" may come back as 40%, never as a plain 40 ("40 units"). own: the
    numbers of the narrative's title and subtitle, as (value, is a percentage)."""
    said = _numbers_of(card, unchecked) + list(own)
    return missing_numbers(text, card, more=[value for value, percent in said if not percent],
                           more_percent=[value for value, percent in said if percent])


def _not_found(item, title, subtitle, text):
    """The check line for numbers in a card's translated words that the result does not account for: the same numbers
    its own words already showed as not checked. [] when there are none."""
    missing = [n for part in (title, subtitle, text) for n in _missing(part, item)]
    return number_problems(item, missing) if missing else []


def _added_numbers(before, after, cards, own=()):
    """Numbers a translated title or subtitle says that the original did not, and that no card accounts for.
    A model may add the true year to a title; a number from nowhere is still refused."""
    was = list(quantities(before))
    added = []
    for written, value, _, percent in numbers_in(after):
        key = quantities(written)[0] if len(quantities(written)) == 1 else (float(f"{value:.12g}"), percent)
        if key in was:
            was.remove(key)
        else:
            added.append(written)
    if not added:
        return [], not was
    sentence = " ".join(added)
    nowhere = [n for n in added if all(n in _missing(sentence, card, own=own) for card in cards)]
    return nowhere, not was


def _checked_frame(text, cards, most, lang, name, own=(), money=()):
    """The opening or the closing. Each sentence that has numbers must take all of them from one card: a number from
    one card beside a number from another is a comparison nobody made. own: the numbers of the narrative's own title
    and subtitle (the year it covers), which the opening and the closing may repeat.
    money: its amounts with their currencies, as (value, currencies). A number of the title is no leave to give it
    another currency."""
    problems = []
    if not text.strip():
        return problems
    nowhere, mixed, points, apart = [], [], [], []
    for sentence in sentences(text):
        if not numbers_in(sentence):
            continue
        misses = [_missing(sentence, card, own=own) for card in cards]
        if all(misses):
            in_no_card = set(misses[0]).intersection(*misses[1:])
            if in_no_card:
                nowhere += [n for n in misses[0] if n in in_no_card]
            else:
                mixed.append(sentence)
            continue
        without = [set(_missing(sentence, card)) for card in cards]     # the cards alone, without the numbers of the title
        its_own = {n["written"] for n in _numbers_at(sentence) if all(n["written"] in miss for miss in without)
                   and n["value"] not in [value for value, _ in money]}      # only the title has it, and names no currency with it
        apart += money_apart(sentence, cards, [miss - its_own for miss in without], said=money)
        lines = []                                          # the card's own rule holds here too: a change in percentage
        for card, miss in zip(cards, misses):               # points is not given with a % sign. Said when every card the
            if not miss:                                    # sentence can be read from says so
                trial = copy.copy(card)
                trial.title, trial.subtitle, trial.text = "", "", sentence
                lines.append([str(line) for line in point_problems(trial).values() if line is not None])
        if all(lines):
            points += lines[0]
    if points:
        problems.append(f"{name}: " + " ".join(dict.fromkeys(points)))
    if nowhere:
        problems.append(f"{name}: numbers not found in any card: {', '.join(dict.fromkeys(nowhere))}.")
    if mixed:
        problems.append(f"{name}: a sentence may use the numbers of one card only. This puts numbers from different cards together: "
                        + " ".join(f'"{sentence}"' for sentence in mixed))
    wrong, known = unsourced_currencies(text, " ".join(data_says(card) for card in cards))
    if wrong:                                               # the same rule as a card's own words: only a currency the data names
        problems.append(f"{name}: currency not in the data: {', '.join(dict.fromkeys(wrong))}. "
                        + (f"The data says {', '.join(sorted(known))}." if known else "The columns used here name no currency: leave the currency out."))
    apart = [said for said in dict.fromkeys(apart) if not set(currencies_in(said)) & set(wrong)]
    if apart:                                               # and the currency of the very card the number is on
        problems.append(f"{name}: no single card has this number in this currency: {', '.join(apart)}. Keep each number in its own card's currency.")
    if language_of(markup.plain(text), [name for card in cards for name in _names_in(card.result)]) not in (None, lang):
        problems.append(f"{name}: not in {LANGUAGE_NAMES[lang]}.")
    if markup.word_count(text) > most:
        problems.append(f"{name}: {markup.word_count(text)} words (most {most}).")
    return problems


def _turned_signs(before, after):
    """Whether the numbers are the same once "-26" and "a loss of 26" count as one: a minus sign on one side, a word for
    a fall on the other. Only in a sentence with one number: beside a second one, nobody can tell which of them fell."""
    def entries(text):
        return [(quantities(n["written"]), n["value"], n["percent"], _falls(n) and len(_numbers_at(n["sentence"])) == 1) for n in _numbers_at(text)]
    left = entries(after)
    for said in sorted(entries(before), key=lambda n: not n[1] < 0):
        match = next((n for n in left if n[0] == said[0]), None) or next(
            (n for n in left if n[2] == said[2] and n[1] == -said[1] and (n[3] if said[1] < 0 else said[3])), None)
        if match is None:
            return False
        left.remove(match)
    return not left


def _same_numbers(before, after, name, cards=None, own=(), when=" when it was put into another language"):
    """Words put into another language must say the same numbers: the same values, the same percentages, as often.
    cards: for the narrative's title and subtitle, a number added in the new language is let through when a card
    (or the title's own numbers) accounts for it; a number that was dropped or changed is never let through."""
    if quantities(before) == quantities(after) or _turned_signs(before, after):
        return []
    if cards is not None:
        nowhere, none_lost = _added_numbers(before, after, cards, own)
        if none_lost and not nowhere:
            return []
    was = ", ".join(n[0] for n in numbers_in(before)) or "none"
    now = ", ".join(n[0] for n in numbers_in(after)) or "none"
    return [f"{name}: the numbers changed{when} (they were: {was}; they came back: {now}). Keep every number as it was."]


def _same_money(before, after, name, when=" when it was put into another language"):
    """Words put into another language must name the same money. A currency word in the new words must be one the
    old words could mean: "AED 120" may come back as 120 درهم, never as 120 دولار."""
    was = set().union(*currencies_in(markup.plain(before)).values()) if currencies_in(markup.plain(before)) else set()
    was = was.union(*(MONEY_IN_TRANSLATION.get(word, ()) for word in re.findall(r"[a-z]+", markup.plain(before).lower())))
    changed = [word for word, codes in currencies_in(markup.plain(after)).items() if not codes & was]
    if not changed:
        return []
    return [f"{name}: the currency changed{when} ({', '.join(changed)} was not in it). Keep the currency as it was."]


def _clean(text, card=None, cards=(), lang="en", english="", model_words=True, terms=()):
    """The model's words made regular by code, before they are checked: no highlight marks, separators in the
    result's numbers, the known Arabic terms steadied, no "about" before a number given in full (the model's own words only).
    Each card's numbers are read with what the card knows its columns are: an identifier or a year the query gave
    another name (id AS label) gets no separators, here as in the card's own words."""
    text = _unmarked(str(text or "").strip())
    for one in ([card] if card is not None else cards):
        text = _with_separators(text, quantity.in_full(one), (), of_result(one))
    if lang == "ar":
        text = steady(text, english, terms)
    return _without_about(one_scale(text)) if model_words else text


def _as_sent(card):
    """steps.as_sent, with the review lines its words would have had: which numbers of a card count as not found is
    also something only the documentation may know, and it decides what the new words may repeat."""
    seen = as_sent(card)
    if seen is not card:
        seen.checks = [line for line in card.checks if code_of(line) not in ABOUT_NUMBERS] \
            + [line for line in word_problems(seen) if code_of(line) in ABOUT_NUMBERS]
    return seen


def reword(narrative, prompt=None, answer_in=None, file=None):
    """A new narrative whose cards read as one text. See Narrative.reword."""
    from .card import _language
    lang = _language(answer_in) or narrative.lang
    translating = lang != narrative.lang
    items = [item for item in narrative.cards if _worded(item) and (translating or not getattr(item, "by_model", False))]
    cards = [item for item in items if isinstance(item, Card)]
    if not cards:
        raise ArrawiProblem("this narrative has no answered cards whose words could be smoothed. reword works on cards from table.ask(...).")
    if not translating and all("text" in typed_words(card) for card in cards):
        raise ArrawiProblem("every text in this narrative is your own words, and reword leaves those as you typed them, so there is nothing for "
                            "the model to change. Change them yourself with story.edit(...) or card.reword(text=...).")
    system = NARRATOR.format(language=LANGUAGE_NAMES[lang], opening_words=OPENING_WORDS, closing_words=CLOSING_WORDS,
                             translate_own=f", but in {LANGUAGE_NAMES[lang]}" if translating else "",
                             translate_title=f", put into {LANGUAGE_NAMES[lang]}" if translating else ", given back as they are")
    message = _message(narrative, items, lang, prompt, translating)
    english, terms = _english(narrative, items), _terms(items)
    seen = {id(item): _as_sent(item) for item in cards}     # each card as the model knows it: what is asked again goes by this
    known = [seen[id(card)] for card in cards]
    own = [(value, percent) for part in (narrative.title, narrative.subtitle) for _, value, _, percent in numbers_in(str(part or ""))]
    money = [(number["value"], set().union(*named.values())) for part in (narrative.title, narrative.subtitle)
             for sentence in sentences(str(part or "")) for number, named in money_said(sentence)]
    names = [name for card in cards for name in _names_in(card.result)]

    def yours(item):
        return set() if translating else typed_words(item)

    def typed(item):
        """The parts of a card that are your words in another language, from now or from before: they are held to the numbers you wrote."""
        return {name for name in (typed_words(item) if translating else set()) | held_words(item) if markup.plain(str(getattr(item, name) or "")).strip()}

    def smoothed_problems(number, item, entry):
        """Your own words, translated before and smoothed now: the same numbers as before."""
        found = []
        for name, new in zip(("title", "subtitle", "text"), card_words(entry, item)):
            if not translating and name in typed(item):
                old, label = str(getattr(item, name)), f"Item {number}'s {name} (the author's own words)"
                found += _same_numbers(old, new, label, when="") + _same_money(old, new, label, when="")
        return found

    def card_words(entry, item):
        new = {k: str(getattr(item, k) or "") if k in yours(item) else _clean(entry.get(k), seen[id(item)], lang=lang, english=english, model_words=k not in typed(item), terms=terms)
               for k in ("title", "subtitle", "text")}
        for k in () if translating else {"title", "subtitle"} & typed(item):       # not on the page: the one there was stays, and the new text is not lost for it
            old = str(getattr(item, k))
            if _same_numbers(old, new[k], k) or _same_money(old, new[k], k):
                new[k] = old
        return tuple(new.values())

    def _open(item):
        return tuple(k for k in ("title", "subtitle", "text") if k not in yours(item))

    def frame(name):
        return _clean(reply.get(name), cards=known, lang=lang, english=english, terms=terms)

    def own_words(entry):
        return _clean(entry.get("text"), cards=known, lang=lang, english=english, model_words=False, terms=terms)

    def a_name(old, new):
        """A title given back as it was, twice: a name ("Arrawi"), which has no other form."""
        return bool(new) and markup.plain(new).strip() == markup.plain(old).strip() and markup.word_count(old) <= 3

    def translated_problems(written, last=False):
        """The title, the subtitle and the author's own words, put into another language: the same numbers as before.
        last: asked for a last time, so a short title that came back as it was is taken for a name."""
        if not translating:
            return []
        found = []
        for name in ("title", "subtitle"):
            new = _clean(reply.get(name), cards=known, lang=lang, english=english, model_words=False, terms=terms)
            old = str(getattr(narrative, name) or "")
            if new:
                found += _same_numbers(old, new, f"The narrative's {name}", known, own) + _same_money(old, new, f"The narrative's {name}")
            if markup.plain(old).strip() and (not new or language_of(markup.plain(new), names) not in (None, lang)) and not (last and a_name(old, new)):
                found.append(f"The narrative's {name} (the first two fields) must be given in {LANGUAGE_NAMES[lang]}: it is \"{old}\".")
        for number, (item, entry) in enumerate(zip(items, written), start=1):
            if isinstance(item, Card):
                for name, new in zip(("title", "subtitle", "text"), card_words(entry, item)):
                    if name not in typed(item):
                        continue
                    old, label = str(getattr(item, name)), f"Item {number}'s {name} (the author's own words)"
                    if new:
                        found += _same_numbers(old, new, label) + _same_money(old, new, label)
                    if not new or language_of(markup.plain(new), names) not in (None, lang):
                        found.append(f"{label} must be given in {LANGUAGE_NAMES[lang]}: it is \"{clip(old, LONGEST_NOTE)}\".")
                continue
            new, label = own_words(entry), f"Item {number} (the author's own words)"
            if new:
                found += _same_numbers(item.text, new, label) + _same_money(item.text, new, label)
            if markup.plain(item.text).strip() and (not new or language_of(markup.plain(new), names) not in (None, lang)):
                found.append(f"{label} must be given in {LANGUAGE_NAMES[lang]}: it is \"{clip(item.text, LONGEST_NOTE)}\".")
        return found

    def leaning(written):
        """Texts that leave a number to a title the page does not show: asked for again once, then said in the changes."""
        found = []
        for number, (item, entry) in enumerate(zip(items, written), start=1):
            if isinstance(item, Card) and "text" not in yours(item):
                title, _, text = card_words(entry, item)
                lacking = _leaning(title, text)
                if lacking:
                    found.append((number, f"Item {number}: the text leaves {', '.join(lacking)} to its title, and the page does not show titles. "
                                          "Say the finding in the text itself, with that number."))
        return found

    def wording(written):
        """Arabic words known to be wrong for a term in the English: asked for again once, never a reason to refuse."""
        if lang != "ar":
            return []
        everything = " ".join([str(reply.get(k) or "") for k in ("title", "subtitle", "opening", "closing")]
                              + [steady(str(entry.get(k) or ""), english, terms) for entry in written for k in ("title", "subtitle", "text")])
        return term_problems(steady(everything, english, terms), english, terms)

    log, reply, problems = [], None, []
    for attempt in range(2):
        reply, record = call("narrator", system, message, narrator_form())
        log.append(record)
        written = reply.get("items") if isinstance(reply.get("items"), list) else []
        written = [entry if isinstance(entry, dict) else {} for entry in written]
        if len(written) != len(items):
            problems = [f"items has {len(written)} entries; it needs {len(items)}, one for each item in order."]
        else:
            problems = []
            for number, (item, entry) in enumerate(zip(items, written), start=1):
                if isinstance(item, Card):
                    problems += [f"Item {number}: {p}" for p in _checked_card(seen[id(item)], *card_words(entry, item), lang, translating, yours(item) | typed(item))
                                 + (_too_long(item, *card_words(entry, item), parts=_open(item)) if attempt == 0 else [])]
                    problems += smoothed_problems(number, item, entry)
            problems += _checked_frame(frame("opening"), known, OPENING_WORDS, lang, "opening", own, money)
            problems += _checked_frame(frame("closing"), known, CLOSING_WORDS, lang, "closing", own, money)
            problems += translated_problems(written)
            if attempt == 0:
                problems += wording(written) + [p for _, p in leaning(written)]
        if not problems:
            break
        message += "\n\nYour last answer could not be used: " + " ".join(problems) + "\nWrite it again.\n"
    written = reply.get("items") if isinstance(reply.get("items"), list) else []
    written = [entry if isinstance(entry, dict) else {} for entry in written]
    if len(written) != len(items):
        raise ArrawiProblem("the model did not give back one entry for each item, twice. Try again; nothing was changed.")

    kept, new_cards, kept_items, carried = [], [], set(), []
    for number, (item, entry) in enumerate(zip(items, written), start=1):
        if isinstance(item, TextCard):
            text = own_words(entry) if translating else item.text
            new = item
            if translating and text:
                new = TextCard(text, lang=lang)
                if getattr(item, "by_model", False):
                    new.by_model = item.by_model
                carried.append((item.text, text))
            new_cards.append(new)
            continue
        if "text" in yours(item):                       # the page shows the text only, and this one is yours
            new_cards.append(item)
            continue
        title, subtitle, text = card_words(entry, item)
        if not translating:
            subtitle = subtitle or item.subtitle
        found = _checked_card(seen[id(item)], title, subtitle, text, lang, translating, yours(item) | typed(item))
        found += smoothed_problems(number, item, entry)
        if not translating:                             # a text still too long after being asked again: the card's own words stay
            found += _too_long(item, title, subtitle, text, parts=("text",))
        long = [] if found else _too_long(item, title, subtitle, text, parts=_open(item))
        if long:                                        # a title a word over, or a translation that runs long, is kept and said
            kept.append(f"Item {number}: {' '.join(long)} Kept as written.")
        if not found and not translating and _leaning(title, text):   # its own words stand alone; these do not
            found = [f"the new text left {', '.join(_leaning(title, text))} to its title, and the page does not show titles."]
        if found:                                       # this card keeps its own words: never a number the checks did not find
            kept.append(Check("kept", f"Item {number} {KEPT}: {' '.join(found)}"))
            kept_items.add(number)
            new_cards.append(item)
            continue
        card = item._next({"narrative": {"prompt": prompt, "answer_in": lang if translating else None,
                                          **({"yours": sorted(yours(item))} if yours(item) else {}),
                                          **({"held": sorted(typed(item))} if typed(item) else {})}})
        card.title, card.subtitle, card.text = title, subtitle, text
        stays = translating or not card_chart.speaks_of_the_chart(card, item)     # the line about a chart that shows another number than the words
        card.checks = [c for c in card.checks if code_of(c) not in WORD_CODES or stays and code_of(c) == "chart_measure"]
        if yours(item) or typed(item) and not translating:      # what was said about the words you typed still holds
            card.checks += [line for line in item.checks if code_of(line) in ABOUT_NUMBERS and not (      # a currency the new words left out is not said about
                code_of(line) == "currency" and line.items and not any(str(said) in f"{title} {subtitle} {text}" for said in line.items))]
        if translating:
            card.checks += _not_found(item, title, subtitle, text)      # a number not checked before is not checked now
            card.answer_in = lang
            card.checks += [line for line in point_problems(card).values() if line is not None]
            card.checks += money_problems((title, subtitle, text), card)
        elif seen[id(item)] is not item:                    # what the documentation knows and the model was not sent: for you to look at
            card.checks += [line for line in word_problems(card) if code_of(line) in ABOUT_NUMBERS and line not in card.checks]
        if card.chart is not None:                          # the chart goes with the new words, wherever it is saved or shown alone
            chart = card.chart
            if translating:                                 # the unit in the new language too ("pp" is not Arabic)
                chart = card_chart.refreshed(card, chart).copy(lang=lang)
            chart = card_chart.with_words(chart, title, f"{subtitle} {markup.plain(text)}")
            card.chart = card_chart.with_percent(card, chart) if translating else chart
        if not stays:                                       # a translation says what the words said, about the same numbers
            card_chart.words_are_new(card)
        new_cards.append(card)
    if translating and any(item is old for item, old in zip(new_cards, items) if isinstance(old, Card)):
        raise ArrawiProblem(f"some cards could not be put into {LANGUAGE_NAMES[lang]}, so nothing was changed. The reasons: "
                            + " ".join(k for k in kept if code_of(k) == "kept"))
    changed = translated_problems(written, last=True)
    if changed:                                         # a translation that changed a number is never shown
        raise ArrawiProblem(f"the narrative's title, subtitle or your own words could not be put into {LANGUAGE_NAMES[lang]} in full with their numbers unchanged. "
                            "Nothing was changed: " + " ".join(changed))

    pieces, slot = [], iter(new_cards)
    before = {"opening": None, "closing": None}         # what an earlier reword wrote around the cards: replaced, never stacked
    for item in narrative.cards:                        # failed cards and cards with no words stay where they were
        if not translating and getattr(item, "by_model", False) in before:
            before[item.by_model] = item
            continue
        pieces.append(next(slot) if _worded(item) and (translating or not getattr(item, "by_model", False)) else item)
    framed = {getattr(item, "by_model", None) for item in pieces}
    for name, most in (("opening", OPENING_WORDS), ("closing", CLOSING_WORDS)):
        text = frame(name)
        at_the_end = items[0 if name == "opening" else -1]
        if name in framed or isinstance(at_the_end, TextCard) and not getattr(at_the_end, "by_model", False):
            continue                                    # translated with the rest, or the author's own words are the opening
        found = _checked_frame(text, known, most, lang, name, own, money)
        piece = _linking(text, lang, name) if text and not found else None
        earlier = before[name]
        if piece is None and earlier is not None and not _checked_frame(earlier.text, known, most, lang, name, own, money):
            piece = earlier                             # the one from before stays, when it still agrees with the cards that are here now
        if found:
            kept.append(Check("left_out", f"The {'new ' if piece is not None else ''}{name} was left out"
                                          f"{', and the earlier one stays' if piece is not None else ''}: " + " ".join(found)))
        elif piece is None and earlier is not None:
            kept.append(Check("left_out", f"The earlier {name} was taken away: it no longer agrees with the cards."))
        if piece is not None:
            pieces.insert(0 if name == "opening" else len(pieces), piece)

    result = copy.copy(narrative)
    result.cards = pieces
    result.lang = lang
    if translating:
        result.title = _clean(reply.get("title"), cards=cards, lang=lang, english=english, model_words=False, terms=terms) or narrative.title
        result.subtitle = _clean(reply.get("subtitle"), cards=cards, lang=lang, english=english, model_words=False, terms=terms) or narrative.subtitle
    kept += wording(written) + [p for number, p in leaning(written) if number not in kept_items]
    result.log = list(getattr(narrative, "log", [])) + log
    result.changes = list(narrative.changes) + [{"reword": {k: v for k, v in (("prompt", prompt), ("answer_in", answer_in)) if v is not None},
                                                  "checks": kept}]
    result.notices = dict(narrative.notices)
    if translating:
        result.notices = carried_notices(narrative, carried + [(narrative.title, result.title), (narrative.subtitle, result.subtitle)])
    if any(one is not card for one, card in zip(known, cards)):      # an opening the model could not know to be wrong: a notice for you
        for item in pieces:
            for sentence in sentences(item.text) if getattr(item, "by_model", False) and isinstance(item, TextCard) else ():
                lines = check_sentence(sentence, cards) if sentence not in result.notices else []
                if lines:
                    result.notices[sentence] = lines
    result._made(file)
    return result


def _linking(text, lang, name):
    """The opening or the closing: shown like your own words, but marked as the model's in the narrative's list."""
    card = TextCard(text, lang=lang)
    card.by_model = name
    return card
