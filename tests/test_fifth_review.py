"""Fixes from the fifth outside review of 15 December 2026 (of commit 7364c0f), as rules:

- one reading of what a result column is drives both the number check and the picture: a percentage is drawn as the
  percentage it is, whatever the model proposes as a unit, and a fraction of one (0.004) is never drawn 100 times small;
- a name given in the query (AS rate) settles nothing about percentages;
- each review line is about the number it names: nothing is softened, and nothing is blamed, that the result does not show;
- the note about what to review is worked out when a page is saved, from the cards on it then, and says truly what
  that page shows.
The model step is a stand-in, so these tests need no key."""
import copy
import os
import pickle
import re
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import lineage, number_sources  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def says(text, unit="", seen=None):
    def reply(system, message, form, step="?"):
        if seen is not None:
            seen.append(step)
        return copy.deepcopy({"title": "T", "subtitle": "S", "text": text, "unit": unit})
    return reply


def rates(values=("0.2%", "0.6%", None, "0.4%")):
    return arrawi.Table(pd.DataFrame({"area": list("abcd")[:len(values)], "rate": list(values), "sold": [1, 2, 3, 4][:len(values)]}), name="rates")


def ask(sql, text="The average rate was 0.4%.", unit="", table=None, **more):
    arrawi.use(model=says(text, unit))
    return (table or rates()).ask("q?", sql=sql, **more)


def drawn(card):
    """The numbers the picture writes, as written."""
    return re.findall(r">(-?[\d.,]+%?)<", card.chart.body)


def codes(card):
    return [code_of(c) for c in card.checks]


# ---------------------------------------------------------------------------------------------------------------------
# The picture writes a percentage as the percentage it is
SAME_RATE = ["SELECT AVG(rate) AS value FROM rates",                              # 0.4 in the result
             "SELECT AVG(rate) / 100 AS value FROM rates",                        # 0.004 in the result
             "SELECT 0.01 * AVG(rate) AS value FROM rates",
             "SELECT SUM(rate) / COUNT(rate) AS value FROM rates"]


@pytest.mark.parametrize("sql", SAME_RATE)
@pytest.mark.parametrize("unit", ["", "{}%", "{} percent", "{} points"])
def test_the_big_number_is_the_percentage_whatever_unit_the_model_proposes(sql, unit, tmp_path):
    card = ask(sql, unit=unit)
    assert card.checks == [] and drawn(card) == ["0.40%"]
    assert card.result.iloc[0, 0] == pytest.approx(0.004 if "100" in sql or "0.01" in sql else 0.4)   # the result is never changed
    assert ">0.40%<" in card._repr_html_() and "0.0040" not in card._repr_html_()
    card.save(str(tmp_path / "card.json"))
    card.save(str(tmp_path / "card.svg"))
    assert "0.40%" in (tmp_path / "card.svg").read_text(encoding="utf-8")
    for given in (None, rates(("5%", "6%", "7%", "8%"))):                         # loaded alone, or with another table
        assert drawn(arrawi.Card.load(str(tmp_path / "card.json"), table=given)) == ["0.40%"]


def test_arabic_shows_the_same_number():
    card = ask("SELECT AVG(rate) / 100 AS value FROM rates", text="بلغ متوسط المعدل 0.4%.", answer_in="ar")
    assert card.checks == [] and "0.40%" in card.chart.body and "0.0040" not in card.chart.body


def test_every_chart_of_a_percentage_column_carries_the_sign_and_a_fraction_is_turned_once():
    for sql in ("SELECT area, rate FROM rates WHERE rate IS NOT NULL", "SELECT area, rate / 100 AS share FROM rates WHERE rate IS NOT NULL"):
        card = ask(sql, text="x")
        assert card.chart.plan.chart_type == "bar" and drawn(card)[:3] == ["0.20%", "0.60%", "0.40%"]
        again = card.redraw(sort=str(card.result.columns[1]), ascending=True)
        assert sorted(drawn(again)[:3]) == ["0.20%", "0.40%", "0.60%"]            # drawn again: still turned once, not twice
        assert drawn(card.redraw(chart_type="table"))[:1] == ["0.20%"]


