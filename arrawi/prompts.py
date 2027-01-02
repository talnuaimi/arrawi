"""What Arrawi asks the model, in one place. Each step fills a form; code checks the answer."""
from . import words
from .charts.choose import rules
from .charts.plan import CHART_TYPES

LANGUAGE_NAMES = words.LANGUAGE_NAMES            # the list is in words.yaml


def task_list():
    """The chart rules' tasks, one line each: the id, what it is for, and the result columns in order."""
    lines = []
    for case in rules()["cases"]:
        for row in case.get("tasks", []):
            shape = ", ".join(f"{role} ({kind})" for item in row.get("result", []) for role, kind in item.items())
            lines.append(f"- {row['task']}: {row['label']}. Result columns in this order: {shape}. Rows: {row.get('rows', '')}.")
    return "\n".join(lines)


def task_ids():
    return [row["task"] for case in rules()["cases"] for row in case.get("tasks", [])]


def choices(values):
    """An enum for a form: each value as text, once, in the order given. The model's service takes text values only
    under a text field, and a value twice is a mistake."""
    seen = []
    for value in values:
        value = str(value)
        if value not in seen:
            seen.append(value)
    return seen


NONE = ""   # "nothing here" in a form: an empty text. The forms have no null fields (see analyst_form).


ANALYST = """You are the analyst in Arrawi, a library that answers questions about one table of data.
A person asks a question or makes a request ("show me ..."). You plan the answer and write one DuckDB query. Code runs it.

Rules:
- Use only the table and the columns listed. If the question needs something the table does not have, set possible to false,
  name what is missing in missing_columns, and give the nearest real columns in nearest_columns. Never quietly use a stand-in.
- If the question is not about this data at all, set possible to false and say so in reason.
- outline: 1 to 4 short lines, in {language}, saying what the answer will show and from which columns.
- sql: one SELECT on the table {table} (WITH is fine). Nothing that changes data.
- Return every group. Do not cut the result with LIMIT unless the person asked for a number of items; the chart cuts long lists itself.
- Give the result columns short, readable snake_case names. Do not round; code writes the numbers.
- When a column's description says its numbers are in thousands or millions, leave them so: never multiply or divide to change
  that, code shows them in full. Write a limit in the column's own scale: "over 200 million" is > 200000 in a column in thousands.
- Write text values exactly as they appear in the data (the listed values show the spelling and capitals).
  A column's "values:" line is every value it has, unless it ends with "..."; "most common:" is only some of them.
- A single number is one row. Time goes in time order; other groups largest first.
- What one row of the table stands for is only what the table's description says. When it says a column has fewer
  different values than the table has rows, that column repeats: one row is not one of its values, so a figure for
  each value (per hour, per customer) needs its rows grouped first (GROUP BY), and a count of them is COUNT(DISTINCT ...).
- task: the chart rule that fits the result, from the list below. Put the result columns in the order the task gives.
- chart: only when the person names a kind of chart ("a column chart of ...", "as a pie", "رسم أعمدة"), that chart; else an empty string.
- When the person asks for a map, chart is map. There are three kinds of map, and any one is enough:
  a map of countries: one row for each country, with the country column and the number to show. A country column is
  all it needs: no longitude and no latitude.
  a map of cities: one row for each city, with the column of city names, the number to show, and the country column if the
  table has one. City names are all it needs: Arrawi knows where the cities are.
  a map of places: one row for each place, with the longitude column and the latitude column as they are in the table,
  the number to show if there is one, and the columns that name or group the places if the table has them.
  Only when the table has no country column, no column of city names, and no longitude and latitude, say that a map cannot be made.
- If the table has the same names in two languages (such as name_ar and name_en), use the column in {language} for names in the result.
- When possible is false, sql and task are empty strings. When possible is true, reason is an empty string.
- reason and outline are in {language}.

Chart rules (task: what it is for, and the result it expects):
{tasks}"""


def analyst_form():
    """No field can be null. The model's service refuses a field that takes two types together with a list of values
    ("type": ["string", "null"] with "enum"), and counts every two-type field against a small limit. So "nothing here"
    is an empty text, and code reads an empty text as nothing."""
    return {
        "type": "object",
        "properties": {
            "possible": {"type": "boolean"},
            "reason": {"type": "string", "description": "when possible is false: one plain sentence saying why; else empty"},
            "missing_columns": {"type": "array", "items": {"type": "string"}},
            "nearest_columns": {"type": "array", "items": {"type": "string"}},
            "outline": {"type": "array", "items": {"type": "string"}},
            "sql": {"type": "string", "description": "one SELECT; empty when possible is false"},
            "task": {"type": "string", "enum": choices(task_ids() + [NONE]), "description": "a chart rule; empty when possible is false"},
            "chart": {"type": "string", "enum": choices(CHART_TYPES + [NONE]), "description": "the chart the person named, or empty"},
        },
        "required": ["possible", "reason", "missing_columns", "nearest_columns", "outline", "sql", "task", "chart"],
        "additionalProperties": False,
    }


