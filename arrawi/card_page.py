"""How a card looks: on a page, in a notebook and as text. The answer first; the workings one click away."""
import html
import json

from .checks import code_of
from . import markup, number_sources
from .card_chart import resized
from .charts.layout import card_size
from .charts.page import css as chart_css, for_notebook

LABELS = {
    "en": {"workings": "How this was worked out", "question": "Question", "plan": "Plan", "query": "Query", "checks": "Checks",
           "rows": "Rows in the data: {table} · Rows used: {used} · Rows in the result: {result}",
           "rows_short": "Rows in the data: {table} · Rows in the result: {result}",
           "chart": "Chart as code", "as_code": "As code", "changes": "Changes", "cannot": "Arrawi cannot answer this from the data",
           "failed": "Arrawi could not work this out", "missing": "Not in the data", "nearest": "Nearest columns",
           "settings": "Model", "sent": "Sent to the model", "sent_analyst": "for the query", "sent_writer": "for the words", "documentation": "Documentation", "data": "Data", "as_of": "as of", "none": "none", "task": "Chart rule"},
    "ar": {"workings": "كيف حُسبت الإجابة", "question": "السؤال", "plan": "الخطة", "query": "الاستعلام", "checks": "الفحوص",
           "rows": "صفوف البيانات: {table} · الصفوف المستخدمة: {used} · صفوف النتيجة: {result}",
           "rows_short": "صفوف البيانات: {table} · صفوف النتيجة: {result}",
           "chart": "الرسم كسطر برمجي", "as_code": "كسطر برمجي", "changes": "التعديلات", "cannot": "لا يستطيع الراوي الإجابة عن هذا من البيانات",
           "failed": "تعذّر على الراوي حساب الإجابة", "missing": "غير موجود في البيانات", "nearest": "أقرب الأعمدة",
           "settings": "النموذج", "sent": "ما أُرسل إلى النموذج", "sent_analyst": "للاستعلام", "sent_writer": "للنص", "documentation": "التوثيق", "data": "البيانات", "as_of": "بتاريخ", "none": "لا يوجد", "task": "قاعدة الرسم"},
}


# ---------------------------------------------------------------------------------------------------------------------
# What to review before a page is shared. One function works it out, from the cards that are on the page at the moment
# it is saved, for every kind of page: a card, a dashboard, a narrative, and a chart that carries a card's words. The
# note is for the person making the page. A page never shows it: a reader's file holds no review notes (see workings_html).
OMITTED = "Author review notes are omitted from this reader layout; see each card in the notebook or its card.checks."


LABELLED = {"scale_unread": "a number whose scale could not be followed", "currency": "a currency the data does not name", "chart_measure": "the chart shows another number than the words"}      # how the note names a line that lists no number


def to_review(named, without=()):
    """[(what the card is called, [its review lines])] for the cards with something about their numbers to look at.
    named: [(name, item)], where an item is a card, or a chart made for a card and showing its words.
    without: codes that say nothing about this page (a page of words has no chart to look at)."""
    found = []
    for name, item in named:
        card = item if hasattr(item, "checks") else None
        if card is None:
            card = getattr(item, "words_of", None)          # a card's chart, put on a page or saved on its own
            if not hasattr(card, "checks") or not (getattr(item, "title", "") or getattr(item, "subtitle", "")):
                continue
        lines = [check for check in card.checks or [] if code_of(check) in number_sources.REVIEW_CODES and code_of(check) not in without]
        if lines:
            found.append((name, lines))
    return found


def review_note(named, without=()):
    """The one line printed when a page is saved, or "" when no card on it has anything to review."""
    found = to_review(named, without)
    if not found:
        return ""

    def short(lines):
        said = []
        for line in lines:
            listed = getattr(line, "items", None) or []
            code = code_of(line)
            said += ([str(n) for n in listed] if code in ("numbers", "percent_unread", "currency") and listed else [str(listed[0])] if code == "percentage_points" and listed
                     else [LABELLED.get(code, "averaging rule")])
        return ", ".join(dict.fromkeys(said))
    count = len(found)
    return (f"Review before sharing: {count} card{'s' if count > 1 else ''} on this page {'have' if count > 1 else 'has'} numbers to look at: "
            + "; ".join(f"{name} ({short(lines)})" for name, lines in found) + ". " + OMITTED)


