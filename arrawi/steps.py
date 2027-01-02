"""The two model steps of an ask. The analyst writes the plan and the query; code checks and runs the query.
The writer writes the title, subtitle and text from the result; code checks every number and the length.
Each step changes the card it is given. Card.requery and Card.reword call them again."""
import copy
import re
from numbers import Real

import pandas as pd
import sqlglot
from sqlglot import exp

from . import guard, markup, quantity, scale
from .checks import AVERAGING_MAYBE, AVERAGING_RULE, NO_TEXT, NOT_FOUND, PERCENT_UNREAD, POINT_CHANGE, POINT_SCALE, SCALE_UNREAD, UNIT_UNREAD, LIMIT_IN_FULL, TEXT_SAYS, not_matched, NO_ROWS_CODES, TOO_MANY, WORD_CODES, Check, _named_share, code_of, currencies_in, _numbers_at, language_of, money_said, numbers_in, sentences, unsourced_currencies, unsourced_numbers
from .model import call
from .problem import ArrawiProblem
from .table import _documentation_words, clip, number_for_model
from .prompts import ANALYST, LANGUAGE_NAMES, WRITER, analyst_form, task_list, writer_form
from . import words
from .kinds import for_chart, of_result
from .lineage import averaging, compared_with, distinct_values_query
from .scale import beside_money
from .terms import glossary, place_terms, steady, term_problems

ROWS_TO_WRITER = 60
LONGEST_CELL = 200


def analyst_message(card, correction=None):
    table = card.source
    message = table.describe(documentation=card.context.get("documentation", True), stats=card.context.get("stats", True))
    message += f"\n\nAnswer language: {LANGUAGE_NAMES[card.answer_in]}.\nQuestion: {card.question}\n"
    if correction:
        message += ("\nAn earlier answer to this question used this plan and query:\n"
                    + "\n".join(f"- {line}" for line in card.outline) + f"\n{card.sql}\n"
                    + f"\nThe person asks for this change: {correction}\nWrite the new plan and query.\n")
    return message


def analyse(card, correction=None):
    card._need_table("A new query")
    system = ANALYST.format(language=LANGUAGE_NAMES[card.answer_in], table=card.source.name, tasks=task_list())
    message = analyst_message(card, correction)
    card.context["sent"] = {**card.context.get("sent", {}), "analyst": sent_to("analyst", card)}
    problem = None
    for attempt in range(2):
        reply, record = call("analyst", system, message, analyst_form())
        card.log.append(record)
        reply = _analyst_reply(reply)
        if not reply.get("possible", False):
            card.status = "cannot answer"
            card.reason = (reply.get("reason") or "").strip()
            columns = {c.lower(): c for c in card.source.columns}
            card.missing_columns = [m for m in reply.get("missing_columns") or [] if m and m.lower() not in columns]
            card.nearest_columns = [columns[n.lower()] for n in reply.get("nearest_columns") or [] if n and n.lower() in columns]
            card.outline = list(reply.get("outline") or [])
            return
        card.outline, card.sql, card.task = list(reply.get("outline") or []), reply.get("sql"), reply.get("task")
        card.asked_chart = _known_chart(reply.get("chart"))        # a chart the person named in the question, used first
        card.query_by = "model"
        try:
            result, warnings, facts = guard.run(card.sql, card.source)
        except guard.QueryProblem as found:
            problem = str(found)                           # the person sees the reason in full; the model only what it may know
            told = problem if card.context.get("stats", True) else found.for_model
            message += f"\nYour query could not be used: {told}\nWrite the plan and query again.\n"
            continue
        no_match = [w for w in warnings if code_of(w) in NO_ROWS_CODES]
        if no_match and attempt == 0:
            if card.context.get("stats", True):
                problem = " ".join(no_match)
                message += f"\nYour query ran, but: {problem}\nCheck the spelling of text values against the listed values and write it again.\n"
            else:                                           # stats=False: the model is never told the column's real values
                problem = " ".join(guard.without_values(w) for w in no_match)
                message += f"\nYour query ran, but: {problem}\nCheck the text values and write it again.\n"
            continue
        card.result, card.facts, card.status = result, facts, "answered"
        card.checks += warnings + result_notes(card)
        return
    card.status, card.reason = "failed", f"The query did not work after two tries: {problem}"


def write(card):
    if card.result is None:
        return
    words = card.words
    system = WRITER.format(language=LANGUAGE_NAMES[card.answer_in], title_words=words["title"],
                           subtitle_words=words["subtitle"], text_words=words["text"])
    total = len(card.result)
    long = total > ROWS_TO_WRITER
    half = ROWS_TO_WRITER // 2                          # a long result: its first and its last rows, so the newest periods
    full = quantity.in_full(as_sent(card))                # never "212,400" for 212,400 thousand: the numbers are multiplied out first
    shown = (pd.concat([full.head(half), full.tail(half)]) if long else full).copy()   # are never cut
    for column in shown.columns:                       # one long cell cannot make the model call cost more
        if _is_text(shown[column]):
            shown[column] = shown[column].map(lambda v: clip(v, LONGEST_CELL) if isinstance(v, str) else v)
    table_text = shown.to_csv(index=False, float_format=number_for_model).replace("\r\n", "\n")   # one line ending on every system
    if long:
        lines = table_text.splitlines()
        more = "many" if card.facts.get("result_cut") else f"{total - 2 * half:,}"
        table_text = "\n".join(lines[:half + 1] + [f"... {more} more rows, not shown to you here (never mention this to the reader) ..."]
                               + lines[half + 1:])
        summary = _summary_of(as_sent(card))
        if summary:
            whole = card.facts.get("rows_before_cut") if card.facts.get("whole_result") else None
            table_text += ("\n\nSummary of " + (f"all {whole or total:,} rows" if whole or not card.facts.get("result_cut") else "some of the rows, picked at random")
                           + (" of the whole result, worked out over every row (use these for totals, counts, averages, spread, lowest and highest):\n"
                              if whole else " (use these for spread, typical values, lowest and highest):\n") + summary)
    documented = []
    if card.context.get("documentation", True):
        kept_in = quantity.times_of(as_sent(card))
        described = told(card)["documentation"]            # as the table described them when the result was made
        for column in card.result.columns:
            if described.get(str(column)):
                source = told(card).get("documented_as", {}).get(str(column))     # the author's words in full, never cut
                full_now = " (The numbers of the result above are in full already.)" if str(column) in kept_in else ""
                documented.append(f"- {column}{f' ({source})' if source else ''}: {described[str(column)]}{full_now}")
    seen = as_sent(card)
    message = (f"Question: {card.question}\nAnswer in: {LANGUAGE_NAMES[card.answer_in]}\n\nPlan:\n"
               + "\n".join(f"- {line}" for line in card.outline)
               + f"\n\nQuery:\n{card.sql}\n\nResult ({(card.facts.get('rows_before_cut') if card.facts.get('result_cut') else None) or len(card.result):,} rows"
               + (" or more" if card.facts.get("result_cut") and card.facts.get("whole_result") is None else "")
               + (f", the first {half} and the last {half} shown" if long else "")
               + f"):\n{table_text}\n" + facts_for_writer(seen)
               + ("\nWhat the result's columns mean:\n" + "\n".join(documented) + "\n" if documented else "")
               + (glossary(english_of(card), terms_of(card)) if card.answer_in == "ar" else ""))
    from .card_chart import asks_for_the_chart
    message += f"\n{asks_for_the_chart(card)}\n" if asks_for_the_chart(card) else ""
    card.context["sent"] = {**card.context.get("sent", {}), "writer": sent_to("writer", card, described=bool(documented))}
    problems = []
    for attempt in range(2):
        reply, record = call("writer", system, message, writer_form())
        card.log.append(record)
        card.title, card.subtitle, card.text = (tidy(str(reply.get(k) or "").strip(), seen) for k in ("title", "subtitle", "text"))
        card.highlight, card.unit = None, _text_or_none(reply.get("unit"))   # nothing is highlighted unless you ask: redraw(highlight=...)
        problems = word_problems(as_sent(card))            # asked again only for what it could know, and told no more
        if not problems:
            break
        message += "\nYour last answer could not be used: " + " ".join(problems) + "\nWrite it again.\n"
    def has(found, code):
        return any(code_of(p) == code for p in found)
    if has(problems, "language") or has(problems, "empty"):      # one more try, then a plain refusal: never a card in the
        asked = ((f"\nWrite every word in {LANGUAGE_NAMES[card.answer_in]}.\n" if has(problems, "language") else "")   # wrong language, or with no text
                 + ("\nThe text is empty. Answer the question in the text.\n" if has(problems, "empty") else ""))
        reply, record = call("writer", system, message + asked, writer_form())
        card.log.append(record)
        card.title, card.subtitle, card.text = (tidy(str(reply.get(k) or "").strip(), seen) for k in ("title", "subtitle", "text"))
        card.unit = _text_or_none(reply.get("unit"))
        problems = word_problems(as_sent(card))
        if has(problems, "empty"):
            raise ArrawiProblem("the model gave no text to answer with, in three tries. "
                                "Try again; if it keeps happening, try another model with arrawi.use(model=...).")
        if has(problems, "language"):
            raise ArrawiProblem(f"the model wrote in another language, not {LANGUAGE_NAMES[card.answer_in]}, three times. "
                                "Try again; if it keeps happening, try another model with arrawi.use(model=...).")
    if as_sent(card) is not card:                          # the lines the author reads come from everything the table knows
        problems = word_problems(card)
    if card.unit and money_problems((card.unit,), card):   # a currency the data does not name never goes on the chart's numbers
        card.unit = None
    problems = _within_words(card, problems)
    card.checks = [c for c in card.checks if code_of(c) not in WORD_CODES]      # found again by their codes (checks.CODES)
    card.checks += problems


