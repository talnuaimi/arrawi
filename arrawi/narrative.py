"""Narrative: the same cards as a dashboard, read from top to bottom like an article.

    arrawi.Narrative(
        title="Flats in Dubai, August to October 2026",
        subtitle="Where flats sold, and what they cost",
        source="Dubai Land Department",
        cards=[arrawi.TextCard("Three months of **registered sales**."), top_card, price_card, arrawi.TextCard("So ...")],
        file="flats-narrative.html",
    )

A narrative is one piece of text: the title, then each card's words as a paragraph, with your own linking text
(a TextCard) between them. The steps are make, look, edit, save: narrative.edit(...) changes words by hand, with no model,
and nothing is saved until narrative.save("flats-narrative.html") or file=. narrative.text gives the words as plain text,
to paste into an email.
A narrative has no charts. To give a story and its charts together, put both on a dashboard, the story as a TextCard.
"""
import html
from types import SimpleNamespace

from . import card_page, number_sources
from .card import Card, card_css
from .charts.chart import Chart
from .charts.layout import card_pixels
from .charts.page import css as chart_css, font_faces
from .charts.style import read_style
from .checks import language_of
from .dashboard import TextCard, finish_page, page_colours, page_file, page_language, write_page
from .markup import blocks, inline, plain, shown
from .model import ArrawiProblem

WORDS_ONLY = ("To give a story and its charts together, put them on a dashboard: arrawi.Dashboard(layout=\"A A B\", "
              "cards={\"A\": arrawi.TextCard(story.body), \"B\": card}).")
CHARTS_WERE_HERE = ("charts", "chart_size", "colour", "colours", "compact")        # what a narrative took while it could show charts


def _no_charts(old):
    """A narrative is words only. charts=True asked for charts, so it is refused; a setting of how a chart looks has
    nothing to work on, so it is left aside and said."""
    unknown = [name for name in old if name not in CHARTS_WERE_HERE]
    if unknown:
        raise ArrawiProblem(f"Narrative has no {unknown[0]}=. help(arrawi.Narrative) lists what it takes.")
    if old.get("charts"):
        raise ArrawiProblem(f"a narrative is words only, so it has no charts=. {WORDS_ONLY}")
    left = [f"{name}=" for name in old if name != "charts" and old[name] is not None]
    if left:
        print(f"Note: a narrative is words only, so {', '.join(left)} changed nothing.")


