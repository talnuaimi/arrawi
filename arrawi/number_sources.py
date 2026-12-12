"""Where each number in a card's words comes from, for the reader: point at a number to see its row and column.

This only looks: it matches the numbers already written against the result, after the card is made. It changes
nothing that is sent to the model and nothing about how a card is checked. The numbers the card's own check could not
find in the result are "not checked" (said in a grey line under the words); every other number is tied to the cells
it matches, worked out from cells (a total, a share, a difference), or, when the matching cannot show which cells,
simply "checked".
"""
import html
import json
import re

import pandas as pd

from .checks import FREE_NUMBERS, numbers_in

ROWS_SHOWN = 50            # rows of the result shown under the words for the marks: a longer result is cut, the words still say the row
MOST_PAIRS = 60            # differences and shares are looked for between the first rows only (a long result would be slow)

WORDS = {
    "en": {"cell": "One cell: row {row}, {column}.", "total": "Worked out: the total of {column}, all {rows} rows.",
           "share": "Worked out: {a} ÷ the total {total} of {column}.", "change": "Worked out: ({hi} − {lo}) ÷ {b}, {column}.",
           "difference": "Worked out: {a} − {b}, {column}.", "rows": "The number of rows in the result.",
           "several": "Could come from more than one place: {options}", "or": " or ",
           "checked": "Checked: it follows from the result or from facts about the data.",
           "not_checked": "Not checked: {n} was not found in this card's result. It may come from somewhere else, such as another card or the author.",
           "line": "Not checked against the result: {numbers}", "result": "The result the words come from",
           "first_rows": "The first {shown} of {total} rows."},
    "ar": {"cell": "خلية واحدة: الصف {row}، {column}.", "total": "محسوب: مجموع {column}، كل الصفوف ({rows}).",
           "share": "محسوب: {a} ÷ المجموع {total} في {column}.", "change": "محسوب: ({hi} − {lo}) ÷ {b}، {column}.",
           "difference": "محسوب: {a} − {b}، {column}.", "rows": "عدد صفوف النتيجة.",
           "several": "قد يأتي من أكثر من موضع: {options}", "or": " أو ",
           "checked": "تُحقّق منه: يأتي من النتيجة أو من معلومات عن البيانات.",
           "not_checked": "لم يُتحقّق منه: لم يوجد {n} في نتيجة هذه البطاقة. قد يأتي من مكان آخر، مثل بطاقة أخرى أو من الكاتب.",
           "line": "لم يُتحقّق منه مقابل النتيجة: {numbers}", "result": "النتيجة التي جاءت منها الأرقام",
           "first_rows": "أول {shown} من {total} صفًا."},
}


def not_checked(card):
    """The numbers the card's own check could not find in the result, as written: the same list as card.checks."""
    found = []
    for check in card.checks or []:
        if check.startswith("Numbers not found in the result: "):
            found += [n.strip() for n in check[len("Numbers not found in the result: "):].rstrip(".").split(", ") if n.strip()]
    return list(dict.fromkeys(found))


def _plain_number(value):
    return f"{value:,.0f}" if abs(value - round(value)) < 1e-9 else f"{value:,.2f}"


def _ties(result, value, tolerance, percent, words):
    """[(words, [(row, column), ...])] for one number."""
    numeric = [c for c in result.columns if pd.api.types.is_numeric_dtype(result[c]) and not pd.api.types.is_bool_dtype(result[c])]
    found = []
    if not percent:
        for column in numeric:
            for row, cell in result[column].items():
                if pd.notna(cell) and abs(float(cell) - value) <= tolerance:
                    found.append((words["cell"].format(row=row + 1, column=column), [(row, column)]))
        if found:
            return found
        for column in numeric:
            if abs(float(result[column].sum()) - value) <= tolerance and len(result) > 1:
                return [(words["total"].format(column=column, rows=len(result)), [(r, column) for r in result.index])]
    for column in numeric:
        cells = result[column].dropna().head(MOST_PAIRS)
        total = float(result[column].sum())
        for row, cell in cells.items():
            cell = float(cell)
            if percent and total and abs(cell / total * 100 - value) <= tolerance:
                found.append((words["share"].format(a=_plain_number(cell), total=_plain_number(total), column=column), [(row, column)]))
        for a_row, a in cells.items():
            for b_row, b in cells.items():
                a, b = float(a), float(b)
                if a_row == b_row or not b:
                    continue
                if percent and abs(abs(a - b) / abs(b) * 100 - value) <= tolerance:
                    found.append((words["change"].format(hi=_plain_number(max(a, b)), lo=_plain_number(min(a, b)), b=_plain_number(b), column=column), [(a_row, column), (b_row, column)]))
                if not percent and a > b and abs((a - b) - value) <= tolerance:
                    found.append((words["difference"].format(a=_plain_number(a), b=_plain_number(b), column=column), [(a_row, column), (b_row, column)]))
    if not found and not percent and len(result) == value:
        found.append((words["rows"], []))
    return found


