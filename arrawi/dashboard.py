"""Dashboard: the cards you keep, placed on a grid you draw with letters, and TextCard for your own words.

    arrawi.Dashboard(
        title="Flats in Dubai, August to October 2026",
        subtitle="Off-plan sales lead, but ready flats cost more per square metre",
        source="Dubai Land Department",
        layout='''
            A B C
            F F F
            K D D
        ''',
        cards={"A": total_card, "B": price_card, "C": TextCard("**Read me first** ..."), "F": month_card, "K": area_card, "D": map_card},
        file="flats.html",
    )

Three letters a row is the usual page. The same letter repeated is one card over several units; a dot (.) is a unit left empty.
"""
import html
import os
import re

from . import files
from .card import Card, card_css
from .charts.chart import Chart
from .charts.page import css as chart_css, font_faces
from .charts.style import read_style
from .checks import language_of
from .markup import blocks, plain
from .model import ArrawiProblem


class TextCard:
    """Your own words on the dashboard, written in Markdown: **bold**, *italic*, # heading, - list, [words](link),
    and ==text== for the highlight colour. Raw HTML is shown as text, never run."""

    def __init__(self, text, lang=None):
        self.text = str(text)
        from .card import _language
        self.lang = _language(lang, "lang") or language_of(plain(self.text)) or "en"

    def html(self, size=(1, 1)):
        direction = "rtl" if self.lang == "ar" else "ltr"
        return (f"<section class='ar-card ar-textcard' dir='{direction}' lang='{self.lang}' style='--across:{size[0]};--down:{size[1]}'>"
                f"{blocks(self.text, self.lang)}</section>")

    def __repr__(self):
        return f"<TextCard: {plain(self.text)[:60]}{'...' if len(self.text) > 60 else ''}>"


def read_layout(layout):
    """The rows of letters, and where each letter's box starts and how big it is: {letter: (left, top, across, down)}."""
    text = str(layout or "").replace("/", "\n")
    rows = []
    for line in text.strip().splitlines():
        letters = line.split()
        if len(letters) == 1 and len(letters[0]) > 1:               # "ABC" written without spaces
            letters = list(letters[0])
        if letters:
            rows.append(letters)
    if not rows:
        raise ArrawiProblem("the layout is empty. Draw the page as rows of letters, one letter for each unit, for example:\n"
                            "    A B C\n    F F F\n    K D D")
    width = len(rows[0])
    drawing = "\n".join("    " + " ".join(row) for row in rows)
    for number, row in enumerate(rows, start=1):
        if len(row) != width:
            raise ArrawiProblem(f"row {number} of the layout has {len(row)} letters and row 1 has {width}. Every row needs the same number.\n{drawing}")
    if width > 6:
        raise ArrawiProblem(f"the layout is {width} units wide. Six is the most; three is the usual page.")
    boxes = {}
    for letter in dict.fromkeys(cell for row in rows for cell in row if cell != "."):
        places = [(r, c) for r, row in enumerate(rows) for c, cell in enumerate(row) if cell == letter]
        top, left = min(r for r, _ in places), min(c for _, c in places)
        down, across = max(r for r, _ in places) - top + 1, max(c for _, c in places) - left + 1
        if len(places) != down * across:
            raise ArrawiProblem(f"the letter {letter} is not a rectangle in the layout. A card has to be a box of the same letter.\n{drawing}")
        boxes[letter] = (left, top, across, down)
    return rows, boxes



def page_colours(style, cards, colour, highlight_colour, colours):
    """A page's own colours: checked, put into the page style, and given to every chart on the page."""
    import copy
    from .charts.colours import colour_choice, colour_value, mixed, readable
    colour = colour_value(colour) if colour else None
    highlight_colour = colour_value(highlight_colour, "highlight_colour") if highlight_colour else None
    colours = colour_choice(colours) if colours else None
    if highlight_colour:
        style = read_style(dict(style), highlight_colour=highlight_colour, highlight_text_colour=readable(mixed(highlight_colour, "#000000", 0.15), style["card_background"]))
    if not (colour or highlight_colour or colours):
        return style, cards

    def one(item):
        if isinstance(item, Chart):
            return item.coloured(colour, highlight_colour, colours)
        if isinstance(item, Card) and item.chart is not None:
            item = copy.copy(item)
            item.chart = item.chart.coloured(colour, highlight_colour, colours)
        return item
    return style, ({key: one(item) for key, item in cards.items()} if isinstance(cards, dict) else [one(item) for item in cards])


def page_numbers(cards, compact):
    """A page's choice of short numbers (compact=True) or numbers in full (compact=False), given to every chart on it."""
    import copy
    if compact is None:
        return cards
    if not isinstance(compact, bool):
        raise ArrawiProblem(f"compact= takes True (19.6K, 1.2M) or False (numbers in full), not {compact!r}.")

    def one(item):
        if isinstance(item, Chart):
            return item.compacted(compact)
        if isinstance(item, Card) and item.chart is not None:
            item = copy.copy(item)
            item.chart = item.chart.compacted(compact)
        return item
    return {key: one(item) for key, item in cards.items()} if isinstance(cards, dict) else [one(item) for item in cards]