def tidy(text, card):
    """The model's words made regular by code, before they are checked: no highlight marks, separators in the
    result's numbers (1,865), the known Arabic terms steadied, and no "about" before a number given in full."""
    facts = [card.facts.get(k) for k in ("rows_in_table", "rows_used", "rows_in_result")]
    text = _with_separators(_unmarked(text), quantity.in_full(card), facts, of_result(card))
    if card.answer_in == "ar":
        text = steady(text, english_of(card), terms_of(card))
    if text and quantity.times_of(card) and not re.search(r"(?<!\d)(?!(?:19|20)\d\d(?!\d))[\d,.]*\d{3}", text):      # a heading of numbers that are shown in full
        text = scale.in_base_words(text)
    return _without_about(one_scale(text))


_THOUSANDS_OF = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{5,}(?:\.\d+)?)\s?(" + "|".join(
    re.escape(w) for w in sorted((w for w in words.SCALES if len(w) > 2), key=len, reverse=True)) + r")(?![^\W\d_]|[-\u2010\u2011][^\W\d_])", re.I)
_A_RANGE = re.compile(r"\d\s*(?:-|\u2013|\u2014|(?<![^\W\d_])(?:" + "|".join(re.escape(str(w)) for listed in words.WORDS["numbers"]["between_years"].values() for w in listed) + r"))\s*$", re.I)


def one_scale(text):
    """"212,400 thousand" is 212.4 million: a number of a thousand or more with a scale word is written in the next one."""
    def better(match):
        if _A_RANGE.search(text[:match.start()]):            # "between 1,200 and 1,300 thousand": the word is for both
            return match.group(0)
        value = float(match.group(1).replace(",", "")) * words.SCALES[match.group(2).lower()]
        steps = [(size, names) for size, names in words.SCALE_WORDS.items() if size <= value]
        if not steps or value >= 1e15:
            return match.group(0)
        size, names = max(steps)
        written = f"{value / size:,.3f}".rstrip("0").rstrip(".")
        if abs(float(written.replace(",", "")) * size - value) > 1e-9 * value:
            written = f"{value / size:,.1f}" if size < 1e6 else written      # 1,234,567 thousand: 1.235 billion
        word = names["ar" if re.search("[\u0621-\u064A]", match.group(2)) else "en"]
        return f"{written} {word.title() if match.group(2)[0].isupper() else word}"
    return _THOUSANDS_OF.sub(better, text) if text else text


_FULL_NUMBER = (r"(?:(?:" + words.CODE + r")\s?)?(\d{1,3}(?:,\d{3})+|\d{4,})(\.\d+)?(?![\d,]|\.\d|\s?(?:" + words.PERCENT + "|"
                + "|".join(re.escape(w) + (r"\b" if w.isascii() else "") for w in sorted(words.SCALES, key=len, reverse=True)) + "))")
_ABOUT = re.compile(r"(?:(?<![\u0621-\u064A])(?:" + words.ABOUT_AR + r")|\b(?:" + words.ABOUT_EN + r"))\s+(?=" + _FULL_NUMBER + ")", re.I)


def _without_about(text):
    """"about 4,197,837" and "نحو 4,197,837" lose the "about": a number written out to its last digit is not "about".
    A rounded number keeps it ("about 4.2 million", "about 18%", "about 4,200,000")."""
    if not text:
        return text

    def better(match):
        number = re.match(_FULL_NUMBER, text[match.end():], re.I)
        whole, decimals = number.group(1).replace(",", ""), number.group(2)
        if decimals or not whole.endswith("0"):
            return ""
        return match.group(0)
    changed = _ABOUT.sub(better, text)
    return changed[:1].upper() + changed[1:] if text[:1].isupper() else changed


def terms_of(card):
    """The author's own terms for the card's data (Table(terms=...)), and the Arabic names of the cities and countries
    in its result, where the author's terms do not give them."""
    own = getattr(getattr(card, "source", None), "terms", None) or []
    given = {str(term["english"]).lower() for term in own}
    return own + [term for term in place_terms(card) if term["english"].lower() not in given]


def english_of(card):
    """The English a card was made from, where a term to be said in Arabic may be: the question, the query and the
    data's own names and values."""
    return " ".join([str(card.question or ""), str(card.sql or "")] + _names_in(card.result)[:300])


def percent_points(card):
    """The positions of the result's columns that are percentages already: 0.4 there is 0.4%, never 40%. Like the three
    below, read from the one record of what the result's numbers are (quantity.py), kept with the result."""
    return quantity.positions(card, quantity.PERCENTAGES, "points")


def percent_fractions(card):
    """The positions of the result's columns that are fractions for certain: 0.5 there is 50%, and never 0.5%."""
    return quantity.positions(card, quantity.PERCENTAGES, "fraction")


def percent_unread(card):
    """The positions of the result's columns worked out from a percentage in a way Arrawi cannot read (a rate times a
    count, a total over other rows). Arrawi says nothing about percentages for them."""
    return quantity.positions(card, (quantity.UNREAD,))


def percent_columns(card):
    """The positions of the result's columns whose own numbers may be written with a % sign: every percentage and
    change in percentage points, on whatever scale. A temperature of 21.0 is not 21%, and neither is its average."""
    return quantity.positions(card, quantity.PERCENTAGES)


def point_changes(card):
    """The positions of the result's columns that are a change in percentage points (one rate taken from another)."""
    return quantity.positions(card, (quantity.POINTS_CHANGE,))


def currencies_to_save(card, sent_only=False):
    """The currencies the card's data names, to save with the card, so its words are checked the same without the
    table. sent_only: those the model was sent (with documentation=False, none that only the documentation names)."""
    return sorted(unsourced_currencies("", data_says(as_sent(card) if sent_only else card))[1])


def percentages_to_save(card):
    """Which result columns are percentages, by name. The record itself is saved in card.told; this shorter form is
    what files had before it, and is still written so those files and these read the same."""
    if card.result is None:
        return None
    columns = [str(c) for c in card.result.columns]
    return {"columns": [columns[p] for p in sorted(percent_columns(card))], "points": [columns[p] for p in sorted(percent_points(card))],
            "fractions": [columns[p] for p in sorted(percent_fractions(card))],
            "unread": [columns[p] for p in sorted(percent_unread(card))]}


def data_says(card):
    """Everything the data says about itself, as text, for the currency check: column names, documentation, units,
    the question and the query. The currencies the table names are taken when the result is made and kept with it
    (told), like all else the table said about it: documentation changed later is for the next query."""
    parts = [str(card.question or ""), str(card.sql or "")]
    if card.result is not None:
        parts += [str(c) for c in card.result.columns]
        told(card)
    if getattr(card, "currencies", None) is not None:
        return " ".join(parts + [str(c) for c in card.currencies])
    return " ".join(parts + _table_says(card.source, card))


_CURRENCY_COLUMN = {str(word).lower() for word in words.WORDS["column_names"]["currency"]}      # a column of this name speaks for the others


def _every_column(sql):
    """Whether a query can use a column without writing its name: COLUMNS('price.*'), UNPIVOT ... IN (*), #2,
    FROM t AS x(a, b), WITH x(a, b) AS (...). Also when it cannot be read."""
    if re.search(r"\bcolumns\s*\(|\bin\s*\(\s*\*|#\d", sql, re.I):
        return True
    try:
        return any(alias.args.get("columns") for alias in sqlglot.parse_one(sql, read="duckdb").find_all(exp.TableAlias))
    except Exception:
        return True


def _table_says(table, card=None):
    """What a table says about the columns a card's query names or its result holds, in pieces of text: their names, the
    units the file writes, their documentation. Without a card, about every column. A column the query never touched says nothing about this result: the
    currency of an unused budget is not the currency of the fee."""
    if table is None:
        return []
    asked = str(getattr(card, "sql", None) or "").lower()
    shown = {str(c).lower() for c in card.result.columns} if card is not None and card.result is not None else set()
    every = not asked or _every_column(card.sql)
    used = {str(c) for c in table.columns if every or str(c).lower() in shown or str(c).strip().lower() in _CURRENCY_COLUMN
            or re.search(r"(?<!\w)" + re.escape(str(c).lower().replace('"', '""')) + r"(?!\w)", asked)}
    columns = {str(c) for c in table.columns}
    parts = sorted(used) + [str(u) for c, u in (getattr(table, "units", {}) or {}).items() if str(c) in used]
    parts.append(str(getattr(table, "row_line", None) or ""))        # "All amounts are in AED" on the (table) line is said of every column
    for name, entry in (getattr(table, "documentation", {}) or {}).items():
        if str(name) in columns and str(name) not in used:
            continue
        parts += [str(v) for v in entry.values() if v] if isinstance(entry, dict) else [str(entry)]
    return parts


