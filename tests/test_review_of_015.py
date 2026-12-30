"""What the readings of 0.1.5 found, each with the case that showed it."""
import os

import pandas as pd
import pytest

import arrawi
from arrawi import number_sources
from arrawi.checks import Check, code_of
from arrawi.model import ArrawiProblem


def table():
    return arrawi.Table(pd.DataFrame({"area": ["a", "b"], "n": [70, 30], "revenue": [900, 100]}), name="t")


def card(text="a took 70.", sql="SELECT area, n FROM t", **settings):
    return table().ask("which area?", sql=sql, model=lambda system, message, form, step=None: {
        "title": "Areas", "subtitle": "By area", "text": text, "unit": "", "highlight": ""}, **settings)


def test_an_old_opening_about_a_card_that_is_gone_does_not_stay():
    """Its number is on no card any more, so it goes with the card; one that still agrees stays, and the author is told so."""
    first, second = card("a took 70."), card("b took 100.", sql="SELECT area, revenue FROM t WHERE area = 'b'")
    opening, texts = ["a reached 70 at first."], ["a took 70.", "b took 100."]

    def model(system, message, form, step=None):
        return {"title": "", "subtitle": "", "opening": opening[0], "closing": "",
                "items": [{"title": "Areas", "subtitle": "By area", "text": text} for text in texts]}
    story = arrawi.Narrative(title="S", cards=[first, second])
    framed = story.reword(model=model)
    assert "a reached 70 at first." in framed.body
    opening[0] = "It was 999."
    kept = framed.reword(model=model)
    assert "a reached 70 at first." in kept.body and any("the earlier one stays" in line for line in kept.changes[-1]["checks"])
    texts.pop(0)
    gone = framed.edit(cards=[item for item in framed.cards if item is not framed.cards[1]])
    after = gone.reword(model=model)
    assert "a took 70." not in gone.body and "a reached 70" not in after.body
    opening[0] = ""
    assert any("no longer agrees" in line for line in gone.reword(model=model).changes[-1]["checks"])


def test_a_warning_about_the_chart_goes_only_with_new_words_in_the_text():
    made = card("a took 900 in revenue.", sql="SELECT area, revenue, n FROM t", chart_type="bar").redraw(x="revenue", y="area")
    other = made.redraw(x="n", y="area")
    assert "chart_measure" in map(code_of, other.checks)
    assert "chart_measure" in map(code_of, other.reword(subtitle="By area").checks)
    assert "chart_measure" not in map(code_of, other.reword(text="a took 70.").checks)


def test_a_currency_line_of_an_older_card_is_shown_whole_in_arabic():
    made = card("باعت 70.", answer_in="ar")
    line = "Currency not in the data: دولار. The data says AED."
    made.checks = [Check("currency", line)]
    assert number_sources.review_lines(made) == [line]


def test_an_older_cards_warning_is_not_lost_by_a_new_text():
    made = card("It is 70 in GBP. ok")
    made.checks = [Check("currency", "Currency not in the data: GBP.")]                  # as 0.1.4 saved it: no list of the words
    story = arrawi.Narrative(cards=[made]).edit(body="It is 70 in GBP. yes")
    assert any("GBP" in str(line) for line in story.checks)


def test_a_number_inside_another_is_not_the_number():
    made = card("The first sold 15. The other sold 5.")
    made.checks = [Check("numbers", "Review 5: this value could not be matched to the result.", ["5"])]
    story = arrawi.Narrative(cards=[made]).edit(body="The first sold 15. The other sold 5. Done.")
    assert len(story.checks) == 1


def test_a_year_in_a_heading_is_not_questioned_when_the_results_hold_no_dates():
    story = arrawi.Narrative(cards=[card()])
    assert story.edit(subtitle="August to October 2026").checks == []
    for heading in ("2026", "Flats in Dubai, 2026", "Aug 2026", "In 2026"):
        assert story.edit(subtitle=heading).checks == [], heading
    assert story.edit(subtitle="2,026 flats").checks and story.edit(subtitle="AED 2026").checks and story.edit(subtitle="999 flats").checks


@pytest.mark.parametrize("text", ["It sold 1950 flats.", "a sold 1950.", "The total was 2050 units."])
def test_an_amount_that_looks_like_a_year_is_still_questioned(text):
    assert arrawi.Narrative(cards=[card()]).edit(subtitle=text).checks


@pytest.mark.parametrize("values", [["2019", "2020"], [2019, 2020], ["2019-01", "2020-01"], ["Jan 2019", "FY2020"]])
def test_a_wrong_year_is_questioned_when_the_result_holds_any(values):
    made = arrawi.Table(pd.DataFrame({"season": values, "n": [70, 30]}), name="t").ask("which?", sql="SELECT season, n FROM t", model=lambda system, message, form, step=None: {
        "title": "", "subtitle": "", "text": "It sold 70.", "unit": "", "highlight": ""})
    assert arrawi.Narrative(cards=[made]).edit(subtitle="Sales in 2026 were good").checks


@pytest.mark.parametrize("written", ["$70", "70$", "£70", "70€", "GBP70"])
def test_a_currency_sign_that_touches_its_number_keeps_its_warning(written):
    made = card(f"It sold {written} there.")
    made.checks = [Check("currency", "Review the currency.", [written.replace("70", "")])]
    assert arrawi.Narrative(cards=[made]).edit(body=f"It sold {written} there.\n\nThanks.").checks


def test_a_story_with_no_answers_has_no_workings_to_lose():
    assert arrawi.Narrative(cards=["Only words"], workings=True, show_sources=True).edit(body="New").body == "New"
    with pytest.raises(ArrawiProblem, match="workings"):
        arrawi.Narrative(cards=[card()], workings=True).edit(body="New")


@pytest.mark.parametrize("page", [lambda: arrawi.Dashboard(title=2026, subtitle=5, source=7, layout="A", cards={"A": "x"}),
                                  lambda: arrawi.Narrative(title=2026, subtitle=None, source=None, cards=["x"])])
def test_a_title_that_is_a_number_is_written_as_it_is(page, tmp_path):
    made = page()
    made.save(tmp_path / "p.html")
    assert "2026" in (tmp_path / "p.html").read_text(encoding="utf-8")


def test_what_the_system_refuses_is_one_sentence(tmp_path, monkeypatch):
    page = arrawi.Narrative(title="t", cards=["x"])
    (tmp_path / "folder.html").mkdir()
    for name in ("folder.html", "a" * 300 + ".html", "a\0b.html"):
        with pytest.raises(ArrawiProblem, match="could not write"):
            page.save(tmp_path / name)
    page.save(tmp_path / "p.html")
    before = (tmp_path / "p.html").read_bytes()
    with pytest.raises(ArrawiProblem, match="broken character"):
        page.edit(title="a\ud800b").save(tmp_path / "p.html")

    def refuse(*_):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(ArrawiProblem, match="Permission denied"):
        page.edit(title="new").save(tmp_path / "p.html")
    assert (tmp_path / "p.html").read_bytes() == before and sorted(os.listdir(tmp_path)) == ["folder.html", "p.html"]