def web_page_name(file, what):
    """A dashboard or a narrative is a web page: refuse a file name with another ending."""
    ending = os.path.splitext(str(file))[1].lower()
    if ending not in (".html", ".htm"):
        raise ArrawiProblem(f"a {what} is saved as a web page, so its file name ends in .html"
                            + (f", not {ending}" if ending else "") + f": file=\"{what}.html\". "
                            "For a picture of one card use card.save(\"card.png\").")


def page_file(file, what):
    """The file a page is to be written to, looked at before anything is made or any model is called: None, or a name
    that ends in .html in a folder that is there."""
    if file is None:
        return None
    if not isinstance(file, (str, os.PathLike)) or not str(file).strip():
        raise ArrawiProblem(f"file={file!r} is not a file name. Use file=\"{what}.html\" to save the page as it is made, "
                            f"or leave file= out and save it later with .save(\"{what}.html\").")
    web_page_name(file, what)
    folder = os.path.dirname(os.path.abspath(str(file)))
    if not os.path.isdir(folder):
        raise ArrawiProblem(f"there is no folder {folder} to save into.")
    return file


def page_language(lang):
    """A page's lang=, in the same words as answer_in=: "ar", "Arabic", "en", "English"."""
    from .card import _language
    return _language(lang, "lang") or "en"


def finish_page(page, file, what, example):
    """A page was made: written to file when a file was named, otherwise said to be unsaved, with what to look at."""
    page.file = None
    if file is not None:
        page.save(file)
        return
    print(f"Not saved. Use .save(\"{example}.html\") to write the page.")
    page.review(say=True)


def write_page(page, file, what, content):
    """The one way a page is written: the name is looked at and the review note worked out before the file is touched, so
    a page is written whole or not at all, and page.file is the last file that really was written."""
    if file is None:
        raise ArrawiProblem(f"save() needs a file name, such as .save(\"{what}.html\").")
    file = page_file(file, what)
    content, note = content(), page.review()
    files.write(file, content)                               # all of the page or none of it: see arrawi/files.py
    page.file = file
    print(f"{what.capitalize()} written to {file}.")
    if note:
        print(note)
    return file


