"""A plain page of chart cards on the three-unit grid. The full dashboard lives elsewhere; this one is for previews and the gallery."""
import base64
import html
import os
import re

from .render import FONT_FOLDER


BUNDLED_FONT = "IBM Plex Sans Arabic"
FALLBACK = "Arial, Helvetica, sans-serif"


def for_notebook(html_text, font=BUNDLED_FONT):
    """A card, chart or page as a notebook shows it. A notebook does not have Arrawi's font, so it is put into the
    output (regular and bold, about 600 KB), and every chart names plain fonts to use if it cannot load, never a serif."""
    html_text = re.sub(r'font-family="([^"]*)"',
                       lambda m: m.group(0) if "sans-serif" in m.group(1) else f'font-family="{m.group(1)}, {FALLBACK}"', html_text)
    faces = "<style>" + font_faces(weights=(("400 600", "Regular"), ("700 900", "Bold"))) + "</style>" if font == BUNDLED_FONT else ""
    return faces + html_text


def font_faces(embed=True, weights=((400, "Regular"), (500, "Medium"), (700, "Bold"))):
    """The bundled font for the page. Embedded, so the page works offline and every reader sees the same letters."""
    faces = []
    for weight, name in weights:
        path = os.path.join(FONT_FOLDER, f"IBMPlexSansArabic-{name}.ttf")
        if embed:
            with open(path, "rb") as file:
                source = "data:font/ttf;base64," + base64.b64encode(file.read()).decode()
        else:
            source = "https://fonts.gstatic.com/s/ibmplexsansarabic/v15/"
        faces.append(f"@font-face {{ font-family: 'IBM Plex Sans Arabic'; font-weight: {weight}; src: url({source}) format('truetype'); }}")
    return "\n".join(faces)


def css(style):
    unit = (float(style["canvas_width"]) - 2 * float(style["gap"])) / 3
    return f"""
.ar-page {{ font-family: '{style['font']}', sans-serif; color: {style['text_colour']}; max-width: {style['canvas_width']}px; margin: 0 auto; padding: 24px 0; }}
.ar-page h1 {{ font-size: 28px; margin: 0 0 6px 0; }}
.ar-page h3 {{ font-size: 18px; margin: 28px 0 10px 0; color: {style['muted_colour']}; font-weight: 500; }}
.ar-grid {{ display: grid; grid-template-columns: repeat(3, {unit:.0f}px); grid-auto-rows: {style['row_height']}px; gap: {style['gap']}px;
           grid-auto-flow: row dense; }}
.ar-card {{ grid-column: span var(--across); grid-row: span var(--down); background: {style['card_background']}; border: 1px solid {style['border_colour']};
           border-radius: 4px; padding: {style['card_inset']}px; overflow: hidden; display: flex; flex-direction: column; box-sizing: border-box;
           font-family: '{style['font']}', sans-serif; }}
.ar-title {{ font-size: {style.px('card_title_size')}px; font-weight: 700; margin: 0; line-height: 1.3; }}
.ar-subtitle {{ font-size: {style.px('card_subtitle_size')}px; color: {style['muted_colour']}; margin: 2px 0 0 0; line-height: 1.4; }}
.ar-key {{ display: flex; flex-wrap: wrap; gap: 4px 14px; margin: 10px 0 0 0; font-size: {style.px('axis_label_size')}px; }}
.ar-key-item {{ display: inline-flex; align-items: center; gap: 6px; }}
.ar-swatch {{ width: 10px; height: 10px; display: inline-block; flex: none; }}
.ar-picture {{ flex: 1; min-height: 0; margin-top: 10px; position: relative; }}
.ar-picture > svg {{ position: absolute; inset: 0; width: 100%; height: 100%; direction: ltr; }}
.ar-picture svg text {{ unicode-bidi: plaintext; }}
.ar-note {{ font-size: {style.px('note_size')}px; color: {style['muted_colour']}; margin: 4px 0 0 0; line-height: 1.35; }}
.ar-number {{ font-size: {style.px('big_number_size')}px; font-weight: 700; line-height: 1; margin: auto 0 0 0; white-space: nowrap; }}
.ar-caption {{ font-size: {style.px('card_subtitle_size')}px; color: {style['muted_colour']}; margin: 8px 0 auto 0; }}
.ar-range {{ display: flex; align-items: baseline; gap: 12px; margin: auto 0 0 0; flex-wrap: wrap; }}
.ar-range b {{ font-size: {style.px('big_number_size') * 0.55:.0f}px; line-height: 1.1; }}
.ar-range span {{ color: {style['muted_colour']}; font-size: {style.px('card_subtitle_size')}px; }}
.ar-table {{ width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; margin-top: 10px; table-layout: fixed; }}
.ar-table th, .ar-table td {{ padding: 4px 8px; text-align: start; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ar-table th {{ font-weight: 600; color: {style['muted_colour']}; border-bottom: 1px solid {style['border_colour']}; }}
.ar-table td {{ border-bottom: 1px solid {style['grid_line_colour']}; }}
.ar-table .ar-num {{ text-align: end; }}
.ar-table bdi {{ unicode-bidi: isolate; }}
.ar-table tr.ar-marked td {{ font-weight: 700; color: {style['highlight_text_colour']}; }}
.ar-problem {{ color: #C63131; font-size: 14px; margin-top: 12px; }}
"""


def page_html(charts, title="Charts", lang="en", sections=None, style=None, intro=""):
    """One HTML page. sections: [(heading, [charts])] for a page in parts; otherwise one grid of charts."""
    style = style or (charts[0].style if charts else None)
    if style is None:
        from .style import read_style
        style = read_style()
    sections = sections or [("", charts)]
    body = []
    for heading, items in sections:
        if heading:
            body.append(f"<h3>{html.escape(heading)}</h3>")
        cards = []
        for item in items:
            cards.append(item if isinstance(item, str) else item.html())
        body.append(f"<div class='ar-grid'>{''.join(cards)}</div>")
    direction = "rtl" if lang == "ar" else "ltr"
    return (f"<!DOCTYPE html><html lang='{lang}' dir='{direction}'><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<style>{font_faces()}\nbody {{ margin: 0 16px; background: #F7F8F7; }}{css(style)}</style></head>"
            f"<body><div class='ar-page'><h1>{html.escape(title)}</h1>{intro}{''.join(body)}</div></body></html>")
