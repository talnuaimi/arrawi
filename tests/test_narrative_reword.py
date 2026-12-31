"""narrative.reword(): the cards' words smoothed into one text, every number checked, the charts untouched.
The model step is a stand-in that returns a filled-in form, so these tests need no key."""
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import arrawi  # noqa: E402
from arrawi.forms import form_problems  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402
from arrawi.narrative_words import narrator_form  # noqa: E402
from recorded import Recorded  # noqa: E402
from simulated_sales import DOCUMENTATION, sales  # noqa: E402

RECORDED = Recorded(os.path.join(HERE, "recorded_ask_replies.json"))

SMOOTH = {"title": "", "subtitle": "",
          "opening": "Over three months, 2,031 flats and 250 villas changed hands.",
          "items": [{"title": "Al Waha sold the most flats, 420 of 2,031", "subtitle": "Number of flat sales by area, August to October 2026",
                     "text": "Al Waha led with 420 flats, ahead of Creek Side with 330 and Harbour Point with 260."},
                    {"title": "September dipped, then October was the busiest month", "subtitle": "Number of property sales per month, 2026",
                     "text": "Sales fell from 793 in August to 704 in September, then rose to 874 in October."},
                    {"title": "", "subtitle": "", "text": "Villas are next."},
                    {"title": "250 villas sold over the same months", "subtitle": "Villa sales, August to October 2026",
                     "text": "Beside the flats, 250 villas sold over the same three months."}],
          "closing": "A few areas led, and October was the busiest month."}


@pytest.fixture()
def narrative(tmp_path):
    arrawi.use(model=RECORDED)
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)
    cards = [table.ask("Which areas sold the most flats?"), table.ask("How did the number of sales change from month to month?"),
             arrawi.TextCard("Villas are next."), table.ask("How many villas were sold?")]
    made = arrawi.Narrative(title="Flats, August to October 2026", cards=cards, file=str(tmp_path / "flats.html"))
    yield made
    arrawi.use(model="claude-haiku-5-5")


def _stand_in(reply, seen=None):
    def model(system, message, form, step=None):
        if step != "narrator":
            return RECORDED(system, message, form)
        if seen is not None:
            seen.append(message)
        return copy.deepcopy(reply)
    return model


def test_the_narrator_form_is_one_the_service_accepts():
    assert form_problems(narrator_form()) == []


def test_reword_smooths_the_words_and_keeps_the_charts(narrative, tmp_path):
    seen = []
    arrawi.use(model=_stand_in(SMOOTH, seen))
    after = narrative.reword(prompt="shorter, for a busy reader")
    assert "The author asks: shorter, for a busy reader" in seen[0] and "flats_sold" in seen[0]   # each card's result is sent
    assert after.cards[0].text.startswith("Over three months") and after.cards[0].by_model
    assert after.cards[-1].text.startswith("A few areas led")
    assert after.cards[1].title == "Al Waha sold the most flats, 420 of 2,031"
    assert after.cards[1].chart.code == narrative.cards[0].chart.code            # words only: the same chart, with the new words
    assert after.cards[1].chart.title == after.cards[1].title != narrative.cards[0].chart.title
    assert after.cards[1].changes[-1] == {"narrative": {"prompt": "shorter, for a busy reader", "answer_in": None}}
    assert narrative.cards[0].title != after.cards[1].title and len(narrative.cards) == 4     # the narrative it came from stays
    assert after.changes == [{"reword": {"prompt": "shorter, for a busy reader"}, "checks": []}]
    assert os.listdir(tmp_path) == ["flats.html"] and after.file is None         # looked at first: nothing is saved unless you say so
    assert "words by reword" in repr(after)


def test_a_card_whose_new_words_use_a_number_not_in_its_result_keeps_its_own(narrative):
    slip = copy.deepcopy(SMOOTH)
    slip["items"][3]["text"] = "Beside the flats, 250 villas sold, about one for every 8 flats."      # 8 comes from two cards
    arrawi.use(model=_stand_in(slip))
    after = narrative.reword(file=None)
    villas = after.cards[4]
    assert villas is narrative.cards[3] and villas.title == narrative.cards[3].title
    assert after.changes[-1]["checks"] == ["Item 4 kept its own words: Review 8: this value could not be matched to the result."]
    assert "Checks on the last reword" in repr(after)


def test_an_opening_with_a_number_from_no_card_is_left_out(narrative):
    slip = copy.deepcopy(SMOOTH)
    slip["opening"] = "Over three months, 9,999 homes changed hands."
    arrawi.use(model=_stand_in(slip))
    after = narrative.reword(file=None)
    assert not getattr(after.cards[0], "by_model", False)
    assert any(c.startswith("The opening was left out") for c in after.changes[-1]["checks"])