def card_html(card, size=None, chart=None, with_result=False, author=False, show_sources=True):
    """The card for a page: the answer first. size is the place it gets on the grid.
    with_result: the result under the words, closed, so a number pointed at can mark its cells (a card on its own;
    on a dashboard's grid the words still say the row and column).
    author: the notebook view for the person making the card, which also names any number that could not be traced
    to the result. A published page (saved card, dashboard, narrative, picture) shows only the traced numbers, and
    says nothing about the others; card.checks keeps them all.
    show_sources: False leaves the words plain, with no dotted line under the traced numbers."""
    size = card_size(size or card.size)
    labels = LABELS[card.lang]
    direction = "rtl" if card.lang == "ar" else "ltr"
    chart = chart if chart is not None else (resized(card, size) if card.chart is not None else None)
    if card.status in ("cannot answer", "failed"):
        title = labels["cannot"] if card.status == "cannot answer" else labels["failed"]
        body = f"<p class='ar-text'>{markup.inline(card.reason, card.lang)}</p>"
        if card.missing_columns:
            body += f"<p class='ar-text'><strong>{labels['missing']}:</strong> {html.escape(', '.join(card.missing_columns))}</p>"
        if card.nearest_columns:
            body += f"<p class='ar-text'><strong>{labels['nearest']}:</strong> {html.escape(', '.join(card.nearest_columns))}</p>"
        if card.status == "failed" and card.sql:
            body += (f"<pre dir='ltr' style='white-space:pre-wrap;font-size:12px;background:#f4f4f4;padding:8px;margin:8px 0 0'>"
                     f"{html.escape(card.sql)}</pre>")
        return (f"<section class='ar-card ar-answer' dir='{direction}' lang='{card.lang}' style='--across:{size[0]};--down:{size[1]}'>"
                f"<h2 class='ar-title'>{html.escape(title)}</h2><p class='ar-subtitle'>{html.escape(card.question)}</p>{body}</section>")
    title = f"<h2 class='ar-title'>{markup.inline(card.title, card.lang)}</h2>" if card.title else ""
    subtitle = f"<p class='ar-subtitle'>{markup.inline(card.subtitle, card.lang)}</p>" if card.subtitle else ""
    key = number_sources.new_key()
    words = markup.inline(card.text, card.lang)
    text = f"<p class='ar-text'>{number_sources.marked(words, card, key, author) if show_sources else words}</p>" if card.text else ""
    for line in (number_sources.review_lines(card) if author else []):   # the author's view: what needs a look, said once, here
        text += f"<p class='ar-note ar-review'>{line}</p>"
    picture = ""
    if chart is not None:
        notes = "".join(f"<p class='ar-note'>{html.escape(n.replace(chr(8207), ''))}</p>" for n in chart.plan.notes
                        if not n.startswith("Chosen from task"))
        picture = chart.key_html() + chart.body + notes
    sources = number_sources.result_table(card, key) if with_result else ""
    script = number_sources.SCRIPT if "class='ar-n " in text else ""
    return (f"<section class='ar-card ar-answer' dir='{direction}' lang='{card.lang}' style='--across:{size[0]};--down:{size[1]}'>"
            f"{title}{subtitle}{text}{picture}{sources}</section>{script}")


def facts_line(card):
    labels = LABELS[card.lang]
    facts = card.facts
    if not facts:
        return ""
    if "rows_used" in facts:
        return labels["rows"].format(table=f"{facts['rows_in_table']:,}", used=f"{facts['rows_used']:,}", result=f"{facts['rows_in_result']:,}")
    return labels["rows_short"].format(table=f"{facts['rows_in_table']:,}", result=f"{facts['rows_in_result']:,}")