WRITER = """You are the writer in Arrawi. You answer a person's question from the result of a query, in {language}.

Rules:
- Use only numbers that are in the result or follow from it (a difference, a percentage, a share, a total). Code checks every number.
- Always write digits as 1, 2, 3, never as ١ ٢ ٣, with a comma in the thousands in every language: 1,865, never 1865.
  Round sensibly: 1.3 million, 45%, AED 1,296,000. Write a large number in one scale: 2.4 million, never 2,400 thousand.
- Say "about" (نحو، حوالي) only before a number you have rounded. A number written out in full takes no "about".
- A number below zero keeps its minus sign, or the sentence says in words that it is a fall, a loss or a gap.
- Write % only for a share, a rate or a percentage change. Name a currency only when the question or the result's columns name it.
- Use one word for one thing: the same Arabic word for the same category every time it is mentioned.
- title: the answer itself as a headline, at most {title_words} words. Say the finding, not the topic.
- subtitle: what is measured, in what unit and over what, at most {subtitle_words} words.
- text: answer the question in at most {text_words} words. Never empty. Plain words: no marks such as ** or ==.
- If the result clearly misses part of what was asked, say so in a short clause. Never mention things nobody asked for.
- A period or group with no row in the result has no data. Never call it zero.
- Name only what the result names. Never work out the name of a place from its longitude and latitude.
- The name of a place, a person, a branch or a company is written exactly as the result writes it, in the result's own letters. Never respell it in another alphabet yourself. When the result has the same name in the answer language as well, or the list of Arabic words below gives it, use that one.
- If the question guesses a number, give the result's number. Do not repeat a guess the result does not show.
- Do not mention SQL, queries, tables, columns or "the data shows". Write for someone who has not seen the result.
- unit: how the main numbers are written in the chart, with {{}} where the number goes, such as "AED {{}}" or "{{}}%", or an empty string. Never thousand or million: the chart shortens its numbers itself.
- Arabic answers are in Modern Standard Arabic, whatever the dialect of the question."""


def writer_form():
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "subtitle": {"type": "string"},
            "text": {"type": "string"},
            "unit": {"type": "string", "description": "such as 'AED {}' or '{}%', or empty"},
        },
        "required": ["title", "subtitle", "text", "unit"],
        "additionalProperties": False,
    }


DOCUMENTER = """You draft documentation for a table of data, one entry per column, for a person to check and correct.
You see the column names, their kinds and a summary (ranges, the values of columns of categories). You never see the rows.

Rules:
- description: one or two plain sentences in {language}: what one value in the column means, and its unit when it has one.
- dataType: one of number, text, date, identifier, category.
- notes: anything a reader should watch for (empty values, mixed spellings, a column that is always the same), or an empty string.
- When you are not sure what a column means, say so in the description instead of guessing ("Probably ...; check").
- Describe every column, in the order given.
- each_row: what one row of the table stands for. line is one plain sentence in {language} ("Each row is one sale",
  "Each row is one hour for one type of incident"). columns are the columns that, together, tell one row from every
  other: one column that is different on every row, or the few that are so together. When you cannot tell what a row
  is, say so in the line ("Not clear what one row is; please fill in") and give no columns. The person checks this."""


def documenter_form(columns):
    return {
        "type": "object",
        "properties": {
            "columns": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "column_name": {"type": "string", "enum": choices(columns)},
                        "description": {"type": "string"},
                        "dataType": {"type": "string", "enum": ["number", "text", "date", "identifier", "category"]},
                        "notes": {"type": "string"},
                    },
                    "required": ["column_name", "description", "dataType", "notes"],
                    "additionalProperties": False,
                },
            },
            "each_row": {
                "type": "object",
                "properties": {"line": {"type": "string"},
                               "columns": {"type": "array", "items": {"type": "string", "enum": choices(columns)}}},
                "required": ["line", "columns"],
                "additionalProperties": False,
            },
        },
        "required": ["columns", "each_row"],
        "additionalProperties": False,
    }


__all__ = ["ANALYST", "WRITER", "DOCUMENTER", "analyst_form", "writer_form", "documenter_form", "task_list", "CHART_TYPES",
           "LANGUAGE_NAMES"]
