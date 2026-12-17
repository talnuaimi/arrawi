"""What one row of a table stands for. The rules, each stated over a list of cases:

- Arrawi never says what a row means. Without the author's line, a model is sent only facts that are always true
  (rows empty in every column, exact copies, how many different values a column has), and only with stats on.
- The meaning is one line of the documentation, the entry named (table), in a CSV file, a DataFrame or a dict.
- The columns the line names in brackets are checked against the data; the author is told when they do not hold.
- The line goes to a model only with documentation on; what the data says of it only with stats on as well.
- draft_documentation proposes the line; code checks it and writes what it found in the notes.

Small made-up tables and a stand-in function instead of a model: no key, no network."""
import itertools
import os
import sys

import numpy as np
import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi.shape import shape  # noqa: E402

MEANING = ("One row is", "one row is", "Each row is", "One row of the table", "What one row")


@pytest.fixture(autouse=True)
def default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


class StandIn:
    def __init__(self, sql="SELECT COUNT(*) AS value FROM data", text="There are some."):
        self.sql, self.text, self.sent = sql, text, []

    def __call__(self, system, message, form, step=None):
        self.sent.append((step, message))
        if step == "analyst":
            return {"possible": True, "outline": ["plan"], "sql": self.sql, "task": None}
        return {"title": "Rows", "subtitle": "", "text": self.text, "highlight": None, "unit": None}

    def all(self, step):
        return "\n".join(m for s, m in self.sent if s == step)


def hourly():
    return pd.DataFrame({"hour_id": np.repeat(np.arange(1, 7), 3), "incident_type": ["Crash", "Breakdown", "Hazard"] * 6,
                         "incidents": [5, 2, 1, 6, 3, 0, 4, 2, 2, 7, 1, 1, 3, 3, 0, 5, 2, 1]})


def sales(repeat=0, empty=0):
    ids = list(range(1, 41)) + list(range(1, repeat + 1))
    frame = pd.DataFrame({"sale_id": ids, "area": [f"A{i % 4}" for i in range(len(ids))], "price": [100.5 + i for i in range(len(ids))]})
    if empty:
        frame.loc[frame.index[:empty], "sale_id"] = None
    return frame


# Tables where some column, or some pair, is different on every row by chance or by design: none gets a meaning.
TABLES = {
    "tiny": pd.DataFrame({"city": ["Dubai", "Sharjah", "Ajman"], "pop": [3, 2, 1], "rank": [1, 2, 3]}),
    "pair by design": hourly(),
    "id by design": sales(),
    "pair by chance": pd.DataFrame({"a": [1, 1, 2, 2], "b": ["x", "y", "x", "y"], "v": [1.5, 2.5, 3.5, 4.5]}),
    "almost an id": sales(repeat=1),
    "one row": pd.DataFrame({"a": [1], "b": ["x"]}),
}


@pytest.mark.parametrize("name", TABLES)
@pytest.mark.parametrize("stats", [True, False])
def test_without_the_authors_line_no_step_is_told_what_a_row_means(name, stats):
    table = arrawi.Table(TABLES[name].copy())
    model = StandIn()
    arrawi.use(model=model)
    card = table.ask("How many?", stats=stats)
    sent = model.all("analyst").split("Table data:")[-1] + model.all("writer")     # the table's description, not the standing rules
    assert not any(words in sent for words in MEANING), sent
    assert table.each_row is None and "what one row is" not in " ".join(card.context["sent"]["writer"])
    assert not {"key", "per_value", "near_key"} & set(shape(table))


@pytest.mark.parametrize("name", TABLES)
def test_every_fact_said_about_a_column_is_true_of_the_data(name):
    frame = TABLES[name]
    table = arrawi.Table(frame.copy())
    text = table.describe()
    for column in frame.columns:
        entry = shape(table)["columns"].get(column)
        if entry is None:
            continue
        assert entry["different"] == frame[column].nunique() and entry["filled"] == frame[column].notna().sum()
        line = text.split(f"- {column} (")[1].split("\n- ")[0]
        if frame[column].nunique() == len(frame):
            assert "different on every row" in line
        else:
            assert f"{frame[column].nunique():,} different values in {len(frame):,} rows" in line
    assert ("different on every row" in text) == any(frame[c].nunique() == len(frame) > 1 for c in shape(table)["columns"])


@pytest.mark.parametrize("copies", [0, 1, 3])
@pytest.mark.parametrize("empty", [0, 2])
def test_exact_copies_and_empty_rows_are_counted_and_sent_only_with_stats(copies, empty):
    frame = pd.concat([sales(), sales().head(copies), pd.DataFrame({"sale_id": [None] * empty, "area": [None] * empty, "price": [None] * empty})],
                      ignore_index=True)
    table = arrawi.Table(frame)
    found = shape(table)
    assert found["copies"] == copies and found["empty_rows"] == empty and found["rows_with_data"] == 40 + copies
    for stats in (True, False):
        model = StandIn()
        arrawi.use(model=model)
        table.ask("How many?", stats=stats)
        for step in ("analyst", "writer"):
            assert ("exact cop" in model.all(step)) == (stats and copies > 0), (step, stats)
            assert ("empty in every column" in model.all(step)) == (stats and empty > 0), (step, stats)


