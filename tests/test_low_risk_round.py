"""The low-risk round of 14 December 2026: files written all or nothing, a model for one table or one ask,
closing a table, and making a page before saving it. The model step is a stand-in, so these tests need no key."""
import copy
import os
import sys
import threading

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import files, model as settings_of  # noqa: E402
from arrawi.charts import draw  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def stand_in(name, text="a has 1."):
    def reply(system, message, form, step="?"):
        reply.steps.append(step)
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"],
                    "sql": "SELECT k, n FROM data", "task": "cn.rank", "chart": ""}
        if step == "narrator":
            return {"title": "", "subtitle": "", "opening": "", "closing": "", "items": [{"title": "T", "subtitle": "S", "text": text}]}
        return copy.deepcopy({"title": "T", "subtitle": "S", "text": text, "unit": ""})
    reply.name, reply.steps = name, []
    return reply


def table():
    return arrawi.Table(pd.DataFrame({"k": ["a", "b"], "n": [1, 2]}), name="data")


def made_by(card):
    return [record["model"] for record in card.log if "model" in record]


# ---------------------------------------------------------------------------------------------------------------------
# Files are written all or nothing
def test_a_file_is_written_whole_or_the_old_one_is_left_whole(tmp_path, monkeypatch):
    path = str(tmp_path / "page.html")
    files.write(path, "the old page")

    class Breaks(str):
        pass

    def fails(self, *args, **kwargs):
        raise OSError("the disk is full")
    real = os.fsync
    monkeypatch.setattr(os, "fsync", fails)                              # the write fails after some of it is on disk
    with pytest.raises(ArrawiProblem, match="disk is full"):
        files.write(path, "half of the new pa")
    monkeypatch.setattr(os, "fsync", real)
    assert open(path, encoding="utf-8").read() == "the old page" and os.listdir(tmp_path) == ["page.html"]   # and no spare file is left
    files.write(path, "the new page")
    files.write(str(tmp_path / "picture.png"), b"\x89PNG")
    assert open(path, encoding="utf-8").read() == "the new page" and open(tmp_path / "picture.png", "rb").read() == b"\x89PNG"
    with pytest.raises(ArrawiProblem, match="no folder"):
        files.write(str(tmp_path / "nowhere" / "page.html"), "x")


def test_everything_arrawi_saves_goes_through_the_one_safe_writer(tmp_path, monkeypatch):
    """A page that fails while it is being made leaves the page that was there. And no other part of the code opens a
    file for writing by itself: a new kind of file cannot quietly skip the safe writer."""
    import re
    root = os.path.join(os.path.dirname(HERE), "arrawi")
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".py") and name != "files.py":
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                assert not re.search(r"""open\([^)]*["'][wax]b?\+?["']|\.to_csv\(\s*[^i)\s]|\.write_text\(|\.write_bytes\(""", text), name
    arrawi.use(model=stand_in("m"))
    card = table().ask("q", sql="SELECT k, n FROM data")
    written = []
    real = files.write
    monkeypatch.setattr(files, "write", lambda path, content: written.append(os.path.basename(path)) or real(path, content))
    for name in ("card.html", "card.json", "card.png", "card.svg"):
        card.save(str(tmp_path / name))
    for name in ("chart.html", "chart.json", "chart.png", "chart.svg"):
        card.chart.save(str(tmp_path / name))
    arrawi.Dashboard(title="D", layout="A", cards={"A": card}, file=str(tmp_path / "dash.html"))
    arrawi.Narrative(title="N", cards=[card], file=str(tmp_path / "story.html"))
    assert sorted(written) == sorted(["card.html", "card.json", "card.png", "card.svg", "chart.html", "chart.json", "chart.png",
                                      "chart.svg", "dash.html", "story.html"])
    page = str(tmp_path / "dash.html")
    before = open(page, encoding="utf-8").read()
    board = arrawi.Dashboard(title="D2", layout="A", cards={"A": card}, file=None)
    monkeypatch.setattr(type(board), "html", lambda self: (_ for _ in ()).throw(RuntimeError("the page broke while it was made")))
    with pytest.raises(RuntimeError):
        board.save(page)
    assert open(page, encoding="utf-8").read() == before


