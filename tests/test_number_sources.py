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
    return {s["written"]: re.sub("[\u2066-\u2069]", "", s["say"]) for s in number_sources.sources(card)}


def test_cells_totals_shares_and_row_counts(cards):
    found = says(cards["top"])
    assert kinds(cards["top"]) == {"420": "tied", "21%": "tied", "2,031": "tied", "330": "tied", "14": "tied"}
    assert found["420"] == "Matches row 1, flats_sold."
    assert found["2,031"].startswith("Worked out: the total of flats_sold")
    assert found["14"] == "The number of rows in the result."
    assert found["21%"] == "Worked out: 420 ÷ the total 2,031 of flats_sold."     # a share of the total wins over chance changes between rows


def test_arabic_labels_and_a_change(cards):
    found = says(cards["price"])
    assert found["1,494,500"] == "يطابق الصف 1، median_price_aed."
    assert found["24.3%"].startswith("محسوب: (1,494,500 − 1,132,000) ÷ 1,494,500")


def test_not_checked_is_exactly_the_cards_own_check(cards):
    odd = cards["odd"]
    assert odd.checks == ["Review 15%: this value could not be matched to the result."]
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


def test_no_unchecked_line_when_every_number_is_checked(cards):
    assert "Not checked" not in card_page.card_html(cards["top"], with_result=True)
    assert number_sources.review_lines(cards["top"]) == []


def test_arabic_unchecked_line():
    class Fake:
        lang = "ar"
        checks = [arrawi.checks.Check("numbers", "Review 58%: this value could not be matched to the result.", ["58%"])]
    assert number_sources.review_lines(Fake())[0].startswith("راجع <bdi dir='ltr'>")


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


# ---- Tufool, 12 Dec: the reader sees only the traced numbers; the author sees the list ---------------------------------
def test_the_author_sees_the_unchecked_number_in_grey_not_red(cards):
    html = cards["odd"]._repr_html_()
    assert "<p class='ar-note ar-review'>Review 15%: this value could not be matched to the result.</p>" in html
    assert "Only you see" not in html and "Not checked" not in html
    assert "ar-n-unchecked" in html
    unchecked_rule = [line for line in number_sources.CSS.splitlines() if "ar-n-unchecked" in line]
    assert all("red" not in line and "wavy" not in line for line in unchecked_rule)


def test_a_published_page_says_nothing_about_unchecked_numbers(cards, tmp_path):
    page = tmp_path / "card.html"
    cards["odd"].save(str(page))
    saved = page.read_text(encoding="utf-8")
    words = saved.split("<p class='ar-text'>")[1].split("</p>")[0]
    assert "ar-review" not in saved and "class='ar-n ar-n-unchecked" not in saved and "15%" in words
    assert "Review 15%: this value could not be matched to the result." in saved                     # in the folded workings, for anyone who opens them
    assert cards["odd"].checks == ["Review 15%: this value could not be matched to the result."]       # the record is kept as it was
    assert "class='ar-sources'" in saved and "ar-n-checked" in saved


def test_dashboard_marks_traced_numbers_without_a_table_or_a_not_checked_line(cards, tmp_path):
    dash = tmp_path / "dash.html"
    arrawi.Dashboard(title="Flats", layout="A B", cards={"A": cards["top"], "B": cards["odd"]}, file=str(dash))
    text = dash.read_text(encoding="utf-8")
    assert "ar-n-checked" in text and "class='ar-sources'" not in text
    assert "ar-review" not in text and "class='ar-n ar-n-unchecked" not in text


def test_narrative_marks_traced_numbers_and_says_nothing_about_the_rest(cards, tmp_path):
    file = tmp_path / "story.html"
    arrawi.Narrative(title="Flats", cards=[cards["top"], cards["odd"], cards["price"]], file=str(file), charts=True)
    text = file.read_text(encoding="utf-8")
    assert text.count("class='ar-sources'") == 3 and "ar-n-checked" in text
    assert "ar-review" not in text and "راجع" not in text and "class='ar-n ar-n-unchecked" not in text


def test_saved_picture_matches_the_published_page(cards, tmp_path):
    file = tmp_path / "odd.svg"
    cards["odd"].save(str(file))
    assert "Not checked" not in file.read_text(encoding="utf-8")


# ---- review and bug bash ---------------------------------------------------------------------------------------------
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from arrawi import markup  # noqa: E402


def fake(result, text, lang="en", checks=()):
    class Fake:
        pass
    card = Fake()
    card.result, card.text, card.lang, card.checks = result, text, lang, list(checks)
    return card