def as_sent(card):
    """The card as a model knows it. With documentation=False that is a copy of the card that knows nothing the
    documentation says; otherwise it is the card itself. Everything that decides whether a model is asked again, and
    what it is then told, is worked out from this copy: a second request that depends on something the model was never
    sent would let it out by the back door. The lines the author reads come from the card, which knows everything."""
    if card.context.get("documentation", True) or card.result is None:
        return card
    kept = told(card)                                       # a card from an older file has no "sent": what the documentation said is taken out here
    seen = copy.copy(card)
    seen.__dict__.pop("_said_numbers", None)                # worked out for the card's own words, with all it knows
    seen.told = {**kept, "documentation": {}, "documented_as": {}, "row_line": "", "scaled_limits": [], "numbers": _without_the_documented(kept.get("numbers")),
                 **(kept.get("sent") or {}), "sent": None}
    if card.source is not None:
        seen.source = card.source.without_documentation()
    seen.percentages = None
    seen.currencies = card.currencies_sent or []
    return seen


def _without_the_documented(entries):
    """For a card from a file that does not keep how its numbers read without the documentation: what only the
    documentation said about a number is left out."""
    return [quantity.plain(entry) if isinstance(entry, dict) and entry.get("by") == "documentation" else entry for entry in entries] \
        if isinstance(entries, list) else entries


def missing_numbers(text, card, more=(), more_percent=(), years=True, counts=True):
    """The numbers in the text that the card's result and facts do not account for, as written. more: other plain
    numbers the text may use; more_percent: other percentages it may use, as percentages only.
    years=False: without the years the rows cover, to see which numbers pass only as such a year.
    counts=False: without the counts of rows, to see which numbers pass only as such a count.

    The rows kept of a longer result are not a count of the data: "covers 10,000 records" is wrong of 25,000. The
    writer is not given that number (write), and the card's words may say it only where they also say how many
    rows there are ("10,000 of the 25,000 rows")."""
    asked = [n for n in _asked_numbers(card) if not _like_a_year(n)]
    result, names = _measured(card)
    known, cut = told(card), bool(card.facts.get("result_cut"))
    shown = []
    if cut and counts and card.facts.get("rows_before_cut") and any(
            value == card.facts["rows_before_cut"] and not percent
            for part in (text, card.title, card.subtitle, card.text) for _, value, _, percent in numbers_in(part or "")):
        shown = [card.facts.get("rows_kept", len(card.result))]
    sizes = quantity.times_of(card)
    given = extra_numbers(card, counts=counts) + asked + list(more) + shown
    if card.sql:                                  # WHERE revenue > 200000 of a column in thousands: "above 200 million"
        given += [limit * size for limit, size in _scaled_limits(card)]

    def not_in(result, text):
        return unsourced_numbers(text, result, given, counts=asked,
                                 totals=[card.facts.get("rows_in_table"), card.facts.get("rows_used"), _rows_with_data(card)] if counts else [],
                                 percent_columns=percent_columns(card), percent_points=percent_points(card), extra_percent=more_percent,
                                 percent_fractions=percent_fractions(card), years=covered_years(card) if years else (),
                                 exact=names + exact_numbers(card), sample=cut, year_columns=_positions(card, known.get("year_columns")),
                                 codes=_positions(card, known.get("code_columns")))
    missing = not_in(result, text)
    if missing and sizes and kept_in_words(card, text):     # "Sharjah made 212,400 (in thousands of AED)": the scale is said, once, beside it
        scaled = {number["written"] for number in _numbers_at(text) if number["scale"]}      # "212 thousand" says its own
        missing = [written for written in missing if written in scaled or beside_money(text, written) or not_in(card.result, written)]
    missing += [written for written in _a_count_as_money(text, card) if written not in missing and not any(value in more for _, value, _, _ in numbers_in(written))]
    limits = {limit for limit, size in _scaled_limits(card)} - {value for _, value, _, _ in numbers_in(card.question or "")}
    if limits:                                               # WHERE revenue > 200000 is 200 million: "AED 200,000" is not that limit
        full, given = quantity.in_full(card), [n for n in given if n not in limits]
        missing += [number["written"] for sentence in sentences(text or "") for number, _ in money_said(sentence)
                    if number["value"] in limits and number["written"] not in missing and not_in(full, number["written"])]
    return missing


def _scaled_limits(card):
    """[(a number the query compares a column kept in thousands with, 1000)]: 200000 in WHERE revenue > 200000."""
    return [(limit, size) for _, limit, size in told(card)["scaled_limits"]]


def _limits_in_scale(card, table, entries):
    """[[column, limit, size]] for _scaled_limits, found when the result is made and kept with the card."""
    if table is None or not card.sql or not re.search(r"\d{2}", str(card.sql)):
        return []
    own = {str(c): scale.of_column(table, c) for c in table.columns if table.kind(c) == "number"}
    own.update({entry["column"]: entry["times"] for entry in entries if entry.get("times")})      # revenue * 1000 AS revenue is in full
    return [[column, limit, size] for column, size in own.items() if (size or 1) > 1
            for limit in compared_with(card.sql, [column], as_they_are=True)]


def kept_in_words(card, text):
    """Whether this very text says the scale its numbers are in. A heading does not count: a story leaves it out."""
    sizes = set(quantity.times_of(card).values())           # the scale the words say must be the column's own
    return scale.said(markup.plain(str(text or ""))) in sizes


def _like_a_year(number):
    from .kinds import FIRST_YEAR, LAST_YEAR
    return float(number).is_integer() and FIRST_YEAR <= number <= LAST_YEAR


def exact_numbers(card):
    """Numbers the words may say as they are and in no rounded form. Years the query itself names (WHERE year =
    2019) and the years its date columns span: "in 2020" is not 2019 said loosely, as "about 2,000 units" may be
    1,998. Every number written inside a text value ("summer 2025", "Route 66", a code kept as text): it is part of
    a name. And the lowest and highest identifier of a result too long to keep whole, which the writer is given
    (_summary_of): counted by the database over every row, so true even when their rows are not among those kept."""
    found = [int(n) for n in re.findall(r"\d{1,9}", card.sql or "") if _like_a_year(int(n))]
    for column in (card.result.columns if card.result is not None else ()):
        if _is_text(card.result[column]):
            for value in card.result[column].dropna().astype(str).head(5000):
                found += [int(n) for n in re.findall(r"\d{1,40}", value)]
    names = {str(card.result.columns[position]) for position in name_positions(card)} if card.result is not None else set()
    for column, facts in ((card.facts.get("whole_result") or {}).items() if card.facts.get("result_cut") else ()):
        if str(column) in names and isinstance(facts, dict):
            found += [int(v) for v in (facts.get("lowest"), facts.get("highest"))
                      if isinstance(v, Real) and not isinstance(v, bool) and float(v).is_integer()]
    for first, last in told(card)["date_spans"].values():
        try:
            found += list(range(int(str(first)[:4]), int(str(last)[:4]) + 1))[:MOST_YEARS]
        except ValueError:
            continue
    return found


def money_problems(texts, card):
    """The check lines for the currencies in a card's words: one the data does not name, and a number of one column
    written in the currency of another ("GBP 70" where 70 is the fee in AED and the budget is in GBP)."""
    wrong, known, swapped = [], set(), []
    for text in texts:
        found, known = unsourced_currencies(text, data_says(card))
        wrong += found
        swapped += _in_another_currency(text, card)
    swapped = [said for said in dict.fromkeys(swapped) if said.split(" ")[0] not in wrong]
    beside = [Check("currency", f"Currency not in the data: {', '.join(swapped)}. The result gives this number in another currency.", swapped)] if swapped else []
    if not wrong:
        return beside
    says = f"The data says {', '.join(sorted(known))}." if known else "The columns used here name no currency: leave the currency out."
    return [Check("currency", "Currency not in the data: " + ", ".join(dict.fromkeys(wrong)) + ". " + says, list(dict.fromkeys(wrong)))] + beside


def _foreign_unit(card):
    """The unit the model gave the chart when it names a currency the table names nowhere. The currency of another column
    is only left off the chart (write), with no line about it: nobody has seen it."""
    everywhere = " ".join([data_says(card)] + [str(code) for code in told(card).get("table_currencies") or []])
    return card.unit if card.unit and unsourced_currencies(card.unit, everywhere)[0] else ""


def _limits(card, column, times=None):
    """The numbers the query compares a column with: 50 in WHERE budget > 50. In full, for a column kept in thousands."""
    compared = re.findall(rf"(?<!\w){re.escape(str(column))}\"?\s*(?:[<>=!]+|between)\s*(\d+(?:\.\d+)?)(?:\s+and\s+(\d+(?:\.\d+)?))?", str(card.sql or ""), re.I)
    return [float(value) * (times or 1) for pair in compared for value in pair if value]


