"""A card as one picture: title, subtitle, words, colour key, chart and notes on a white card.

    card.save("card.png")        the whole card, as the reader sees it
    card.chart.save("chart.png") the chart alone

The picture is put together as an SVG and turned into a PNG by the same converter that draws the charts, so it needs
no browser. Lines are broken by an estimate of each word's width, a little on the safe side.
"""
import html
import re
import unicodedata

from . import markup, number_sources
from .card_page import LABELS
from .charts import language, render
from .charts.layout import card_pixels

_MARKED = re.compile(r"(==\S(?:.*?\S)?==|\*\*\S(?:.*?\S)?\*\*)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_RTL, _END = "\u202B", "\u202C"          # "what follows runs right to left" and "back to before"


def _words(text):
    """The words of a piece of text, each as (word, mark, glued). mark is "" (plain), "bold" or "mark" (the highlight
    colour). glued is True when the word follows the one before with no space, like a comma after a highlighted word."""
    found = []
    after_space = True
    for piece in _MARKED.split(_LINK.sub(r"\1", str(text or ""))):
        kind = ""
        if len(piece) > 4 and piece.startswith("==") and piece.endswith("=="):
            piece, kind = piece[2:-2], "mark"
        elif len(piece) > 4 and piece.startswith("**") and piece.endswith("**"):
            piece, kind = piece[2:-2], "bold"
        else:
            piece = markup.plain(piece)
        for number, word in enumerate(piece.split()):
            glued = number == 0 and not after_space and not piece[:1].isspace() and bool(found)
            found.append((word, kind, glued))
        if piece:
            after_space = piece[-1:].isspace()
    return found


def _width(word, size, bold=False):
    """About how wide a word is. Narrow letters count less; bold counts a little more."""
    units = sum(0.3 if c in "il.,:;'|!·" else 0.75 if c in "MWmw@%" else 0.62 if c.isupper() or c.isdigit() else 0.54 for c in word)
    return units * size * (1.06 if bold else 1.0)


def _lines(words, size, width, bold=False):
    """Words broken into lines that fit the width."""
    lines, line, used = [], [], 0.0
    space = 0.28 * size
    for word, kind, glued in words:
        wide = _width(word, size, bold or kind in ("bold", "mark"))
        if line and not glued and used + space + wide > width:
            lines.append(line)
            line, used = [], 0.0
        used += (space if line and not glued else 0) + wide
        line.append((word, kind, glued))
    if line:
        lines.append(line)
    return lines


def _runs(line, style, rtl):
    """One line as SVG text: plain words, and bold or highlighted ones in their own tspan.

    A right-to-left line is wrapped in the Unicode marks that say so, so numbers and English names fall in the right
    place. The converter doubles letters when an Arabic word with a vowel mark (such as a shadda) sits after a change
    of weight or colour, so a line that has both is written plain."""
    text = ""
    for number, (word, kind, glued) in enumerate(line):
        text += ("" if number == 0 or glued else " ") + word
    marked = any(kind for _, kind, _ in line)
    if marked and any(unicodedata.combining(c) for c in text):
        marked = False
    if not marked:
        return html.escape(_RTL + text + _END if rtl else text)
    pieces = []
    for number, (word, kind, glued) in enumerate(line):
        word = ("" if number == 0 or glued else " ") + word
        if rtl and number == 0:
            word = _RTL + word
        if rtl and number == len(line) - 1:
            word += _END
        look = ""
        if kind == "bold":
            look = " font-weight='700'"
        elif kind == "mark":
            look = f" font-weight='700' fill='{style['highlight_text_colour']}'"
        pieces.append(f"<tspan{look}>{html.escape(word)}</tspan>")
    return "".join(pieces)


class _Sheet:
    """The picture being built, from the top down."""

    def __init__(self, style, lang, width):
        self.style, self.lang, self.width = style, lang, width
        self.inset = float(style["card_inset"])
        self.inner = width - 2 * self.inset
        self.rtl = lang == "ar"
        self.y = self.inset
        self.parts = []

    def gap(self, pixels):
        self.y += pixels

    def text(self, text, size, colour, weight=400, line_height=1.4):
        words = _words(text)
        if not words:
            return
        edge = self.width - self.inset if self.rtl else self.inset
        anchor = " text-anchor='end'" if self.rtl else ""
        for line in _lines(words, size, self.inner, bold=weight >= 600):
            self.y += size * line_height
            self.parts.append(f"<text x='{edge:.1f}' y='{self.y - size * (line_height - 1) / 2 - size * 0.22:.1f}' font-size='{size:.0f}' "
                              f"font-weight='{weight}' fill='{colour}' xml:space='preserve'{anchor}>{_runs(line, self.style, self.rtl)}</text>")

    def key(self, items):
        """The colour key: a swatch and a name for each group, on as many rows as it needs."""
        if not items:
            return
        size = self.style.px("axis_label_size")
        row, x = size + 10, 0.0
        self.y += 10
        for name, colour, shape in items:
            name = language.plain(name)
            wide = 16 + _width(name, size) + 14
            if x and x + wide > self.inner:
                x = 0.0
                self.y += row
            left = self.width - self.inset - x - 10 if self.rtl else self.inset + x
            radius = 5 if shape == "circle" else 2
            self.parts.append(f"<rect x='{left:.1f}' y='{self.y + 3:.1f}' width='10' height='10' rx='{radius}' fill='{colour}'/>")
            at = left - 6 if self.rtl else left + 16
            anchor = " text-anchor='end'" if self.rtl else ""
            self.parts.append(f"<text x='{at:.1f}' y='{self.y + 12:.1f}' font-size='{size:.0f}' fill='{self.style['text_colour']}'{anchor}>"
                              f"{html.escape(_RTL + name + _END if self.rtl else name)}</text>")
            x += wide
        self.y += row

    def picture(self, svg):
        """The chart's own picture, placed under what is already there."""
        size = re.search(r"<svg[^>]*?\swidth=\"([\d.]+)\"[^>]*?\sheight=\"([\d.]+)\"", svg)
        if not size:
            return
        wide, high = float(size.group(1)), float(size.group(2))
        scale = min(1.0, self.inner / wide)
        left = self.inset + (self.inner - wide * scale) / 2
        inner = svg.replace("preserveAspectRatio='xMidYMin meet' ", "", 1)
        inner = re.sub(r"<svg ", f"<svg x='{left:.1f}' y='{self.y + 10:.1f}' ", inner, count=1)
        if scale < 1:
            inner = re.sub(r"\swidth=\"[\d.]+\"", f" width=\"{wide * scale:.1f}\"", inner, count=1)
            inner = re.sub(r"\sheight=\"[\d.]+\"", f" height=\"{high * scale:.1f}\"", inner, count=1)
        self.parts.append(inner)
        self.y += 10 + high * scale

    def line(self, text, size, colour, weight=400, gap=1.2):
        """One line that is never broken (a big number, a date range)."""
        edge = self.width - self.inset if self.rtl else self.inset
        anchor = " text-anchor='end'" if self.rtl else ""
        self.y += size * gap
        self.parts.append(f"<text x='{edge:.1f}' y='{self.y - size * 0.18:.1f}' font-size='{size:.0f}' font-weight='{weight}' fill='{colour}'{anchor}>"
                          f"{html.escape(_RTL + text + _END if self.rtl else text)}</text>")

    def words_card(self, found):
        """A number, date range or table card, written from the same parts as the page."""
        style = self.style
        dark, muted = style["text_colour"], style["muted_colour"]
        big, small = style.px("big_number_size"), style.px("card_subtitle_size")
        self.gap(10)
        if found["kind"] == "number":
            scale = min(1.0, self.inner / max(1.0, _width(found["value"], big, True)))
            self.line(found["value"], big * scale, dark, 700)
            self.gap(4)
            self.text(" · ".join([found["name"]] + [f"{name}: {text}" for name, text in found["caption"]]), small, muted)
        elif found["kind"] == "date_range":
            text = f"{found['first']} {found['to']} {found['last']}"
            size = big * 0.55
            self.line(text, size * min(1.0, self.inner / max(1.0, _width(text, size, True))), dark, 700)
            self.gap(4)
            self.text(found["caption"], small, muted)
        else:
            self.table(found)

    def table(self, found):
        size, pad, row = 13.0, 8.0, 26.0
        head, rows = found["head"], found["rows"]
        widest = [max([_width(name, size, True)] + [_width(cells[i], size, marked) for cells, marked in zip(rows, found["marked"])]) + 2 * pad + 2
                  for i, (name, _) in enumerate(head)]
        spare = max(0.0, self.inner - sum(widest)) / len(widest)                 # the table fills the card, as on the page
        scale = min(1.0, self.inner / max(1.0, sum(widest)))
        widths = [w * scale + spare for w in widest]

        def fitted(text, width, bold=False):
            text = str(text)
            if _width(text, size, bold) <= width - 2 * pad + 1:
                return text
            while len(text) > 1 and _width(text + "…", size, bold) > width - 2 * pad:
                text = text[:-1]
            return text + "…"

        def cells(texts, top, colour, weight):
            left = 0.0
            for (name, number), text, width in zip(head, texts, widths):
                at_end = number != self.rtl                      # numbers sit at the far edge of their column
                start = self.width - self.inset - left - width if self.rtl else self.inset + left
                x = start + width - pad if at_end else start + pad
                text = fitted(text, width, weight >= 600)
                self.parts.append(f"<text x='{x:.1f}' y='{top + row * 0.68:.1f}' font-size='{size:.0f}' font-weight='{weight}' fill='{colour}'"
                                  f"{' text-anchor=' + chr(39) + 'end' + chr(39) if at_end else ''}>"
                                  f"{html.escape(_RTL + text + _END if self.rtl else text)}</text>")
                left += width

        def rule(top, colour):
            self.parts.append(f"<rect x='{self.inset:.1f}' y='{top:.1f}' width='{self.inner:.1f}' height='1' fill='{colour}'/>")

        cells([name for name, _ in head], self.y, self.style["muted_colour"], 600)
        self.y += row
        rule(self.y - 1, self.style["border_colour"])
        for texts, marked in zip(rows, found["marked"]):
            cells(texts, self.y, self.style["highlight_text_colour"] if marked else self.style["text_colour"], 700 if marked else 400)
            self.y += row
            rule(self.y - 1, self.style["grid_line_colour"])

    def svg(self):
        height = self.y + self.inset
        return (f"<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' width='{self.width:.0f}' "
                f"height='{height:.0f}' viewBox='0 0 {self.width:.0f} {height:.0f}' font-family='{self.style['font']}'>"
                f"<rect width='100%' height='100%' fill='{self.style['card_background']}'/>{''.join(self.parts)}</svg>")


def _plain_content(found):
    """The card's words without the marks that tell a browser which way Arabic text runs (the picture adds its own)."""
    def clean(part):
        if isinstance(part, str):
            return language.plain(part)
        if isinstance(part, (list, tuple)):
            return type(part)(clean(item) for item in part)
        return part
    return {name: clean(part) for name, part in found.items()}


def card_svg(card):
    """The whole card as one SVG picture."""
    from .card_page import card_style
    style = card_style(card)
    sheet = _Sheet(style, card.lang, card_pixels(style, card.size)[0])
    dark, muted = style["text_colour"], style["muted_colour"]
    labels = LABELS[card.lang]
    if card.status in ("cannot answer", "failed"):
        sheet.text(labels["cannot"] if card.status == "cannot answer" else labels["failed"], style.px("card_title_size"), dark, 700, 1.3)
        sheet.text(card.question, style.px("card_subtitle_size"), muted)
        sheet.gap(6)
        sheet.text(card.reason, style.px("card_subtitle_size"), dark, line_height=1.5)
        if card.missing_columns:
            sheet.text(f"**{labels['missing']}:** {', '.join(card.missing_columns)}", style.px("card_subtitle_size"), dark, line_height=1.5)
        if card.nearest_columns:
            sheet.text(f"**{labels['nearest']}:** {', '.join(card.nearest_columns)}", style.px("card_subtitle_size"), dark, line_height=1.5)
        return sheet.svg()
    sheet.text(card.title, style.px("card_title_size"), dark, 700, 1.3)
    sheet.text(card.subtitle, style.px("card_subtitle_size"), muted)
    if card.text:
        sheet.gap(6)
        sheet.text(card.text, style.px("card_subtitle_size"), dark, line_height=1.5)
    unchecked = number_sources.not_checked(card)
    if unchecked:                                       # the same numbers as the card's check, in grey, never red
        words = number_sources.WORDS["ar" if card.lang == "ar" else "en"]["line"]
        sheet.text(words.format(numbers=("، " if card.lang == "ar" else ", ").join(unchecked)), style.px("note_size"), muted)
    chart = card.chart
    if chart is not None and getattr(chart, "svg", None):
        sheet.key(chart.key)
        sheet.picture(chart.svg)
    elif chart is not None and getattr(chart, "content", None):      # number, date range and table cards are words, not a picture
        sheet.words_card(_plain_content(chart.content))
    if chart is not None:
        notes = [language.plain(n) for n in chart.plan.notes if not n.startswith("Chosen from task")]
        if notes:
            sheet.gap(4)
        for note in notes:
            sheet.text(note, style.px("note_size"), muted, line_height=1.35)
    return sheet.svg()


def card_png(card, scale=2):
    """The whole card as a PNG picture, on a white card."""
    return render.svg_to_png(card_svg(card), scale=scale)