def test_your_own_words_stay_as_written(narrative):
    changed = copy.deepcopy(SMOOTH)
    changed["items"][2]["text"] = "Villas, a much smaller market, are next."
    arrawi.use(model=_stand_in(changed))
    after = narrative.reword(file=None)
    assert after.cards[3] is narrative.cards[2]


def test_a_reply_with_the_wrong_number_of_items_changes_nothing(narrative):
    short = copy.deepcopy(SMOOTH)
    short["items"] = short["items"][:2]
    arrawi.use(model=_stand_in(short))
    with pytest.raises(ArrawiProblem, match="one entry for each item"):
        narrative.reword(file=None)


def test_reword_into_arabic_puts_every_card_and_your_words_into_arabic(narrative):
    arabic = {"title": "الشقق من أغسطس إلى أكتوبر 2026", "subtitle": "",
              "opening": "",
              "items": [{"title": "الواحة الأعلى في مبيعات الشقق بـ 420 شقة", "subtitle": "عدد مبيعات الشقق حسب المنطقة",
                         "text": "تصدّرت الواحة بـ 420 شقة، تليها كريك سايد بـ 330 شقة."},
                        {"title": "تراجعت المبيعات في سبتمبر ثم ارتفعت في أكتوبر", "subtitle": "عدد المبيعات في كل شهر",
                         "text": "انخفضت المبيعات من 793 في أغسطس إلى 704 في سبتمبر، ثم ارتفعت إلى 874 في أكتوبر."},
                        {"title": "", "subtitle": "", "text": "ننتقل إلى الفلل."},
                        {"title": "بيعت 250 فيلا", "subtitle": "مبيعات الفلل", "text": "بيعت 250 فيلا خلال الأشهر الثلاثة."}],
              "closing": ""}
    arrawi.use(model=_stand_in(arabic))
    after = narrative.reword(answer_in="ar", file=None)
    assert after.lang == "ar" and after.title == "الشقق من أغسطس إلى أكتوبر 2026"
    assert after.cards[0].answer_in == "ar" and after.cards[0].chart.plan.lang == "ar"
    assert after.cards[2].text == "ننتقل إلى الفلل." and after.cards[2].lang == "ar"
    assert narrative.lang == "en"


def test_a_narrative_without_answered_cards_says_so():
    words_only = arrawi.Narrative(cards=[arrawi.TextCard("Just my words.")], file=None)
    with pytest.raises(ArrawiProblem, match="no answered cards"):
        words_only.reword()


def test_the_narrator_is_told_its_rules():
    from arrawi.narrative_words import NARRATOR
    for rule in ("Code checks every number", "no causes, no forecasts", "never as ١ ٢ ٣", "no marks such as ** or =="):
        assert rule in NARRATOR
    assert json.dumps(narrator_form())


def test_a_number_the_card_could_not_check_stays_not_checked_after_reword(tmp_path):
    # the card's own words carry 3,100, which its check could not find; reworded words that repeat it must not pass
    from arrawi import number_sources
    arrawi.use(model=RECORDED)
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)
    odd = table.ask("How did the number of sales change from month to month?").reword(
        text="Sales fell from 793 in August to 704 in September, then rose to 874 in October, with 3,100 sales in all.")
    odd.changes = []                                        # as if the model had written it: words typed by hand are never reworded
    assert number_sources.not_checked(odd) == ["3,100"]
    made = arrawi.Narrative(title="Sales", cards=[odd], file=None)
    reply = {"title": "", "subtitle": "", "opening": "", "closing": "",
             "items": [{"title": "October was the busiest month", "subtitle": odd.subtitle,
                        "text": "Sales dipped to 704 in September and rose to 874 in October, 3,100 sales in all."}]}
    arrawi.use(model=_stand_in(reply))
    after = made.reword(file=None)
    card = after.cards[0]
    assert card is odd or number_sources.not_checked(card) == ["3,100"]
    assert "3,100" in " ".join(after.changes[-1]["checks"])
    arrawi.use(model="claude-haiku-5-5")


def test_place_names_in_english_do_not_make_arabic_words_count_as_english(narrative):
    reply = copy.deepcopy(SMOOTH)
    reply["items"][0]["text"] = "تصدّرت Al Waha بـ 420 شقة، تلتها Creek Side بـ 330 ثم Harbour Point بـ 260."
    reply["items"][0]["title"] = "Al Waha Creek Side Harbour Point: 420"
    from arrawi.narrative_words import _checked_card
    card = narrative.cards[0]
    problems = _checked_card(card, "تصدّرت Al Waha Creek Side Harbour Point", "", reply["items"][0]["text"], "ar")
    assert not [p for p in problems if p.startswith("Not in")]