def _a_count_as_money(text, card):
    """["212,000"]: numbers written with a currency that stand in the result only as a count (212,000 tickets beside AED 212
    million of revenue). Said only when the result has an amount to confuse it with."""
    if card.result is None or not currencies_in(text or ""):
        return []
    entries = quantity.record(card)
    amounts = [place for place, entry in enumerate(entries) if entry["what"] == quantity.AMOUNT and entry.get("currency")]
    counts = [place for place, entry in enumerate(entries) if entry["what"] == quantity.COUNT
              or entry["what"] == quantity.NUMBER and not entry.get("currency") and entry.get("counts")]
    if not amounts or not counts:
        return []
    result, found = quantity.in_full(card), []
    given = extra_numbers(card) + _asked_numbers(card) + [limit for place in amounts for limit in _limits(card, entries[place]["column"], entries[place].get("times"))]
    given += [v for place in amounts for v in (_summary_in_full(card).get(str(result.columns[place])) or {}).values() if isinstance(v, Real)] \
        if card.facts.get("whole_result") else []
    for sentence in sentences(text):
        for number, _ in money_said(sentence):
            def near(values):
                return bool(((values.abs() - abs(number["value"])).abs() <= number["tolerance"]).any())
            cells = {place: pd.to_numeric(result.iloc[:, place], errors="coerce").astype(float) for place in amounts + counts}
            others = [pd.to_numeric(result.iloc[:, place], errors="coerce").astype(float).dropna() for place, entry in enumerate(entries)
                      if place not in counts and entry["what"] is not None]
            if any(near(cells[place].dropna()) for place in counts) and not any(near(values) for values in others) and unsourced_numbers(
                    number["written"], result.iloc[:, amounts], given) and not any(
                    near((cells[a] / cells[c].where(cells[c] != 0)).dropna()) for a in amounts for c in counts):      # AED 50 for each ticket
                found.append(number["written"])
    return found


def _other_limits(card, columns):
    """The numbers written in the query that are not limits of these columns."""
    written = [float(value.replace("_", "")) for value in re.findall(r"(?<![\w.])\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?", str(card.sql or ""))]
    for value in [value for column in columns for value in _limits(card, column)]:
        if value in written:
            written.remove(value)
    return written


