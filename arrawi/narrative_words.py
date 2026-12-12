"""narrative.reword(): the words of a narrative's cards smoothed into one text by the model.

Words only: charts, queries and results stay as they are. Each card's new words are checked against that card's
result, like the card's own words; the opening and the closing against the results of all the cards. A card whose new
words fail the checks keeps its own words, and the narrative says so in its changes. Your own words (TextCards) are
given back as you wrote them, unless the narrative is put into another language.
"""
import copy

import pandas as pd

from . import markup
from .card import Card
from .checks import language_of, unsourced_numbers
from .dashboard import TextCard
from .model import ArrawiProblem, call
from .prompts import LANGUAGE_NAMES
from .steps import _asked_numbers, _is_text, _names_in, _unmarked, _with_separators, extra_numbers
from .table import LONGEST_NOTE, clip, number_for_model

OPENING_WORDS = 50
CLOSING_WORDS = 50
LINK_WORDS = 15            # room in each card's text for a link to the card before
ROWS_PER_CARD = 30         # rows of each card's result the model sees: the first 15 and the last 15

NARRATOR = """You edit a data narrative made with Arrawi. It is a list of items in reading order: cards (each with its
own words and the result its numbers come from) and the author's own words. You write in {language}.

Make the items read as one text:
- opening: one short paragraph, at most {opening_words} words, that says what the narrative looks at and what it finds.
  If the first item is the author's own words, they are the opening: give an empty opening.
- closing: one short paragraph, at most {closing_words} words, that draws the findings together. No new findings.
  If the last item is the author's own words, they are the closing: give an empty closing.
- items: one entry for every item, in the same order.
  - For a card: title is its finding as a headline (at most the words given for it); subtitle is what is measured;
    text says the finding in at most the words given for it, links to the item before where that helps, and does not
    repeat what an earlier item already said.
  - For the author's own words: give back title and subtitle empty and the text exactly as written{translate_own}.
- Use only numbers that are in a card's words or its result, or that follow from one card's result (a difference, a
  share, a total). Code checks every number, card by card.
- Never add a claim the cards do not support: no causes, no forecasts, no advice.
- Always write digits as 1, 2, 3, never as ١ ٢ ٣. Plain words: no marks such as ** or ==.
- Do not mention cards, charts, queries, tables or columns. Write for a reader who sees only the page.
- Arabic is Modern Standard Arabic."""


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
    """The items the model writes for: answered cards and your own words. Charts and failed cards are left as they are."""
    return isinstance(item, TextCard) or (isinstance(item, Card) and item.status == "answered" and item.result is not None)


def _result_text(card):
    result = card.result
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


def _message(narrative, items, lang, prompt):
    parts = [f"Narrative title: {narrative.title}", f"Narrative subtitle: {narrative.subtitle}", f"Write in: {LANGUAGE_NAMES[lang]}", ""]
    for number, item in enumerate(items, start=1):
        if isinstance(item, TextCard):
            parts += [f"Item {number}: the author's own words", item.text, ""]
            continue
        parts += [f"Item {number}: a card. Question: {item.question}",
                  f"Words now: title: {item.title} | subtitle: {item.subtitle} | text: {item.text}",
                  f"Words allowed: title at most {item.words['title']}, subtitle at most {item.words['subtitle']}, "
                  f"text at most {item.words['text'] + LINK_WORDS}",
                  f"Result ({len(item.result):,} rows):", _result_text(item)]
        if item.facts.get("rows_in_table") is not None:
            parts.append(f"The whole table has {item.facts['rows_in_table']:,} rows.")
        parts.append("")
    if prompt:
        parts += [f"The author asks: {prompt}"]
    return "\n".join(parts)


def _checked_card(item, title, subtitle, text, lang):
    """The problems with a card's new words, checked against that card's result."""
    problems = []
    extra = extra_numbers(item) + _numbers_of(item)
    asked = _asked_numbers(item)
    totals = [item.facts.get("rows_in_table"), item.facts.get("rows_used")]
    missing = []
    for part in (title, subtitle, text):
        missing += unsourced_numbers(part, item.result, extra + asked, counts=asked, totals=totals)
    if missing:
        problems.append("Numbers not found in the result: " + ", ".join(dict.fromkeys(missing)) + ".")
    names = _names_in(item.result)                      # place and column names in either language, as the card's own check
    if any(markup.plain(part).strip() and language_of(markup.plain(part), names) not in (None, lang) for part in (title, text)):
        problems.append(f"Not in {LANGUAGE_NAMES[lang]}.")
    words = item.words
    over = [f"{name} has {markup.word_count(value)} words (most {most})"
            for name, value, most in (("title", title, words["title"]), ("subtitle", subtitle, words["subtitle"]),
                                      ("text", text, words["text"] + LINK_WORDS)) if markup.word_count(value) > most]
    if over:
        problems.append("Too many words: " + "; ".join(over) + ".")
    if not title.strip() or not text.strip():
        problems.append("A card needs a title and a text.")
    return problems


def _numbers_of(card):
    """Numbers already in a card's own words that its check found: the new words may repeat them. A number the check
    could not find is never let through this way, so it stays "not checked" after a reword."""
    from .checks import numbers_in
    unchecked = set()
    for check in card.checks or []:
        if check.startswith("Numbers not found in the result: "):
            unchecked |= {n.strip() for n in check[len("Numbers not found in the result: "):].rstrip(".").split(", ")}
    return [value for part in (card.title, card.subtitle, card.text) for written, value, _, _ in numbers_in(part or "")
            if written not in unchecked]