class Dashboard:
    """A page of cards on a grid of letters. It shows itself in a notebook; dashboard.save("flats.html") writes the file.

    title, subtitle   the one thing the page says, and one line under it
    source            the source line at the bottom (left out: the source= you gave the Table, with the date of the data)
    layout            the page drawn as letters, three to a row; the same letter repeated is one bigger card
    cards             which card each letter is: {"A": card, "B": arrawi.TextCard("..."), ...}; a plain string becomes a TextCard
    file              left out, nothing is saved until you call save(); a name such as "flats.html" saves the page as it is made
    lang              "en" or "ar"; left out, the language of the cards
    style             your own style file (see arrawi/charts/chart_style.yaml), or a few of its lines: style={"font": "Arial"}
    colour            one colour for the bars, lines and points of every chart on the page, such as "teal" or "#0072B2"
    highlight_colour  the colour of what each chart highlights, and of ==highlighted== words
    colours           a colour for each name on every chart, such as {"Ready": "teal", "Off-plan": "orange"}, or a list
                      of colours used in order. A card's own colours, set with card.redraw(...), win.
    compact           True writes the numbers on every chart short (19.6K, 1.2M); False writes them in full (19,551).
                      A card's own choice, set with card.redraw(compact=...), wins.
    show_sources      False leaves out the faint dotted line under each number that was traced to the result (pointing
                      at one shows the row and column it matches). Left out or True: the lines are shown.

    When a card on the page has numbers to review (a number not matched to its result, a percentage format, an
    averaging rule), a note is printed each time the page is saved, from the cards on it at that moment;
    dashboard.review() gives the same note at any time. A dashboard leaves these author notes off the page.
    """

    def __init__(self, title="", subtitle="", source="", layout=None, cards=None, file=None, lang=None, style=None,
                 colour=None, highlight_colour=None, colours=None, compact=None, show_sources=True):
        if not isinstance(show_sources, bool):
            raise ArrawiProblem(f"show_sources={show_sources!r} is not understood. Use show_sources=True or show_sources=False.")
        self.show_sources = show_sources
        file = page_file(file, "dashboard")
        if layout is None or not isinstance(cards, dict) or not cards:
            raise ArrawiProblem("Dashboard needs layout= (the page drawn as letters) and cards= (which card each letter is), "
                                "for example cards={\"A\": card_a, \"B\": card_b}.")
        self.rows, self.boxes = read_layout(layout)
        self.cards = {}
        for letter in self.boxes:
            if letter not in cards:
                raise ArrawiProblem(f"the layout has the letter {letter}, and cards= does not say which card that is. Add \"{letter}\": your_card.")
            item = cards[letter]
            if isinstance(item, str):
                item = TextCard(item)
            if not isinstance(item, (Card, TextCard, Chart)):
                raise ArrawiProblem(f"\"{letter}\" in cards= is not a card. Use a card from table.ask(...), a chart, or arrawi.TextCard(\"...\").")
            self.cards[letter] = item
        self.unused = [letter for letter in cards if letter not in self.boxes]
        self.title, self.subtitle, self.source = ("" if words is None else str(words) for words in (title, subtitle, source))
        self.style, self.cards = page_colours(read_style(style), self.cards, colour, highlight_colour, colours)
        self.cards = page_numbers(self.cards, compact)
        if lang is None:
            found = [getattr(c, "lang", None) or getattr(getattr(c, "plan", None), "lang", None) for c in self.cards.values()]
            found = [f for f in found if f]
            lang = language_of(f"{title} {subtitle}") or (max(set(found), key=found.count) if found else "en")
        self.lang = page_language(lang)
        if not source:                                      # no source line given: the cards' own named source, if they agree
            from .card_page import page_source
            self.source = page_source([c for c in self.cards.values() if isinstance(c, Card)], self.lang)
        self.problems = []
        if self.unused:
            print(f"Not on the page, because the layout does not use them: {', '.join(self.unused)}.")
        finish_page(self, file, "dashboard", "dashboard")

    def review(self, say=False):
        """What to look at before the page is shared: the cards on it, as they are now, whose numbers have a review
        line. Worked out afresh each time (the cards of a page can be changed after it is made) and kept in
        dashboard.note; say=True prints it. Hiding the dotted lines (show_sources=False) changes nothing here."""
        from .card_page import review_note
        self.note = review_note([(f"{letter} \"{plain(item.title)}\"" if getattr(item, "title", "") else letter, item)
                                 for letter, item in self.cards.items() if letter in self.boxes])
        if say and self.note:
            print(self.note)
        return self.note

    def _piece(self, letter):
        left, top, across, down = self.boxes[letter]
        item = self.cards[letter]
        if isinstance(item, Card):
            chart = item._resized((across, down)) if item.chart is not None else None
            chart = chart.copy(on_grid=True) if chart is not None and chart.plan.chart_type == "table" else chart
            fragment = item.html(size=(across, down), chart=chart, show_sources=self.show_sources)
        elif isinstance(item, TextCard):
            fragment = item.html(size=(across, down))
        else:
            chart = item if tuple(item.plan.size) == (across, down) else item.copy(size=(across, down))
            chart = chart.copy(on_grid=True) if chart.plan.chart_type == "table" else chart
            fragment = chart.html()
        place = f"grid-column:{left + 1} / span {across};grid-row:{top + 1} / span {down};"   # on an Arabic page column 1 is on the right
        return re.sub(r"style='", f"style='{place}", fragment, count=1)

    def html(self):
        columns = len(self.rows[0])
        unit = (float(self.style["canvas_width"]) - (columns - 1) * float(self.style["gap"])) / columns
        pieces = "".join(self._piece(letter) for letter in self.boxes)
        direction = "rtl" if self.lang == "ar" else "ltr"
        head = (f"<h1>{html.escape(self.title)}</h1>" if self.title else "") + \
               (f"<p class='ar-dash-subtitle'>{html.escape(self.subtitle)}</p>" if self.subtitle else "")
        foot = f"<p class='ar-dash-source'>{html.escape(self.source)}</p>" if self.source else ""
        return (f"<div class='ar-page' dir='{direction}' lang='{self.lang}'>{head}"
                f"<div class='ar-grid' style='grid-template-columns:repeat({columns}, {unit:.0f}px)'>{pieces}</div>{foot}</div>")

    def _css(self):
        style = self.style
        return (chart_css(style) + card_css(style) +
                f".ar-dash-subtitle {{ font-size: 17px; color: {style['muted_colour']}; margin: 0 0 22px 0; }}\n"
                f".ar-dash-source {{ font-size: 12px; color: {style['muted_colour']}; margin: 14px 0 0 0; }}\n")

    def save(self, file):
        """Write the page to an .html file. Returns the name; dashboard.file is the last file written."""
        return write_page(self, file, "dashboard", self._page)

    def _page(self):
        return (f"<!DOCTYPE html><html lang='{self.lang}' dir='{'rtl' if self.lang == 'ar' else 'ltr'}'><head><meta charset='utf-8'>"
                f"<meta name='viewport' content='width=device-width, initial-scale=1'><title>{html.escape(self.title or 'Dashboard')}</title>"
                f"<style>{font_faces()}\nbody {{ margin: 0 16px; background: #F7F8F7; }}{self._css()}</style></head>"
                f"<body>{self.html()}</body></html>")

    def _repr_html_(self):
        from .charts.page import for_notebook
        return for_notebook(f"<style>{self._css()}</style>{self.html()}", self.style["font"])

    def __repr__(self):
        drawing = "\n".join("  " + " ".join(row) for row in self.rows)
        return f"<Dashboard: {self.title or 'no title'}>\n{drawing}"