def _in_another_currency(text, card):
    """["GBP 70"]: numbers that stand in the result only in columns of another currency than the one they are written with.
    Said only when the number cannot come from any other column. A currency no column of the result has (GBP named by a
    budget the query only filters on) belongs to none of its amounts, nor to a total or a difference of them."""
    if card.result is None or not currencies_in(text or ""):
        return []
    entries = quantity.record(card)
    amounts = {place: entry.get("currency") or entry["worth"] for place, entry in enumerate(entries)
               if entry["what"] == quantity.AMOUNT and entry.get("currency") or entry.get("worth")}       # as it is, or worked out: revenue_usd
    if not amounts:
        return []
    result, summary = quantity.in_full(card), _summary_in_full(card) if card.facts.get("whole_result") else {}
    by_row = any(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", str(card.sql or "").lower()) for word in _CURRENCY_COLUMN)      # each row names its currency
    asked = [(number["value"], set().union(*money.values())) for sentence in sentences(str(card.question or "")) for number, money in money_said(sentence)]
    whole, found = summary, []
    for sentence in sentences(text):
        for number, money in money_said(sentence):
            codes = set().union(*money.values())
            limits = [value for place, currency in amounts.items() if currency in codes for value in _limits(card, entries[place]["column"], entries[place].get("times"))]
            if number["value"] in limits or any(number["value"] == value and codes & named for value, named in asked):
                continue                                     # "over GBP 50": a limit you set
            other = [place for place, currency in amounts.items() if currency not in codes]
            held = len(other) < len(amounts)
            if not held and by_row:
                continue
            if not held and number["value"] in _other_limits(card, [entries[place]["column"] for place in other]):
                continue                                     # "budgets over GBP 50", of a column that is only filtered on
            rest = result.iloc[:, [place for place in range(len(entries)) if place not in other]]
            worked_out = [v for column in rest.columns for v in (whole.get(str(column)) or {}).values() if isinstance(v, Real)]
            cells = [result.iloc[:, place].dropna().astype(float) for place in other]
            theirs = any((abs(values - number["value"]) <= number["tolerance"]).any() for values in cells) or not unsourced_numbers(
                number["written"], result.iloc[:, other], [v for place in other for v in (whole.get(str(result.columns[place])) or {}).values() if isinstance(v, Real)])
            if theirs and unsourced_numbers(number["written"], rest, worked_out):
                found.append(f"{next(iter(money))} {number['written']}")
    return found


def _within_words(card, problems):
    """A text still over its word limit after the retries loses whole sentences from the end, while one is left:
    the words limit holds, and no sentence is cut in the middle or changed. Said on the card."""
    most = card.words["text"]
    if markup.word_count(card.text) <= most:
        return problems
    sentences = re.findall(r".+?(?:[.!?؟](?=\s|$)|$)\s*", card.text.strip(), re.DOTALL)
    dropped = 0
    while len(sentences) > 1 and markup.word_count("".join(sentences)) > most:
        sentences.pop()
        dropped += 1
    if not dropped or markup.word_count("".join(sentences)) > most:
        return problems
    before = markup.word_count(card.text)
    card.text = "".join(sentences).strip()
    problems = word_problems(card)
    return problems + [Check("ending", f"Last sentence{'s' if dropped > 1 else ''} of the text left out: it had {before} words, most {most}.")]


def sent_to(step, card, described=False):
    """What a model step was sent, as a short list in plain words. The card keeps it (card.context["sent"]), so anyone
    can see which of documentation= and stats= was really in play. The full messages are in card.log.

    documentation=False: no step is sent the documentation. stats=False: no step is sent facts about the table's
    values (ranges, common values, the date range, spelling hints on a retry). Always sent: column names and kinds
    (a kind includes the % or currency sign a file writes on a column of numbers),
    the number of rows, and to the writer the result of the query."""
    documentation, stats = card.context.get("documentation", True), card.context.get("stats", True)
    if step == "analyst":
        return (["column names and kinds", "number of rows"] + (["documentation"] if documentation else [])
                + (["summary of each column", "facts about the rows (empty rows, exact copies, different values in a column, names written more than one way)",
                   "spelling hints if a text value matches nothing"] if stats else []))
    return (["question, plan and query", f"result (up to {ROWS_TO_WRITER} rows: the first and last {ROWS_TO_WRITER // 2}, with a summary of all of them)", "number of rows in the table and used by the query"]
            + (["documentation of the result's columns"] if described else []) + (["date range of the dates the query used"] if stats and _used_spans(card) else [])
            + (["facts about the rows (empty rows, exact copies)"] if stats and told(card)["shape_line"] else [])
            + (["what one row is, as the documentation says"] if documentation and told(card).get("row_line") else []))


# ---------------------------------------------------------------------------------------------------------------------
# What the table said about a result, kept with the result. The writer, the number check and the way numbers are
# written need a few things only the table knows: what the result's columns mean, the first and last date of its date
# columns, what one row is, what kind each result column is, and the documentation its chart is drawn with. They are taken from the table once, when the result
# is made, and kept on the card (card.told) and in its file. From then on every step reads them from the card and
# never from the table: so a card says the same about its numbers after its table is closed, and a card loaded from a
# file with another table (given for the next query) never has old numbers explained with the new table's words. A
# file saved before this was kept has nothing to go by, and says nothing, in place of borrowing.
def nothing_told():
    return {"documentation": {}, "documented_as": {}, "date_spans": {}, "years": {}, "year_columns": [], "name_columns": [], "key_columns": [], "code_columns": [], "shape_line": "", "row_line": "", "copies": None, "rows_with_data": None, "kinds": {}, "chart": {}, "numbers": None, "table_currencies": [], "scaled_limits": []}


_GUESSED_ROW = re.compile(r"One row of the table is one pair of .*$", re.S)


def told(card):
    """What the card's table said about its result when the result was made (see above). Taken on first use, then kept."""
    kept = getattr(card, "told", None)
    if kept is not None:
        if _GUESSED_ROW.search(kept.get("shape_line") or ""):
            kept = {**kept, "shape_line": _GUESSED_ROW.sub("", kept["shape_line"]).strip()}    # an older copy's own guess of what a row is
        return {**nothing_told(), **kept}
    found, table = nothing_told(), card.source
    if card.result is None:
        return found
    found["kinds"] = dict(of_result(card))
    found["numbers"] = quantity.of_result(card)             # what each number of the result is (quantity.py)
    found["scaled_limits"] = _limits_in_scale(card, table, found["numbers"])
    names = {str(column) for column in card.result.columns}
    found["chart"] = {str(name): entry for name, entry in (for_chart(card) or {}).items() if str(name) in names}
    if table is not None:
        from .shape import shape, writer_lines, writer_row_line
        amounts = []
        roles = _roles(card, table, amounts)
        found["documentation"], found["documented_as"] = _documented(card, table, roles, amounts)
        found["date_spans"] = {str(column): [first, last] for column, (first, last) in table.date_spans().items()}
        found.update(_years_and_names(card, table, table.kinds, roles))
        found["shape_line"] = writer_lines(table)
        rows = shape(table)
        found["copies"] = rows["copies"] or None
        if card.context.get("documentation", True):             # the author's line: what one row is. Kept only when it was sent
            found["row_line"] = writer_row_line(table, stats=card.context.get("stats", True))
        found["rows_with_data"] = rows["rows_with_data"] if rows["empty_rows"] else None
    found["table_currencies"] = sorted(unsourced_currencies("", " ".join(_table_says(table)))[1])
    if getattr(card, "currencies", None) is None:
        card.currencies = _codes(card, table)
        card.currencies_sent = card.currencies
    if table is not None and not card.context.get("documentation", True) and table.without_documentation() is not table:
        alone = copy.copy(card)                             # and how the same result reads without the documentation, when the model
        alone.source, alone.currencies = table.without_documentation(), None      # is not sent it (as_sent)
        found["sent"] = told(alone)
        card.currencies_sent = alone.currencies
    card.told = found
    return found


def _codes(card, table):
    """The codes of the currencies the table names for the columns this result was made from."""
    return sorted(unsourced_currencies("", " ".join(_table_says(table, card)))[1])


def _documented(card, table, roles, amounts):
    """(words, sources) for the writer: what the author wrote about each column of the result, found by the column
    of the table it comes from and never by the name the query gives it. status AS region is told what status
    means, under the label region; COUNT(*) AS status is a count and is told nothing. A column is described when
    its values are the table column's own (as they are, or some of them: MAX), or when it is an amount of that one
    column in its own unit (its total, its average: SUM(sales) AS total). Should the result ever hold two columns
    under one name from different columns, neither is described.
    sources: {result column: how it comes from the table's column}, where it is not that column under its own name."""
    documentation, described, sources = getattr(table, "documentation", None) or {}, {}, {}
    for column, role, amount in zip(card.result.columns, roles, amounts):
        as_it_is = role.source if role.picked or role.kept else None
        source = as_it_is if as_it_is is not None else amount
        entry = documentation.get(source) if source is not None else None
        said = "" if as_it_is is not None and str(source).lower() == str(column).lower() else \
            f"the column {source} of the table" if as_it_is is not None and role.kept else f"worked out from the column {source} of the table"
        described.setdefault(str(column), []).append((source, said, _documentation_words(entry) if isinstance(entry, dict) else ""))
    words = {}
    for column, found in described.items():
        if len({source for source, _, _ in found}) == 1 and found[0][2]:
            words[column] = found[0][2]
            if found[0][1]:
                sources[column] = found[0][1]
    return words, sources


def _years_and_names(card, table, kinds, roles=None):
    roles = _roles(card, table) if roles is None else roles
    sources = [role.source if role.kept else None for role in roles]
    names, keys = _name_columns(card, table, kinds, roles)
    years = [str(column) for column, role in zip(card.result.columns, roles)               # a column of years of the table, as it is or
             if role.year or (role.picked and (kinds.get(role.source) or ("",))[0] == "year")]   # some of it (MAX), or the year of a date
    codes = [str(column) for column, source in zip(card.result.columns, sources)
             if source is not None and table.kind(source) == "text"
             and ((kinds.get(source) or ("",))[0] == "identifier" or words.column_says(source, "identifier"))]
    return {"years": _years_used(card, table, kinds), "year_columns": years, "name_columns": names, "key_columns": keys, "code_columns": codes}


def _positions(card, names):
    """The places in the result of the columns named, for names the result has once."""
    names = {str(name) for name in names} if isinstance(names, (list, tuple)) else set()
    columns = [str(c) for c in card.result.columns] if card.result is not None else []
    return {position for position, column in enumerate(columns) if column in names and columns.count(column) == 1}


def _parsed(card):
    import sqlglot
    try:
        return sqlglot.parse_one(str(card.sql).strip().rstrip(";"), read="duckdb") if card.sql else None
    except Exception:
        return None


def _a_star(tree):
    """The query takes columns by a star (SELECT *, t.*). COUNT(*) takes none."""
    from sqlglot import exp
    return tree is not None and any(not isinstance(found.parent, exp.Func) for found in tree.find_all(exp.Star))


def _roles(card, table, amounts=None):
    """For each column of the result, what it is as the query hands it on from the table (lineage.Role): the table's
    column it is, taken as it is (id, id AS ref, CAST(id AS BIGINT), through a WITH or a query in FROM), whether a
    query on its way groups by it, and whether it is the year of a date. Each is followed from where it stands in the
    result, so two columns the query gave one name (sales AS choice, id AS choice) are told apart; a column of
    SELECT * is found by its name. A query that cannot be followed is read at its own level only.
    amounts: a list to fill, for each column, with the one column of the table it is an amount of (lineage.amount_of:
    SUM(sales) AS total), or None."""
    from .lineage import Role, amount_of, columns_listed, role, trace
    tree = _parsed(card)
    found, top_star = [], False
    try:                                # a star's columns have a place only when the reader's list of columns is the result's own
        listed, own_names = columns_listed(card.sql, table) if card.sql else None, [str(c).lower() for c in card.result.columns]
        starred = listed is not None and len(listed) == len(own_names) and all(a is None or a == b for a, b in zip(listed, own_names))
    except Exception:
        starred = False
    try:
        own = _grouped_by(tree)
    except Exception:
        own = None
    for position, column in enumerate(card.result.columns):
        followed, amount = None, None
        try:
            if card.sql:
                top_star = isinstance(tree, sqlglot_select()) and any(e.is_star for e in tree.expressions)
                if top_star and list(card.result.columns).count(column) == 1:   # a column of SELECT * has no place of its
                    asked = (str(column), None, False)                          # own in the query: it is found by its name
                else:
                    asked = (f"arrawi no such name {position}", position, starred)
                followed = role(card.sql, table, *asked)
                amount = amount_of(card.sql, table, *asked) if amounts is not None and followed is not None else None
            else:
                source = {str(c).lower(): c for c in table.columns}.get(str(column).lower())
                followed = Role(source=source, kept=source is not None, picked=source is not None)
        except Exception:
            followed = None
        if followed is None:                # not followed: the column as the query writes it (a bare column of the table
            source = None                   # only, never its name alone), grouped by the query's own GROUP BY
            try:
                alone = card.sql and list(card.result.columns).count(column) == 1 and tree is not None and tree.find(sqlglot_union()) is None
                written = trace(card.sql, table, str(column), position) if alone else None      # of a UNION's sides nothing is claimed
                source = written.columns[0] if written is not None and written.as_is and written.columns else None
            except Exception:
                source = None
            grouped = source is not None and own is not None and (own["all"] or str(column).lower() in own["names"] or position in own["positions"])
            followed = Role(source=source, kept=source is not None, picked=source is not None, grouped=grouped)
        found.append(followed)
        if amounts is not None:
            amounts.append(amount)
    return found


def sqlglot_select():
    from sqlglot import exp
    return exp.Select


def sqlglot_union():
    from sqlglot import exp
    return getattr(exp, "SetOperation", exp.Union)


def _name_columns(card, table, kinds, roles):
    """(names, keys): the result's columns that are one of the table's identifier columns, taken as it is (see
    _roles): names written in digits. A column the query works out is never one of them, whatever it is
    called: COUNT(*) AS number is a count.
    names: every such column; no note under a number points at one. keys: those of them that are an identifier
    for certain. Only keys are kept out of the number check: a column that is an identifier by its name alone and
    repeats its values (number, zip) may be a measurement, and a total of it stays a number of the data. A key is:
    - a column the documentation calls an identifier, or one that is different on every row of the table;
    - a column that a query on its way from the table to the result groups by, also beside another column (customer
      by region): the query's own GROUP BY, or that of a WITH or a query in FROM that hands the column on.
      When a query further out joins other rows to those groups, the column is a key only while the columns the
      result holds of that one grouped query are, together, still different on every row (the join may have
      repeated the groups). SELECT DISTINCT a is GROUP BY a.
    A grouped query that only filters the rows (WHERE x IN (...), a JOIN to it) groups other columns, and makes no key.
    kinds: the table's kinds, read with or without its documentation (see _as_known)."""
    from .table import quote
    names, keys = [], []

    def still_groups(role):
        """The columns the result holds of this column's grouped query are, together, different on every row."""
        beside = [position for position, other in enumerate(roles) if other.joined and other.kept and other.source is not None and other.within is role.within]
        return len(card.result) > 1 and bool(beside) and not card.result.iloc[:, beside].duplicated().any()

    for position, (column, role) in enumerate(zip(card.result.columns, roles)):
        source = role.source if role.kept else None
        held = kinds.get(source) if source is not None else None
        if not held or held[0] != "identifier":
            continue
        names.append(str(column))
        try:
            different = held[1] == "documentation" or table.connection.execute(
                f"SELECT COUNT(DISTINCT {quote(source)}) = COUNT({quote(source)}) FROM {table.quoted_name}").fetchone()[0]
        except Exception:
            different = False
        if different or role.grouped or (role.joined and still_groups(role)):
            keys.append(str(column))
    return names, keys


def _part(node, name):
    """A part of a query by its name. The library calls some of them "from" or "from_", by its version."""
    return node.args.get(name) if node.args.get(name) is not None else node.args.get(name + "_")


def _grouped_by(tree):
    """What the query's own GROUP BY names: {"all", "names", "positions"}, or None when it has none. names: the
    columns named there (also inside ROLLUP), in small letters, and the names the query gives them; positions:
    their places in the result."""
    from sqlglot import exp
    if not isinstance(tree, exp.Select) or tree.args.get("group") is None:
        return None
    group, selected = tree.args["group"], list(tree.expressions)
    found = {"all": bool(group.args.get("all")), "names": set(), "positions": set()}
    given = {str(e.alias).lower(): place for place, e in enumerate(selected) if isinstance(e, exp.Alias)}
    for key in group.expressions:
        if isinstance(key, exp.Literal) and key.is_int and 1 <= int(key.this) <= len(selected):
            found["positions"].add(int(key.this) - 1)
    for key in group.find_all(exp.Column):
        name = str(key.name).lower()
        found["names"].add(name)
        if name in given:
            found["positions"].add(given[name])
        found["positions"] |= {place for place, e in enumerate(selected)
                               if isinstance(e.unalias(), exp.Column) and str(e.unalias().name).lower() == name}
    for place in sorted(found["positions"]):                 # and under the name the query gives it
        found["names"].add(str(selected[place].alias_or_name).lower())
    if found["all"]:                                         # GROUP BY ALL: every column taken as it is
        found["names"] |= {str(e.alias_or_name).lower() for e in selected if isinstance(e.unalias(), exp.Column)}
    return found


MOST_YEARS = 400           # the different years of one column that are read: more than that and nothing is claimed


def _years_used(card, table, kinds):
    """{column of years: the years among the rows the query takes}, for the table's columns of years. The words may
    name these as the period the answer covers ("between 2017 and 2019"). Worked out by asking the table, so a year
    with no row, a year another region has, and a year the query's own filter leaves out are not among them. A
    query whose rows cannot be said for certain (see lineage.distinct_values_query) gives nothing."""
    from .kinds import FIRST_YEAR, LAST_YEAR
    found = {}
    for column, held in (kinds or {}).items():
        if not held or held[0] != "year" or table.kind(column) != "number":
            continue
        rows = None if card.result is None or card.facts.get("result_cut") else len(card.result)   # all the rows the query gave,
        asking = distinct_values_query(card.sql, table.name, column, rows=rows)                    # never the rows kept of a long result
        if not asking:
            continue
        try:
            rows = table.connection.execute(f"SELECT * FROM ({asking}) AS arrawi_years LIMIT {MOST_YEARS + 1}").fetchall()
        except Exception:
            continue
        values = [row[0] for row in rows if row[0] is not None]
        if len(rows) > MOST_YEARS or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() for v in values):
            continue
        found[str(column)] = sorted(int(v) for v in values if FIRST_YEAR <= v <= LAST_YEAR)
    return found