class Narrative:
    """Cards in reading order, as one page of words. It shows itself in a notebook;
    narrative.save("story.html") writes the file.

    title, subtitle   the one thing the page says, and one line under it
    source            the source line at the bottom (left out: the source= you gave the Table, with the date of the data)
    cards             the cards in the order the reader should meet them: [arrawi.TextCard("..."), card, card, ...];
                      a plain string becomes a TextCard
    file              left out, nothing is saved until you call save(); a name such as "story.html" saves the page as it is made
    workings          True puts "How this was worked out" under each answer, closed.
                      Left out or False: the page has none.
    show_sources      True puts a faint dotted line under each number that was traced to the result; pointing at the
                      number says where it comes from. Left out or False: the numbers are plain.
    lang              "en" or "ar"; left out, the language of the cards
    style             your own style file (see arrawi/charts/chart_style.yaml), or a few of its lines: style={"font": "Arial"}
    highlight_colour  the colour of ==highlighted== words
    """

    def __init__(self, title="", subtitle="", source="", cards=None, file=None, workings=None,
                 lang=None, style=None, highlight_colour=None, show_sources=None, **old):
        _no_charts(old)
        file = page_file(file, "narrative")
        self.cards = self._items(cards)
        self.title, self.subtitle, self.source = ("" if words is None else str(words) for words in (title, subtitle, source))
        for name, value in (("workings", workings), ("show_sources", show_sources)):
            if value is not None and not isinstance(value, bool):
                raise ArrawiProblem(f"{name}={value!r} is not understood. Use {name}=True or {name}=False.")
        self.workings, self.show_sources = bool(workings), bool(show_sources)
        self.style, _ = page_colours(read_style(style), [], None, highlight_colour, None)
        if lang is None:
            found = [c.lang for c in self.cards if c.lang]
            lang = language_of(f"{title} {subtitle}") or (max(set(found), key=found.count) if found else "en")
        self.lang = page_language(lang)
        self.source_given = bool(source)
        if not source:                                      # no source line given: the cards' own named source, if they agree
            self.source = self._own_source()
        self.changes = []                     # changes of the words (edit, reword) go here, so the author can compare and go back
        self.log = []                         # the model calls of narrative.reword, as on a card
        self.notices = {}                     # {sentence of your own words: what to look at in it}, from narrative.edit
        self.checked_against = []             # after edit(body=...): the cards the text came from, only to check numbers against
        self._left_out()
        self._made(file)

    @staticmethod
    def _items(cards):
        """The cards= list, looked at item by item."""
        if isinstance(cards, dict):
            raise ArrawiProblem("Narrative takes cards= as a list in reading order, for example cards=[intro, card_a, card_b]. "
                                "A dict with letters is for arrawi.Dashboard.")
        if not isinstance(cards, (list, tuple)) or not cards:
            raise ArrawiProblem("Narrative needs cards= : a list of cards in the order the reader should meet them, "
                                "for example cards=[arrawi.TextCard(\"...\"), card_a, card_b].")
        made = []
        for number, item in enumerate(cards, start=1):
            if isinstance(item, str):
                item = TextCard(item)
            if isinstance(item, Chart):
                raise ArrawiProblem(f"item {number} in cards= is a chart, and a narrative is words only. {WORDS_ONLY}")
            if not isinstance(item, (Card, TextCard)):
                raise ArrawiProblem(f"item {number} in cards= is not a card. Use a card from table.ask(...) or arrawi.TextCard(\"...\").")
            made.append(item)
        return made

    def _own_source(self):
        return card_page.page_source([c for c in self.cards if isinstance(c, Card)], self.lang)

    def _left_out(self):
        count = sum(not self._has_words(item) for item in self.cards)
        if count:
            print(f"Note: a narrative shows words only, so {count} item{'s' if count > 1 else ''} in cards= with no words "
                  f"(a question that could not be answered, or a card whose text is empty) {'are' if count > 1 else 'is'} left out.")

    def _made(self, file):
        finish_page(self, file, "narrative", "story")

    @property
    def checks(self):
        """What to look at in your own words, from narrative.edit: numbers that none of the narrative's results holds.
        The words of a card have their own, in card.checks."""
        from .narrative_edit import _loose_sentences
        on_page = dict.fromkeys(_loose_sentences(self)) if self.notices else {}
        return [line for sentence in on_page for line in self.notices.get(sentence, [])]

    def review(self, say=False):
        """What to look at before the page is shared: the cards on it, as they are now, whose numbers have a review
        line. Worked out afresh each time and kept in narrative.note; say=True prints it. The page itself never shows it."""
        from .narrative_edit import loose_words
        from .checks import sentences
        named = [(f"item {number}" + (f" \"{plain(item.title)}\"" if getattr(item, "title", "") else ""), item)
                 for number, item in enumerate(self.cards, 1) if isinstance(item, Card) and self._has_words(item)]
        for name, text in loose_words(self) if self.notices else ():
            named.append((name, SimpleNamespace(checks=[line for s in sentences(text) for line in self.notices.get(s, [])])))
        self.note = card_page.review_note(named, without=("chart_measure",))
        if say and self.note:
            print(self.note)
        return self.note

    def reword(self, prompt=None, answer_in=None, file=None, model=None):
        """A new narrative whose cards read as one text: an opening, links between the cards, less repetition and a
        closing. Words only: the queries and results stay as they are. One model call (two if the first
        answer fails the checks).

        narrative.reword()                         smooth the words
        narrative.reword(prompt="shorter, for a minister")   with your own wish for the words
        narrative.reword(answer_in="ar")           the whole narrative in Arabic (or "en"), your own words too

        Every number in the new words is checked against the card it belongs to. In the opening and the closing, a
        sentence may use the numbers of one card only. A card whose new words fail the checks keeps its own words,
        and narrative.changes says so. Words you typed (TextCards, and a card's title, subtitle or text given with
        card.reword) stay as you wrote them, though the model reads them. An opening and a closing it wrote before are
        replaced, not added to. With answer_in= the narrative is put into another language, your own words too; the
        title, the subtitle and your own words must then keep their numbers.
        The checks hold each number to its result. They do not read the sentence: a right number can still sit in
        a sentence that says the wrong thing about it, so read the new words before you publish them.
        This narrative stays as it is. Nothing is saved unless file= names a file: look first, then new.save("...").
        model: a model for this one rewording, in place of arrawi.use's."""
        from .model import chosen, using
        from .narrative_words import reword
        file = page_file(file, "narrative")                  # before any model is called
        with using(chosen({"model": model} if model is not None else {})):    # taken once, for the second try as well
            return reword(self, prompt=prompt, answer_in=answer_in, file=file)

    @staticmethod
    def _has_words(item):
        if isinstance(item, Card) and item.status in ("cannot answer", "failed"):
            return False
        return bool(plain(item.text or "").strip())

    @property
    def text(self):
        """The narrative as plain text, to paste into an email: the title, the subtitle, then each paragraph, with an
        empty line between them. Without marks such as ** and ==. See body for the text to edit."""
        parts = [shown(self.title), shown(self.subtitle)]
        parts += [shown(item.text, lines=isinstance(item, TextCard)) for item in self.cards if self._has_words(item)]
        return "\n\n".join(part.strip() for part in parts if part and part.strip())

    @property
    def body(self):
        """The paragraphs only, with their links and marks and without the title and the subtitle: copy it from
        print(story.body), change it, and give it back with story.edit(body=\"\"\"...\"\"\"). On a dashboard it is
        arrawi.TextCard(story.body)."""
        return "\n\n".join(str(item.text).strip() for item in self.cards if self._has_words(item))

    def edit(self, *, cards=None, body=None, title=None, subtitle=None, file=None):
        """Change the narrative by hand. It never calls a model. Returns a new narrative and leaves this one as it is.

        story.edit(cards=[intro, top_card.reword(text="..."), price_card])   change, move, add or take away items;
                                                 each card stays tied to its own result. Start from story.cards.
        story.edit(body=\"\"\"...\"\"\")               a whole new text in place of the old one. Copy the old one from
                                                 print(story.body). From then on the words are yours alone, tied to no result.
        story.edit(title="...", subtitle="...")  the headings only; "" takes one away

        New or changed words of your own are checked: a number that is in none of the narrative's results gets a notice
        (story.checks). A notice stops nothing. Nothing is saved unless file= names a file."""
        from .narrative_edit import edit
        return edit(self, cards=cards, body=body, title=title, subtitle=subtitle, file=file)

    def _piece(self, item):
        if not self._has_words(item):
            return ""
        direction = "rtl" if item.lang == "ar" else "ltr"
        if isinstance(item, TextCard):
            return f"<div class='ar-passage ar-own-words' dir='{direction}' lang='{item.lang}'>{blocks(item.text, item.lang)}</div>"
        text, table, script = inline(item.text, item.lang), "", ""      # the card's words as one paragraph, nothing else
        if self.show_sources:
            key = number_sources.new_key()
            text = number_sources.marked(text, item, key)
            script = number_sources.SCRIPT if "class='ar-n " in text else ""
            table = number_sources.result_table(item, key)
        workings = (table + card_page.workings_html(item, chart=False)) if self.workings else ""
        return f"<section class='ar-passage' dir='{direction}' lang='{item.lang}'><p>{text}</p>{script}{workings}</section>"

    def html(self):
        direction = "rtl" if self.lang == "ar" else "ltr"
        head = (f"<h1>{html.escape(self.title)}</h1>" if self.title else "") + \
               (f"<p class='ar-story-subtitle'>{html.escape(self.subtitle)}</p>" if self.subtitle else "")
        foot = f"<p class='ar-story-source'>{html.escape(self.source)}</p>" if self.source else ""
        pieces = "".join(self._piece(item) for item in self.cards)
        return f"<article class='ar-page ar-story' dir='{direction}' lang='{self.lang}'>{head}{pieces}{foot}</article>"

    def _css(self):
        style = self.style
        column, _ = card_pixels(style, (2, 1))
        body = style.px("card_subtitle_size") + 3
        return (chart_css(style) + card_css(style) + f"""
.ar-story {{ max-width: {column:.0f}px; font-size: {body}px; line-height: 1.6; }}
.ar-story h1 {{ font-size: 32px; line-height: 1.25; }}
.ar-story-subtitle {{ font-size: {body + 3}px; color: {style['muted_colour']}; margin: 0 0 12px 0; }}
.ar-story-source {{ font-size: 12px; color: {style['muted_colour']}; margin: 32px 0 0 0; border-top: 1px solid {style['border_colour']}; padding-top: 10px; }}
.ar-passage {{ margin: 14px 0 0 0; }}
.ar-passage p {{ margin: 0 0 10px 0; }}
.ar-own-words h3 {{ font-size: {style.px('card_title_size') + 4}px; margin: 0 0 6px 0; }}
.ar-own-words h4, .ar-own-words h5 {{ font-size: {body + 1}px; margin: 14px 0 4px 0; }}
.ar-own-words ul, .ar-own-words ol {{ margin: 0 0 10px 0; padding-inline-start: 22px; }}
.ar-own-words a {{ color: inherit; }}
.ar-story .ar-workings {{ margin: 4px 0 0 0; }}
""")

    def save(self, file):
        """Write the page to an .html file. Returns the name; narrative.file is the last file written."""
        return write_page(self, file, "narrative", self._page)

    def _page(self):
        direction = "rtl" if self.lang == "ar" else "ltr"
        return (f"<!DOCTYPE html><html lang='{self.lang}' dir='{direction}'><head><meta charset='utf-8'>"
                f"<meta name='viewport' content='width=device-width, initial-scale=1'><title>{html.escape(self.title or 'Narrative')}</title>"
                f"<style>{font_faces()}\nbody {{ margin: 0 16px; background: #FFFFFF; }}{self._css()}</style></head>"
                f"<body>{self.html()}</body></html>")

    def _repr_html_(self):
        from .charts.page import for_notebook
        return for_notebook(f"<style>{self._css()}</style>{self.html()}", self.style["font"])

    def __repr__(self):
        lines = [f"<Narrative: {self.title or 'no title'}>"]
        for number, item in enumerate(self.cards, start=1):
            kind = ("words by reword" if getattr(item, "by_model", False) else "your words") if isinstance(item, TextCard) else "card"
            name = getattr(item, "title", "") or getattr(item, "question", "") or getattr(item, "text", "")
            lines.append(f"  {number}. {kind}{'' if self._has_words(item) else ' (left out: words only)'}: {str(name)[:60]}")
        if self.checks:
            lines += ["Your own words:"] + [f"  - {c}" for c in self.checks]
        if self.changes and self.changes[-1].get("checks"):
            lines += ["Checks on the last reword:"] + [f"  - {c}" for c in self.changes[-1]["checks"]]
        return "\n".join(lines)
