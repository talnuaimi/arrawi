"""What a page, a translation and an edit may publish: the latest words, and numbers and currencies a card supports."""
import re

import pandas as pd
import pytest

import arrawi


def _item(text, title="Final title", subtitle="Final subtitle"):
    return {"title": title, "subtitle": subtitle, "text": text}


def _narrator(*items, opening="", closing=""):
    def reply(system, message, schema, step=None):
        assert step == "narrator"
        return {"title": "", "subtitle": "", "items": list(items), "opening": opening, "closing": closing}
    return reply


def _card(frame, text, documentation=None):
    def writer(system, message, schema, step=None):
        assert step == "writer"
        return {**_item(text, "Original title", "Draft marker"), "unit": "", "highlight": ""}

    table = arrawi.Table(pd.DataFrame(frame), name="t", documentation=documentation)
    card = table.ask("What is the result?", sql="SELECT * FROM t", model=writer)
    assert card.status == "answered" and card.chart is not None and not card.checks
    return card


def _amount(value, currency):
    return _card({"n": [value]}, f"The price was {currency} {value}.", {"n": f"price in {currency}"})


@pytest.mark.parametrize("on_dashboard", [True, False])
def test_revised_chart_publishes_only_current_words(tmp_path, on_dashboard):
    original = _amount(70, "AED")
    model = _narrator(_item("It cost AED 70."))
    revised = arrawi.Narrative(cards=[original]).reword(model=model)
    chart = revised.cards[0].chart
    export = arrawi.Dashboard(layout="A", cards={"A": chart}) if on_dashboard else chart
    path = tmp_path / "published.html"
    export.save(path)
    page = path.read_text(encoding="utf-8")
    assert "Draft marker" in original.chart.subtitle
    assert "Draft marker" not in page and "Final title" in page and "It cost AED 70." in page


@pytest.mark.parametrize("where", ["opening", "closing"])
def test_model_cannot_borrow_a_currency_from_another_result(where):
    first, second = _amount(70, "AED"), _amount(30, "GBP")
    story = arrawi.Narrative(cards=[first, second])
    wrong = "The price was GBP 70."
    assert story.edit(cards=[wrong, first, second]).review()
    model = _narrator(_item(first.text), _item(second.text), **{where: wrong})
    assert wrong not in story.reword(model=model).body


def test_unsupported_currency_notice_survives_translation():
    first = _amount(70, "AED")
    edited = arrawi.Narrative(cards=[first]).edit(cards=["The price was USD 70.", first])
    assert edited.review()
    model = _narrator(_item("بلغ السعر 70 دولار.", "", ""), _item("بلغ السعر 70 درهم.", "السعر", ""))
    translated = edited.reword(answer_in="ar", model=model)
    assert translated.review()


def test_translation_preserves_numbers_in_handwritten_card_text():
    first = _card({"area": ["West", "East"], "sales": [70, 30]}, "Sales reached 70.")
    story = arrawi.Narrative(cards=[first.reword(text="The West sold 70.")])
    model = _narrator(_item("باع الغرب 30.", "المبيعات", ""))
    with pytest.raises(arrawi.ArrawiProblem):
        story.reword(answer_in="ar", model=model)


def test_removing_only_supporting_result_rechecks_opening_before_save(tmp_path):
    first = _card({"n": [70]}, "The result is 70.")
    other = _card({"n": [38]}, "The result is 38.")
    story = arrawi.Narrative(cards=[first, other])
    intro = "Sales were 70."
    model = _narrator(_item(first.text), _item(other.text), opening=intro)
    revised = story.reword(model=model)
    assert revised.cards[0].text == intro and not revised.review()
    final = revised.edit(cards=[revised.cards[0], revised.cards[-1]])
    path = tmp_path / "edited.html"
    final.save(path)
    assert intro not in path.read_text(encoding="utf-8") or "70" in final.review()


def test_control_plain_story_and_full_card_publish_only_the_latest_words(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    original = _amount(70, "AED")
    revised = arrawi.Narrative(cards=[original]).reword(model=_narrator(_item("It cost AED 70.")))
    assert not list(tmp_path.glob("*.html"))
    for obj, name in ((revised, "story.html"), (revised.cards[0], "card.html")):
        path = tmp_path / name
        obj.save(path)
        page = path.read_text(encoding="utf-8")
        assert "Draft marker" not in page
        assert "It cost AED 70." in re.sub(r"<[^>]*>", "", page)


def test_control_valid_translation_with_same_number_is_accepted():
    first = _card({"area": ["West", "East"], "sales": [70, 30]}, "Sales reached 70.")
    story = arrawi.Narrative(cards=[first.reword(text="The West sold 70.")])
    model = _narrator(_item("باع الغرب 70.", "المبيعات", ""))
    revised = story.reword(answer_in="ar", model=model)
    assert revised.body == "باع الغرب 70." and not revised.review()