def told_by_an_older_file(card, documentation=None):
    """For a card loaded from a file saved before card.told was kept: only what that file itself holds (the
    documentation saved for its chart) and what the result's own names and values show. Nothing from a table given now."""
    found, table = nothing_told(), card.source
    for column, entry in (documentation or {}).items():
        if isinstance(entry, dict) and entry.get("description"):
            found["documentation"][str(column)] = str(entry["description"])
    found["chart"] = {str(name): entry for name, entry in (documentation or {}).items()}
    card.source = None
    try:
        found["kinds"] = dict(of_result(card)) if card.result is not None else {}
        found["numbers"] = quantity.from_percentages(card) if getattr(card, "percentages", None) else quantity.of_result(card)
        for name, entry in (for_chart(card) or {}).items():
            before = found["chart"].get(str(name))
            found["chart"][str(name)] = {**(before if isinstance(before, dict) else {}), **entry} if isinstance(entry, dict) else entry
    finally:
        card.source = table
    card.told = found


def _summary_numbers(result, facts=None):
    """{column: {name: value}} for each number column of a long result: count, lowest, quartiles, highest, average.
    A result too long to keep whole has these figures (and its totals) from the database, over every row."""
    if facts and facts.get("whole_result"):
        return facts["whole_result"]
    numbers = {}
    for column in result.columns:
        values = result[column]
        if pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values) and values.notna().any():
            v = values.dropna().astype(float)
            numbers[column] = {"count": int(len(v)), "lowest": v.min(), "quarter": v.quantile(0.25), "median": v.median(),
                               "three quarters": v.quantile(0.75), "highest": v.max(), "average": v.mean()}
    return numbers


def _summary_in_full(card):
    """The summary with the numbers of a column kept in thousands multiplied out, as in the result the writer sees."""
    sizes = quantity.times_of(card)
    return {column: {name: value if name == "count" or value is None else float(f"{float(value) * sizes[str(column)]:.15g}") for name, value in facts.items()}
            if str(column) in sizes else facts for column, facts in _summary_numbers(card.result, card.facts).items()}


def _summary_of(card):
    """The summary of a long result's number columns, for the writer. Of an identifier only how many there are, the
    lowest and the highest: no total and no average of names written in digits."""
    lines = []
    names = {str(card.result.columns[position]) for position in name_positions(card)}
    uncounted = card.facts.get("result_cut") and card.facts.get("whole_result") is None
    for column, facts in _summary_in_full(card).items():
        if str(column) in names:
            facts = {name: value for name, value in facts.items() if name in ("count", "lowest", "highest")}
        if uncounted:                                       # the rows kept of a result nobody counted: no count of them
            facts = {name: value for name, value in facts.items() if name != "count"}
        lines.append(f"- {column}: " + ", ".join(f"{name} {number_for_model(value)}" for name, value in facts.items()))
    return "\n".join(lines)


def _used_spans(card):
    """The date ranges of the date columns the query used, when they span more than one day: no trivia about a load date."""
    sql = (card.sql or "").lower()
    return {c: (a, b) for c, (a, b) in told(card)["date_spans"].items()
            if a != b and re.search(r"(?<![\w])" + re.escape(str(c).lower()) + r"(?![\w])", sql)}


def facts_for_writer(card):
    facts = card.facts
    line = f"\nThe whole table has {facts.get('rows_in_table', 0):,} rows."
    if card.context.get("stats", True):                                  # the table's date range is a summary fact
        spans = _used_spans(card)
        if spans:
            line += " Dates in the table: " + "; ".join(f"{c} from {a} to {b}" for c, (a, b) in spans.items()) + "."
    if card.context.get("stats", True):                                  # facts about the rows: empty rows, exact copies
        shape_line = told(card)["shape_line"]
        if shape_line:
            line += " " + shape_line
    if card.context.get("documentation", True):                          # what one row is: the author's line, never a guess
        row_line = told(card)["row_line"]
        if row_line:
            line += " " + row_line
    if "rows_used" in facts:
        line += (f" Rows that passed the query's filters: {facts['rows_used']:,} (counted before any grouping or LIMIT,"
                 " so not what the result's rows cover).")
    if facts.get("result_cut") and facts.get("whole_result") is not None:   # counted, even with no number column
        line += (f" The result had {facts['rows_before_cut']:,} rows; the rows you see are some of them, picked at random."
                 " Take every total, count and average from the summary of the whole result, never by adding up the rows you see.")
    elif facts.get("result_cut"):
        line += (f" The result had {facts['rows_before_cut']:,} rows or more; the rows you see are some of them, picked at random."
                 " Give no total and no count of rows from it.")
    return line + quantity.for_writer(card) + "\n"


def extra_numbers(card, counts=True):
    """Numbers the words may use besides the result's own. counts=False leaves out the counts of rows. A year the
    query names, the years of the date columns and the numbers inside text values are not here: they are said
    exactly (exact_numbers). Nor are the rows kept of a longer result (see missing_numbers)."""
    cut = bool(card.facts.get("result_cut"))
    uncounted = cut and card.facts.get("whole_result") is None   # some rows of a result nobody counted: how many were kept says nothing
    extra = [card.facts.get("rows_in_table"), card.facts.get("rows_used")] + ([] if cut else [card.facts.get("rows_in_result")]) if counts else []
    names = {str(card.result.columns[position]) for position in name_positions(card)} if card.result is not None else set()
    if card.sql:                                               # numbers in the query and the table's name: ..._summer2025, WHERE price > 2000000
        extra += [n for n in (int(n) for n in re.findall(r"\d{1,9}", card.sql)) if not _like_a_year(n)]
    if card.result is not None:
        codes = _positions(card, told(card).get("code_columns"))
        for position, column in enumerate(card.result.columns):   # numbers inside text values: "summer 2025", "2025/26" (the digits
            series = card.result.iloc[:, position]                 # of a code are said exactly, under any name the query gives it)
            if _is_text(series) and position not in codes and not words.column_says(str(column), "identifier"):
                for value in series.dropna().astype(str).head(5000):
                    extra += [n for n in (int(n) for n in re.findall(r"\d{1,9}", value)) if not _like_a_year(n)]
        if len(card.result) > ROWS_TO_WRITER:
            for column, facts in _summary_in_full(card).items():
                if str(column) not in names:                   # no total or average of identifiers
                    extra += [v if isinstance(v, int) else float(v) for name, v in facts.items() if v is not None and (name != "count" or not uncounted)]
            extra += [card.facts.get("rows_before_cut")] if counts else []
    extra += [_rows_with_data(card), _copies(card)] if counts else []
    for first, last in told(card)["date_spans"].values():
        extra += [int(first[8:10]), int(last[8:10])] if len(first) >= 10 else []
    return extra


