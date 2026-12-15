"""Fixes from the fourth outside review of 14 December 2026 (of commit 55897dc), written as rules that hold however
the code is changed next:

- the same sum written two ways is checked the same way (an average spelled out as a total over its count);
- what a card says about its result comes from the card, never from the table it happens to hold: the same words
  go to the model whether the card is loaded with its own table, another table, a closed table or none;
- writing a file changes nothing that belongs to the whole program.
The model step is a stand-in, so these tests need no key."""
import copy
import json
import os
import re
import stat
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import files, kinds, lineage  # noqa: E402
from arrawi.checks import code_of  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def says(text, seen=None):
    def reply(system, message, form, step="?"):
        if seen is not None:
            seen.append((step, message))
        return copy.deepcopy({"title": "T", "subtitle": "S", "text": text, "unit": ""})
    return reply


def flagged(table, sql, text):
    arrawi.use(model=says(text))
    return [code_of(c) for c in table.ask("q?", sql=sql).checks]


# ---------------------------------------------------------------------------------------------------------------------
# The same sum, written two ways, is checked the same way
def rates():
    """Rates the file writes with a % sign, one of them empty: their average is 0.4 (0.4%), over 3 of the 4 rows."""
    return arrawi.Table(pd.DataFrame({"area": ["a", "b", "c", "d"], "rate": ["0.2%", "0.6%", None, "0.4%"], "sold": [1, 2, 3, 4]}), name="rates")


AVERAGE = "SELECT AVG(rate) AS value FROM rates"
SAME_AS_THE_AVERAGE = [
    "SELECT SUM(rate) / COUNT(rate) AS value FROM rates",
    "SELECT SUM(rate) * 1.0 / NULLIF(COUNT(rate), 0) AS value FROM rates",
    "SELECT CAST(SUM(rate) AS DOUBLE) / COUNT(rate) AS value FROM rates",
    "WITH totals AS (SELECT SUM(rate) AS added, COUNT(rate) AS counted FROM rates) SELECT added / counted AS value FROM totals",
    "SELECT added / counted AS value FROM (SELECT SUM(rate) AS added, COUNT(rate) AS counted FROM rates) AS totals",
    "SELECT SUM(rate) / COUNT(*) AS value FROM rates WHERE rate IS NOT NULL",
    "SELECT SUM(rate) / COUNT(*) AS value FROM rates WHERE rate >= 0",
    "SELECT SUM(rate) FILTER (WHERE rate IS NOT NULL) / COUNT(*) FILTER (WHERE rate IS NOT NULL) AS value FROM rates",
    "SELECT 100 * SUM(rate / 100) / COUNT(rate) AS value FROM rates",
]


@pytest.mark.parametrize("sql", SAME_AS_THE_AVERAGE)
def test_an_average_spelled_out_is_checked_like_the_average(sql):
    table = rates()
    assert abs(table.connection.execute(sql).fetchone()[0] - 0.4) < 1e-9          # it is the same number ...
    assert lineage.reading(sql, table, "value", {"rate"}, 0) == lineage.reading(AVERAGE, table, "value", {"rate"}, 0) == lineage.POINTS
    for text in ("The average rate was 0.4%.", "The average rate was 40%.", "The average rate was 0.4."):
        assert flagged(table, sql, text) == flagged(table, AVERAGE, text), text   # ... so every sentence fares the same
    assert flagged(table, sql, "The average rate was 0.4%.") == [] and flagged(table, sql, "The average rate was 40%.") == ["numbers"]


def test_the_same_holds_for_a_fraction_and_inside_groups():
    table = rates()
    fraction = "SELECT SUM(rate / 100) / COUNT(rate) AS value FROM rates"         # 0.004, which is 0.4%
    assert lineage.reading(fraction, table, "value", {"rate"}, 0) == lineage.FRACTION
    assert flagged(table, fraction, "The average rate was 0.4%.") == [] and flagged(table, fraction, "The average rate was 0.004%.") == ["numbers"]
    grouped = "SELECT area, SUM(rate) / COUNT(rate) AS value FROM rates WHERE rate IS NOT NULL GROUP BY area ORDER BY area"
    assert flagged(table, grouped, "In a it was 0.2% and in b 0.6%.") == [] and flagged(table, grouped, "In a it was 20%.") == ["numbers"]


