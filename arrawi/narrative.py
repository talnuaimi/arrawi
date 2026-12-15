"""Narrative: the same cards as a dashboard, read from top to bottom like an article.

    arrawi.Narrative(
        title="Flats in Dubai, August to October 2026",
        subtitle="Where flats sold, and what they cost",
        source="Dubai Land Department",
        cards=[arrawi.TextCard("Three months of **registered sales**."), top_card, price_card, arrawi.TextCard("So ...")],
        file="flats-narrative.html",
    )

A narrative is one piece of text: the title, then each card's words as a paragraph, with your own linking text
(a TextCard) between them. narrative.text gives the same words as plain text, to paste into an email or to put on a
dashboard with arrawi.TextCard(narrative.text).
charts=True shows the cards in full instead: each card's title as a heading, its subtitle, its chart under its words
(a number sits beside them) and "How this was worked out" one click away.
"""
import html
import os

from . import files, number_sources
from .card import LABELS, Card, card_css
from .charts.chart import Chart
from .charts.layout import card_pixels, card_size
from .charts.page import css as chart_css, font_faces
from .charts.style import read_style
from .checks import language_of
from .dashboard import TextCard, page_colours, page_numbers, web_page_name
from .markup import blocks, inline, plain
from .model import ArrawiProblem

SMALL_CHARTS = ("number", "date_range")         # these sit beside the words; every other chart sits under them


def _plain_chart(chart, size):
    """The chart at the narrative's size, with no room kept for a title: the heading is above it, in the text."""
    return chart.copy(size=size, title="", subtitle="")