def covered_years(card):
    """The years the rows of the answer cover, from the table's columns of years (see _years_used): a set of whole
    numbers. A saved card that holds anything else there gives nothing."""
    from .kinds import FIRST_YEAR, LAST_YEAR
    kept = told(card).get("years")
    found = set()
    for years in (kept.values() if isinstance(kept, dict) else ()):
        if isinstance(years, (list, tuple)) and len(years) <= MOST_YEARS:
            found |= {y for y in years if isinstance(y, int) and not isinstance(y, bool) and FIRST_YEAR <= y <= LAST_YEAR}
    return found


def name_positions(card):
    """The positions of the result's columns that are identifiers of the table for certain, taken as they are
    (told["key_columns"], see _name_columns): the columns the number check measures nothing from."""
    kept = told(card).get("key_columns")
    kept = {str(name) for name in kept} if isinstance(kept, (list, tuple)) else set()
    columns = [str(c) for c in card.result.columns] if card.result is not None else []
    return {position for position, column in enumerate(columns) if column in kept and columns.count(column) == 1}


def _measured(card):
    """(the result with its identifier columns emptied, the identifiers themselves). An identifier is a name written
    in digits: the words may say it as it is ("branch 120"), and nothing may be worked out from it. No total of
    identifiers, no difference between two of them and no growth from one to the next is a number of the data."""
    names = name_positions(card)
    if not names:
        return quantity.in_full(card), []
    result, said = quantity.in_full(card).copy(), []
    for position in names:
        for value in card.result.iloc[:, position].dropna().head(guard.MOST_ROWS).tolist():
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and float(value).is_integer():
                said.append(int(value))
        result.isetitem(position, pd.Series([None] * len(result), index=result.index, dtype=object))
    return result, said


def _copies(card):
    """The rows that are exact copies of another, when the table has some and the writer was told of them."""
    return told(card)["copies"] if card.context.get("stats", True) else None


def _rows_with_data(card):
    """The rows that are not empty in every column, when the table has empty rows and the writer was told of them."""
    return told(card)["rows_with_data"] if card.context.get("stats", True) else None


def _as_written(value):
    """A number of the result written plainly, for a message: 0.4, 1,250, 0.004."""
    value = float(value)
    return f"{value:,.0f}" if value == int(value) and abs(value) < 1e15 else f"{value:,.6f}".rstrip("0").rstrip(".")


def _said(written):
    """(value, tolerance) of a percentage as written in the text ("0.3%"), or None for anything else."""
    read = [n for n in numbers_in(written) if n[3]]
    return (read[0][1], read[0][2]) if len(read) == 1 else None


def _without_its_scale(card, written):
    """("times", column, the number in full) for a number that is a cell of a column kept in thousands, said without them."""
    read = [n for n in numbers_in(written) if not n[3]]
    sizes = quantity.times_of(card)
    if len(read) != 1 or not sizes:
        return None
    for position, name in enumerate(str(c) for c in card.result.columns):
        if name in sizes:
            for cell in pd.to_numeric(card.result.iloc[:, position], errors="coerce").dropna().head(guard.MOST_ROWS):
                if cell and abs(read[0][1] - float(cell)) <= read[0][2]:
                    return "times", name, float(f"{float(cell) * sizes[name]:.15g}")
    return None


def number_problems(card, missing):
    """The check lines for the numbers of a text that the result does not account for (missing, as written). Each
    number gets the one line the evidence supports, and no more:

    - the text gives a percentage on the wrong scale of a column Arrawi can read: "Text says 40%; the calculated
      value is 0.4%". Only said when the number is that very cell, 100 times too big or too small;
    - the number is a cell of a column whose percentages Arrawi cannot read, on one scale or the other: the format
      of that column is what needs a look, and the line names the column;
    - anything else could not be matched, and that is all that is said: nothing in the result explains it."""
    missing = list(dict.fromkeys(missing))
    result = card.result
    points, fractions, unread = percent_points(card), percent_fractions(card), percent_unread(card)
    problems, unmatched, formats = [], [], {}
    for written in missing:
        said = _said(written)
        bound = None
        if said is not None:
            value, tolerance = said
            for position in sorted(points | fractions | unread):
                column = str(result.columns[position])
                for cell in pd.to_numeric(result.iloc[:, position], errors="coerce").dropna().head(guard.MOST_ROWS):
                    shown = float(cell) * (100 if position in fractions else 1)        # what the cell is, as a percentage
                    if position in unread:
                        if abs(value - shown) <= tolerance or abs(value - shown * 100) <= tolerance:
                            bound = ("format", column)
                    elif shown and (abs(value - shown * 100) <= tolerance or abs(value - shown / 100) <= tolerance):
                        bound = ("scale", column, shown)
                    if bound:
                        break
                if bound:
                    break
        if bound is None:                                   # the table's number as it stands, of a column kept in thousands
            bound = _without_its_scale(card, written)
        if bound and bound[0] == "times":
            problems.append(Check("numbers", TEXT_SAYS.format(said=written, calculated=_as_written(bound[2]), column=bound[1]), [written]))
        elif bound and bound[0] == "scale":
            problems.append(Check("numbers", TEXT_SAYS.format(said=written, calculated=_as_written(bound[2]) + "%", column=bound[1]), [written]))
        elif bound:
            formats.setdefault(bound[1], []).append(written)
        else:
            unmatched.append(written)
    if unmatched:
        problems.insert(0, not_matched(unmatched))
    for column, numbers in formats.items():
        problems.append(Check("percent_unread", PERCENT_UNREAD.format(column=column, numbers=", ".join(numbers)), numbers))
    return problems


_POINT_WORDS = "|".join(sorted((re.escape(str(w)) for w in words.WORDS["numbers"]["point_words"]), key=len, reverse=True))


def point_problems(card):
    """A change in percentage points written as a percent: the result column is one rate taken from another
    (5.2% - 4.9%), and the text gives its value with a % sign and no word for points. 0.3 points is not 0.3%."""
    changes, result = point_changes(card), card.result
    if not changes or result is None:
        return {}
    levels = (percent_points(card) | percent_fractions(card)) - changes
    fractions = percent_fractions(card)

    def cell_of(columns, value, tolerance):
        for position in sorted(columns):
            for cell in pd.to_numeric(result.iloc[:, position], errors="coerce").dropna().head(guard.MOST_ROWS):
                shown = float(cell) * (100 if position in fractions else 1)
                if abs(abs(value) - abs(shown)) <= tolerance:
                    return str(result.columns[position]), shown
        return None

    found = {}
    for part in (card.title, card.subtitle, card.text):
        text = markup.plain(part or "")
        for written, value, tolerance, percent in numbers_in(text):
            if written in found:
                continue
            in_points = re.search(re.escape(written) + r"[\s\-]*(?:" + _POINT_WORDS + r")(?![^\W\d_])", text, re.I)
            if in_points and not percent:                   # "0.4 percentage points": read on the scale the picture draws,
                if cell_of(changes, value, tolerance):      # so 0.004 kept as a fraction is 0.4 points and never 0.004
                    found[written] = None
                    continue
                for position in sorted(changes & fractions):
                    for cell in pd.to_numeric(result.iloc[:, position], errors="coerce").dropna().head(guard.MOST_ROWS):
                        if abs(abs(value) - abs(float(cell))) <= tolerance and written not in found:
                            found[written] = Check("percentage_points", POINT_SCALE.format(
                                said=written, calculated=_as_written(abs(float(cell)) * 100), column=str(result.columns[position])),
                                [written, str(result.columns[position]), _as_written(abs(float(cell)) * 100)])
                continue
            if not percent or in_points:                    # "0.3% points": said as points
                continue
            bound = cell_of(changes, value, tolerance)
            if bound and not cell_of(levels, value, tolerance):
                found[written] = Check("percentage_points", POINT_CHANGE.format(said=written, column=bound[0], value=_as_written(abs(bound[1]))),
                                       [written, bound[0], _as_written(abs(bound[1]))])
    return found


