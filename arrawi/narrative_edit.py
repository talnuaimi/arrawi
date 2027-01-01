"""narrative.edit(): your own changes to a narrative, by hand. No model is ever called here.

    story = story.edit(cards=[intro, top_card.reword(text="Al Waha led with 420 flats."), price_card])
    story = story.edit(body='''Three months of registered sales.

    Al Waha led with 420 flats.''')
    story = story.edit(title="Flats in Dubai", subtitle="August to October 2026")

cards= keeps every card tied to its own result. body= is a whole new text: from then on the words are yours alone and
belong to no card, also the sentences that stayed the same. Two cards can say the same sentence about two places, so
nothing is guessed about which paragraph came from which card.

What is checked. A card's words are checked against that card, as always. Words that belong to no card (a TextCard, the
title, the subtitle, a new body) are checked when they are new or changed: a number that none of the narrative's results
holds, and a currency that does not belong to that number, get a notice. A notice stops nothing and changes no word,
and no notice does not mean that a sentence is right: a right number can stand in a wrong sentence.
"""
import copy
import re
import textwrap

from . import markup
from .card import Card
from .checks import Check, _numbers_at, _years_said, code_of, currencies_in, money_said, normalise_digits, sentences, unsourced_currencies
from .dashboard import TextCard, page_file
from .kinds import FIRST_YEAR, LAST_YEAR
from .model import ArrawiProblem
from .words import WORDS
from .steps import _in_another_currency, data_says, missing_numbers, told

MONTHS = WORDS["months"]["en_short"]
NOT_CHECKED = "Not checked: this narrative has no results."
OWN_NOW = ("The words are now your own: they are no longer tied to the results they came from. "
           "To change one card and keep it tied to its result, use story.edit(cards=[...]).")