class Narrative:
    """Cards in reading order, as one page of words (and, with charts=True, charts). Writes the HTML file when it is made,
    and shows itself in a notebook.

    title, subtitle   the one thing the page says, and one line under it
    source            the source line at the bottom (left out: the source= you gave the Table, with the date of the data)
    cards             the cards in the order the reader should meet them: [arrawi.TextCard("..."), card, card, ...];
                      a plain string becomes a TextCard
    file              the HTML file to write (None: do not write a file)
    charts            False (the default): one piece of text, each card's words as a paragraph. No card headings,
                      subtitles, charts or workings. True: each card in full, with its heading, subtitle and chart.
    chart_size        how big each chart is drawn, on the dashboard's grid: (2, 1) is two units across and one down
    workings          True puts "How this was worked out" under each answer, closed; False leaves it out.
                      Left out: shown with charts=True, left out of the words-only page.
    show_sources      True puts a faint dotted line under each number that was traced to the result; pointing at the
                      number says where it comes from. False leaves the numbers plain.
                      Left out: shown with charts=True, left out of the words-only page.
    lang              "en" or "ar"; left out, the language of the cards
    style             your own style file (see arrawi/charts/chart_style.yaml), or a few of its lines: style={"font": "Arial"}
    colour            one colour for the bars, lines and points of every chart on the page, such as "teal" or "#0072B2"
    highlight_colour  the colour of what each chart highlights, and of ==highlighted== words
    colours           a colour for each name on every chart, such as {"Ready": "teal", "Off-plan": "orange"}, or a list
                      of colours used in order. A card's own colours, set with card.redraw(...), win.
    compact           True writes the numbers on every chart short (19.6K, 1.2M); False writes them in full (19,551).
                      A card's own choice, set with card.redraw(compact=...), wins.
    """

    def __init__(self, title="", subtitle="", source="", cards=None, file="narrative.html", chart_size=(2, 1), workings=None,
                 lang=None, style=None, colour=None, highlight_colour=None, colours=None, compact=None, charts=False, show_sources=None):
        if isinstance(cards, dict):
            raise ArrawiProblem("Narrative takes cards= as a list in reading order, for example cards=[intro, card_a, card_b]. "
                                "A dict with letters is for arrawi.Dashboard.")
        if not isinstance(cards, (list, tuple)) or not cards:
            raise ArrawiProblem("Narrative needs cards= : a list of cards in the order the reader should meet them, "
                                "for example cards=[arrawi.TextCard(\"...\"), card_a, card_b].")
        self.cards = []
        for number, item in enumerate(cards, start=1):
            if isinstance(item, str):
                item = TextCard(item)
            if not isinstance(item, (Card, TextCard, Chart)):
                raise ArrawiProblem(f"item {number} in cards= is not a card. Use a card from table.ask(...), a chart, or arrawi.TextCard(\"...\").")
            self.cards.append(item)
        self.title, self.subtitle, self.source = title, subtitle, source
        self.chart_size = card_size(chart_size)
        if not 1 <= self.chart_size[0] <= 3:
            raise ArrawiProblem(f"chart_size={chart_size!r} is too wide for a narrative. Use 1, 2 or 3 units across, for example (2, 1).")
        if not isinstance(charts, bool):
            raise ArrawiProblem(f"charts={charts!r} is not understood. Use charts=True to show the charts, or leave it out for words only.")
        self.charts = charts
        self.workings = charts if workings is None else bool(workings)
        if show_sources is not None and not isinstance(show_sources, bool):
            raise ArrawiProblem(f"show_sources={show_sources!r} is not understood. Use show_sources=True or show_sources=False.")
        self.show_sources = charts if show_sources is None else show_sources
        self.style, self.cards = page_colours(read_style(style), self.cards, colour, highlight_colour, colours)
        self.cards = page_numbers(self.cards, compact)
        if lang is None:
            found = [getattr(c, "lang", None) or getattr(getattr(c, "plan", None), "lang", None) for c in self.cards]
            found = [f for f in found if f]
            lang = language_of(f"{title} {subtitle}") or (max(set(found), key=found.count) if found else "en")
        self.lang = "ar" if lang == "ar" else "en"
        if not source:                                      # no source line given: the cards' own named source, if they agree
            from .card_page import page_source
            self.source = page_source([c for c in self.cards if isinstance(c, Card)], self.lang)
        self.file = file
        self.changes = []                     # word changes (narrative.reword) go here, so the author can compare and go back
        self.log = []                         # the model calls of narrative.reword, as on a card
        left_out = sum(not self._has_words(item) for item in self.cards)
        if left_out and not self.charts:
            print(f"Note: a narrative shows words only, so {left_out} item{'s' if left_out > 1 else ''} in cards= with no words "
                  f"(a chart on its own, or a question that could not be answered) {'are' if left_out > 1 else 'is'} left out. "
                  "Add charts=True to show everything.")
        if file:
            self.save(file)
            print(f"Narrative written to {file}.")
        else:
            self.review(say=True)                           # no file yet: said now, and again whenever the page is saved

    def review(self, say=False):
        """What to look at before the page is shared: the cards on it, as they are now, whose numbers have a review
        line. Worked out afresh each time and kept in narrative.note; say=True prints it. The note says truly whether
        this page shows the review notes (with workings=True they are in "How this was worked out") or leaves them out."""
        from .card_page import review_note
        self.note = review_note([(f"item {number}" + (f" \"{plain(item.title)}\"" if getattr(item, "title", "") else ""), item)
                                 for number, item in enumerate(self.cards, 1) if self._has_words(item) or self.charts],
                                workings=bool(self.workings))
        if say and self.note:
            print(self.note)
        return self.note

    def reword(self, prompt=None, answer_in=None, file=None, model=None):
        """A new narrative whose cards read as one text: an opening, links between the cards, less repetition and a
        closing. Words only: the charts, queries and results stay as they are. One model call (two if the first
        answer fails the checks).

        narrative.reword()                         smooth the words
        narrative.reword(prompt="shorter, for a minister")   with your own wish for the words
        narrative.reword(answer_in="ar")           the whole narrative in Arabic (or "en"), your own words too

        Every number in the new words is checked against the card it belongs to. In the opening and the closing, a
        sentence may use the numbers of one card only. A card whose new words fail the checks keeps its own words,
        and narrative.changes says so. Your own words (TextCards) stay as you wrote them, unless answer_in= puts the
        narrative into another language; then the title, the subtitle and your own words must keep their numbers.
        The checks hold each number to its result. They do not read the sentence: a right number can still sit in
        a sentence that says the wrong thing about it, so read the new words before you publish them.
        This narrative stays as it is. file: where to write the new one (left out: this file's name with -reworded).
        model: a model for this one rewording, in place of arrawi.use's."""
        from .model import chosen, using
        from .narrative_words import reword
        with using(chosen({"model": model} if model is not None else {})):    # taken once, for the second try as well
            return reword(self, prompt=prompt, answer_in=answer_in, file=file)

    @staticmethod
    def _has_words(item):
        return isinstance(item, TextCard) or (isinstance(item, Card) and item.status not in ("cannot answer", "failed") and bool(item.text))

    @property
    def text(self):
        """The narrative as plain text: the title, the subtitle, then each paragraph, with an empty line between them.
        Paste it into an email, or put it on a dashboard with arrawi.TextCard(narrative.text)."""
        from .markup import plain
        parts = [self.title, self.subtitle]
        for item in self.cards:
            if self._has_words(item):
                parts.append(plain(item.text) if isinstance(item, TextCard) else str(item.text))
        return "\n\n".join(part.strip() for part in parts if part and part.strip())

    def _figure(self, chart, small=False):
        size = (1, 1) if small else self.chart_size
        chart = _plain_chart(chart, size)
        width, height = card_pixels(self.style, size)
        notes = "".join(f"<p class='ar-note'>{html.escape(n.replace(chr(8207), ''))}</p>" for n in chart.plan.notes
                        if not n.startswith("Chosen from task"))
        height = "auto" if small else f"{height:.0f}px"         # a number needs no more room than its own lines
        return (f"<figure class='ar-card ar-figure' style='width:{width:.0f}px;height:{height}'>"
                f"{chart.key_html()}{chart.body}{notes}</figure>")

    def _piece(self, item):
        if isinstance(item, TextCard):
            direction = "rtl" if item.lang == "ar" else "ltr"
            return f"<div class='ar-passage ar-own-words' dir='{direction}' lang='{item.lang}'>{blocks(item.text, item.lang)}</div>"
        if isinstance(item, Chart):
            if not self.charts:
                return ""
            lang = item.plan.lang
            heading = f"<h2>{html.escape(item.title)}</h2>" if item.title else ""
            words = f"<p class='ar-lede'>{html.escape(item.subtitle)}</p>" if item.subtitle else ""
            small = item.plan.chart_type in SMALL_CHARTS
            return self._passage(lang, heading, words, self._figure(item, small), small, "")
        lang = item.lang
        labels = LABELS[lang]
        if not self.charts:                                 # words only: the card's words as one paragraph, nothing else
            if not self._has_words(item):
                return ""
            text, table, script = inline(item.text, lang), "", ""
            if self.show_sources:
                key = number_sources.new_key()
                text = number_sources.marked(text, item, key)
                script = number_sources.SCRIPT if "class='ar-n " in text else ""
                table = number_sources.result_table(item, key)
            workings = (table + item.workings_html()) if self.workings else ""
            return self._passage(lang, "", f"<p>{text}</p>{script}", "", False, workings)
        if item.status in ("cannot answer", "failed"):
            heading = f"<h2>{html.escape(labels['cannot'] if item.status == 'cannot answer' else labels['failed'])}</h2>"
            words = f"<p class='ar-lede'>{html.escape(item.question)}</p><p>{inline(item.reason, lang)}</p>"
            if item.missing_columns:
                words += f"<p><strong>{labels['missing']}:</strong> {html.escape(', '.join(item.missing_columns))}</p>"
            return self._passage(lang, heading, words, "", False, "")
        heading = f"<h2>{inline(item.title, lang)}</h2>" if item.title else ""
        key = number_sources.new_key()
        words = (f"<p class='ar-lede'>{inline(item.subtitle, lang)}</p>" if item.subtitle and self.charts else "") + \
                (f"<p>{number_sources.marked(inline(item.text, lang), item, key) if self.show_sources else inline(item.text, lang)}</p>"
                 if item.text else "")
        if "class='ar-n " in words:
            words += number_sources.SCRIPT
        small = self.charts and item.chart is not None and item.chart.plan.chart_type in SMALL_CHARTS
        figure = self._figure(item.chart, small) if self.charts and item.chart is not None else ""
        return self._passage(lang, heading, words, figure, small,
                             (number_sources.result_table(item, key) + item.workings_html()) if self.workings else "")

    @staticmethod
    def _passage(lang, heading, words, figure, small, workings):
        direction = "rtl" if lang == "ar" else "ltr"
        body = f"<div class='ar-beside'><div class='ar-words'>{words}</div>{figure}</div>" if small and figure else f"{words}{figure}"
        return f"<section class='ar-passage' dir='{direction}' lang='{lang}'>{heading}{body}{workings}</section>"

    def html(self):
        direction = "rtl" if self.lang == "ar" else "ltr"
        head = (f"<h1>{html.escape(self.title)}</h1>" if self.title else "") + \
               (f"<p class='ar-story-subtitle'>{html.escape(self.subtitle)}</p>" if self.subtitle else "")
        foot = f"<p class='ar-story-source'>{html.escape(self.source)}</p>" if self.source else ""
        pieces = "".join(self._piece(item) for item in self.cards)
        return f"<article class='ar-page ar-story' dir='{direction}' lang='{self.lang}'>{head}{pieces}{foot}</article>"

    def _css(self):
        style = self.style
        column, _ = card_pixels(style, (max(2, self.chart_size[0]), 1))
        inset = float(style["card_inset"])
        body = style.px("card_subtitle_size") + 3
        return (chart_css(style) + card_css(style) + f"""
.ar-story {{ max-width: {column:.0f}px; font-size: {body}px; line-height: 1.6; }}
.ar-story h1 {{ font-size: 32px; line-height: 1.25; }}
.ar-story-subtitle {{ font-size: {body + 3}px; color: {style['muted_colour']}; margin: 0 0 12px 0; }}
.ar-story-source {{ font-size: 12px; color: {style['muted_colour']}; margin: 32px 0 0 0; border-top: 1px solid {style['border_colour']}; padding-top: 10px; }}
.ar-passage {{ margin: {28 if self.charts else 14}px 0 0 0; }}
.ar-passage h2 {{ font-size: {style.px('card_title_size') + 4}px; line-height: 1.3; margin: 0 0 6px 0; }}
.ar-passage p {{ margin: 0 0 10px 0; }}
.ar-passage .ar-lede {{ color: {style['muted_colour']}; }}
.ar-own-words h3 {{ font-size: {style.px('card_title_size') + 4}px; margin: 0 0 6px 0; }}
.ar-own-words h4, .ar-own-words h5 {{ font-size: {body + 1}px; margin: 14px 0 4px 0; }}
.ar-own-words ul, .ar-own-words ol {{ margin: 0 0 10px 0; padding-inline-start: 22px; }}
.ar-own-words a {{ color: inherit; }}
.ar-figure {{ background: none; border: none; margin: 6px -{inset:.0f}px 0 -{inset:.0f}px; max-width: calc(100% + {2 * inset:.0f}px); }}
.ar-beside {{ display: flex; gap: 16px; align-items: flex-start; }}
.ar-beside .ar-words {{ flex: 1; }}
.ar-beside .ar-figure {{ margin: 0 -{inset:.0f}px; flex: none; }}
.ar-story .ar-workings {{ margin: 4px 0 0 0; }}
""")

    def save(self, file):
        web_page_name(file, "narrative")
        direction = "rtl" if self.lang == "ar" else "ltr"
        page = (f"<!DOCTYPE html><html lang='{self.lang}' dir='{direction}'><head><meta charset='utf-8'>"
                f"<meta name='viewport' content='width=device-width, initial-scale=1'><title>{html.escape(self.title or 'Narrative')}</title>"
                f"<style>{font_faces()}\nbody {{ margin: 0 16px; background: #FFFFFF; }}{self._css()}</style></head>"
                f"<body>{self.html()}</body></html>")
        files.write(file, page)                              # all of the page or none of it: see arrawi/files.py
        self.review(say=True)                                # said at every save, from the cards on the page now
        return file

    def _repr_html_(self):
        from .charts.page import for_notebook
        return for_notebook(f"<style>{self._css()}</style>{self.html()}", self.style["font"])

    def __repr__(self):
        lines = [f"<Narrative: {self.title or 'no title'}>"]
        for number, item in enumerate(self.cards, start=1):
            kind = ("words by reword" if getattr(item, "by_model", False) else "your words") if isinstance(item, TextCard) \
                else "chart" if isinstance(item, Chart) else "card"
            name = getattr(item, "title", "") or getattr(item, "question", "") or getattr(item, "text", "")
            lines.append(f"  {number}. {kind}{'' if self.charts or self._has_words(item) else ' (left out: words only)'}: {str(name)[:60]}")
        if self.changes and self.changes[-1].get("checks"):
            lines += ["Checks on the last reword:"] + [f"  - {c}" for c in self.changes[-1]["checks"]]
        return "\n".join(lines)