def test_a_measure_with_decimals_gets_no_count_of_different_values():
    table = arrawi.Table(sales())
    assert "price" not in shape(table)["columns"] and "different" not in table.describe().split("- price (")[1]


# ---------------------------------------------------------------------------------------------------------------------
# The author's line.
def as_dict(line):
    return {"(table)": line, "area": "The area of the sale"}


def as_nested_dict(line):
    return {"(TABLE)": {"description": line}, "area": {"description": "The area of the sale"}}


def as_frame(line):
    return pd.DataFrame({"column_name": ["(table)", "area"], "description": [line, "The area of the sale"], "dataType": ["", "text"]})


def as_arabic_name(line):
    return {"(الجدول)": line, "area": "The area of the sale"}


def as_file(line, folder):
    path = os.path.join(str(folder), "documentation.csv")
    as_frame(line).to_csv(path, index=False, encoding="utf-8-sig")
    return path


FORMS = [as_dict, as_nested_dict, as_frame, as_arabic_name, as_file]

# (the line, the table, the columns it names, whether the data agrees, words of the note)
LINES = [
    ("Each row is one sale (sale_id)", sales(), ["sale_id"], True, None),
    ("Each row is one sale (SALE_ID)", sales(), ["sale_id"], True, None),
    ("Each row is one sale (sale_id).", sales(), ["sale_id"], True, None),
    ("كل صف عملية بيع واحدة (sale_id)", sales(), ["sale_id"], True, None),
    ("Each row is one sale (sale_id)", sales(repeat=5), ["sale_id"], False, "40 different values in 45 rows, so 5 rows repeat"),
    ("Each row is one sale (sale_id)", sales(repeat=1), ["sale_id"], False, "so 1 row repeats"),
    ("Each row is one sale (sale_id)", sales(empty=3), ["sale_id"], False, "sale_id is empty on 3 of the 40 rows"),
    ("Each row is one area (area)", sales(), ["area"], False, "area has 4 different values in 40 rows"),
    ("Each row is one hour for one type (hour_id, incident_type)", hourly(), ["hour_id", "incident_type"], True, None),
    ("Each row is one hour for one type (hour_id، incident_type)", hourly(), ["hour_id", "incident_type"], True, None),
    ("Each row is one hour for one type (hour_id + incident_type)", hourly(), ["hour_id", "incident_type"], True, None),
    ("Each row is one hour (a clock hour) for one type (hour_id, incident_type)", hourly(), ["hour_id", "incident_type"], True, None),
    ("Each row is one hour and count (hour_id, incidents)", hourly(), ["hour_id", "incidents"], False, "together have"),
    ("Each row is one sale", sales(), [], None, "names no column in brackets"),
    ("Each row is one sale (a flat or a villa)", sales(), [], None, "names no column in brackets"),
    ("Each row is one sale (sale_id, buyer)", sales(), [], None, "names buyer, which is not a column"),
]


@pytest.mark.parametrize("form", FORMS, ids=lambda f: f.__name__)
@pytest.mark.parametrize("case", LINES, ids=lambda c: c[0][-32:] + str(c[3]))
def test_the_line_is_read_from_every_form_and_checked_against_the_data(form, case, tmp_path, capsys):
    line, frame, columns, holds, note = case
    documentation = form(line, tmp_path) if form is as_file else form(line)
    if "area" not in frame.columns:
        documentation = {"(table)": line} if isinstance(documentation, dict) else documentation
    table = arrawi.Table(frame.copy(), documentation=documentation)
    printed = capsys.readouterr().out
    found = table.each_row
    assert found["line"] == line and found["columns"] == columns and found["holds"] is holds
    assert "(table)" not in table.documentation and "(TABLE)" not in table.documentation and "(الجدول)" not in table.documentation
    missing = printed.split("Note:")[0].lower()                             # the entry is not taken for a missing column
    assert "(table)" not in missing and "(الجدول)" not in missing
    if holds:
        assert found["note"] is None and line not in printed
    else:
        assert note in found["note"] and line in printed and note in printed    # the author is told, at loading


@pytest.mark.parametrize("case", [c for c in LINES if c[3] is not None], ids=lambda c: c[0][-32:] + str(c[3]))
@pytest.mark.parametrize("documentation,stats", list(itertools.product([True, False], repeat=2)))
def test_the_line_follows_the_documentation_switch_and_the_data_follows_stats(case, documentation, stats):
    line, frame, columns, holds, note = case
    table = arrawi.Table(frame.copy(), documentation={"(table)": line})
    model = StandIn()
    arrawi.use(model=model)
    card = table.ask("How many?", documentation=documentation, stats=stats)
    for step in ("analyst", "writer"):
        sent = model.all(step)
        assert (line in sent) == documentation, (step, documentation, stats)
        assert ("The data does not agree" in sent) == (documentation and stats and holds is False), (step, documentation, stats)
    assert ("what one row is, as the documentation says" in card.context["sent"]["writer"]) == documentation
    if holds and len(columns) > 1:
        assert ("needs its rows grouped first" in model.all("analyst").split("Table data:")[-1]) == (documentation and stats)