def result_notes(card):
    """Notes about the result itself, made once when the result is made: they are not about the words, so a new
    wording neither removes nor repeats them. Today one: an average spelled out that also counts the rows with no value."""
    table, result = card.source, card.result
    if table is None or result is None or not card.sql:
        return []
    notes = []
    asked = {value for _, value, _, percent in numbers_in(str(card.question or "")) if not percent}
    in_its_scale = scale.said(str(card.question or "")) not in (None, 1) or re.search(r"(?<!\d)1000(?!\d)|1e3", str(card.sql or ""), re.I)
    limits = {(limit, size): column for column, limit, size in reversed(told(card)["scaled_limits"])}      # one line for each limit
    for (limit, size), column in limits.items() if not in_its_scale else ():      # "over AED 200 million" written as
        if limit in asked and limit >= size:                 # 200000000 for a column in thousands
            said = [column, f"{limit:,.0f}", scale.in_words(size), f"{limit / size:,.10g}"]
            notes.append(Check("scale_unread", LIMIT_IN_FULL.format(column=said[0], limit=said[1], scale=said[2], right=said[3]), said))
    for entry in quantity.record(card):   # worked out from a column in thousands, in a way that was not followed
        if entry.get("kept_in"):
            named = [entry["column"], ", ".join(entry["kept_in"])]
            notes.append(Check("scale_unread", (UNIT_UNREAD if entry.get("unread") else SCALE_UNREAD).format(name=named[0], column=named[1]),
                               named + ["documentation"] if entry.get("unread") else named))
    for position in range(result.shape[1]):
        name = str(result.columns[position])
        for column, counting in averaging(card.sql, table, name, position, scoped=True):
            try:                                            # the rows this very calculation takes: its WHERE, its FILTER
                rows, empty = table.connection.execute(counting).fetchone() if counting else (None, None)
            except Exception:
                rows, empty = None, None
            if rows is None:                                # they cannot be counted for certain: say what to check, and
                notes.append(Check("averaging_rule", AVERAGING_MAYBE.format(name=name, column=column), [name, column]))   # claim nothing
            elif empty:
                notes.append(Check("averaging_rule", AVERAGING_RULE.format(name=name, column=column, empty=f"{empty:,}", rows=f"{rows:,}"),
                                   [name, column, int(empty), int(rows)]))
    return notes


def word_problems(card):
    """The check lines for the card's words."""
    problems = []
    if not markup.plain(card.text or "").strip():           # a card answers in its text: a title alone is not an answer
        problems.append(Check("empty", NO_TEXT))
    if card.result is not None:
        missing = []
        for part in (card.title, card.subtitle, card.text):
            missing += missing_numbers(part, card)
        points = point_problems(card)                      # numbers said in percentage points: {as written: a line, or None when right}
        missing = [written for written in missing if written not in points]
        if missing:
            problems += number_problems(card, missing)
        problems += [line for line in points.values() if line is not None]
        problems += money_problems((card.title, card.subtitle, card.text, _foreign_unit(card)), card)   # the chart's unit too
    if any(part and language_of(markup.plain(part), _names_in(card.result)) not in (None, card.answer_in)
           for part in (card.title, card.text)):                # the title too: never an English headline over Arabic words
        problems.append(Check("language", f"The text is not in {LANGUAGE_NAMES[card.answer_in]}."))
    over = [f"{name} has {markup.word_count(getattr(card, name))} words (most {card.words[name]})"
            for name in ("title", "subtitle", "text") if markup.word_count(getattr(card, name)) > card.words[name]]
    if over:
        problems.append(Check("length", TOO_MANY + ": " + "; ".join(over) + "."))
    if card.answer_in == "ar":
        problems += term_problems(" ".join(str(t or "") for t in (card.title, card.subtitle, card.text)), english_of(card), terms_of(card))
    return problems


def _is_text(values):
    """A column of text, whichever way this version of pandas stores it."""
    return pd.api.types.is_object_dtype(values) or pd.api.types.is_string_dtype(values)


def _text_or_none(value):
    """A form's text, or None when it is empty: the forms write "nothing here" as an empty text."""
    return None if value is None or not str(value).strip() else str(value)


def _whole_values(result, kinds=None):
    """The whole numbers in the result's number columns, as the card's tables write them with separators, and whether
    the result holds years (a date column, or a column recorded as years), whose values are never given commas.
    kinds: {result column: kind} from arrawi.kinds.of_result; without it each column is guessed from its name and values.
    A year or an identifier is never one of the numbers that get separators."""
    values, has_years = set(), False
    if result is None:
        return values, has_years
    from .kinds import of_values
    for column in result.columns:
        kind = kinds.get(str(column)) if kinds is not None else (of_values(column, result[column]) if list(result.columns).count(column) == 1 else None)
        if kind == "year":
            has_years = True
            continue
        if kind == "identifier":
            continue
        series = result[column]
        if pd.api.types.is_datetime64_any_dtype(series) or (series.dtype == object and len(series.dropna())
                                                             and all(hasattr(v, "year") for v in series.dropna().head(50))):
            has_years = True
            continue
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            for v in series.dropna().head(5000):
                try:
                    if float(v) == int(v) and abs(int(v)) >= 1000:
                        values.add(abs(int(v)))
                except (OverflowError, ValueError):
                    continue
    return values, has_years


YEAR_WORDS, MONTH_WORDS = words.BEFORE_A_YEAR, words.MONTH_NAMES            # the lists are in words.yaml


def _with_separators(text, result, extra=(), kinds=None):
    """A number from the result written by the model without separators (2673) gets them (2,673), as in the table
    beside it. Only numbers that are in the result, and never one that may be a year: when the result holds years
    (a date column, or a column named for years) no number from 1000 to 2100 is touched; otherwise one after a
    word such as "in", "between", "August" or "و" is left as written."""
    if not text:
        return text
    values, has_years = _whole_values(result, kinds)
    values |= {abs(int(n)) for n in extra if isinstance(n, (int, float)) and n == n and abs(n) >= 1000 and float(n).is_integer()}
    if not values:
        return text

    def better(match):
        number = int(match.group(0))
        if number not in values:
            return match.group(0)
        if 1000 <= number <= 2100:
            if has_years:
                return match.group(0)
            before = text[:match.start()]
            glued = before[-1:] in ("و", "ب", "ل") and (len(before) < 2 or not before[-2].isalpha())
            words = before.split()
            word = words[-1].lower().strip("(,") if words else ""
            after = re.match(r"[ ,]*(?:and |or |و|to |إلى )?(\d{4})(?!\d)", text[match.end():])
            if after and 1000 <= int(after.group(1)) <= 2100:
                return match.group(0)                        # "2017, 2018 and 2019": a list of years
            if glued or word in ("and", "or", "و"):          # "2017 and 2018", "و2018": a year when the number before it is one;
                earlier = re.findall(r"\d[\d,.]*", before)   # "3,481 flats and 1865 flats": a count, when it is not
                if not earlier or re.fullmatch(r"(?:1\d|20|21)\d\d[,.]?", earlier[-1]):
                    return match.group(0)
            elif word in YEAR_WORDS or word.capitalize() in MONTH_WORDS or re.fullmatch(r"\d{4},?", word):
                return match.group(0)                        # "in 2026", "between 1955 and 2005": a year, left as written
        return f"{number:,}"
    return re.sub(r"(?<![\d.,٫٬])\d{4,}(?![\d]|[.,٫]\d)", better, text)


def _unmarked(text):
    """The model's words without highlight marks: highlighted words are the author's choice, made with reword(text=...)."""
    return re.sub(r"==(.*?)==", r"\1", text).replace("==", "")


def _known_chart(value):
    from .charts.plan import CHART_TYPES
    value = str(value or "").strip().lower()
    return value if value in CHART_TYPES else None


def _known_task(value):
    """The task as the chart rules spell it. The service keeps to the form's list but may change a capital letter."""
    value = _text_or_none(value)
    if value is None:
        return None
    from .prompts import task_ids
    found = [t for t in task_ids() if t.lower() == value.strip().lower()]
    return found[0] if found else value


def _texts(value):
    return [str(v) for v in value if v is not None] if isinstance(value, (list, tuple)) else ([] if value is None else [str(value)])


def _yes(value):
    return value is True or str(value).strip().lower() == "true"


def _analyst_reply(reply):
    """The analyst's form with every field of the type the code expects. The model's service keeps to the form;
    a stand-in function may not."""
    return {**reply, "possible": _yes(reply.get("possible")), "reason": str(reply.get("reason") or ""), "sql": _text_or_none(reply.get("sql")), "task": _known_task(reply.get("task")),
            "outline": _texts(reply.get("outline")), "missing_columns": _texts(reply.get("missing_columns")),
            "nearest_columns": _texts(reply.get("nearest_columns"))}


def _names_in(result):
    """The result's column names and its text values, which may be in either language."""
    if result is None:
        return []
    names = [str(c) for c in result.columns]
    for column in result.columns:
        if _is_text(result[column]):
            values = result[column].dropna()             # and the last rows, which the writer is shown too
            names += [str(v) for v in values.unique()[:500]] + [str(v) for v in values.tail(ROWS_TO_WRITER // 2).unique()]
    return names


def _asked_numbers(card):
    """The numbers the question asks with and the query uses ("the top 5", "flats above 2,000,000"): the answer may
    repeat them. A number that is only in the question ("is revenue 999?") is a guess, not a fact, so it is not allowed."""
    asked = {value for _, value, _, _ in numbers_in(card.question)}
    used = {value for _, value, _, _ in numbers_in(card.sql or "")}
    return sorted(asked & used)