def sources(card):
    """Every number in card.text, in order: {"written", "kind", "say", "cells"}. kind is "tied" (one or more possible
    sources, said in words), "checked" (the check found it, the matching cannot show the cells), "not_checked", or
    "free" (a small count such as "the top 3", left plain)."""
    if card.result is None or not card.text:
        return []
    words = WORDS["ar" if card.lang == "ar" else "en"]
    unchecked = set(not_checked(card))
    result = card.result.reset_index(drop=True)
    small = min(FREE_NUMBERS, len(result))
    out = []
    for written, value, tolerance, percent in numbers_in(card.text):
        if written in unchecked:
            out.append({"written": written, "kind": "not_checked", "say": words["not_checked"].format(n=written), "cells": []})
            continue
        if not percent and "." not in written and value == round(value) and 1 <= value <= small:
            out.append({"written": written, "kind": "free", "say": "", "cells": []})
            continue
        ties = _ties(result, value, tolerance, percent, words)
        if not ties:
            out.append({"written": written, "kind": "checked", "say": words["checked"], "cells": []})
        elif len(ties) == 1:
            out.append({"written": written, "kind": "tied", "say": ties[0][0], "cells": ties[0][1]})
        else:
            options = words["or"].join(t[0].rstrip(".") for t in ties[:3])
            out.append({"written": written, "kind": "tied", "say": words["several"].format(options=options) + ".",
                        "cells": [cell for t in ties[:3] for cell in t[1]]})
    return out


def marked(text_html, card, key):
    """The card's words as HTML (from markup.inline), with each tied or checked number wrapped so a reader can point at it."""
    found = sources(card)
    if not found:
        return text_html
    out, at = [], 0
    for number, entry in enumerate(found):
        if entry["kind"] in ("free",):
            continue
        where = _find_in_text(text_html, entry["written"], at)
        if where < 0:
            continue
        cells = json.dumps([[int(r), str(c)] for r, c in entry["cells"][:ROWS_SHOWN * 3]], ensure_ascii=False)
        look = "ar-n-checked" if entry["kind"] != "not_checked" else "ar-n-unchecked"
        say = html.escape(entry["say"], quote=True)
        out.append(text_html[at:where])
        out.append(f"<span class='ar-n {look}' tabindex='0' role='button' data-card='{key}' data-cells='{html.escape(cells, quote=True)}' "
                   f"title='{say}' aria-label='{html.escape(entry['written'], quote=True)}. {say}'>{text_html[where:where + len(entry['written'])]}</span>")
        at = where + len(entry["written"])
    out.append(text_html[at:])
    return "".join(out)


def _find_in_text(text_html, written, start):
    """Where the number starts in the HTML, outside tags, and not inside a longer number."""
    for match in re.finditer(re.escape(written), text_html[start:]):
        where = start + match.start()
        before, after = text_html[:where], text_html[where + len(written):]
        if before.rfind("<") > before.rfind(">"):
            continue
        if (before and (before[-1].isdigit() or before[-1] in ".,")) or (after and after[0].isdigit()):
            continue
        return where
    return -1


def unchecked_line(card):
    """The grey line under the words: the numbers that could not be checked, or "" when there are none."""
    numbers = not_checked(card)
    if not numbers:
        return ""
    words = WORDS["ar" if card.lang == "ar" else "en"]
    shown = "، ".join if card.lang == "ar" else ", ".join
    return words["line"].format(numbers=shown(f"<bdi dir='ltr'>{html.escape(n)}</bdi>" for n in numbers))


def result_table(card, key):
    """The result under the words, closed, with each cell named so a pointed-at number can mark it."""
    if card.result is None or not any(s["cells"] for s in sources(card)):
        return ""
    words = WORDS["ar" if card.lang == "ar" else "en"]
    result = card.result.reset_index(drop=True)
    shown = result.head(ROWS_SHOWN)
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in shown.columns)

    def cell(value):
        if isinstance(value, float) and value == value:
            return _plain_number(value)
        if hasattr(value, "strftime"):
            return str(value)[:10] if str(value).endswith("00:00:00") else str(value)
        return "" if value is None or (isinstance(value, float) and value != value) else f"{value:,}" if isinstance(value, int) else str(value)
    rows = "".join("<tr><td class='ar-r'>" + str(r + 1) + "</td>" + "".join(
        f"<td data-cell='{key}|{r}|{html.escape(str(c), quote=True)}'>{html.escape(cell(v))}</td>" for c, v in row.items()) + "</tr>"
        for r, row in shown.iterrows())
    more = f"<p class='ar-note'>{words['first_rows'].format(shown=ROWS_SHOWN, total=f'{len(result):,}')}</p>" if len(result) > ROWS_SHOWN else ""
    return (f"<details class='ar-sources' data-card='{key}'><summary>{html.escape(words['result'])}</summary>"
            f"<table dir='ltr'><tr><th></th>{head}</tr>{rows}</table>{more}</details>")