def wrapped(card):
    return re.findall(r"<span class='ar-n [^>]*>(.*?)</span>", number_sources.marked(markup.inline(card.text, card.lang), card, "k"))


def test_a_result_with_infinity_or_odd_types_never_stops_the_card():
    card = fake(pd.DataFrame({"n": [np.inf, 420.0, np.nan], "d": pd.array([1, None, 3], dtype="Int64")}), "420 flats")
    assert kinds(card) == {"420": "tied"}
    assert "inf" in number_sources.result_table(card, "k")


def test_two_columns_with_one_name_are_told_apart_by_position():
    card = fake(pd.DataFrame([[1, 420, 330]], columns=["a", "n", "n"]), "420 and 330 flats")
    found = number_sources.sources(card)
    assert [s["cells"] for s in found] == [[(0, 1)], [(0, 2)]]


def test_a_percentage_already_in_the_result_is_one_cell():
    shares = fake(pd.DataFrame({"area": ["A", "B"], "share_pct": [24.3, 75.7]}), "A had 24.3% of sales.")
    fractions = fake(pd.DataFrame({"area": ["A", "B"], "share": [0.243, 0.757]}), "A had 24.3% of sales.")
    assert says(shares)["24.3%"] == "Matches row 1, share_pct."
    assert says(fractions)["24.3%"] == "Matches row 1, share."


def test_numbers_are_found_however_they_are_written():
    assert wrapped(fake(pd.DataFrame({"n": [1_200_000]}), "بلغ 1.2 مليون درهم", "ar")) == ["1.2"]
    assert wrapped(fake(pd.DataFrame({"n": [420]}), "باعت ٤٢٠ شقة", "ar")) == ["٤٢٠"]
    assert wrapped(fake(pd.DataFrame({"n": [-120, 5]}), "fell by −120, then -120")) == ["−120", "-120"]


def test_a_number_inside_a_word_is_not_wrapped():
    card = fake(pd.DataFrame({"n": [420, 1]}), "Block Q420 sold 420 flats.")
    html = number_sources.marked(markup.inline(card.text), card, "k")
    assert "Q420" in html and html.count("class='ar-n ") == 1


def test_each_showing_of_a_card_has_its_own_name(cards):
    first, second = card_page.card_html(cards["top"], with_result=True), card_page.card_html(cards["top"], with_result=True)
    name = re.compile(r"data-card='(c[0-9a-f]+)'")
    assert set(name.findall(first)).isdisjoint(name.findall(second))


def test_labels_survive_a_page_without_its_character_set(cards):
    html = card_page.card_html(cards["price"], with_result=True)
    for attribute in re.findall(r"(?:title|aria-label)='([^']*)'", html):
        assert attribute.isascii()
    assert "&#247;" in card_page.card_html(cards["top"], with_result=True)     # ÷


def test_worked_out_sums_read_left_to_right_in_arabic(cards):
    say = [s["say"] for s in number_sources.sources(cards["price"]) if s["written"] == "24.3%"][0]
    assert "⁦(1,494,500 − 1,132,000) ÷ 1,494,500⁩" in say


def test_label_numbers_and_table_cells_keep_one_number_of_decimals():
    card = fake(pd.DataFrame({"a": ["x", "y"], "p": [24.3, 1.25]}), "24.3 then 1.25")
    cells = re.findall(r"<td data-cell='k\|\d\|1'>([^<]*)", number_sources.result_table(card, "k"))
    assert cells == ["24.30", "1.25"]


def test_a_pinned_number_lets_go_on_a_click_elsewhere_or_esc():
    script = number_sources.SCRIPT
    assert "'Escape'" in script and "document.addEventListener('click'" in script
    assert "lang === 'ar' ? 'rtl' : 'ltr'" in script


def test_a_year_is_marked_only_when_it_is_a_value_in_the_result():
    covered = fake(pd.DataFrame({"month": ["Aug", "Sep"], "sales": [793, 704]}), "Sales fell from 793 in August 2026 to 704.")
    assert kinds(covered) == {"793": "tied", "2026": "free", "704": "tied"}
    assert "2026" not in wrapped(covered) and number_sources.review_lines(covered) == []
    in_result = fake(pd.DataFrame({"year": [2025, 2026], "sales": [1500, 2031]}), "In 2026 sales reached 2,031.")
    assert kinds(in_result)["2026"] == "tied" and "2026" in wrapped(in_result)
    near = fake(pd.DataFrame({"a": ["x", "y"], "n": [2000, 26]}), "A gap of 2026 is not a year here: 2,026 is.")
    assert kinds(near)["2026"] == "free"

