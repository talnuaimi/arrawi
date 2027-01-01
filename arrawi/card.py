"""One ask gives one card: the answer first (title, subtitle, text, chart), and the workings one step away.

    card = table.ask("Which areas sold the most flats?")
    card = card.requery(prompt="flats only, not villas")     # a new query: 2 model calls
    card = card.requery(sql="SELECT ...")                    # your own query: 1 model call (the words)
    card = card.redraw(chart_type="column", top=5)           # the chart only: no model call
    card = card.reword(answer_in="ar")                       # new words from the same result: 1 model call
    card = card.reword(text="My own sentence.")              # your own words: no model call, numbers still checked
"""
import contextlib
import copy
import functools
import html
import io
import json
import os
import re
import time

import numpy as np
import pandas as pd

from . import __version__, card_chart, card_page, files, guard, markup, quantity, steps
from .card_page import LABELS, card_css  # noqa: F401  (Dashboard and Narrative use them from here)
from .charts.chart import Chart
from .charts.layout import card_size
from .charts.saved import documentation_of, table_from_saved, table_to_saved
from .charts.page import css as chart_css, font_faces
from .checks import Check, code_of, coded, language_of, with_codes
from .model import ArrawiProblem, chosen, settings, using

WORDS = {"title": 12, "subtitle": 15, "text": 40}
SAVED_FORM = 3            # the form of a saved card: 2 keeps every number in full and each column's kind; 3 saves lengths of time whole


def _language(value, name="answer_in"):
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("ar", "arabic", "عربي", "العربية"):
        return "ar"
    if text in ("en", "english"):
        return "en"
    raise ArrawiProblem(f"{name}={value!r} is not a language Arrawi writes. Use \"en\" or \"ar\".")


# What each part of a saved card must be, so a file that was changed by hand is refused with the part named,
# before anything is built from it. A part may also be missing or empty (null).
_TEXT, _LIST, _RECORD = (str,), (list,), (dict,)
SAVED_PARTS = {"question": _TEXT, "status": _TEXT, "reason": _TEXT, "title": _TEXT, "subtitle": _TEXT, "text": _TEXT, "sql": _TEXT,
               "task": _TEXT, "made": _TEXT, "missing_columns": _LIST, "nearest_columns": _LIST, "outline": _LIST, "checks": _LIST,
               "check_codes": _LIST, "check_items": _LIST, "currencies": _LIST, "currencies_sent": _LIST, "changes": _LIST, "log": _LIST, "size": _LIST,
               "language_given": _RECORD, "facts": _RECORD, "settings": _RECORD, "data": _RECORD, "context": _RECORD, "words": _RECORD,
               "result": _RECORD, "chart": _RECORD, "percentages": _RECORD, "chart_kinds": _RECORD, "chart_style": _RECORD, "chart_documentation": _RECORD,
               "told": _RECORD, "written_for": _LIST}
_PART_NAMES = {_TEXT: "text", _LIST: "a list", _RECORD: "a record of names and values"}


def _check_saved(saved, path):
    for name, kind in SAVED_PARTS.items():
        value = saved.get(name)
        if value is not None and not isinstance(value, kind):
            raise ArrawiProblem(f"{path} is not a saved card: its {name} should be {_PART_NAMES[kind]}.")
    size = saved.get("size")
    if size is not None and (len(size) != 2 or not all(isinstance(n, int) and not isinstance(n, bool) for n in size)):
        raise ArrawiProblem(f"{path} is not a saved card: its size should be two whole numbers.")
    if not all(isinstance(line, str) for line in saved.get("checks") or []):
        raise ArrawiProblem(f"{path} is not a saved card: its checks should be lines of text.")


def _words(max_words):
    words = dict(WORDS)
    if isinstance(max_words, dict):
        unknown = [k for k in max_words if k not in WORDS]
        if unknown:
            raise ArrawiProblem(f"max_words= takes title, subtitle and text, not {', '.join(unknown)}.")
        words.update({k: _whole(v) for k, v in max_words.items()})
    elif max_words is not None:
        words["text"] = _whole(max_words)
    return words