def test_a_table_with_only_the_line_has_documentation():
    table = arrawi.Table(sales(), documentation={"(table)": "Each row is one sale (sale_id)"})
    model = StandIn()
    arrawi.use(model=model)
    card = table.ask("How many?")
    assert card.context["documentation"] is True and "Each row is one sale (sale_id)" in model.all("writer")


def test_new_documentation_replaces_the_line_and_its_check():
    table = arrawi.Table(sales(repeat=2), documentation={"(table)": "Each row is one sale (sale_id)"})
    assert table.each_row["holds"] is False
    table.document({"(table)": "Each row is one line of a sale (sale_id, price)"})
    assert table.each_row["holds"] is True and "one line of a sale" in table.describe()
    table.document({"area": "The area"})
    assert table.each_row is None and "What one row is" not in table.describe()


def test_a_column_really_named_like_the_entry_is_still_a_column():
    table = arrawi.Table(pd.DataFrame({"table": [1, 2], "v": [3.5, 4.5]}), documentation={"table": "The table number", "(table)": "Each row is one table (table)"})
    assert table.documentation["table"]["description"] == "The table number" and table.each_row["holds"] is True


def test_a_card_keeps_the_line_it_was_written_with(tmp_path):
    table = arrawi.Table(sales(repeat=2), documentation={"(table)": "Each row is one sale (sale_id)"})
    arrawi.use(model=StandIn())
    card = table.ask("How many?")
    assert "Each row is one sale (sale_id)" in card.told["row_line"] and "does not agree" in card.told["row_line"]
    path = str(tmp_path / "card.json")
    card.save(path)
    back = arrawi.Card.load(path)
    assert back.told["row_line"] == card.told["row_line"]


# ---------------------------------------------------------------------------------------------------------------------
# The draft.
def drafted(frame, each_row, tmp_path):
    def documenter(system, message, form, step="?"):
        assert "each_row" in form["required"] and "each_row" in system
        reply = {"columns": [{"column_name": c, "description": "A column", "dataType": "text", "notes": ""} for c in frame.columns]}
        if each_row is not None:
            reply["each_row"] = each_row
        return reply
    arrawi.use(model=documenter)
    return arrawi.draft_documentation(arrawi.Table(frame.copy()), file=str(tmp_path / "draft.csv"))


DRAFTS = [
    (sales(), {"line": "Each row is one sale", "columns": ["sale_id"]}, "Each row is one sale (sale_id)", "Checked against the data"),
    (sales(), {"line": "Each row is one sale.", "columns": ["SALE_ID"]}, "Each row is one sale (sale_id)", "Checked against the data"),
    (sales(repeat=3), {"line": "Each row is one sale", "columns": ["sale_id"]}, "Each row is one sale (sale_id)", "Does not hold in the data"),
    (hourly(), {"line": "Each row is one hour for one type", "columns": ["hour_id", "incident_type"]},
     "Each row is one hour for one type (hour_id, incident_type)", "Checked against the data"),
    (hourly(), {"line": "Each row is one hour", "columns": ["hour_id"]}, "Each row is one hour (hour_id)", "Does not hold in the data"),
    (sales(), {"line": "Not clear what one row is; please fill in", "columns": []}, "Not clear what one row is; please fill in", "No columns named"),
    (sales(), {"line": "Each row is one sale", "columns": ["buyer"]}, "Each row is one sale", "No columns named"),
    (sales(), {"line": "", "columns": []}, "", "please fill in"),
    (sales(), None, "", "please fill in"),
    (sales(), "one sale", "", "please fill in"),
]


@pytest.mark.parametrize("case", DRAFTS, ids=lambda c: str(c[1])[:50] + c[3][:12])
def test_the_draft_proposes_the_line_and_code_says_whether_the_data_agrees(case, tmp_path, capsys):
    frame, each_row, line, note = case
    draft = drafted(frame, each_row, tmp_path)
    first = draft.iloc[0]
    assert first["column_name"] == "(table)" and first["description"] == line and note in first["notes"]
    assert list(draft["column_name"])[1:] == list(frame.columns)
    for given in (draft, str(tmp_path / "draft.csv")):                      # the draft and its file load as they are
        table = arrawi.Table(frame.copy(), documentation=given)
        assert (table.each_row or {}).get("line") == (line or None)
        if "Checked" in note:
            assert table.each_row["holds"] is True
        if "Does not hold" in note:
            assert table.each_row["holds"] is False


# ---------------------------------------------------------------------------------------------------------------------
# Found by the review and the bug bash of this change.
def keyed(first, second):
    return pd.DataFrame({"a": first, "b": second, "v": [1.5 + i for i in range(len(first))]})


# (table, the columns of (a, b) that alone are on more than one row)
REPEATS = [
    (keyed([1, 1, 2, 2], ["x", "y", "x", "y"]), ["a", "b"]),
    (keyed([1, 2, 3, 4], ["x", "y", "x", "y"]), ["b"]),
    (keyed([1, 1, 2, 2], ["w", "x", "y", "z"]), ["a"]),
    (keyed([1, 2, 3, 4], ["w", "x", "y", "z"]), []),
    (keyed([1], ["w"]), []),
]