def test_a_draft_of_the_documentation_is_written_the_same_safe_way(tmp_path):
    def documenter(system, message, form, step="?"):
        return {"columns": [{"column_name": "k", "description": "اسم", "dataType": "text", "notes": ""},
                            {"column_name": "n", "description": "A count", "dataType": "number", "notes": ""}]}
    arrawi.use(model=documenter)
    path = str(tmp_path / "draft.csv")
    arrawi.draft_documentation(table(), file=path)
    assert open(path, "rb").read().startswith(b"\xef\xbb\xbf")           # the mark Excel needs to read Arabic
    back = pd.read_csv(path)
    assert list(back["column_name"]) == ["(table)", "k", "n"] and back["description"][1] == "اسم"
    assert arrawi.Table(pd.DataFrame({"k": ["a"], "n": [1]}), documentation=path).documentation["n"]


# ---------------------------------------------------------------------------------------------------------------------
# A model for one table or one ask
def test_a_table_can_have_its_own_model_and_an_ask_its_own():
    everyone, mine, once = stand_in("for everyone"), stand_in("this table's"), stand_in("this ask's")
    arrawi.use(model=everyone)
    plain, special = table(), table()
    shown = special.use(model=mine)
    assert shown["model"] == "this table's" and "function" not in shown
    a, b, c = plain.ask("q"), special.ask("q"), special.ask("q", model=once)
    assert (set(made_by(a)), set(made_by(b)), set(made_by(c))) == ({"for everyone"}, {"this table's"}, {"this ask's"})
    assert (a.settings["model"], b.settings["model"], c.settings["model"]) == ("for everyone", "this table's", "this ask's")
    assert settings_of.settings()["model"] == "for everyone"             # arrawi.use itself is as it was
    # what a card does next uses the same model as its ask
    assert set(made_by(b.requery(prompt="again"))[len(made_by(b)):]) == {"this table's"}
    assert set(made_by(c.reword(answer_in="en", max_words=30))[len(made_by(c)):]) == {"this ask's"}
    assert set(made_by(a.reword(max_words=30))[len(made_by(a)):]) == {"for everyone"}
    special.use()                                                        # back to arrawi.use
    assert set(made_by(special.ask("q"))) == {"for everyone"}
    special.use(effort="high")                                           # one setting of its own, the rest follows arrawi.use
    arrawi.use(model=stand_in("a newer one"))
    card = special.ask("q")
    assert card.settings["effort"] == "high" and card.settings["model"] == "a newer one" and plain.ask("q").settings["effort"] == "low"


def test_a_refused_choice_for_a_table_or_an_ask_changes_nothing():
    arrawi.use(model=stand_in("for everyone"))
    data = table()
    data.use(model=stand_in("this table's"))
    before = dict(data.own_settings)
    for bad in ({"provider": "not-a-provider"}, {"model": 5}, {"key": "sk-ant-secret"}, {"effort": "enormous"}):
        with pytest.raises(ArrawiProblem):
            data.use(**bad)
        assert data.own_settings == before
    with pytest.raises(ArrawiProblem):
        data.ask("q", model=5)
    assert settings_of.settings()["model"] == "for everyone"


def test_a_piece_of_work_keeps_the_settings_it_started_with():
    """arrawi.use changed half way through an ask (from another cell, another thread) does not change that ask."""
    second = stand_in("second")

    def first(system, message, form, step="?"):
        arrawi.use(model=second)                                         # someone changes the setting while this ask is running
        return stand_in("x")(system, message, form, step)
    first.name = "first"
    arrawi.use(model=first)
    card = table().ask("q")                                              # two steps: the analyst, then the writer
    assert made_by(card) == ["first", "first"] and card.settings["model"] == "first"
    assert settings_of.settings()["model"] == "second"                   # and the change holds for the next ask
    # two tables at work at the same moment, each with its own model
    seen, tables = {}, {name: table() for name in ("one", "two")}
    for name, data in tables.items():
        data.use(model=stand_in(name))

    def work(name):
        seen[name] = [made_by(tables[name].ask("q")) for _ in range(5)]
    threads = [threading.Thread(target=work, args=(name,)) for name in tables]
    [t.start() for t in threads], [t.join() for t in threads]
    assert all(set(sum(seen[name], [])) == {name} for name in tables)