def _checked_frame(text, cards, most, lang, name):
    """The opening or the closing: every number must come from one of the cards."""
    problems = []
    if not text.strip():
        return problems
    missing = None
    for card in cards:
        found = set(unsourced_numbers(text, card.result, extra_numbers(card) + _numbers_of(card),
                                      totals=[card.facts.get("rows_in_table"), card.facts.get("rows_used")]))
        missing = found if missing is None else missing & found
    if missing:
        problems.append(f"{name}: numbers not found in any card: {', '.join(sorted(missing))}.")
    if language_of(markup.plain(text), [name for card in cards for name in _names_in(card.result)]) not in (None, lang):
        problems.append(f"{name}: not in {LANGUAGE_NAMES[lang]}.")
    if markup.word_count(text) > most:
        problems.append(f"{name}: {markup.word_count(text)} words (most {most}).")
    return problems


def _clean(text, result=None):
    text = _unmarked(str(text or "").strip())
    return _with_separators(text, result, ()) if result is not None else text


def reword(narrative, prompt=None, answer_in=None, file=None):
    """A new narrative whose cards read as one text. See Narrative.reword."""
    from .card import _language
    lang = _language(answer_in) or narrative.lang
    translating = lang != narrative.lang
    items = [item for item in narrative.cards if _worded(item)]
    cards = [item for item in items if isinstance(item, Card)]
    if not cards:
        raise ArrawiProblem("this narrative has no answered cards whose words could be smoothed. reword works on cards from table.ask(...).")
    system = NARRATOR.format(language=LANGUAGE_NAMES[lang], opening_words=OPENING_WORDS, closing_words=CLOSING_WORDS,
                             translate_own=f", but in {LANGUAGE_NAMES[lang]}" if translating else "")
    message = _message(narrative, items, lang, prompt)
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
                    found = _checked_card(item, _clean(entry.get("title"), item.result), _clean(entry.get("subtitle"), item.result),
                                          _clean(entry.get("text"), item.result), lang)
                    problems += [f"Item {number}: {p}" for p in found]
            problems += _checked_frame(_clean(reply.get("opening")), cards, OPENING_WORDS, lang, "opening")
            problems += _checked_frame(_clean(reply.get("closing")), cards, CLOSING_WORDS, lang, "closing")
        if not problems:
            break
        message += "\n\nYour last answer could not be used: " + " ".join(problems) + "\nWrite it again.\n"
    written = reply.get("items") if isinstance(reply.get("items"), list) else []
    written = [entry if isinstance(entry, dict) else {} for entry in written]
    if len(written) != len(items):
        raise ArrawiProblem("the model did not give back one entry for each item, twice. Try again; nothing was changed.")

    kept, new_cards = [], []
    for number, (item, entry) in enumerate(zip(items, written), start=1):
        if isinstance(item, TextCard):
            text = _clean(entry.get("text")) if translating else item.text
            new_cards.append(TextCard(text, lang=lang) if translating and text else item)
            continue
        title, subtitle, text = (_clean(entry.get(k), item.result) for k in ("title", "subtitle", "text"))
        if not translating:
            subtitle = subtitle or item.subtitle
        found = _checked_card(item, title, subtitle, text, lang)
        if found:                                       # this card keeps its own words: never a number the checks did not find
            kept.append(f"Item {number} kept its own words: {' '.join(found)}")
            new_cards.append(item)
            continue
        card = item._next({"narrative": {"prompt": prompt, "answer_in": lang if translating else None}})
        card.title, card.subtitle, card.text = title, subtitle, text
        card.checks = [c for c in card.checks if not c.startswith(("Numbers not found", "Too many words", "The text is not in"))]
        if translating:
            card.answer_in = lang
            if card.chart is not None:
                card.chart = card.chart.copy(lang=lang)
        new_cards.append(card)
    if translating and any(item is old for item, old in zip(new_cards, items) if isinstance(old, Card)):
        raise ArrawiProblem(f"some cards could not be put into {LANGUAGE_NAMES[lang]} with every number found. "
                            "Nothing was changed: " + " ".join(kept))

    pieces, slot = [], iter(new_cards)
    for item in narrative.cards:                        # charts and failed cards stay where they were
        pieces.append(next(slot) if _worded(item) else item)
    opening, closing = _clean(reply.get("opening")), _clean(reply.get("closing"))
    frame_problems = _checked_frame(opening, cards, OPENING_WORDS, lang, "opening") + _checked_frame(closing, cards, CLOSING_WORDS, lang, "closing")
    if opening and not any(p.startswith("opening") for p in frame_problems):
        pieces.insert(0, _linking(opening, lang))
    elif opening:
        kept.append("The opening was left out: " + " ".join(p for p in frame_problems if p.startswith("opening")))
    if closing and not any(p.startswith("closing") for p in frame_problems):
        pieces.append(_linking(closing, lang))
    elif closing:
        kept.append("The closing was left out: " + " ".join(p for p in frame_problems if p.startswith("closing")))

    result = copy.copy(narrative)
    result.cards = pieces
    result.lang = lang
    if translating:
        result.title = _clean(reply.get("title")) or narrative.title
        result.subtitle = _clean(reply.get("subtitle")) or narrative.subtitle
    result.log = list(getattr(narrative, "log", [])) + log
    result.changes = list(narrative.changes) + [{"reword": {k: v for k, v in (("prompt", prompt), ("answer_in", answer_in)) if v is not None},
                                                  "checks": kept}]
    result.file = file or (_next_file(narrative.file) if narrative.file else None)
    if result.file:
        result.save(result.file)
        print(f"Narrative written to {result.file}.")
    return result


def _linking(text, lang):
    """The opening or the closing: shown like your own words, but marked as the model's in the narrative's list."""
    card = TextCard(text, lang=lang)
    card.by_model = True
    return card


def _next_file(file):
    stem, dot, ending = str(file).rpartition(".")
    return f"{stem}-reworded.{ending}" if dot else f"{file}-reworded"