@pytest.mark.parametrize("frame,repeat", REPEATS, ids=lambda v: "-".join(v) if isinstance(v, list) else None)
def test_only_a_column_that_really_repeats_is_said_to_repeat(frame, repeat):
    table = arrawi.Table(frame.copy(), documentation={"(table)": "Each row is one a for one b (a, b)"})
    assert table.each_row["holds"] is True and table.each_row["repeat"] == repeat
    text = table.describe()
    assert ("needs its rows grouped first" in text) == bool(repeat)
    for column in ("a", "b"):
        assert (f"one {column}" in text.split("One row is not")[-1].split(":")[0] if repeat else False) == (column in repeat)


@pytest.mark.parametrize("documentation,stats", list(itertools.product([True, False], repeat=2)))
def test_the_writer_is_given_no_number_about_the_rows_that_the_check_then_refuses(documentation, stats):
    frame = pd.concat([sales(repeat=7), sales().head(3)], ignore_index=True)
    table = arrawi.Table(frame, documentation={"(table)": "Each row is one sale (sale_id)"})
    model = StandIn(text="There are 50 rows; 3 of them are exact copies.")
    arrawi.use(model=model)
    card = table.ask("How many?", documentation=documentation, stats=stats)
    written = model.all("writer").split("What one row of the table is")[-1].split("\n")[0] if documentation else ""
    assert not any(letter.isdigit() for letter in written.replace("(sale_id)", ""))       # the author's line and no count
    flagged = [c for c in card.checks if getattr(c, "code", None) == "numbers"]
    assert bool(flagged) == (not stats)                # the 3 copies were told with stats on, and only then


@pytest.mark.parametrize("documentation,stats", list(itertools.product([True, False], repeat=2)))
def test_the_saved_card_holds_the_line_only_when_it_was_sent(documentation, stats, tmp_path):
    table = arrawi.Table(sales(repeat=2), documentation={"(table)": "Each row is one sale (sale_id)", "area": "Where"})
    arrawi.use(model=StandIn())
    card = table.ask("How many?", documentation=documentation, stats=stats)
    path = str(tmp_path / "card.json")
    card.save(path)
    saved = open(path, encoding="utf-8").read()
    assert ("Each row is one sale" in saved) == documentation and ("does not agree" in saved) == (documentation and stats)


def test_a_card_of_an_older_copy_does_not_send_that_copys_guess_again():
    table = arrawi.Table(hourly())
    model = StandIn()
    arrawi.use(model=model)
    card = table.ask("How many?")
    card.told = {key: value for key, value in card.told.items() if key not in ("row_line", "copies")}
    card.told["shape_line"] = "2 of these rows are empty in every column (16 rows hold data). One row of the table is one pair of hour_id and incident_type, so a row is not one hour_id."
    card.reword(max_words=30)
    last = [m for s, m in model.sent if s == "writer"][-1]
    assert "One row of the table" not in last and "2 of these rows are empty in every column (16 rows hold data)." in last


# (column names, the line, the columns it names)
NAMES = [
    (["sale_id", "area"], "Each row is one sale in one area (sale_id and area)", ["sale_id", "area"]),
    (["sale_id", "area"], "Each row is one sale in one area (sale_id / area)", ["sale_id", "area"]),
    (["sale_id", "area"], 'Each row is one sale ("sale_id")', ["sale_id"]),
    (["sale_id", "area"], "كل صف عملية بيع في منطقة (sale_id و area)", ["sale_id", "area"]),
    (["sale_id", "area"], "Each row is one sale in one area （sale_id，area）", ["sale_id", "area"]),
    (["sale_id", "area"], "Each row is one sale (sale_id) in the register", ["sale_id"]),
    (["sale_id", "area"], "Each row is one sale (sale_id) (see the notes)", []),          # the last brackets, and only those
    (["sale_id", "area"], "Each row is one sale, not one (area), so (sale_id)", ["sale_id"]),
    (["sale_id", "area"], "Each row is one sale (sale_id" + ") (" * 3000 + "sale_id)", ["sale_id"]),
    (["a'", "a"], "Each row is one a (a')", ["a'"]),
    (["'tis", "area"], "Each row is one of these ('tis)", ["'tis"]),
    (["«a»", "a"], "Each row is one a («a»)", ["«a»"]),
    (["price (AED)", "area"], "Each row is one price (price (AED))", ["price (AED)"]),
    (["a,b", "area"], "Each row is one pair (a,b)", ["a,b"]),
    (["x+y", "area"], "Each row is one sum (x+y, area)", []),
    (["Sale ID", "area"], "Each row is one sale (sale id)", ["Sale ID"]),
    (["land and sea", "area"], "Each row is one place (land and sea)", ["land and sea"]),
]