def test_zero_negative_and_large_rates_are_written_without_assumptions():
    table = rates(("0%", "-2.5%", "250%", "100%"))
    card = ask("SELECT area, rate FROM rates", text="x", table=table)
    assert sorted(drawn(card)[:4]) == sorted(["0%", "-2%", "250%", "100%"])       # one number of decimal places for the whole chart
    assert codes(ask("SELECT MAX(rate) AS top FROM rates", text="The top rate was 250%.", table=table)) == []
    assert codes(ask("SELECT MIN(rate) AS low FROM rates", text="The lowest rate fell to -2.5%.", table=table)) == []


def test_a_count_beside_a_rate_never_gets_one_sign_for_both():
    card = ask("SELECT area, rate, sold FROM rates WHERE rate IS NOT NULL", text="x", unit="{}%").redraw(chart_type="table")
    assert card.chart.plan.unit is None and "1%" not in drawn(card) and "1" in drawn(card)
    count = ask("SELECT COUNT(*) AS n FROM rates", text="There are 4 areas.", unit="{}%")
    assert drawn(count) == ["4"]                                                  # a % the model proposes for a count is left off
    plain = arrawi.Table(pd.DataFrame({"area": ["a", "b"], "sold": [40, 60]}), name="sales")
    arrawi.use(model=says("x", "{}%"))
    assert sorted(drawn(plain.ask("q?", sql="SELECT area, sold FROM sales"))[:2]) == ["40", "60"]
    arrawi.use(model=says("x", "{} flats"))                                       # any other unit is still the model's to propose
    assert plain.ask("q?", sql="SELECT area, sold FROM sales").chart.plan.unit == "{} flats"


def test_a_unit_you_set_yourself_stays():
    card = ask("SELECT area, rate FROM rates WHERE rate IS NOT NULL", text="x").redraw(unit="{} pts")
    assert card.chart.plan.unit == "{} pts" and card.redraw(ascending=True, sort="rate").chart.plan.unit == "{} pts"


# ---------------------------------------------------------------------------------------------------------------------
# A name given in the query settles nothing
@pytest.mark.parametrize("worked", ["SUM(rate) / COUNT(*)", "rate * sold", "SUM(rate) * COUNT(rate)"])
def test_the_same_sum_is_checked_the_same_under_any_name(worked):
    found = set()
    for name in ("value", "rate", "share_pct", "anything"):
        sql = f"SELECT {worked} AS {name} FROM rates WHERE area = 'b'" if "sold" in worked else f"SELECT {worked} AS {name} FROM rates"
        number = rates().connection.execute(sql).fetchone()[0]
        right, wrong = f"It was {number:.4g}%.", f"It was {number * 100:.4g}%."
        found.add((tuple(codes(ask(sql, text=right))), tuple(codes(ask(sql, text=wrong)))))
    assert len(found) == 1, found                                                 # one outcome, whatever the column is called
    assert list(found)[0][0] != list(found)[0][1] or "percent_unread" in list(found)[0][0]   # never both scales passed as right


def test_a_total_over_all_rows_is_still_a_percentage_and_its_averaging_rule_is_noted():
    sql = "SELECT SUM(rate) / COUNT(*) AS value FROM rates"                       # 1.2 over 4 rows, one of them with no rate: 0.3
    seen = []
    arrawi.use(model=says("The rate per row was 0.3%.", seen=seen))
    card = rates().ask("q?", sql=sql)
    assert codes(card) == ["averaging_rule"] and seen == ["writer"]               # a note about the result: the writer is not asked again
    note = card.checks[0]
    assert note == ("Review averaging rule for 'value': the calculation divides by every row it takes, including rows with no rate "
                    "(1 of the 4 rows it takes). AVG(rate) would take only the rows that have one.") and note.items == ["value", "rate", 1, 4]
    assert drawn(card) == ["0.30%"]
    assert codes(ask(sql, text="The rate per row was 30%.")) == ["averaging_rule", "numbers"]
    assert codes(card.reword(text="It was 0.3%.")) == ["averaging_rule"]          # new words neither remove nor repeat it
    assert lineage.averaging(sql, card.source, "value", 0) == ["rate"]
    for real in ("SELECT AVG(rate) AS value FROM rates", "SELECT SUM(rate) / COUNT(rate) AS value FROM rates",
                 "SELECT SUM(rate) / COUNT(*) AS value FROM rates WHERE rate IS NOT NULL"):
        assert lineage.averaging(real, card.source, "value", 0) == [] and codes(ask(real)) == []
    full = rates(("0.2%", "0.6%", "0.1%", "0.3%"))                                # no empty rate: every row is a recorded rate
    assert codes(ask(sql, text="The average rate was 0.3%.", table=full)) == []