NOT_AN_AVERAGE = [
    "SELECT SUM(rate) / COUNT(*) AS value FROM rates",                            # counts the row with no rate too: 0.3
    "SELECT SUM(rate) / COUNT(sold) AS value FROM rates",                         # another column's count
    "SELECT SUM(rate) / COUNT(DISTINCT rate) AS value FROM rates",
    "SELECT SUM(rate) FILTER (WHERE sold > 1) / COUNT(rate) AS value FROM rates",  # a total of some rows over a count of all
    "SELECT SUM(rate) / (SELECT COUNT(rate) FROM rates WHERE sold > 2) AS value FROM rates",
    "SELECT SUM(rate) / COUNT(rate) / COUNT(rate) AS value FROM rates",
    "SELECT SUM(rate) * COUNT(rate) AS value FROM rates",
    "SELECT COUNT(rate) AS value FROM rates",
]


@pytest.mark.parametrize("sql", NOT_AN_AVERAGE)
def test_a_total_over_other_rows_is_not_taken_for_an_average(sql):
    assert lineage.reading(sql, rates(), "value", {"rate"}, 0) == lineage.UNRESOLVED


def test_a_percentage_arrawi_cannot_read_is_said_to_be_unconfirmed_not_wrong(tmp_path):
    table, sql = rates(), "SELECT SUM(rate) / COUNT(*) AS value FROM rates"       # 0.3 over all 4 rows
    arrawi.use(model=says("The rate per row was 0.3%."))
    card = table.ask("q?", sql=sql)
    assert [code_of(c) for c in card.checks] == ["numbers", "percent_unread"]
    note = [c for c in card.checks if code_of(c) == "percent_unread"][0]
    assert "could not be confirmed" in note and "value" in note and note.items == ["value"]
    assert flagged(table, sql, "The figure was 0.3.") == []                       # the plain number is in the result
    assert flagged(table, sql, "It rose to 9.") == ["numbers"]                    # a number that is nowhere: no such note
    card.save(str(tmp_path / "card.json"))                                        # and the saved card says the same, with no table
    loaded = arrawi.Card.load(str(tmp_path / "card.json"))
    assert [code_of(c) for c in loaded.checks] == ["numbers", "percent_unread"]
    arrawi.use(model=says("The rate per row was 0.3%."))
    assert [code_of(c) for c in loaded.reword(max_words=30).checks] == ["numbers", "percent_unread"]


# ---------------------------------------------------------------------------------------------------------------------
# What a card says about its result comes from the card
SALES = {"area": ["north", "north", "south", None], "amount": [10, 20, 70, None],
         "day": pd.to_datetime(["2024-01-05", "2024-03-01", "2024-06-30", None])}
QUERY = "SELECT area, SUM(amount) AS amount FROM sales WHERE day >= DATE '2024-01-01' AND area IS NOT NULL GROUP BY area ORDER BY area"


def own_table():
    return arrawi.Table(pd.DataFrame(SALES), name="sales",
                        documentation={"amount": {"description": "Sales in dirhams, as first described"}, "area": {"description": "Sales region"}})


def other_table():
    return arrawi.Table(pd.DataFrame({"area": ["east"], "amount": [5], "day": pd.to_datetime(["2031-02-03"])}), name="sales",
                        documentation={"amount": {"description": "Litres of water, a later table"}})


def saved_card(tmp_path, **switches):
    arrawi.use(model=says("North sold 30 and south sold 70."))
    card = own_table().ask("Sales by area?", sql=QUERY, **switches)
    assert card.status == "answered" and card.checks == []
    return card, card.save(str(tmp_path / "card.json")) or str(tmp_path / "card.json")