@pytest.mark.parametrize("names,line,columns", NAMES, ids=lambda v: v if isinstance(v, str) else None)
def test_columns_are_read_from_the_brackets_however_they_are_written(names, line, columns):
    frame = pd.DataFrame({names[0]: range(6), names[1]: ["n", "s"] * 3})
    table = arrawi.Table(frame, documentation={"(table)": line})
    assert table.each_row["columns"] == columns and (table.each_row["holds"] is not None) == bool(columns)


@pytest.mark.parametrize("names,line,columns", [case for case in NAMES if case[2]], ids=lambda v: v if isinstance(v, str) else None)
def test_a_draft_and_the_table_loaded_from_it_say_the_same(names, line, columns, tmp_path):
    frame = pd.DataFrame({names[0]: range(6), names[1]: ["n", "s"] * 3})
    for proposed in ({"line": line.rsplit(" (", 1)[0] if line.endswith(")") else line, "columns": columns},
                     {"line": line, "columns": columns}, {"line": line, "columns": []}):
        draft = drafted(frame, proposed, tmp_path)
        first = draft.iloc[0]
        table = arrawi.Table(frame.copy(), documentation=str(tmp_path / "draft.csv"))
        found = table.each_row
        assert found["line"] == first["description"]
        assert ("Checked against the data" in first["notes"]) == (found["holds"] is True), (proposed, first["notes"], found)
        assert ("Does not hold" in first["notes"]) == (found["holds"] is False)


@pytest.mark.parametrize("value", [None, float("nan"), "", "  ", "nan", {"description": None}, {"description": float("nan")}, {"notes": "see the file"}])
def test_an_entry_that_says_nothing_is_no_line(value, capsys):
    table = arrawi.Table(sales(), documentation={"(table)": value, "area": "Where"})
    assert table.each_row is None and "one row" not in table.describe().lower() and "Note:" not in capsys.readouterr().out


def test_the_first_entry_that_says_something_is_the_line():
    table = arrawi.Table(sales(), documentation={"(table)": "", "(الجدول)": "Each row is one sale (sale_id)", "(TABLE)": "Something else"})
    assert table.each_row["line"] == "Each row is one sale (sale_id)"


@pytest.mark.parametrize("name", ["(table)", "(الجدول)", "(Table)"])
def test_a_column_that_really_has_the_entrys_name_keeps_its_documentation(name, tmp_path):
    frame = pd.DataFrame({name: [1, 2, 3], "v": [1.5, 2.5, 3.5]})
    other = "(الجدول)" if name.lower() == "(table)" else "(table)"
    table = arrawi.Table(frame, documentation={name: "The table number at the restaurant", other: f"Each row is one table ({name})"})
    assert table.documentation[name]["description"] == "The table number at the restaurant"
    assert table.each_row["columns"] == [name] and "The table number at the restaurant" not in table.each_row["line"]
    draft = drafted(frame, {"line": "Each row is one table", "columns": [name]}, tmp_path)
    assert list(draft["column_name"]) == [other, name, "v"]
    assert arrawi.Table(frame, documentation=draft).each_row["holds"] is True


def test_rows_empty_in_every_column_do_not_break_the_line():
    frame = pd.concat([sales(), pd.DataFrame({"sale_id": [None] * 3, "area": [None] * 3, "price": [None] * 3})], ignore_index=True)
    table = arrawi.Table(frame, documentation={"(table)": "Each row is one sale (sale_id)"})
    assert table.each_row["holds"] is True
    blank = arrawi.Table(pd.DataFrame({"a": [None, None], "b": [None, None]}), documentation={"(table)": "Each row is one a (a)"})
    assert blank.each_row["holds"] is None and "no rows with data" in blank.each_row["note"]


LONG = "of a flat or a villa, as the land department registered it on the day, " * 40


@pytest.mark.parametrize("documentation", [
    {"(table)": "Each row is one sale " + LONG + "and this is its last word: zenith (sale_id)"},
    {"sale_id": {"description": "The number of the sale " + LONG + "and this is its last word: zenith"}},
    {"sale_id": {"description": "The sale", "notes": LONG + "and this is its last word: zenith"}},
], ids=["the line about a row", "a description", "notes"])
def test_documentation_is_never_cut_short_for_a_model(documentation):
    """However long the author's documentation is, the analyst and the writer are given all of it."""
    table = arrawi.Table(sales(), documentation=documentation)
    model = StandIn()
    arrawi.use(model=model)
    table.ask("How many?")                                              # the analyst reads the table's description
    table.ask("Which sales?", sql="SELECT sale_id, price FROM data")    # the writer reads what is said of the result's columns
    assert len(LONG) > 2000
    assert LONG.strip() in table.describe() and "zenith" in table.describe()
    for step in ("analyst", "writer"):
        assert LONG.strip() in model.all(step) and "zenith" in model.all(step), step


LICENCES = pd.DataFrame({
    "license_number": [101, 102, 103], "issuing_authority": ["Trakhees", "Intlaq", "Local License"],
    "licence_category": ["Commercial", "Industrial", "Tourism"], "licence_status": ["Active", "Cancelled", "Frozen"],
    "issue_date": pd.to_datetime(["2020-01-05", "2021-03-09", "2022-07-01"]), "expiry_date": pd.to_datetime(["2025-01-05", "2026-03-09", "2027-07-01"]),
    "cancellation_date": pd.to_datetime([None, "2023-02-02", None])})