CSS = """
.ar-n { border-radius: 2px; padding: 0 1px; unicode-bidi: isolate; cursor: pointer; }
.ar-n-checked { text-decoration: underline dotted #8F9894 1.5px; text-underline-offset: 4px; text-decoration-skip-ink: none; }
.ar-n-unchecked { text-decoration: none; cursor: default; }
.ar-n:focus-visible { outline: 2px solid #1A1A1A; outline-offset: 2px; }
.ar-n.ar-on { background: #E6EBE9; }
.ar-n-tip { position: absolute; z-index: 5; max-width: 340px; background: #1A1A1A; color: #FFFFFF; font-size: 13px; line-height: 1.45;
            padding: 6px 9px; border-radius: 4px; pointer-events: none; }
.ar-sources summary { font-size: 13px; cursor: pointer; }
.ar-sources table { border-collapse: collapse; font-size: 12px; margin-top: 6px; }
.ar-sources td, .ar-sources th { border-bottom: 1px solid #E9EEEC; padding: 2px 8px; text-align: right; }
.ar-sources td.ar-r { color: #8F9894; }
.ar-sources td.ar-cell-on { background: #E6EBE9; font-weight: 700; box-shadow: inset 3px 0 0 #1A1A1A; }
@media print { .ar-n-checked { text-decoration: none; } .ar-sources, .ar-n-tip { display: none; } }
"""

# Small and optional: without it (a viewer that does not run scripts) the label still shows as the number's own tooltip.
SCRIPT = """<script>(function(){
if (window.__arrawiNumbers) return; window.__arrawiNumbers = true;
let kept = null, tip = null;
function clear(){ document.querySelectorAll('.ar-n.ar-on').forEach(s=>s.classList.remove('ar-on'));
  document.querySelectorAll('td.ar-cell-on').forEach(t=>t.classList.remove('ar-cell-on')); if (tip) { tip.remove(); tip = null; } }
function show(el){ clear(); el.classList.add('ar-on');
  tip = document.createElement('div'); tip.className = 'ar-n-tip'; tip.textContent = el.dataset.say; tip.dir = el.closest('[dir]') ? el.closest('[dir]').dir : 'ltr'; tip.style.fontFamily = getComputedStyle(el).fontFamily;
  document.body.appendChild(tip); const a = el.getBoundingClientRect();
  tip.style.top = (window.scrollY + a.bottom + 6) + 'px';
  tip.style.left = Math.max(8, Math.min(window.scrollX + a.left, window.scrollX + document.documentElement.clientWidth - tip.offsetWidth - 8)) + 'px';
  const box = document.querySelector(`.ar-sources[data-card="${el.dataset.card}"]`);
  JSON.parse(el.dataset.cells || '[]').forEach(([r, c]) => { if (!box) return;
    const td = box.querySelector(`td[data-cell="${el.dataset.card}|${r}|${c}"]`); if (td) td.classList.add('ar-cell-on'); }); }
function ready(){ document.querySelectorAll('.ar-n').forEach(el => { if (el.dataset.ready) return; el.dataset.ready = 1;
  el.dataset.say = el.getAttribute('title') || ''; el.removeAttribute('title');
  el.addEventListener('mouseenter', ()=>{ if (!kept) show(el); }); el.addEventListener('mouseleave', ()=>{ if (!kept) clear(); });
  el.addEventListener('focus', ()=>{ if (!kept) show(el); }); el.addEventListener('blur', ()=>{ if (!kept) clear(); });
  const keep = ()=>{ kept = kept === el ? null : el; if (kept) { show(el);
      const box = document.querySelector(`.ar-sources[data-card="${el.dataset.card}"]`); if (box && JSON.parse(el.dataset.cells||'[]').length) box.open = true; } else clear(); };
  el.addEventListener('click', keep);
  el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); keep(); } }); }); }
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready); else ready();
new MutationObserver(ready).observe(document.documentElement, {childList: true, subtree: true});
})();</script>"""