def sent_on_reword(card):
    seen = []
    arrawi.use(model=says("North sold 30 and south sold 70.", seen))
    again = card.reword(max_words=30)
    assert [step for step, _ in seen] == ["writer"] and again.checks == []
    return seen[0][1]


def test_a_card_tells_the_writer_the_same_whatever_table_it_is_loaded_with(tmp_path):
    card, path = saved_card(tmp_path)
    first = sent_on_reword(card)
    assert "as first described" in first and "2024-01-05" in first and "empty in every column" in first
    closed = other_table()
    closed.close()
    for table in (None, own_table(), other_table(), closed):
        sent = sent_on_reword(arrawi.Card.load(path, table=table))
        assert sent == first, "the writer was sent other words" + ("" if table is None else f" with table of {table.rows if not table.closed else 'a closed table'} rows")
        assert "later table" not in sent and "2031" not in sent


def test_a_card_is_reworded_drawn_and_saved_after_its_table_is_closed(tmp_path):
    card, path = saved_card(tmp_path)
    first = sent_on_reword(card)
    card.source.close()
    assert sent_on_reword(card) == first                                          # the card that was asked ...
    loaded = arrawi.Card.load(path, table=other_table())
    loaded.source.close()
    assert sent_on_reword(loaded) == first                                        # ... and one loaded and then closed
    assert loaded.redraw(chart_type="bar").chart is not None
    loaded.save(str(tmp_path / "again.json"))
    assert json.load(open(tmp_path / "again.json", encoding="utf-8"))["told"] == json.load(open(path, encoding="utf-8"))["told"]
    with pytest.raises(ArrawiProblem, match="closed"):
        loaded.requery(sql="SELECT 1 AS one")                                     # only a new query needs the data


class NoTable:
    """A table that gives nothing away but the author's own terms and model: any other read fails the test."""
    terms, own_settings, closed = [], {}, False

    def __getattr__(self, name):
        raise AssertionError(f"a saved card read {name} from the table it was given")


def test_a_loaded_card_reads_nothing_about_its_result_from_the_table_it_is_given(tmp_path):
    card, path = saved_card(tmp_path)
    first = sent_on_reword(card)
    loaded = arrawi.Card.load(path)
    loaded.source = NoTable()
    assert sent_on_reword(loaded) == first
    assert loaded.redraw(chart_type="bar").chart is not None
    assert "south sold" in loaded.html()
    loaded.to_dict()


def test_the_switches_still_decide_what_the_writer_is_sent_from_a_saved_card(tmp_path):
    card, path = saved_card(tmp_path, documentation=False, stats=False)
    sent = sent_on_reword(arrawi.Card.load(path, table=other_table()))
    assert "as first described" not in sent and "later table" not in sent        # documentation=False: no description
    assert "2024-01-05" not in sent and "empty in every column" not in sent      # stats=False: no date range, no row shape
    assert sent == sent_on_reword(card)


def test_a_new_query_takes_what_the_new_table_says(tmp_path):
    card, path = saved_card(tmp_path)
    seen = []
    arrawi.use(model=says("East sold 5.", seen))
    again = arrawi.Card.load(path, table=other_table()).requery(sql="SELECT area, amount FROM sales")
    assert again.checks[-1:] and "not the data" in " ".join(map(str, again.checks))
    assert "later table" in seen[-1][1] and "as first described" not in seen[-1][1]
    assert again.told["documentation"] == {"amount": "Litres of water, a later table"}


def test_a_file_saved_before_this_was_kept_borrows_nothing_from_a_table_given_now(tmp_path):
    card, path = saved_card(tmp_path)
    saved = json.load(open(path, encoding="utf-8"))
    del saved["told"]                                                             # as an older Arrawi saved it
    older = str(tmp_path / "older.json")
    json.dump(saved, open(older, "w", encoding="utf-8"))
    sent = sent_on_reword(arrawi.Card.load(older, table=other_table()))
    assert "later table" not in sent and "2031" not in sent
    assert "as first described" in sent                                           # the documentation the file saved for its chart
    del saved["chart_documentation"]
    json.dump(saved, open(older, "w", encoding="utf-8"))
    sent = sent_on_reword(arrawi.Card.load(older, table=other_table()))
    assert "later table" not in sent and "as first described" not in sent and "What the result's columns mean" not in sent