ONE_SENTENCE_EACH = {
    "license_number": "Identifier assigned to the business licence.", "issuing_authority": "Authority or scheme under which the licence was issued.",
    "licence_category": "Business classification assigned to the licence.", "licence_status": "Administrative state of the licence in the register.",
    "issue_date": "Day the authority issued the licence.", "expiry_date": "Day the licence was due to expire.",
    "cancellation_date": "Day the authority recorded the licence as cancelled."}
EXAMPLES_FOR_SOME = {
    "issuing_authority": "Observed examples: 'Dep. of Economic Development', 'Department of Tourism and Commerce Marketing', 'Dubai Department of "
                         "Economy and Tourism', 'Intlaq', 'Local License', 'Mohammed Bin Rashid Est.', 'National Industries Park', 'Special purpose "
                         "firm (TASKEEN)', 'Trakhees', 'e-Traders License'",
    "licence_category": "Observed examples: 'Commercial', 'Industrial', 'Professional', 'Tourism'",
    "licence_status": "Observed examples: 'Active', 'Cancelled', 'Frozen', 'Liquidated', 'Under Transaction', 'Under construction', 'under admin cancellation'"}


def both_steps(documentation):
    table = arrawi.Table(LICENCES, documentation=documentation)
    model = StandIn()
    arrawi.use(model=model)
    table.ask("How many?")
    table.ask("Which licences?", sql="SELECT * FROM data")
    return table, model.all("analyst"), model.all("writer")


@pytest.mark.parametrize("documentation", [ONE_SENTENCE_EACH, EXAMPLES_FOR_SOME], ids=["one sentence for each column", "examples for some columns"])
def test_a_plain_record_of_column_and_sentence_is_documentation_and_reaches_both_steps_whole(documentation, capsys):
    table, analyst, writer = both_steps(documentation)
    assert "does not have" not in capsys.readouterr().out
    assert set(table.documentation) == set(documentation)                           # columns with no entry are simply not described
    for column, sentence in documentation.items():
        assert f"{column}: {sentence}" in writer, column
        assert sentence in next(line for line in analyst.split("\n") if line.startswith(f"- {column} (")), column


def as_extra_fields_file(folder):
    path = folder / "documentation.csv"
    pd.DataFrame({"column_name": ["licence_status", "issue_date"], "description": ["State of the licence.", "Day of issue."],
                  "notes": ["Frozen means suspended by the authority.", ""], "source": ["The register of licences", ""],
                  "allowed values": ["Active; Cancelled; Frozen", ""]}).to_csv(path, index=False)
    return str(path)


@pytest.mark.parametrize("form", ["file with other headers", "record with other fields", "record inside a record", "list of values"])
def test_every_field_the_author_writes_reaches_both_steps_and_none_is_dropped(form, tmp_path):
    """Documentation need not be only description and notes: any other field is sent under its own name."""
    documentation, expected = {
        "file with other headers": (lambda: as_extra_fields_file(tmp_path), ["State of the licence.", "Frozen means suspended by the authority.",
                                                                            "source: The register of licences", "allowed values: Active; Cancelled; Frozen"]),
        "record with other fields": (lambda: {"licence_status": {"meaning": "State of the licence.", "caveat": "Frozen means suspended."}},
                                     ["meaning: State of the licence.", "caveat: Frozen means suspended."]),
        "record inside a record": (lambda: {"licence_status": {"description": "State.", "values": {"Active": "in force", "Frozen": "suspended"}}},
                                   ["State.", "values: Active: in force, Frozen: suspended"]),
        "list of values": (lambda: {"licence_status": {"description": "State.", "examples": ["Active", "Frozen"]}}, ["State.", "examples: Active, Frozen"]),
    }[form]
    _, analyst, writer = both_steps(documentation())
    for said in expected:
        assert said in analyst and said in writer, said
    assert "dataType" not in writer


def test_the_data_type_is_told_as_the_kind_of_the_column_and_not_as_words():
    _, analyst, writer = both_steps({"license_number": {"description": "The licence.", "dataType": "identifier"}})
    assert "- license_number: The licence.\n" in writer + "\n" and "identifier" in next(l for l in analyst.split("\n") if l.startswith("- license_number"))


CODES = pd.DataFrame({"status": ["A", "A", "R"], "region": ["A", "R", "R"], "fee": [10, 20, 30]})
CODEBOOK = {"status": {"description": "Outcome of the application.", "values": {"A": "Approved", "R": "Rejected"}},
            "region": {"description": "Emirate of the applicant.", "values": {"A": "Ajman", "R": "Ras Al Khaimah"}}}
OF_STATUS, OF_REGION = "A: Approved, R: Rejected", "A: Ajman, R: Ras Al Khaimah"