def data_line(card, lang=None):
    """Where the card's data came from and when it was loaded: "Dubai Land Department (sales.csv), as of 2026-12-10 08:15"."""
    data = card.data or {}
    named, file, loaded = data.get("named_source"), data.get("source"), data.get("as_of")
    where = f"{named} ({file})" if named and file and file != "a DataFrame" else (named or file or "")
    if loaded:
        where += f"{', ' if where else ''}{LABELS[lang or card.lang]['as_of']} {loaded}"
    return where


def page_source(cards, lang):
    """The source line of a page when its author gave none: the cards' named source and the date of their data,
    when every card that has a named source agrees. Otherwise nothing."""
    data = [c.data for c in cards if getattr(c, "data", None) and c.data.get("named_source")]
    names = {d["named_source"] for d in data}
    if len(names) != 1:
        return ""
    dates = sorted(str(d["as_of"])[:10] for d in data if d.get("as_of"))
    return names.pop() + (f", {LABELS[lang]['as_of']} {dates[-1]}" if dates else "")


def workings_html(card, author=False, chart=True):
    """The workings, one click away.

    A page that is given to a reader holds what explains the answer, and only what is listed here: the question, the
    plan, the query, the row counts, the chart rule and settings, what kinds of information were sent to the model, the
    source and date of the data, and the model's name. How the card came to be stays with its author: earlier drafts,
    what was asked of the model along the way, and the review notes. author: the notebook view, which adds those.
    chart: False for a page that has no charts."""
    labels = LABELS[card.lang]
    parts = [f"<p><strong>{labels['question']}:</strong> {html.escape(card.question)}</p>"]
    if card.outline:
        parts.append(f"<p><strong>{labels['plan']}:</strong></p><ul>" + "".join(f"<li>{html.escape(l)}</li>" for l in card.outline) + "</ul>")
    if card.sql:
        parts.append(f"<p><strong>{labels['query']}:</strong></p><pre dir='ltr'>{html.escape(card.sql)}</pre>")
    if card.facts:
        parts.append(f"<p>{html.escape(facts_line(card))}</p>")
    if card.task and chart:
        parts.append(f"<p><strong>{labels['task']}:</strong> <bdi>{html.escape(card.task)}</bdi></p>")
    if author and card.checks:
        parts.append(f"<p><strong>{labels['checks']}:</strong></p><ul>" + "".join(f"<li dir='ltr'>{html.escape(c)}</li>" for c in card.checks) + "</ul>")
    if chart and card.chart is not None:
        parts.append(f"<p><strong>{labels['chart']}:</strong></p><pre dir='ltr'>{html.escape(card.chart.code)}</pre>")
    if author and card.changes:
        parts.append(f"<p><strong>{labels['changes']}:</strong></p><ol dir='ltr'>" +
                     "".join(f"<li><code>{html.escape(json.dumps(c, ensure_ascii=False, default=str))}</code></li>" for c in card.changes) + "</ol>")
    sent = (card.context or {}).get("sent") or {}
    if sent:
        steps = {"analyst": labels["sent_analyst"], "writer": labels["sent_writer"]}
        parts.append(f"<p class='ar-note'>{labels['sent']}: " + " ".join(
            f"<bdi dir='ltr'>{html.escape(steps[step])}: {html.escape(', '.join(sent[step]))}.</bdi>" for step in steps if sent.get(step)) + "</p>")
    data = data_line(card)
    if data:
        parts.append(f"<p class='ar-note'>{labels['data']}: <bdi>{html.escape(data)}</bdi></p>")
    model = card.settings.get("model", "")
    parts.append(f"<p class='ar-note'>{labels['settings']}: <bdi>{html.escape(str(model))}</bdi> · {labels['documentation']}: "
                 f"{html.escape(card.data.get('documentation') or labels['none'])}</p>")
    direction = "rtl" if card.lang == "ar" else "ltr"
    return (f"<details class='ar-workings' dir='{direction}' lang='{card.lang}'><summary>{labels['workings']}</summary>"
            f"{''.join(parts)}</details>")


def card_style(card):
    if card.chart is not None:
        return card.chart.style
    from .charts.style import read_style
    return read_style()