def _tidy(text):
    """What a paste changes without anyone meaning it: line endings, an indent every line shares, empty lines around it."""
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    first, newline, rest = text.partition("\n")              # a text that starts right after the quotes has no indent on its first line
    if newline and first.strip() and not first[:1].isspace():
        text = first + newline + textwrap.dedent(rest)
    else:
        text = textwrap.dedent(text)
    lines = [line.rstrip() if not line.strip() else line for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def edit(story, cards=None, body=None, title=None, subtitle=None, file=None):
    """See Narrative.edit."""
    if cards is not None and body is not None:
        raise ArrawiProblem("edit takes cards= (the items, each tied to its own result) or body= (a whole new text), not both.")
    if cards is None and body is None and title is None and subtitle is None:
        raise ArrawiProblem("there is nothing to change. edit takes cards=, body=, title= or subtitle=.")
    for name, value in (("body", body), ("title", title), ("subtitle", subtitle)):
        if value is not None and not isinstance(value, str):
            raise ArrawiProblem(f"{name}= takes text, not {value!r}." + (" The items of a narrative go in cards=." if name == "body" else ""))
    file = page_file(file, "narrative")
    result = copy.copy(story)
    result.cards, result.changes, result.log = list(story.cards), list(story.changes), list(story.log)
    result.file, result.checked_against = None, list(story.checked_against)
    change = {}
    replaced = False
    if cards is not None:
        result.cards = result._items(cards)
        change["cards"] = len(result.cards)
        if not story.source_given:
            result.source = result._own_source()
    elif body is not None:
        if not markup.plain(body).strip():
            raise ArrawiProblem("body= is empty. A narrative needs words; to take one item away, leave it out of cards=.")
        replaced = _tidy(body) != _tidy(story.body)
        if replaced:
            _refuse_a_loss(story)
            result.checked_against = _answers(story) or list(story.checked_against)
            result.cards = [TextCard(part) for part in re.split(r"\n[ \t]*\n", _tidy(body)) if part.strip()]
            change["body"] = body
    for name, value in (("title", title), ("subtitle", subtitle)):
        if value is not None:
            setattr(result, name, value.strip())
            change[name] = value.strip()
    result.changes.append({"edit": change, "before": {"title": story.title, "subtitle": story.subtitle, "body": story.body}})
    result.notices, unchecked = _notices(story, result)
    if replaced:
        print(OWN_NOW)
    for line in result.checks:
        print(line)
    if unchecked:
        print(NOT_CHECKED)
    result._left_out()
    result._made(file)
    return result


def _refuse_a_loss(story):
    """A whole new text cannot carry what belongs to the items it replaces: refused with what would go, by name."""
    lost = []
    if story.workings and _answers(story):
        lost.append("the workings under each answer (workings=True)")
    if story.show_sources and _answers(story):
        lost.append("the lines that show where each number comes from (show_sources=True)")
    hidden = [number for number, item in enumerate(story.cards, 1) if not story._has_words(item)]
    if hidden:
        lost.append(f"item{'s' if len(hidden) > 1 else ''} {', '.join(map(str, hidden))}, which the page does not show")
    if lost:
        raise ArrawiProblem(f"a new body= would lose {' and '.join(lost)}. Change the words of one item instead and give the list again: "
                            "story.edit(cards=[...]). print(story) lists the items, and story.cards holds them.")


def _answers(story):
    """The answered cards whose words are on the page."""
    return [item for item in story.cards if isinstance(item, Card) and story._has_words(item) and item.result is not None]


def loose_words(story):
    """[(what it is called, its text)] for the words on the page that belong to no card."""
    found = [("the title", story.title), ("the subtitle", story.subtitle)]
    found += [(f"item {number}", item.text) for number, item in enumerate(story.cards, 1) if isinstance(item, TextCard)]
    return [(name, str(text)) for name, text in found if str(text or "").strip()]


def _loose_sentences(story):
    return [sentence for _, text in loose_words(story) for sentence in sentences(text)]


def _stands_in(item, text):
    """The item is in the text, and a number is there by itself: 5 is not in "15" or "5.2"."""
    if not re.search(r"\d", item):
        return item in text
    return re.search(rf"(?<![\d.,]){re.escape(item)}(?!\d|[.,]\d)", text) is not None


# A year by itself, as a heading ends: "2026", "Flats in Dubai, 2026", "Aug 2026".
_HEADING_YEAR = re.compile(r"(?:^|[,،:(]\s*|\b(?:" + "|".join(MONTHS) + r")\.?\s+)((?:19|20)\d\d)\)?[.]?\s*$", re.I)


def _holds_years(card):
    """Whether a result has anything written like a year, in a number, a date or a text."""
    known = told(card) or {}
    if any(known.get(key) for key in ("years", "year_columns", "date_spans")):
        return True
    return any(re.search(r"(?<![\d.,])(19|20)\d\d(?!\d|[.,]\d)", str(value)) for column in card.result.columns
               for value in [column, *card.result[column].dropna().unique()[:2000]])


def _card_sentences(story):
    """{sentence: the notices its card has about it} for the cards' words on the page."""
    found = {}
    for card in _answers(story):
        about = [line for line in card.checks or [] if code_of(line) in ("numbers", "percent_unread", "percentage_points", "currency")]
        if any(not getattr(line, "items", None) for line in about):
            continue                                         # a card saved by 0.1.4 does not say which words a line is about: looked at afresh
        for sentence in sentences(card.text):
            written = normalise_digits(sentence)
            lines = [Check(code_of(line), str(line), line.items) for line in about
                     if any(_stands_in(str(item), written) for item in line.items[:1 if code_of(line) == "percentage_points" else None])]
            found.setdefault(sentence, []).extend(lines)
    return found


def _notices(before, after):
    """({sentence: [its notices]}, whether numbers were left unchecked because there is no result to check with).

    A sentence that was there before is not asked again about what it said then: you have seen it. It is looked at when
    the results have changed, for a number that one of the results before held and none of those left does."""
    cards, earlier = _answers(after) or after.checked_against, _answers(before) or before.checked_against
    fewer = bool({id(card.result) for card in earlier} - {id(card.result) for card in cards})
    said, on_cards = set(_loose_sentences(before)), _card_sentences(before)
    kept, unchecked = {}, False
    for sentence in dict.fromkeys(_loose_sentences(after)):
        noticed = before.notices.get(sentence)
        if noticed and not cards:
            kept[sentence] = noticed
            continue
        if not noticed and (sentence in said or sentence in on_cards):      # yours already, or a card's own sentence that is yours now:
            lines = on_cards.get(sentence) or [] if sentence not in said else []      # what its card said goes with it
            if fewer:
                lines = lines + _lost(sentence, earlier, cards, {item for line in lines for item in line.items or []})
            if lines:
                kept[sentence] = lines
            continue
        if not cards:
            unchecked = unchecked or bool(_numbers_at(sentence))
            continue
        found = check_sentence(sentence, cards)
        if found:
            kept[sentence] = found
    return kept, unchecked


def _lost(sentence, earlier, cards, said=()):
    """The notices for what a sentence says that the results before accounted for and the results now do not."""
    then = {item for line in check_sentence(sentence, earlier, all_years=True) for item in line.items} | set(said)
    return check_sentence(sentence, cards, without=then)


def money_apart(sentence, cards, missing=None, but=(), said=()):
    """["GBP 70"]: the numbers written with a currency that no one of these cards holds in that currency. A number of
    one card in the currency of another is a price nobody gave. missing: for each card, the numbers it does not hold;
    left out, every card is taken to hold them all. but: currency words that are said about already. said:
    [(value, currencies)] of amounts that may be repeated as they are."""
    amounts, found = money_said(sentence), []
    if not amounts:
        return found
    missing = missing if missing is not None else [set() for _ in cards]
    named = [set().union(*currencies_in(data_says(card)).values()) for card in cards]
    swapped = [set(_in_another_currency(sentence, card)) for card in cards]      # a card that has both currencies, and this number in the other one
    for number, money in amounts:
        codes = set().union(*money.values())
        if any(value == number["value"] and codes & named_there for value, named_there in said):
            continue
        said_as = f"{next(iter(money))} {number['written']}"
        if not set(money) & set(but) and not any(codes & names for names, misses, wrong in zip(named, missing, swapped)
                                                 if number["written"] not in misses and said_as not in wrong):
            found.append(said_as)
    return found


def check_sentence(sentence, cards, without=(), all_years=False):
    """The notices for one sentence that belongs to no card, against the results of these cards: a number none of them
    holds, and a number written with a currency that no card holding that number names. without: what is not said.
    all_years: a year counts as not found also where no result holds years to check it with."""
    numbers = _numbers_at(sentence)
    missing = [set(missing_numbers(sentence, card)) for card in cards]
    dates = set()                                            # "August to October 2026" over results that hold no years at all: nothing to check with
    if not all_years and cards and not any(_holds_years(card) for card in cards):
        dates = {numbers[i]["written"] for i in _years_said(numbers, set(range(FIRST_YEAR, LAST_YEAR + 1)))}
        dates |= set(_HEADING_YEAR.findall(normalise_digits(sentence)))
    nowhere = list(dict.fromkeys(n["written"] for n in numbers if n["written"] not in dates and all(n["written"] in misses for misses in missing)))
    wrong, _ = unsourced_currencies(sentence, " ".join(data_says(card) for card in cards))
    beside = [said for said in money_apart(sentence, cards, missing, but=wrong) if not any(said.endswith(f" {number}") for number in nowhere)]
    nowhere, wrong, beside = ([item for item in dict.fromkeys(items) if item not in without] for items in (nowhere, wrong, beside))
    notices = []
    if nowhere:
        many = len(nowhere) > 1
        notices.append(Check("numbers", f"Review {', '.join(nowhere)}: {'these numbers were' if many else 'this number was'} not found in this narrative's results.", nowhere))
    if wrong:
        notices.append(Check("currency", f"Review {', '.join(wrong)}: this currency is not named in this narrative's results.", wrong))
    if beside:
        notices.append(Check("currency", f"Review {', '.join(beside)}: no single result has this number in this currency.", beside))
    return notices


def carried_notices(before, pairs):
    """The notices of words that were put into another language: pairs is [(the old text, the new text)]. A number that
    could not be found before is the same number after, and a currency the results do not name is the same currency
    under another word, so the sentence that now holds it keeps the notice. A notice is never lost on the way: one
    whose number or currency is not recognised in the new words stays with their first sentence."""
    kept = {}
    for old, new in pairs:
        lines = [line for sentence in sentences(old or "") for line in before.notices.get(sentence, [])]
        into = sentences(new or "")
        for line in lines if into else ():
            items = [str(item) for item in line.items or []]
            homes = [sentence for sentence in into if any(_says(sentence, item) for item in items)] or into[:1]
            for sentence in homes:
                kept.setdefault(sentence, []).append(line)
    return kept


def _says(sentence, item):
    """Whether a sentence says what a notice is about: its number, its currency under any name, or both together."""
    values = {n["value"] for n in _numbers_at(item)}
    codes = [codes for codes in currencies_in(item).values()]
    if values and not values & {n["value"] for n in _numbers_at(sentence)}:
        return False
    said = set().union(*currencies_in(markup.plain(sentence)).values()) if currencies_in(markup.plain(sentence)) else set()
    return bool(values or codes) and (not codes or any(code & said for code in codes))