def means(sql, documentation=CODEBOOK, reopen=None):
    """What the writer is told the result's columns mean, as lines."""
    table = arrawi.Table(CODES, documentation=documentation)
    model = StandIn()
    arrawi.use(model=model)
    card = table.ask("What happened?", sql=sql)
    if reopen is not None:                                              # saved, opened again with no table, and worded again
        card.save(str(reopen / "card.json"))
        model.sent.clear()

        def in_arabic(system, message, form, step=None):
            model.sent.append((step, message))
            return {"title": "الطلبات", "subtitle": "", "text": "هناك بعض الطلبات.", "highlight": None, "unit": None}
        arrawi.use(model=in_arabic)
        arrawi.Card.load(str(reopen / "card.json")).reword(answer_in="ar")
    message = model.all("writer")
    return message.split("What the result's columns mean:")[1].split("\n\n")[0].strip().split("\n") if "columns mean:" in message else []


@pytest.mark.parametrize("reopened", [False, True], ids=["as asked", "saved and opened again"])
@pytest.mark.parametrize("sql,expected,never", [
    ("SELECT status, COUNT(*) AS n FROM data GROUP BY status", [f"- status: Outcome of the application. values: {OF_STATUS}"], OF_REGION),
    ("SELECT status AS outcome, COUNT(*) AS n FROM data GROUP BY status", [f"- outcome (the column status of the table): Outcome of the application. values: {OF_STATUS}"], OF_REGION),
    ("SELECT status AS region, COUNT(*) AS n FROM data GROUP BY status", [f"- region (the column status of the table): Outcome of the application. values: {OF_STATUS}"], OF_REGION),
    ("WITH w AS (SELECT status AS region FROM data) SELECT CAST(region AS VARCHAR) AS region, COUNT(*) AS n FROM w GROUP BY 1",
     [f"- region (the column status of the table): Outcome of the application. values: {OF_STATUS}"], OF_REGION),
    ("SELECT region AS status, status AS region FROM data", [f"- status (the column region of the table): Emirate of the applicant. values: {OF_REGION}",
                                                             f"- region (the column status of the table): Outcome of the application. values: {OF_STATUS}"], None),
    ("SELECT COUNT(*) AS status FROM data", [], "Approved"),                                       # a count called status is a count
    ("SELECT region, COUNT(status) AS status FROM data GROUP BY region", [f"- region: Emirate of the applicant. values: {OF_REGION}"], "Approved"),
    ("SELECT status || region AS status FROM data", [], "Approved"),                               # worked out from two columns
    ("SELECT MAX(status) AS last, COUNT(*) AS n FROM data", [f"- last (worked out from the column status of the table): Outcome of the application. values: {OF_STATUS}"], OF_REGION),
    ("SELECT status AS code, region AS code FROM data", "each by its own source", None),           # one name given twice
    ("SELECT status AS region FROM data UNION ALL SELECT region FROM data", [], "Approved"),       # the sides do not agree
    ("SELECT status AS region FROM data WHERE fee > 10 UNION ALL SELECT status FROM data WHERE fee <= 10",
     [f"- region (the column status of the table): Outcome of the application. values: {OF_STATUS}"], OF_REGION),
    ("SELECT * FROM data", [f"- status: Outcome of the application. values: {OF_STATUS}", f"- region: Emirate of the applicant. values: {OF_REGION}"], None),
])
def test_the_writer_is_told_what_a_column_means_by_where_it_comes_from_not_by_its_name(sql, expected, never, reopened, tmp_path):
    found = means(sql, reopen=tmp_path if reopened else None)
    if expected == "each by its own source":
        assert len(found) == 2 and "(the column status of the table)" in found[0] and OF_STATUS in found[0] and OF_REGION not in found[0]
        assert "(the column region of the table)" in found[1] and OF_REGION in found[1] and OF_STATUS not in found[1]
        return
    assert found == expected, sql
    assert never is None or never not in "\n".join(found)


FEES = {"status": "Outcome.", "fee": "Fee paid, in AED."}


@pytest.mark.parametrize("expression,told", [
    ("SUM(fee) AS fee", "- fee (worked out from the column fee of the table): Fee paid, in AED."),     # the commonest query of all
    ("SUM(fee) AS total", "- total (worked out from the column fee of the table): Fee paid, in AED."),
    ("ROUND(AVG(fee), 1) AS typical", "- typical (worked out from the column fee of the table): Fee paid, in AED."),
    ("MEDIAN(CAST(fee AS DOUBLE)) AS middle", "- middle (worked out from the column fee of the table): Fee paid, in AED."),
    ("COUNT(fee) AS fee", None), ("COUNT(*) AS fee", None), ("COUNT(DISTINCT fee) AS fee", None),      # a count is a count
    ("SUM(fee) / COUNT(*) AS fee", None), ("SUM(fee * 2) AS fee", None), ("SUM(fee) FILTER (WHERE fee > 10) AS fee", None),
    ("SUM(fee) + SUM(fee) AS fee", None), ("SUM(LENGTH(status)) AS fee", None), ("100.0 * SUM(fee) / SUM(SUM(fee)) OVER () AS fee", None),
])
def test_an_amount_of_one_column_is_told_what_that_column_means_and_a_count_is_not(expression, told):
    for sql in (f"SELECT status, {expression} FROM data GROUP BY status",
                f"WITH w AS (SELECT status, {expression} FROM data GROUP BY status) SELECT * FROM w"):
        assert means(sql, FEES) == ["- status: Outcome."] + ([told] if told else []), sql