def test_the_averaging_note_is_about_any_column_not_only_percentages():
    table = arrawi.Table(pd.DataFrame({"k": list("abcd"), "price": [10.0, 20.0, None, 30.0]}), name="goods")
    arrawi.use(model=says("The figure was 15."))
    card = table.ask("q?", sql="SELECT SUM(price) / COUNT(*) AS per_row FROM goods")
    assert codes(card) == ["averaging_rule"] and "1 of the 4 rows it takes" in card.checks[0]


# ---------------------------------------------------------------------------------------------------------------------
# Each review line is about the number it names
BOTH = "SELECT AVG(rate) AS known_rate, rate * sold AS derived FROM rates WHERE area = 'b' GROUP BY rate, sold"   # 0.6 and 1.2


def test_an_unrelated_wrong_number_is_not_explained_by_a_column_arrawi_cannot_read():
    card = ask(BOTH, text="The average of the available rates was 57%.")
    assert card.checks == ["Review 57%: this value could not be matched to the result."] and card.checks[0].items == ["57%"]


def test_a_number_that_is_a_cell_of_an_unread_column_asks_for_its_format():
    for said in ("1.2%", "120%"):                                                 # that cell, on either scale: the format is the question
        card = ask(BOTH, text=f"The derived figure was {said}.")
        assert card.checks == [f"Review percentage format for 'derived': Arrawi could not determine how this result represents a percentage ({said})."]
        assert codes(card) == ["percent_unread"] and card.checks[0].items == [said]
        assert number_sources.not_checked(card) == [said]


def test_a_percentage_on_the_wrong_scale_of_a_known_column_is_said_as_it_is():
    assert ask("SELECT AVG(rate) AS value FROM rates", text="The average rate was 40%.").checks == ["Text says 40%; the calculated value is 0.4% (value)."]
    assert ask("SELECT AVG(rate) / 100 AS value FROM rates", text="The average rate was 0.004%.").checks == ["Text says 0.004%; the calculated value is 0.4% (value)."]
    assert codes(ask("SELECT AVG(rate) AS value FROM rates", text="The average rate was 40%.")) == ["numbers"]
    mixed = ask("SELECT AVG(rate) AS value FROM rates", text="The average rate was 40%, up from 17 and 3%.")
    assert mixed.checks == ["Review 17, 3%: these values could not be matched to the result.", "Text says 40%; the calculated value is 0.4% (value)."]


def test_the_notebook_says_the_same_sentences_and_no_more(tmp_path):
    card = ask(BOTH, text="It was 57% and the derived figure was 120%.")
    page = card._repr_html_()
    for check in card.checks:
        assert f"<p class='ar-note ar-review'>{check.replace(chr(39), '&#x27;')}</p>" in page
    assert page.count("ar-note ar-review") == 2 and "Only you see" not in page and "Not checked" not in page
    clean = ask("SELECT AVG(rate) AS value FROM rates")
    assert "ar-review" not in clean._repr_html_()                                 # a number that was checked gets no warning
    card.save(str(tmp_path / "card.html"))
    saved = (tmp_path / "card.html").read_text(encoding="utf-8")
    assert "ar-review" not in saved and "Review 57%: this value could not be matched to the result." in saved   # there in the workings


def test_arabic_review_lines_are_written_from_the_same_record():
    card = ask("SELECT SUM(rate) / COUNT(*) AS value FROM rates", text="بلغ المعدل 77% لكل صف.", answer_in="ar")
    assert codes(card) == ["averaging_rule", "numbers"]
    lines = number_sources.review_lines(card)
    assert lines[0].startswith("راجع طريقة حساب المتوسط") and "<bdi dir='ltr'>4</bdi>" in lines[0] and "<bdi dir='ltr'>rate</bdi>" in lines[0]
    assert lines[1] == "راجع <bdi dir='ltr'>77%</bdi>: تعذّرت مطابقة هذه القيمة مع نتيجة الحساب."


# ---------------------------------------------------------------------------------------------------------------------
# The note about what to review, at every save
def two_cards():
    right = ask("SELECT AVG(rate) AS value FROM rates")
    wrong = ask("SELECT AVG(rate) AS value FROM rates", text="The average rate was 77%.")
    return right, wrong