def prompt_code(card):
    """After redraw(prompt=...): the same chart as a line of code, to copy and change. None otherwise."""
    last = card.changes[-1] if card.changes else {}
    redraw = last.get("redraw") if isinstance(last, dict) else None
    if isinstance(redraw, dict) and redraw.get("prompt") is not None and last.get("code"):
        return last["code"]
    return None


def repr_html(card):
    style = card_style(card)
    across = card.size[0]
    width = across * (float(style["canvas_width"]) - 2 * float(style["gap"])) / 3 + (across - 1) * float(style["gap"])
    code = prompt_code(card)
    shown = (f"<div style='max-width:{width:.0f}px;margin:6px 0 0 0;font-size:12px;font-family:&quot;{style['font']}&quot;, sans-serif;color:{style['muted_colour']}' dir='ltr'>"
             f"{html.escape(LABELS[card.lang]['as_code'])}:<pre dir='ltr' style='white-space:pre-wrap;font-size:12px;background:#f4f4f4;"
             f"padding:6px 8px;margin:4px 0 0;color:#1A1A1A'>{html.escape(code)}</pre></div>") if code else ""
    return for_notebook(f"<style>{chart_css(style)}{card_css(style)}</style><div class='ar-grid'>{card_html(card, with_result=True, author=True)}</div>"
                        f"{shown}<div style='max-width:{width:.0f}px'>{workings_html(card, author=True)}</div>", style["font"])


def card_text(card):
    if card.status in ("cannot answer", "failed"):
        lines = [LABELS["en"]["cannot" if card.status == "cannot answer" else "failed"] + ".", card.reason]
        if card.missing_columns:
            lines.append("Not in the data: " + ", ".join(card.missing_columns))
        if card.nearest_columns:
            lines.append("Nearest columns: " + ", ".join(card.nearest_columns))
        if card.status == "failed" and card.sql:
            lines.append("SQL:\n" + card.sql)
        return "\n".join(l for l in lines if l)
    lines = [markup.plain(card.title), markup.plain(card.subtitle), "", markup.plain(card.text), ""]
    if card.chart is not None:
        lines.append(f"Chart: {card.chart.plan.chart_type}. " + facts_line(card))
    if data_line(card, "en"):
        lines.append("Data: " + data_line(card, "en"))
    if card.checks:
        lines += ["Checks:"] + [f"  - {c}" for c in card.checks]
    if prompt_code(card):
        lines.append("As code: " + prompt_code(card))
    lines.append("Workings: card.outline, card.sql, card.result, card.chart.plan, card.log")
    return "\n".join(lines)


def card_css(style):
    return _card_css(style) + number_sources.CSS


def _card_css(style):
    return f"""
.ar-text {{ font-size: {style.px('card_subtitle_size') + 1}px; line-height: 1.45; margin: 8px 0 0 0; color: {style['text_colour']}; }}
.ar-warning {{ color: {style['highlight_text_colour']}; }}
.ar-mark {{ background: none; color: {style['highlight_text_colour']}; font-weight: 700; }}
.ar-workings {{ font-family: '{style['font']}', sans-serif; font-size: 13px; color: {style['text_colour']}; margin: 8px 0 20px 0; }}
.ar-workings summary {{ cursor: pointer; color: {style['muted_colour']}; }}
.ar-workings pre {{ background: #F4F6F5; padding: 8px 10px; border-radius: 4px; white-space: pre-wrap; font-size: 12px; text-align: left; }}
.ar-workings ul, .ar-workings ol {{ margin: 4px 0; }}
.ar-textcard {{ font-size: {style.px('card_subtitle_size') + 1}px; line-height: 1.5; overflow: auto; }}
.ar-textcard h3 {{ font-size: {style.px('card_title_size')}px; margin: 0 0 6px 0; }}
.ar-textcard h4, .ar-textcard h5 {{ font-size: {style.px('card_subtitle_size') + 2}px; margin: 10px 0 4px 0; }}
.ar-textcard p {{ margin: 0 0 8px 0; }}
.ar-textcard ul, .ar-textcard ol {{ margin: 0 0 8px 0; padding-inline-start: 20px; }}
.ar-textcard a {{ color: inherit; }}
"""