def test_documentation_is_found_under_the_columns_exact_name_only():
    """As everywhere else in Arrawi: an entry under another spelling is one the table says it does not have."""
    assert means("SELECT status AS s FROM data", {"STATUS": "Wrong.", "status": "Outcome."}) == ["- s (the column status of the table): Outcome."]
    assert means("SELECT status AS s FROM data", {"STATUS": "Not this table's column."}) == []


def test_a_year_in_the_summary_is_written_as_a_year():
    table = arrawi.Table(pd.DataFrame({"year": [2018, 2020, 2022, 2023], "sales": [1500, 2000, 3000, 4000]}))
    said = table.describe(stats=True)
    assert "min 2018, median 2021, max 2023" in said and "2,018" not in said
    assert "min 1,500" in said                                                                     # other numbers keep their separator
    assert "median 2020.5" in arrawi.Table(pd.DataFrame({"year": [2020, 2021]})).describe(stats=True)


def test_the_wording_of_a_count_of_one_is_singular():
    table = arrawi.Table(pd.DataFrame({"k": [7, 7, 7], "d": pd.to_datetime(["2024-01-01"] * 3), "t": ["a", "a", "a"], "v": [1.5, 2.5, 3.5]}),
                         documentation={"(table)": "Each row is one k (k)"})
    assert "k has 1 different value in 3 rows" in table.each_row["note"]
    text = table.describe()
    assert "1 different values" not in text and text.count("1 different value in 3 rows") == 4      # the line's note and three columns


def test_documentation_given_to_a_closed_table_is_kept_and_said_not_to_be_checked():
    table = arrawi.Table(sales())
    table.close()
    table.document({"(table)": "Each row is one sale (sale_id)"})
    assert table.each_row["holds"] is None and "could not be checked" in table.each_row["note"]
    assert "documentation of what one row is" in repr(table)


def test_a_line_with_thousands_of_brackets_is_read_at_once():
    import time
    line = "Each row is one sale " + "(a) ((b) " * 5000 + "(sale_id)"
    start = time.time()
    table = arrawi.Table(sales(), documentation={"(table)": line})
    assert table.each_row["columns"] == ["sale_id"] and time.time() - start < 5


def test_an_empty_cell_is_not_a_repeat_and_brings_no_advice_to_count_different_values():
    frame = pd.DataFrame({"a": [1, 2, None, 4], "v": [1.5, 2.5, 3.5, 4.5]})
    table = arrawi.Table(frame, documentation={"(table)": "Each row is one a (a)"})
    assert table.each_row["holds"] is False and table.each_row["repeat"] == [] and "a is empty on 1 of the 4 rows" in table.each_row["note"]
    assert "does not agree" in table.describe() and "COUNT(DISTINCT ...)) when you count them" not in table.describe().split("\n- ")[0]
    again = arrawi.Table(pd.DataFrame({"a": [1, 1, 3, 4], "v": [1.5, 2.5, 3.5, 4.5]}), documentation={"(table)": "Each row is one a (a)"})
    assert again.each_row["repeat"] == ["a"] and "COUNT(DISTINCT ...)) when you count them" in again.describe().split("\n- ")[0]


def test_a_key_of_very_many_columns_is_checked_in_three_queries():
    frame = pd.DataFrame({f"c{i}": [1, 2, 3] for i in range(300)})
    table = arrawi.Table(frame)
    asked = []

    class Counting:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, sql, *more):
            asked.append(sql)
            return self.connection.execute(sql, *more)
    from arrawi import shape as shape_module
    real, table.connection = table.connection, Counting(table.connection)
    try:
        found = shape_module.read_line(table, "Each row is one of everything (" + ", ".join(frame.columns) + ")")
    finally:
        table.connection = real
    assert found["holds"] is True and len(found["columns"]) == 300 and len(asked) <= 5


def test_a_saved_card_of_an_older_copy_does_not_send_that_copys_guess_after_loading(tmp_path):
    import json
    table = arrawi.Table(hourly())
    model = StandIn()
    arrawi.use(model=model)
    card = table.ask("How many?")
    path = str(tmp_path / "card.json")
    card.save(path)
    saved = json.load(open(path, encoding="utf-8"))
    holder = saved if "told" in saved else next(v for v in saved.values() if isinstance(v, dict) and "told" in v)
    holder["told"] = {k: v for k, v in holder["told"].items() if k not in ("row_line", "copies")}
    holder["told"]["shape_line"] = "One row of the table is one pair of hour_id and incident_type, so a row is not one hour_id."
    json.dump(saved, open(path, "w", encoding="utf-8"))
    for source in (None, table):
        back = arrawi.Card.load(path, table=source) if source is not None else arrawi.Card.load(path)
        back.reword(max_words=30)
        assert "One row of the table" not in [m for s, m in model.sent if s == "writer"][-1]