def test_a_page_changed_after_it_was_made_is_reviewed_as_it_is_saved(tmp_path, capsys):
    right, wrong = two_cards()
    board = arrawi.Dashboard(title="Rates", layout="A A A", cards={"A": right}, file=str(tmp_path / "d.html"))
    story = arrawi.Narrative(title="Rates", cards=[right], file=str(tmp_path / "n.html"))
    assert board.note == story.note == "" and "Review before" not in capsys.readouterr().out
    board.cards["A"] = wrong
    story.cards[0] = wrong
    assert "77%" in board.review() and "77%" in story.review()                    # asked for at any time
    board.save(str(tmp_path / "d.html"))
    story.save(str(tmp_path / "n.html"))
    said = capsys.readouterr().out
    assert said.count('Review before sharing: 1 card on this page has numbers to look at') == 2 and 'A "T" (77%)' in said and 'item 1 "T" (77%)' in said
    board.cards["A"] = right
    board.save(str(tmp_path / "d.html"))
    assert board.note == "" and "Review before" not in capsys.readouterr().out    # and it goes when the card is put right


def test_the_note_says_truly_what_the_page_shows(tmp_path, capsys):
    right, wrong = two_cards()
    line = "Review 77%: this value could not be matched to the result."
    layouts = [(arrawi.Dashboard(title="R", layout="A A A", cards={"A": wrong}, file=str(tmp_path / "a.html")), False),
               (arrawi.Dashboard(title="R", layout="A A A", cards={"A": wrong}, file=str(tmp_path / "b.html"), show_sources=False), False),
               (arrawi.Narrative(title="R", cards=[wrong], file=str(tmp_path / "c.html")), False),
               (arrawi.Narrative(title="R", cards=[wrong], file=str(tmp_path / "d.html"), workings=True), True),
               (arrawi.Narrative(title="R", cards=[wrong], file=str(tmp_path / "e.html"), charts=True), True),
               (arrawi.Narrative(title="R", cards=[wrong], file=str(tmp_path / "f.html"), charts=True, workings=False), False)]
    capsys.readouterr()
    for page, has_workings in layouts:
        written = open(page.file, encoding="utf-8").read()
        assert (line in written) is has_workings, page.file                       # what the page really holds ...
        assert "77%" in page.note                                                 # (hiding the dotted lines hides no review)
        assert ("included in the workings" in page.note) is has_workings and ("omitted from this reader layout" in page.note) is not has_workings
        assert "Only you" not in page.note and "not told" not in page.note        # ... and no promise about who sees what
    wrong.save(str(tmp_path / "card.html"))
    assert "included in the workings" in capsys.readouterr().out and line in (tmp_path / "card.html").read_text(encoding="utf-8")
    wrong.save(str(tmp_path / "card.svg"))
    assert "omitted from this reader layout" in capsys.readouterr().out
    wrong.save(str(tmp_path / "card.json"))
    right.save(str(tmp_path / "right.html"))
    assert "Review before" not in capsys.readouterr().out                         # a file to load again, and a card with nothing to review


def test_a_cards_chart_saved_or_placed_on_its_own_is_reviewed_with_the_cards_words(tmp_path, capsys):
    arrawi.use(model=says("Area b had the top rate, 77%."))
    wrong = rates().ask("q?", sql="SELECT area, rate FROM rates WHERE rate IS NOT NULL")
    arrawi.use(model=says("Area b had the top rate, 0.6%."))
    right = rates().ask("q?", sql="SELECT area, rate FROM rates WHERE rate IS NOT NULL")
    capsys.readouterr()
    wrong.chart.save(str(tmp_path / "chart.html"))
    assert "77%" in (tmp_path / "chart.html").read_text(encoding="utf-8")        # the chart's page carries the card's words
    assert 'Review before sharing: 1 card on this page has numbers to look at: "T" (77%)' in capsys.readouterr().out
    wrong.redraw(chart_type="column").chart.save(str(tmp_path / "chart.svg"))     # a chart drawn again from it too
    assert "numbers to look at" in capsys.readouterr().out
    right.chart.save(str(tmp_path / "right.html"))
    wrong.chart.save(str(tmp_path / "chart.json"))
    assert "Review before" not in capsys.readouterr().out
    board = arrawi.Dashboard(title="R", layout="A B B", cards={"A": right.chart, "B": wrong.chart}, file=None, colour="teal")
    assert 'B "T" (77%)' in board.note and "A " not in board.note
    assert pickle.loads(pickle.dumps(wrong.chart.plan)).chart_type == wrong.chart.plan.chart_type
    assert "words_of" not in wrong.chart.__getstate__()