def test_a_year_keeps_its_kind_with_the_saved_card(tmp_path):
    table = arrawi.Table(pd.DataFrame({"period": [2023, 2024], "sold": [1500, 2600]}), name="years",
                         documentation={"period": {"description": "Year of sale", "dataType": "year"}})
    arrawi.use(model=says("Sales were 1,500 in 2023 and 2,600 in 2024."))
    card = table.ask("q?", sql="SELECT period AS p, sold FROM years ORDER BY p")
    card.save(str(tmp_path / "card.json"))
    other = arrawi.Table(pd.DataFrame({"period": ["x"], "sold": [1]}), name="years", documentation={"period": {"dataType": "text"}})
    for given in (None, other):
        loaded = arrawi.Card.load(str(tmp_path / "card.json"), table=given)
        assert loaded.told["kinds"] == kinds.of_result(loaded) == {"p": "year"}
        assert kinds.for_chart(loaded)["p"]["dataType"] == "year"
        assert loaded.redraw(chart_type="line").chart.plan.chart_type == "line"


# ---------------------------------------------------------------------------------------------------------------------
# Writing a file changes nothing that belongs to the whole program
def test_writing_a_file_never_touches_the_permission_mask_of_the_program(tmp_path, monkeypatch):
    def refused(mask):
        raise AssertionError("os.umask was called: for that moment every thread of the program makes files open to all")
    monkeypatch.setattr(os, "umask", refused)
    files.write(tmp_path / "new.txt", "one")
    files.write(tmp_path / "new.txt", "two")
    files.write(tmp_path / "new.bin", b"\x00\x01")
    assert (tmp_path / "new.txt").read_text() == "two" and sorted(os.listdir(tmp_path)) == ["new.bin", "new.txt"]
    source = open(files.__file__, encoding="utf-8").read()
    assert not re.search(r"\bumask\s*\(|\bchdir\s*\(|\benviron\b|\bmkstemp\b", source)


@pytest.mark.skipif(os.name != "posix", reason="permission bits are a POSIX matter")
def test_a_new_file_gets_the_permissions_any_new_file_gets_and_an_old_one_keeps_its_own(tmp_path):
    import subprocess
    script = ("import os, sys; sys.path.insert(0, sys.argv[1]); from arrawi import files; os.umask(int(sys.argv[3], 8));"
              "files.write(sys.argv[2], 'x'); open(sys.argv[2] + '.plain', 'w').write('x')")
    for mask in ("022", "077", "027"):                                            # set once, in a program of its own
        path = str(tmp_path / f"made-{mask}.txt")
        subprocess.run([sys.executable, "-c", script, os.path.dirname(HERE), path, mask], check=True)
        assert stat.S_IMODE(os.stat(path).st_mode) == stat.S_IMODE(os.stat(path + ".plain").st_mode) == 0o666 & ~int(mask, 8)
    kept = tmp_path / "kept.txt"
    kept.write_text("old")
    os.chmod(kept, 0o640)
    files.write(kept, "new")
    assert stat.S_IMODE(os.stat(kept).st_mode) == 0o640 and kept.read_text() == "new"


def test_a_spare_file_is_never_one_that_is_already_there(tmp_path, monkeypatch):
    names = iter(["same", "same", "fresh"])
    monkeypatch.setattr(files.secrets, "token_hex", lambda size: next(names))
    taken = tmp_path / ".page.html.same.part"
    taken.write_text("someone else's")
    files.write(tmp_path / "page.html", "<p>new</p>")
    assert taken.read_text() == "someone else's" and (tmp_path / "page.html").read_text() == "<p>new</p>"


