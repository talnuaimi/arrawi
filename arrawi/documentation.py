"""draft_documentation: the model drafts a description of each column, for you to read, correct and keep.

    draft = arrawi.draft_documentation(table)                  # also saved as sales_documentation_draft.csv
    # open the CSV, correct it, save it, then:
    table = arrawi.Table("sales.csv", documentation="sales_documentation.csv")
"""
import pandas as pd

from . import files
from .model import ArrawiProblem, call, chosen, using
from .prompts import DOCUMENTER, LANGUAGE_NAMES, documenter_form


def _row_line(table, proposed):
    """The draft's first entry, named (table): what one row stands for, as the model proposes it, with the columns that
    tell rows apart in brackets, and in its notes what the data says of those columns. The notes come from reading the
    written line back the way Table(documentation=...) will, so the draft and the loaded table always agree.
    None when every name the entry could have is a column of this data."""
    from .shape import _named, read_line, table_names
    names = table_names(table.columns)
    if not names:
        return None
    proposed = proposed if isinstance(proposed, dict) else {}
    line = " ".join(str(proposed.get("line") or "").split())
    spelled = {str(c).lower(): c for c in table.columns}
    given = proposed.get("columns") if isinstance(proposed.get("columns"), list) else []
    columns = list(dict.fromkeys(spelled[str(c).lower()] for c in given if str(c).lower() in spelled))
    if not line:
        return {"column_name": names[0], "description": "", "dataType": "",
                "notes": "What one row stands for was not said by the model; please fill in, e.g. Each row is one sale (sale_id)."}
    if columns and _named(line, table.columns)[0] != columns:
        line = f"{line.rstrip('.').rstrip()} ({', '.join(str(c) for c in columns)})"
    found = read_line(table, line)
    if columns and found["columns"] != columns:                   # a column name that cannot be written in brackets
        line, found = " ".join(str(proposed.get("line")).split()), {"holds": None, "columns": [], "note": None}
    notes = ("Checked against the data: these columns are different on every row." if found["holds"]
             else f"Does not hold in the data: {found['note']} Correct the line or the data." if found["holds"] is False
             else found["note"] if found["columns"]
             else "No columns named, so not checked against the data. Add the columns that tell rows apart in brackets, e.g. (sale_id).")
    return {"column_name": names[0], "description": line, "dataType": "", "notes": notes}


def draft_documentation(table, language="en", file=None):
    """A first draft of the documentation, written by the model from the column names and the summary (never the rows).

    It is a draft: Arrawi marks it as not reviewed until you pass a corrected file or DataFrame to Table(documentation=...).
    language   "en" or "ar", the language of the descriptions
    file       where to save it as CSV; left out, next to nothing is overwritten: <table name>_documentation_draft.csv
    """
    if not hasattr(table, "describe"):
        raise ArrawiProblem("draft_documentation() takes a Table: draft_documentation(arrawi.Table(\"sales.csv\")).")
    language = "ar" if str(language).lower() in ("ar", "arabic") else "en"
    message = table.describe(documentation=bool(table.documentation or table.row_line), stats=True)
    message += f"\n\nWrite the documentation in {LANGUAGE_NAMES[language]}."
    with using(chosen(getattr(table, "own_settings", None))):       # the table's own model, when it has one
        reply, record = call("documenter", DOCUMENTER.format(language=LANGUAGE_NAMES[language]), message,
                             documenter_form(table.columns))
    listed = reply.get("columns") if isinstance(reply.get("columns"), list) else []
    spelled = {str(c).lower(): c for c in table.columns}          # the service may change a capital letter in a name
    by_name = {}
    for row in listed:
        if isinstance(row, dict) and row.get("column_name") is not None:
            name = row["column_name"] if row["column_name"] in table.types else spelled.get(str(row["column_name"]).lower())
            if name is not None:
                by_name.setdefault(name, row)
    rows = []
    for column in table.columns:
        row = by_name.get(column, {"description": "", "dataType": "", "notes": "Not described by the model; please fill in."})
        rows.append({"column_name": column, "description": row.get("description", ""), "dataType": row.get("dataType", ""),
                     "notes": row.get("notes", "")})
    first = _row_line(table, reply.get("each_row"))
    rows = ([first] if first else []) + rows
    draft = pd.DataFrame(rows)
    draft.attrs["arrawi_draft"] = True
    draft.attrs["log"] = record
    path = file or f"{table.name}_documentation_draft.csv"
    files.write(path, "\ufeff" + draft.to_csv(index=False))            # the mark at the start lets Excel read the Arabic
    print(f"Draft saved to {path}. Read it, correct it, and pass the corrected file to Table(documentation=...).")
    return draft
