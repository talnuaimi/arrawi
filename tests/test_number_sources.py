"""Numbers tied to the result: each number in a card's words is matched to the result after the card is made.
Nothing here changes what the model is sent or how a card is checked; these tests use recorded replies, no key."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import arrawi  # noqa: E402
from arrawi import card_page, number_sources  # noqa: E402
from recorded import Recorded  # noqa: E402
from simulated_sales import DOCUMENTATION, sales  # noqa: E402

RECORDED = Recorded(os.path.join(HERE, "recorded_ask_replies.json"))
ODD = "Sales fell from 793 in August to 704 in September, then rose to 874 in October, 15% above August."


@pytest.fixture(scope="module")
def cards():
    arrawi.use(model=RECORDED)
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)
    top = table.ask("Which areas sold the most flats?")
    month = table.ask("How did the number of sales change from month to month?")
    price = table.ask("كم متوسط سعر الشقة على الخارطة مقارنة بالشقة الجاهزة؟")
    odd = month.reword(text=ODD)
    return {"top": top, "month": month, "price": price, "odd": odd}


def kinds(card):
    return {s["written"]: s["kind"] for s in number_sources.sources(card)}


def says(card):
    return {s["written"]: s["say"] for s in number_sources.sources(card)}


def test_cells_totals_shares_and_row_counts(cards):
    found = says(cards["top"])
    assert kinds(cards["top"]) == {"420": "tied", "21%": "tied", "2,031": "tied", "330": "tied", "14": "tied"}
    assert found["420"] == "One cell: row 1, flats_sold."
    assert found["2,031"].startswith("Worked out: the total of flats_sold")
    assert found["14"] == "The number of rows in the result."
    assert found["21%"].startswith("Could come from more than one place")


def test_arabic_labels_and_a_change(cards):
    found = says(cards["price"])
    assert found["1,494,500"] == "خلية واحدة: الصف 1، median_price_aed."
    assert found["24.3%"].startswith("محسوب: (1,494,500 − 1,132,000) ÷ 1,494,500")


def test_not_checked_is_exactly_the_cards_own_check(cards):
    odd = cards["odd"]
    assert odd.checks == ["Numbers not found in the result: 15%."]
    assert number_sources.not_checked(odd) == ["15%"]
    assert kinds(odd)["15%"] == "not_checked"
    assert number_sources.not_checked(cards["month"]) == []
    for name in ("top", "month", "price"):
        assert "not_checked" not in kinds(cards[name]).values()


def test_marks_have_words_for_people_without_a_mouse_or_script(cards):
    html = card_page.card_html(cards["top"], with_result=True)
    spans = re.findall(r"<span class='ar-n ar-n-checked'[^>]*>", html)
    assert len(spans) == 5
    for span in spans:
        assert "tabindex='0'" in span and "title=" in span and "aria-label=" in span
    assert "class='ar-sources'" in html and "data-cell=" in html and "<script>" in html


def test_unchecked_number_is_grey_words_not_red(cards):
    html = card_page.card_html(cards["odd"], with_result=True)
    assert "Not checked against the result: <bdi dir='ltr'>15%</bdi>" in html
    assert "ar-n-unchecked" in html
    assert "ar-highlight" not in html.split("Not checked")[0][-200:]
    css = number_sources.CSS
    unchecked_rule = [line for line in css.splitlines() if "ar-n-unchecked" in line]
    assert all("red" not in line and "wavy" not in line for line in unchecked_rule)
    assert "?" not in re.sub(r"<script.*?</script>", "", html, flags=re.S).split("Not checked")[1][:80]


def test_no_unchecked_line_when_every_number_is_checked(cards):
    assert "Not checked" not in card_page.card_html(cards["top"], with_result=True)
    assert number_sources.unchecked_line(cards["top"]) == ""


def test_arabic_unchecked_line():
    class Fake:
        lang = "ar"
        checks = ["Numbers not found in the result: 58%."]
    assert number_sources.unchecked_line(Fake()).startswith("لم يُتحقّق منه مقابل النتيجة")


def test_saved_page_has_the_result_table_dashboard_does_not(cards, tmp_path):
    page = tmp_path / "card.html"
    cards["top"].save(str(page))
    assert "class='ar-sources'" in page.read_text(encoding="utf-8")
    dash = tmp_path / "dash.html"
    arrawi.Dashboard(title="Flats", layout="A B", cards={"A": cards["top"], "B": cards["odd"]}, file=str(dash))
    text = dash.read_text(encoding="utf-8")
    assert "ar-n-checked" in text and "Not checked against the result" in text
    assert "class='ar-sources'" not in text


def test_narrative_marks_numbers_and_says_not_checked(cards, tmp_path):
    file = tmp_path / "story.html"
    arrawi.Narrative(title="Flats", cards=[cards["top"], cards["odd"], cards["price"]], file=str(file))
    text = file.read_text(encoding="utf-8")
    assert text.count("class='ar-sources'") == 3
    assert "Not checked against the result: <bdi dir='ltr'>15%</bdi>" in text
    assert "لم يُتحقّق" not in text   # the unchecked number is in the English card only


def test_saved_picture_says_not_checked_in_grey(cards, tmp_path):
    file = tmp_path / "odd.svg"
    cards["odd"].save(str(file))
    svg = file.read_text(encoding="utf-8")
    assert "Not checked against the result: 15%" in svg
    line = [part for part in svg.split("<text") if "Not checked against" in part][0]
    assert "#C9442B" not in line


def test_nothing_sent_or_checked_changes(cards):
    for card in cards.values():
        before = (list(card.checks), card.text)
        number_sources.sources(card)
        card_page.card_html(card, with_result=True)
        assert (list(card.checks), card.text) == before


def test_small_whole_numbers_are_free_and_unmarked():
    import pandas as pd

    class Fake:
        lang = "en"
        checks = []
        text = "Three areas sold 420 flats."
        result = pd.DataFrame({"area": ["A", "B", "C"], "flats": [200, 120, 100]})
    found = kinds(Fake())
    assert found.get("420") == "tied"
    assert "3" not in found or found["3"] in ("free", "tied")