# ---------------------------------------------------------------------------------------------------------------------
# Pages: the dotted lines can be left out of a dashboard, and the builder is told of numbers that were not found
def cards_for_a_page():
    table = arrawi.Table(pd.DataFrame({"area": ["north", "south"], "sold": [30, 70]}), name="sales")
    sql = "SELECT area, sold FROM sales ORDER BY area"
    arrawi.use(model=says("North sold 30 and south sold 70."))
    right = table.ask("Sales by area?", sql=sql)
    arrawi.use(model=says("North sold 30 and south sold 99, about 45%."))
    wrong = table.ask("Sales by area?", sql=sql)
    assert right.checks == [] and [code_of(c) for c in wrong.checks] == ["numbers"]
    return right, wrong


def marked_numbers(page):
    return re.findall(r"<span class='ar-n (ar-n-\w+)'", page)


def test_a_dashboard_shows_the_dotted_lines_unless_told_not_to(tmp_path):
    right, wrong = cards_for_a_page()
    shown = arrawi.Dashboard(title="Sales", layout="A A B", cards={"A": right, "B": wrong}, file=None)
    assert shown.show_sources is True and marked_numbers(shown.html()) == ["ar-n-checked"] * 3   # 30, 70 and 30: never the 99
    hidden = arrawi.Dashboard(title="Sales", layout="A A B", cards={"A": right, "B": wrong}, file=str(tmp_path / "d.html"), show_sources=False)
    page = (tmp_path / "d.html").read_text(encoding="utf-8")
    assert marked_numbers(hidden.html()) == [] and marked_numbers(page) == [] and "North sold 30 and south sold 70." in page
    assert "data-cells" not in page
    with pytest.raises(ArrawiProblem, match="show_sources"):
        arrawi.Dashboard(title="Sales", layout="A A A", cards={"A": right}, file=None, show_sources="no")


def test_making_a_page_names_the_cards_whose_numbers_were_not_found(tmp_path, capsys):
    right, wrong = cards_for_a_page()
    capsys.readouterr()
    arrawi.Dashboard(title="Sales", layout="A A A", cards={"A": right}, file=None)
    arrawi.Narrative(title="Sales", cards=[right], file=None)
    assert "not found" not in capsys.readouterr().out                             # nothing to say: nothing said
    board = arrawi.Dashboard(title="Sales", layout="A B C", cards={"A": right, "B": wrong, "C": wrong}, file=str(tmp_path / "d.html"))
    said = capsys.readouterr().out
    assert 'Note: 2 cards on this page have numbers not found in the result: B "T" (99, 45%); C "T" (99, 45%).' in said
    assert "Readers of the page are not told" in said and board.note in said
    story = arrawi.Narrative(title="Sales", cards=[right, wrong], file=str(tmp_path / "n.html"))
    said = capsys.readouterr().out
    assert 'Note: 1 card on this page has numbers not found in the result: item 2 "T" (99, 45%).' in said and story.note in said
    for page in ((tmp_path / "d.html").read_text(encoding="utf-8"), (tmp_path / "n.html").read_text(encoding="utf-8")):
        assert "not found" not in page and "Not checked" not in page              # for the builder, never for the reader
    arrawi.Dashboard(title="Sales", layout="A A A", cards={"A": wrong}, file=None)   # told even when no file is written
    assert "Note: 1 card on this page has numbers not found" in capsys.readouterr().out


def test_a_reworded_narrative_says_it_again(tmp_path, capsys):
    right, wrong = cards_for_a_page()
    story = arrawi.Narrative(title="Sales", cards=[right, wrong], file=None)

    def narrator(system, message, form, step="?"):
        return {"title": "", "subtitle": "", "opening": "", "closing": "",
                "items": [{"title": "T", "subtitle": "S", "text": "North sold 30 and south sold 70."},
                          {"title": "T", "subtitle": "S", "text": "North sold 30 and south sold 99, about 45%."}]}
    arrawi.use(model=narrator)
    capsys.readouterr()
    again = story.reword(file=str(tmp_path / "again.html"))
    assert 'numbers not found in the result: item 2 "T" (99, 45%)' in capsys.readouterr().out and again.note
