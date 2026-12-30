"""Words on cards: a small part of Markdown, plus ==text== for the highlight colour. Raw HTML is shown as text, never run.

    **bold**  *italic*  ==highlight==  [words](https://link)  # heading  - list  1. list  (a blank line starts a new paragraph)
"""
import html
import re

_LATIN_RUN = re.compile(r"([A-Za-z0-9+\-][A-Za-z0-9 ,.%/'&()+\-]*[A-Za-z0-9%)])|([A-Za-z0-9])")


def _isolate_latin(text):
    """Inside Arabic text, English names and signed numbers keep their own direction (-5% stays -5%)."""
    return _LATIN_RUN.sub(lambda m: f"<bdi dir='ltr'>{m.group(0)}</bdi>", text)


def inline(text, lang="en"):
    """One line of text with its marks, as safe HTML."""
    text = html.escape(str(text), quote=False)
    links = []

    def keep_link(match):
        links.append((match.group(1), match.group(2)))
        return f"\x00{len(links) - 1}\x00"

    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", keep_link, text)
    if lang == "ar":
        parts = re.split(r"(\x00\d+\x00|&[a-z]+;)", text)
        text = "".join(p if (p.startswith("\x00") or p.startswith("&")) else _isolate_latin(p) for p in parts)
    text = re.sub(r"==(\S(?:.*?\S)?)==", r"<mark class='ar-mark'>\1</mark>", text)
    text = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(\S(?:.*?\S)?)\*(?![\w*])", r"<em>\1</em>", text)
    for number, (words, link) in enumerate(links):
        shown = words if lang != "ar" else _isolate_latin(words)
        text = text.replace(f"\x00{number}\x00", f"<a href='{html.escape(html.unescape(link), quote=True)}'>{shown}</a>")
    return text


def blocks(text, lang="en"):
    """Several lines: paragraphs, headings and lists."""
    pieces = []
    for block in re.split(r"\n\s*\n", str(text).strip()):
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        while lines:
            heading = re.match(r"(#{1,3})\s+(.*)", lines[0])
            if heading:
                level = len(heading.group(1)) + 2
                pieces.append(f"<h{level}>{inline(heading.group(2), lang)}</h{level}>")
                lines = lines[1:]
                continue
            for pattern, tag in ((r"[-*]\s+(.*)", "ul"), (r"\d+[.)]\s+(.*)", "ol")):
                items = []
                while len(items) < len(lines) and re.match(pattern, lines[len(items)]):
                    items.append(re.match(pattern, lines[len(items)]).group(1))
                if items:
                    pieces.append(f"<{tag}>" + "".join(f"<li>{inline(item, lang)}</li>" for item in items) + f"</{tag}>")
                    lines = lines[len(items):]
                    break
            else:
                count = 1
                while count < len(lines) and not re.match(r"#{1,3}\s|[-*]\s|\d+[.)]\s", lines[count]):
                    count += 1
                pieces.append(f"<p>{inline(' '.join(lines[:count]), lang)}</p>")
                lines = lines[count:]
    return "".join(pieces)


def plain(text):
    """The words without the marks, for counting words and checking numbers."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", str(text))
    return re.sub(r"==|\*\*|(?<![\w*])\*|\*(?![\w*])", "", text)


def shown(text, lines=False):
    """The words as a page shows them, without the marks that inline() turns into formatting, and with every other
    star, equals sign and bracket left where it is: "2 * 3 = 6" stays. lines: also the # of a heading (see blocks)."""
    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r"\1", str(text))
    for mark in (r"==(\S(?:.*?\S)?)==", r"\*\*(\S(?:.*?\S)?)\*\*", r"(?<![\w*])\*(\S(?:.*?\S)?)\*(?![\w*])"):
        text = re.sub(mark, r"\1", text)
    return re.sub(r"(?m)^[ \t]*#{1,3}[ \t]+", "", text) if lines else text


def word_count(text):
    return len(plain(text).split())
