"""draft_documentation: the model drafts a description of each column, for you to read, correct and keep.

    draft = arrawi.draft_documentation(table)                  # also saved as sales_documentation_draft.csv
    # open the CSV, correct it, save it, then:
    table = arrawi.Table("sales.csv", documentation="sales_documentation.csv")
"""
import pandas as pd

from . import files
from .model import ArrawiProblem, call, chosen, using
from .prompts import DOCUMENTER, LANGUAGE_NAMES, documenter_form


def draft_documentation(table, language="en", file=None):
    """A first draft of the documentation, written by the model from the column names and the summary (never the rows).

    It is a draft: Arrawi marks it as not reviewed until you pass a corrected file or DataFrame to Table(documentation=...).
    language   "en" or "ar", the language of the descriptions
    file       where to save it as CSV; left out, next to nothing is overwritten: <table name>_documentation_draft.csv
    """
    if not hasattr(table, "describe"):
        raise ArrawiProblem("draft_documentation() takes a Table: draft_documentation(arrawi.Table(\"sales.csv\")).")
    language = "ar" if str(language).lower() in ("ar", "arabic") else "en"
    message = table.describe(documentation=bool(table.documentation), stats=True)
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
    draft = pd.DataFrame(rows)
    draft.attrs["arrawi_draft"] = True
    draft.attrs["log"] = record
    path = file or f"{table.name}_documentation_draft.csv"
    files.write(path, "\ufeff" + draft.to_csv(index=False))            # the mark at the start lets Excel read the Arabic
    print(f"Draft saved to {path}. Read it, correct it, and pass the corrected file to Table(documentation=...).")
    return draft