def test_a_narrative_can_be_reworded_with_a_model_of_its_own(tmp_path):
    arrawi.use(model=stand_in("for everyone"))
    card = table().ask("q", sql="SELECT k, n FROM data")
    story = arrawi.Narrative(title="Story", cards=[card], file=None)
    other = stand_in("the narrator's")
    story.reword(model=other, file=str(tmp_path / "reworded.html"))
    assert other.steps and set(other.steps) == {"narrator"} and settings_of.settings()["model"] == "for everyone"


# ---------------------------------------------------------------------------------------------------------------------
# Closing a table
def test_a_closed_table_says_so_and_its_cards_still_work(tmp_path):
    arrawi.use(model=stand_in("m"))
    data = table()
    card = data.ask("q")
    data.close()
    data.close()                                                         # closing twice is nothing
    assert data.closed
    for work in (lambda: data.ask("q"), lambda: card.requery(sql="SELECT k FROM data"), lambda: card.requery(prompt="again"),
                 lambda: data.query("SELECT 1")):
        with pytest.raises(ArrawiProblem, match="closed"):
            work()
    assert card.reword(text="b has 2.").checks == [] and card.redraw(chart_type="column").chart.plan.chart_type == "column"
    card.save(str(tmp_path / "card.json"))
    assert arrawi.Card.load(str(tmp_path / "card.json")).text == card.text
    with table() as opened:
        inside = opened.ask("q")
        assert not opened.closed
    assert opened.closed and inside.status == "answered"
    with pytest.raises(RuntimeError):                                    # a with-block closes the table when its work fails too
        with table() as broken:
            raise RuntimeError("something else went wrong")
    assert broken.closed


def test_a_table_that_cannot_be_made_leaves_nothing_open(monkeypatch):
    import duckdb
    opened, real = [], duckdb.connect

    def connect(*args, **kwargs):
        opened.append(real(*args, **kwargs))
        return opened[-1]
    monkeypatch.setattr(duckdb, "connect", connect)
    with pytest.raises(ArrawiProblem):
        arrawi.Table(pd.DataFrame({"a": [1], "b": [2]}).set_axis(["a", "a"], axis=1))
    with pytest.raises(ArrawiProblem):
        arrawi.Table(pd.DataFrame({"a": [1]}), terms=[{"english": "flat"}])
    for connection in opened:
        with pytest.raises(Exception):                                   # it was closed: it cannot be used any more
            connection.execute("SELECT 1")


# ---------------------------------------------------------------------------------------------------------------------
# Making a page, then saving it
def test_a_page_can_be_made_without_writing_a_file_and_saved_later(tmp_path, monkeypatch):
    arrawi.use(model=stand_in("m"))
    card = table().ask("q", sql="SELECT k, n FROM data")
    monkeypatch.chdir(tmp_path)
    board = arrawi.Dashboard(title="Sales", layout="A", cards={"A": card}, file=None)
    story = arrawi.Narrative(title="Sales", cards=[card], file=None)
    assert os.listdir(tmp_path) == []                                    # made, and nothing written
    assert "Sales" in board.html() and "a has 1." in story.html() and story.text
    assert board.save("board.html") == "board.html" and story.save("story.html") == "story.html"
    assert sorted(os.listdir(tmp_path)) == ["board.html", "story.html"]
    assert "<!DOCTYPE html>" in open("board.html", encoding="utf-8").read()
    arrawi.Dashboard(title="Sales", layout="A", cards={"A": card})       # left out, nothing is written either
    assert sorted(os.listdir(tmp_path)) == ["board.html", "story.html"]