def _switch(name, value):
    """documentation= and stats= are on or off: True or False, also as numpy and pandas write them. Text is refused before
    any model is called: "False" in quotes is not False, and nobody would see that it was read as yes."""
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    raise ArrawiProblem(f"{name}= takes True or False, not {value!r}." + (" Write it without quotes." if isinstance(value, str) else ""))


LEFT_OUT = ("The table's documentation was not sent to the model. This card was saved by an earlier Arrawi, which did not keep "
            "whether you wanted it sent. To use it, ask the question again with table.ask(...).")


def _documentation_wanted(card):
    """Whether the person wanted the documentation sent, whatever there was to send at the time: True, False, or None
    when nobody can tell. A card saved by 0.1.4 or before wrote the same thing for "no" and for "there is none", so when
    its table had no documentation then, it does not say."""
    asked = card.context.get("documentation_asked")
    if "documentation_asked" in card.context:                # None: a requery of a card that did not say
        return None if asked is None else bool(asked)
    if card.context.get("documentation"):
        return True
    return None if "documentation" not in card.context or (card.data or {}).get("documentation") in (None, "none") else False


def _documentation_there(table):
    return bool(table.documentation or getattr(table, "row_line", None))


def _whole(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    if isinstance(value, bool) or number < 1:
        raise ArrawiProblem(f"max_words= takes whole numbers of 1 or more, not {value!r}.")
    return number


def ask(table, question, *, sql=None, answer_in=None, asked_in=None, documentation=True, stats=True, chart_type=None, size=(2, 1),
        max_words=None, model=None):
    """Ask a question about a table, or ask for something ("show me ..."). One ask gives one card.

    answer_in       "en" or "ar". Left out, the answer is in the language of the question.
    asked_in        the language of the question, when Arrawi should not work it out (for example Arabic written in Latin letters)
    documentation   send the table's documentation to the model (True) or only the column names (False)
    stats           send the summary of each column (ranges, most common values) to the model
    chart_type      a chart name, when you already know the chart you want
    size            the card's size on the three-unit grid, such as (2, 1); a dashboard redraws it at its own size
    max_words       the most words in the text (40), or {"title": 12, "subtitle": 15, "text": 40}
    model           a model for this one ask (and for later requery or reword of its card), in place of the table's
                    or arrawi.use's: table.ask("...", model="claude-opus-5-5")
    sql             your own query: the model does not write one, it only writes the words for your result.
                    table.ask("Average price by sale type", sql="SELECT sale_type, AVG(price_aed) AS price FROM sales GROUP BY 1")

    When the query has run but a later step fails (the words or the chart), ask still gives back the card, with the
    query and its result on it and card.reason saying which step failed. card.requery(sql=card.sql) tries again.
    """
    if not str(question or "").strip():
        raise ArrawiProblem("ask() needs a question or a request, such as \"Which areas sold the most flats?\".")
    if _looks_like_sql(question):
        raise ArrawiProblem("this looks like SQL. Write the question in words and put the query in sql=, for example "
                            "table.ask(\"Average price by sale type\", sql=\"SELECT ...\").")
    if sql is not None and not str(sql).strip():
        raise ArrawiProblem("sql= is empty. Give a SELECT query, or leave sql= out and the model writes one.")
    documentation, stats = _switch("documentation", documentation), _switch("stats", stats)
    _need_open(table, "ask")
    asked = _language(asked_in) or language_of(question, list(table.columns) + table.known_names()) or "en"
    own = {"model": model} if model is not None else {}
    with using(chosen(getattr(table, "own_settings", None), own)):       # the settings of this ask, taken once for all its steps
        card = Card(question=str(question).strip(), table=table, asked_in=asked, answer_in=_language(answer_in) or asked,
                    asked_in_given=asked_in is not None, answer_in_given=answer_in is not None, size=card_size(size),
                    words=_words(max_words), context={"documentation": documentation and _documentation_there(table),
                                                      "stats": stats, "documentation_asked": documentation})
        card.own_settings = own
        if sql is not None:
            card._run_own_query(str(sql))
        else:
            card._analyse()
        if card.status == "answered":
            _finish(card, chart_type=chart_type)
    return card


def _need_open(table, what):
    if getattr(table, "closed", False):
        raise ArrawiProblem(f"{what} needs the table's data, and this table was closed with table.close(). "
                            "Load it again with arrawi.Table(...).")


def _own_settings(method):
    """A card's requery, reword and redraw run with the settings of its table and of its own ask, taken once at the start."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with using(chosen(getattr(self.source, "own_settings", None), getattr(self, "own_settings", None))):
            return method(self, *args, **kwargs)
    return run


def _looks_like_sql(question):
    """A question that starts like a query: SELECT ... FROM, or WITH ... AS."""
    text = str(question).strip().lower()
    return bool(re.match(r"select\s.+\sfrom\s", text, re.S) or re.match(r"with\s+\w+\s+as\s*\(", text))


def _finish(card, chart_type=None):
    """Words and chart for a card whose query has run. If one of them fails, the card is still given back, with the
    query and its result on it, so the work is not lost; card.reason says which step failed."""
    chart_type = chart_type or getattr(card, "asked_chart", None)      # a chart named in the question comes back when it fits
    for name, step in (("words", lambda: card._write()), ("chart", lambda: card._draw(chart_type=chart_type))):
        try:
            step()
        except ArrawiProblem as problem:
            card.status, card.failed_step = "failed", name
            card.reason = (f"The query ran, but the {name} could not be {'written' if name == 'words' else 'drawn'}: "
                           f"{str(problem).rstrip('.')}. The SQL and its result are on the card; "
                           "card.requery(sql=card.sql) tries again.")
            return

class Card:
    """One answer: title, subtitle, text and chart, with everything that made it (question, plan, query, result, log)."""

    def __init__(self, question, table=None, asked_in="en", answer_in="en", asked_in_given=False, answer_in_given=False,
                 size=(2, 1), words=None, context=None):
        self.question = question
        self.source = table
        self.asked_in, self.answer_in = asked_in, answer_in
        self.language_given = {"asked_in": asked_in_given, "answer_in": answer_in_given}
        self.size = tuple(size)
        self.words = dict(words or WORDS)
        self.context = dict(context or {})
        self.status, self.reason = "new", ""
        self.missing_columns, self.nearest_columns = [], []
        self.outline, self.sql, self.task = [], None, None
        self.asked_chart = None                                  # a chart the person named in the question
        self.query_by = None                 # who wrote the query: "model" or "you"
        self.failed_step = None              # "words" or "chart" when the query ran but a later step failed
        self.result, self.facts = None, {}
        self.title = self.subtitle = self.text = ""
        self.highlight = self.unit = None
        self.chart = None
        self.checks, self.log, self.changes = [], [], []
        self.own_settings = {}                               # a model chosen for this card's own ask (ask(model=...))
        self.written_for = None                              # the number columns the chart showed when the words were written (card_chart.note_measure)
        self.told = None                                     # what the table said about the result (steps.told)
        self.percentages = self.currencies = self.currencies_sent = None   # set on a card loaded from a file: what its result's
                                                              # columns are, kept until a new query replaces the result
        self.settings = {**settings(), "arrawi": __version__}
        self.made = time.strftime("%Y-%m-%d %H:%M:%S")
        self.data = {"source": getattr(table, "source", None), "named_source": getattr(table, "named_source", None),
                     "as_of": getattr(table, "loaded", None), "fingerprint": getattr(table, "fingerprint", None),
                     "documentation": getattr(table, "documentation_status", "none")}

    def _need_table(self, what):
        if self.source is None:
            raise ArrawiProblem(f"{what} needs the table this card came from. Load the card with Card.load(path, table=table).")
        _need_open(self.source, what)

    # ------------------------------------------------------------------------------------------------------------------
    # The steps live in steps.py (model steps), card_chart.py (the chart) and card_page.py (how a card looks)
    # ------------------------------------------------------------------------------------------------------------------
    def _analyse(self, correction=None):
        steps.analyse(self, correction)

    def _write(self):
        steps.write(self)

    def _word_problems(self):
        return steps.word_problems(self)

    def _draw(self, chart_type=None):
        card_chart.first_chart(self, chart_type)
        card_chart.words_are_new(self)

    def _resized(self, size):
        return card_chart.resized(self, size)

    def html(self, size=None, chart=None, show_sources=True):
        """The card for a page: the answer first. size is the place it gets on the grid. show_sources=False leaves out
        the dotted lines under the numbers traced to the result."""
        return card_page.card_html(self, size, chart, show_sources=show_sources)

    def facts_line(self):
        return card_page.facts_line(self)

    def workings_html(self):
        """The workings as a reader's page shows them: question, plan, query, row counts and chart code. The review notes
        and the changes made along the way are in the notebook view of the card, never in a page."""
        return card_page.workings_html(self)

    def _style(self):
        return card_page.card_style(self)

    def _repr_html_(self):
        return card_page.repr_html(self)

    def __repr__(self):
        return card_page.card_text(self)

    # ------------------------------------------------------------------------------------------------------------------
    # Corrections: each returns a new card and keeps this one as it is
    # ------------------------------------------------------------------------------------------------------------------
    def _next(self, change):
        card = copy.copy(self)
        card.checks, card.log, card.changes = list(self.checks), list(self.log), list(self.changes) + [change]
        card.outline, card.facts, card.context = list(self.outline), dict(self.facts), dict(self.context)
        card.parent = self
        card.settings = {**settings(), "arrawi": __version__}
        card.made = time.strftime("%Y-%m-%d %H:%M:%S")
        return card

    def _data_now(self):
        """A new query reads the table the card has now, so the card names that data, and says so when it is not
        the data the first answer came from."""
        table, before = self.source, dict(self.data or {})
        self.data = {"source": table.source, "named_source": table.named_source, "as_of": table.loaded,
                     "fingerprint": table.fingerprint, "documentation": table.documentation_status}
        if before.get("fingerprint") and before["fingerprint"] != table.fingerprint:
            self.changes[-1] = {**self.changes[-1], "data_before": {k: before.get(k) for k in ("source", "named_source", "as_of", "fingerprint")}}
            self.checks.append(Check("data", "The data is not the data the earlier card was made from"
                               + (f" ({before.get('named_source') or before.get('source')}, as of {before.get('as_of')})." if before.get("source") else ".")))

    def _run_own_query(self, sql):
        """Your own query in place of the model's: no plan, no chart rule; the chart is picked from the result."""
        self.outline, self.task, self.query_by = [], None, "you"
        self.context["sent"] = {k: v for k, v in self.context.get("sent", {}).items() if k != "analyst"}   # no model wrote this query
        try:
            self.result, warnings, self.facts = guard.run(sql, self.source)
            self.sql, self.status = sql, "answered"
            self.checks = warnings + steps.result_notes(self) + self.checks
        except guard.QueryProblem as problem:
            self.status, self.reason, self.sql = "failed", str(problem), sql

    @_own_settings
    def requery(self, prompt=None, sql=None):
        """A new query for the same question: in words (prompt=, 2 model calls) or your own SQL (sql=, 1 model call).
        It uses the documentation the table has now, unless the question was asked with documentation=False."""
        if (prompt is None) == (sql is None):
            raise ArrawiProblem("requery takes one of prompt= (a correction in words) or sql= (your own query).")
        self._need_table("requery")
        card = self._next({"requery": {"prompt": prompt} if prompt is not None else {"sql": sql}})
        card.checks, card.failed_step = [], None
        card.result, card.chart, card.reason, card.missing_columns, card.nearest_columns = None, None, "", [], []
        card.title = card.subtitle = card.text = ""         # the old words described the old result
        card.highlight = card.unit = None
        card.percentages = card.currencies = card.currencies_sent = None    # the new result is read from the table it came from
        card.told = None
        wanted = _documentation_wanted(self)                 # the documentation the table has now, unless you switched it off
        there = _documentation_there(self.source)
        card.context["documentation"] = bool(wanted) and there
        card.context["documentation_asked"] = wanted
        card.facts, card.context["sent"] = {}, {}            # the row counts and what the models were sent belong to the
        card._data_now()                                     # old attempt: the new card holds only its own
        if wanted is None and there:                         # never sent on a guess
            card.checks.append(Check("documentation", LEFT_OUT))
        if prompt is not None:
            card._analyse(correction=prompt)                 # (the analyst is shown the old plan and query to correct)
            if card.status == "cannot answer":               # no new query was written: the old one is not this card's
                card.sql, card.task, card.asked_chart = None, None, None
        else:
            card._run_own_query(sql)
        if card.status == "answered":
            _finish(card)
        return card

    @_own_settings
    def redraw(self, prompt=None, size=None, **options):
        """The same result drawn again with other chart settings. No model call, unless you write a prompt.

        card.redraw(chart_type="column"), card.redraw(sort="sales", ascending=True), card.redraw(top=5, other=True),
        card.redraw(breakdown="status", panels="area_name"), card.redraw(prompt="small multiples by area")
        """
        if self.chart is None:
            raise ArrawiProblem("this card has no chart to redraw." + (f" {self.reason}" if self.reason else ""))
        chart = self.chart
        records = []
        if prompt is not None:
            from .charts.prompt import options_from_prompt
            asked = options_from_prompt(prompt, chart, log=records, typed=options)
            asked.update(options)
            options = asked
        if size is not None:
            card = self._next({"redraw": {"size": list(card_size(size))}})
            card.size = card_size(size)
            card.chart = self._resized(size)
            chart = card.chart
            if not options:
                return card
        else:
            card = None
        new_chart = card_chart.with_percent(self, chart.redraw(**options))
        if prompt is not None and new_chart.code == chart.code:      # asked for what the chart already is: no error, a note
            from .charts.prompt import ALREADY
            new_chart.plan.notes.insert(0, ALREADY["ar" if new_chart.plan.lang == "ar" else "en"])
        change = {"redraw": {"prompt": prompt, "options": options} if prompt is not None else options, "code": new_chart.code}
        card = card._next(change) if card is not None else self._next(change)
        card.chart = new_chart
        card_chart.note_measure(card, chart)
        card.log += records
        return card

    @_own_settings
    def reword(self, text=None, title=None, subtitle=None, answer_in=None, max_words=None):
        """New words for the same result. Your own words (text=, title=, subtitle=): no model call, numbers still checked.
        answer_in= or max_words=: the model writes again from the same result (1 model call)."""
        own = {k: v for k, v in (("text", text), ("title", title), ("subtitle", subtitle)) if v is not None}
        model = {k: v for k, v in (("answer_in", answer_in), ("max_words", max_words)) if v is not None}
        if not own and not model:
            raise ArrawiProblem("reword takes text=, title= or subtitle= (your own words), or answer_in= or max_words= (new words from the model).")
        if own and model:
            raise ArrawiProblem("reword takes your own words or new words from the model, not both at once.")
        if self.result is None:
            raise ArrawiProblem("this card has no result to describe." + (f" {self.reason}" if self.reason else ""))
        card = self._next({"reword": {**own, **model}})
        if own:
            for name, value in own.items():
                setattr(card, name, str(value))
            found = ("numbers", "percent_unread", "percentage_points", "currency")      # worked out again from the words as they are now
            card.checks = [c for c in card.checks if code_of(c) not in found + ("length",) + (("chart_measure",) if "text" in own else ())]
            card.checks += [p for p in card._word_problems() if code_of(p) in found]
            if card.status == "failed" and card.failed_step == "words" and "text" in own and markup.plain(card.text).strip():
                card.status, card.failed_step, card.reason = "answered", None, ""     # the model's words failed; your text completes the card
                if card.chart is None:
                    card._draw(chart_type=card.asked_chart or None)
            if card.chart is not None:                      # the picture leaves room for the words above it
                card.chart = card_chart.with_words(card.chart, card.title, f"{card.subtitle} {markup.plain(card.text)}")
            if "text" in own:
                card_chart.words_are_new(card)
            return card
        if answer_in is not None:
            card.answer_in = _language(answer_in)
            card.language_given = {**card.language_given, "answer_in": True}
        if max_words is not None:
            card.words = _words(max_words)
        said = [line for line in card.checks if code_of(line) == "chart_measure"]
        card._write()
        if card.status == "failed" and card.failed_step == "words":   # the words failed before and are written now: the card is whole
            card.status, card.failed_step, card.reason = "answered", None, ""
            if card.chart is None:
                card._draw()
                return card
        if card.chart is not None:
            card.chart = card_chart.with_percent(card, card_chart.refreshed(card, card.chart).copy(lang=card.answer_in, title=card.title,
                                                                       subtitle=f"{card.subtitle} {markup.plain(card.text)}"))
        card.checks = card.checks + said
        if card_chart.speaks_of_the_chart(card, self):
            card.checks = [line for line in card.checks if line not in said]
            card_chart.words_are_new(card)
        return card

    # ------------------------------------------------------------------------------------------------------------------
    # Showing and saving
    # ------------------------------------------------------------------------------------------------------------------
    @property
    def lang(self):
        return self.answer_in

    def to_dict(self):
        """Everything on the card, as plain data. Never the key."""
        result = table_to_saved(self.result) if self.result is not None else None
        documentation = self.chart.documentation if self.chart is not None else None
        return {"arrawi_card": SAVED_FORM, "made": self.made, "question": self.question, "asked_in": self.asked_in, "answer_in": self.answer_in,
                "language_given": self.language_given, "status": self.status, "reason": self.reason,
                "missing_columns": self.missing_columns, "nearest_columns": self.nearest_columns,
                "title": self.title, "subtitle": self.subtitle, "text": self.text, "highlight": self.highlight, "unit": self.unit,
                "outline": self.outline, "sql": self.sql, "task": self.task, "asked_chart": self.asked_chart, "query_by": self.query_by,
                "failed_step": self.failed_step, "facts": self.facts, "result": result,
                "chart": self.chart.plan.to_dict() if self.chart is not None else None,
                "chart_kinds": self.chart.kinds if self.chart is not None else None,
                "chart_style": self.chart.style_changes() if self.chart is not None else {},
                "chart_colours": self.chart.colours if self.chart is not None else None,
                "chart_documentation": documentation_of(documentation, self.result.columns) if self.result is not None else {},
                "size": list(self.size), "words": self.words,
                "context": self.context, "checks": [str(c) for c in self.checks], "check_codes": [code_of(c) for c in self.checks],
                "check_items": [getattr(c, "items", None) for c in self.checks],
                "told": steps.told(self) if self.result is not None else None,
                "percentages": steps.percentages_to_save(self), "currencies": steps.currencies_to_save(self),
                "currencies_sent": steps.currencies_to_save(self, sent_only=True), "changes": self.changes, "settings": self.settings, "data": self.data,
                "written_for": self.written_for,
                "log": self.log}

    def save(self, path):
        """Save the card: .png or .svg (a picture of the card: title, words, colour key and chart, on white),
        .html (the card and its workings, for a reader: no earlier drafts, no review notes) or .json (your working copy:
        everything, drafts and requests to the model included, to load again). The chart alone: card.chart.save("chart.png")."""
        extension = os.path.splitext(str(path))[1].lower()
        if extension not in (".png", ".svg", ".json", ".html", ".htm"):
            raise ArrawiProblem(f"a card is saved as .html, .json, .png or .svg, not {extension or 'a file with no ending'}.")
        folder = os.path.dirname(os.path.abspath(str(path)))
        if not os.path.isdir(folder):
            raise ArrawiProblem(f"there is no folder {folder} to save into.")
        if extension in (".png", ".svg"):
            from . import picture
            written = files.write(path, picture.card_png(self) if extension == ".png" else picture.card_svg(self).encode("utf-8"))
            self.review(say=True)
            return written
        if extension == ".json":
            return files.write(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=1, default=str))
        style = self._style()
        direction = "rtl" if self.lang == "ar" else "ltr"
        page = (f"<!DOCTYPE html><html lang='{self.lang}' dir='{direction}'><head><meta charset='utf-8'>"
                f"<title>{html.escape(markup.plain(self.title) or self.question)}</title><style>{font_faces()}\n"
                f"body {{ margin: 0 16px; background: #F7F8F7; }}{chart_css(style)}{card_css(style)}</style></head><body>"
                f"<div class='ar-page'><div class='ar-grid'>{card_page.card_html(self, with_result=True)}</div>{self.workings_html()}</div></body></html>")
        written = files.write(path, page)
        self.review(say=True)
        return written

    @property
    def kinds(self):
        """What each column of the result holds, as Arrawi reads it: {"n": "count", "average_rate": "percentage",
        "change": "percentage points", "total": "amount", "year": "year", ...}. Worked out once when the result is made
        and kept with the card; the check on the words and the picture both go by it."""
        if self.result is None:
            return {}
        found = {entry["column"]: entry["what"] for entry in quantity.record(self) if entry["what"] and entry["what"] != quantity.UNREAD}
        other = {name: kind for name, kind in steps.told(self)["kinds"].items() if kind != "percentage"}   # a year, a place, a code
        return {**found, **other}

    def review(self, say=False):
        """What to look at before this card is shared: its own review lines about its numbers, as one note ("" when
        there are none). A saved page or picture never shows them."""
        note = card_page.review_note([(f"\"{markup.plain(self.title)}\"" if self.title else "this card", self)])
        if say and note:
            print(note)
        return note

    def __setattr__(self, name, value):
        if name == "checks" and value is not None:
            value = with_codes([value] if isinstance(value, str) else value)                       # every line carries its code, wherever it came from
        if name == "chart" and value is not None:           # a card's chart carries the card's words: it knows whose they are,
            value.words_of = self                           # so the chart saved or put on a page alone is reviewed with them
        object.__setattr__(self, name, value)

    @classmethod
    def load(cls, path, table=None):
        """A saved card (.json). Give table= to requery it."""
        if not os.path.exists(str(path)):
            raise ArrawiProblem(f"there is no file at {path}.")
        if table is not None and not hasattr(table, "fingerprint"):
            raise ArrawiProblem("table= takes the arrawi.Table the card is about, for example Card.load(\"card.json\", table=arrawi.Table(\"sales.csv\")).")
        try:
            with open(path, encoding="utf-8") as file:
                saved = json.load(file)
        except (ValueError, UnicodeDecodeError) as problem:
            raise ArrawiProblem(f"{path} is not a saved card. Cards are loaded from the .json file card.save() writes.") from problem
        if not isinstance(saved, dict) or "question" not in saved or "arrawi_card" not in saved:
            raise ArrawiProblem(f"{path} is not a saved card. Cards are loaded from the .json file card.save() writes.")
        if not isinstance(saved["arrawi_card"], int) or isinstance(saved["arrawi_card"], bool) or saved["arrawi_card"] < 1:
            raise ArrawiProblem(f"{path} is not a saved card. Cards are loaded from the .json file card.save() writes.")
        if saved["arrawi_card"] > SAVED_FORM:
            raise ArrawiProblem(f"{path} was saved by a newer Arrawi than this one. Update Arrawi to open it: pip install --upgrade arrawi")
        _check_saved(saved, path)
        saved = {name: value for name, value in saved.items() if not (value is None and name in SAVED_PARTS)}   # an empty part is a missing part
        if "question" not in saved:                          # the one part a card cannot do without
            raise ArrawiProblem(f"{path} is not a saved card: it has no question.")
        try:
            languages = [_language(saved[name]) or "en" for name in ("asked_in", "answer_in")]
        except (ArrawiProblem, KeyError) as problem:
            raise ArrawiProblem(f"{path} is not a saved card: its language is not one Arrawi writes.") from problem
        try:
            card = cls._from_saved(saved, path, table, languages)
            card._opens()
            return card
        except ArrawiProblem:
            raise
        except Exception as problem:                         # a part that was changed or damaged by hand: said by its name
            raise ArrawiProblem(f"{path} is not a saved card: its {cls._damaged_part(saved, path, languages)} does not read.") from problem

    def _opens(self):
        """Every part of the card that is shown is read once."""
        repr(self)
        card_page.workings_html(self, author=True)

    @classmethod
    def _damaged_part(cls, saved, path, languages):
        """The name of the part without which the file opens, or "content" when it is not one part alone."""
        with contextlib.redirect_stdout(io.StringIO()):
            for name in SAVED_PARTS:
                if name in saved and name != "question":
                    try:
                        cls._from_saved({key: value for key, value in saved.items() if key != name}, path, None, languages)._opens()
                        return name
                    except Exception:
                        continue
        return "content"

    @classmethod
    def _from_saved(cls, saved, path, table, languages):
        card = cls(saved["question"], table=table, asked_in=languages[0], answer_in=languages[1],
                   size=tuple(saved.get("size", (2, 1))), words=saved.get("words"), context=saved.get("context"))
        for name in ("language_given", "status", "reason", "missing_columns", "nearest_columns", "title", "subtitle", "text",
                     "highlight", "unit", "outline", "sql", "task", "asked_chart", "query_by", "failed_step", "facts", "checks", "changes",
                     "settings", "data", "log", "made"):
            if name in saved:
                setattr(card, name, saved[name])
        card.checks = coded(list(card.checks or []), saved.get("check_codes"), saved.get("check_items"))
        card.percentages = saved.get("percentages")          # which result columns are percentages, and the currencies the
        card.currencies = saved.get("currencies")            # data names: they belong to the saved result, and a table given
        card.currencies_sent = saved.get("currencies_sent")  # now is for the next query
        card.written_for = [str(c) for c in saved["written_for"]] if saved.get("written_for") is not None else None
        if saved.get("result"):
            try:
                card.result = table_from_saved(saved["result"])
            except (ValueError, KeyError, TypeError, AttributeError, IndexError) as problem:
                raise ArrawiProblem(f"{path} is not a saved card: its result table does not read ({problem}).") from problem
        if card.result is not None:                          # what the result's own table said about it, never this one
            if isinstance(saved.get("told"), dict):
                card.told = {**steps.nothing_told(), **saved["told"]}
            elif (table is not None and not saved.get("percentages") and (card.data or {}).get("fingerprint")
                  and card.data["fingerprint"] == getattr(table, "fingerprint", None) and not getattr(table, "closed", False)):
                card.told = None                             # a file from before any of this was kept, given the very data it was
                steps.told(card)                             # made from: what that data says about the result is worked out now
            else:
                steps.told_by_an_older_file(card, saved.get("chart_documentation"))
        made_from = (card.data or {}).get("fingerprint")
        if table is not None and made_from and made_from != table.fingerprint:
            print("Note: this card was made from other data than the table you gave"
                  + (f" ({card.data.get('named_source') or card.data.get('source')})" if card.data.get("source") else "")
                  + ". It still shows that data. requery() will use the new table and say so on the card.")
        if saved.get("chart") and card.result is not None:
            from .charts.plan import Plan
            from .charts.style import read_style
            # The saved result keeps the documentation it was drawn with (its category order); a table given now is for
            # the next requery. Only a file from before the documentation was saved takes the table's.
            documentation = saved["chart_documentation"] if "chart_documentation" in saved \
                else (table.documentation if table is not None else None)
            documentation = documentation or None
            from .charts.chart import saved_kinds
            from .charts.plan import ChartProblem
            try:
                plan = Plan.from_dict(saved["chart"])
            except ChartProblem as problem:
                raise ArrawiProblem(f"{path} is not a saved card: {problem}") from problem
            card.chart = Chart.from_saved(card_chart.shown_frame(card), plan, kinds=saved_kinds(saved.get("chart_kinds"), card.result),
                               documentation=documentation, title=card.title,
                               subtitle=f"{card.subtitle} {markup.plain(card.text)}", style=read_style(**(saved.get("chart_style") or {})),
                               colours=saved.get("chart_colours") or None)
            # The unit is resolved again from what the result's numbers are, so a file drawn before Arrawi put the %
            # on itself shows it now. A unit you set with redraw(unit=...) is in the card's changes, and stays.
            yours = any(isinstance(change, dict) and "unit" in (change.get("redraw") or {}) for change in card.changes or [])
            card.chart = card_chart.with_percent(card, card.chart, proposed=not yours)
        return card
