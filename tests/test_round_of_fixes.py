"""The number check's sign, percent, long-number and currency rules; the narrative's sentence and translation checks;
the words-only narrative; and the Arabic wording fixes from the live narrative run.
The model step is a stand-in that returns a filled-in form, so these tests need no key."""
import copy
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import arrawi  # noqa: E402
from arrawi.checks import quantities, unsourced_currencies, unsourced_numbers  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402
from arrawi.steps import _with_separators, _without_about  # noqa: E402
from arrawi.terms import glossary, read_terms, steady, term_problems, terms_in  # noqa: E402
from recorded import Recorded  # noqa: E402
from simulated_sales import DOCUMENTATION, sales  # noqa: E402

TERMS = os.path.join(os.path.dirname(HERE), "examples", "terms", "property_terms.yaml")       # the author's own terms, not Arrawi's

RECORDED = Recorded(os.path.join(HERE, "recorded_ask_replies.json"))


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def writer(title, text, subtitle="What is measured", unit=""):
    """A stand-in model that writes the same words for any card."""
    def model(system, message, form, step=None):
        return {"title": title, "subtitle": subtitle, "text": text, "unit": unit}
    return model


def missing(card):
    return [c for c in card.checks if getattr(c, "code", None) in ("numbers", "currency", "wording")]


# ---------------------------------------------------------------------------------------------------------------------
# The number check
WEATHER = pd.DataFrame({"city": ["Dubai", "Sharjah", "Ajman"], "temperature": [21.0, 19.5, 30.2], "humidity": ["45%", "50%", "62%"]})


def test_a_temperature_is_not_a_percentage():
    arrawi.use(model=writer("Dubai was at 21%", "The temperature in Dubai was 21%."))
    table = arrawi.Table(WEATHER, name="weather", documentation={"temperature": "Temperature at noon, in degrees Celsius."})
    card = table.ask("How warm was each city?", sql="SELECT city, temperature FROM weather")
    assert missing(card) == ["Review 21%: this value could not be matched to the result."]
    arrawi.use(model=writer("Dubai was at 21 degrees", "The temperature in Dubai was 21 degrees."))
    assert missing(table.ask("How warm was each city?", sql="SELECT city, temperature FROM weather")) == []
    arrawi.use(model=writer("Sharjah was the coolest", "The average was 23.6%."))          # an average of it is no percentage either
    assert missing(table.ask("How warm was it?", sql="SELECT AVG(temperature) AS average FROM weather")) != []


def test_a_column_the_data_says_is_a_percentage_may_be_written_with_the_sign():
    arrawi.use(model=writer("Dubai was at 45%", "Humidity in Dubai was 45%."))
    table = arrawi.Table(WEATHER, name="weather")                                         # "45%" in the file: read as a number, unit kept
    assert missing(table.ask("How humid was each city?", sql="SELECT city, humidity FROM weather")) == []
    sold = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)
    query = "SELECT registration_type, 100.0 * COUNT(*) / SUM(COUNT(*)) OVER () AS value FROM sales GROUP BY registration_type ORDER BY value"
    arrawi.use(model=writer("Two kinds of sale", "There are two kinds of sale."))
    written = f"{sold.ask('What share of sales is ready?', sql=query).result['value'].iloc[0]:.1f}%"
    arrawi.use(model=writer(f"The smaller group is {written} of sales", f"The smaller group is {written} of sales."))
    assert missing(sold.ask("What share of sales is ready?", sql=query)) == []            # worked out by the query as a percentage


def test_a_number_below_zero_needs_its_sign_or_a_word_for_it():
    profit = pd.DataFrame({"region": ["North", "South"], "profit": [-120, 300]})
    assert unsourced_numbers("Profit in the North was 120.", profit) == ["120"]
    assert unsourced_numbers("Profit in the North was -120.", profit) == []
    assert unsourced_numbers("Profit in the North was −120.", profit) == []               # the minus sign itself
    assert unsourced_numbers("The North made a loss of 120.", profit) == []
    assert unsourced_numbers("Profit in the North fell by 120.", profit) == []
    assert unsourced_numbers("سجّل الشمال خسارة قدرها 120.", profit) == []
    assert unsourced_numbers("بلغ ربح الشمال 120.", profit) == ["120"]
    assert unsourced_numbers("The South made 300. The North made 120.", profit) == ["120"]   # the word must be in the same sentence
    assert unsourced_numbers("The South fell. The North made 120.", profit) == ["120"]
    assert unsourced_numbers("The South made 420 more than the North.", profit) == []     # a difference has no sign to keep
    assert unsourced_numbers("Profit in the South was -300.", profit) == ["-300"]


def test_a_very_long_whole_number_is_compared_digit_for_digit():
    big = pd.DataFrame({"name": ["a", "b"], "id": [9007199254740992, 5]})
    assert unsourced_numbers("The id is 9,007,199,254,740,993.", big) == ["9,007,199,254,740,993"]
    assert unsourced_numbers("The id is 9,007,199,254,740,992.", big) == []
    assert unsourced_numbers("The two add up to 9,007,199,254,740,997.", big) == []       # the column's total, exactly
    assert unsourced_numbers("The two add up to 9,007,199,254,740,996.", big) == ["9,007,199,254,740,996"]
    assert unsourced_numbers("About 9,007,199,000,000,000.", big) == []                   # a rounded number is still a rounded number


def test_a_currency_the_data_does_not_name_is_refused():
    assert unsourced_currencies("Flats average AED 1,200.", "price_sar: the price in Saudi riyals")[0] == ["AED"]
    assert unsourced_currencies("متوسط السعر 1,200 درهم.", "price_sar")[0] == ["درهم"]
    assert unsourced_currencies("متوسط السعر 1,200 ريال.", "price_sar")[0] == []
    assert unsourced_currencies("Flats average AED 1,200, or 1,200 dirhams.", "amount_aed")[0] == []
    assert unsourced_currencies("Flats average AED 1,200.", "price, size")[0] == ["AED"]  # the data names no currency: the words may not name one
    arrawi.use(model=writer("Villas average USD 3,200,000", "Villas average USD 3,200,000."))
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)
    card = table.ask("What do villas cost?", sql="SELECT AVG(amount_aed) AS average FROM sales WHERE property_sub_type = 'Villa'")
    assert any(c.startswith("Currency not in the data: USD. The data says AED") for c in card.checks)


# ---------------------------------------------------------------------------------------------------------------------
# Arabic wording from the live run
def test_a_count_after_and_gets_its_comma_and_a_year_does_not():
    rooms = pd.DataFrame({"bedrooms": [1, 0, 2, 3], "flats": [3535, 3481, 1865, 430]})
    assert _with_separators("بيعت 3,535 شقة، و3,481 شقة استوديو، و1865 شقة ذات غرفتي نوم", rooms) == \
        "بيعت 3,535 شقة، و3,481 شقة استوديو، و1,865 شقة ذات غرفتي نوم"
    assert _with_separators("Studios sold 3481 and two-bedroom flats 1865.", rooms) == "Studios sold 3,481 and two-bedroom flats 1,865."
    assert _with_separators("بين 2017 و1865", rooms) == "بين 2017 و1865"                    # a list of years stays as written
    assert _with_separators("In 1865 and 2017", rooms) == "In 1865 and 2017"


def test_about_is_dropped_before_a_number_written_in_full():
    assert _without_about("يبلغ المتوسط نحو 4,197,837 درهم، أي أعلى بنحو 18%") == "يبلغ المتوسط 4,197,837 درهم، أي أعلى بنحو 18%"
    assert _without_about("About 4,197,837 flats, around AED 19,906.") == "4,197,837 flats, AED 19,906."
    for rounded in ("about 4.2 million", "about 18%", "about 4,200,000", "حوالي 2.1 مليون", "نحو 4,200"):
        assert _without_about(rounded) == rounded


def test_your_own_terms_are_said_one_way_in_arabic(tmp_path):
    terms = read_terms(os.path.join(os.path.dirname(HERE), "examples", "terms", "property_terms.yaml"))
    english = "What is the average price per square metre, off-plan compared with ready?"
    assert "على الخارطة" in glossary(english, terms) and glossary("How many villas were sold?", terms) == ""
    assert glossary(english, []) == ""                                                  # Arrawi has no terms of its own
    assert steady("للشقق على الخارج نحو", english, terms) == "للشقق على الخارطة نحو"
    assert steady("على الخريطة وجاهزة", english, terms) == "على الخارطة وجاهزة"
    assert steady("على الخريطة", "How many villas?", terms) == "على الخريطة"             # only when the English has the term
    assert steady("على الخريطة", english, []) == "على الخريطة"
    assert term_problems("أي أن سعر الخارج أعلى", english, terms) and not term_problems("الشقق على الخارطة أعلى", english, terms)
    assert term_problems("مبيعات الشقق الراكدة في دبي", "Flat sales in Dubai", terms)
    assert not term_problems("مبيعات الشقق في دبي", "Flat sales in Dubai", terms)
    assert not term_problems("مبيعات الشقق الراكدة في دبي", "Flat sales in Dubai", [])    # no terms given: nothing is flagged
    assert not terms_in("The line stayed flatter this year", terms) and terms_in("Off plan flats", terms)   # whole words only
    own = read_terms([{"english": "churn", "arabic": "معدل التسرب", "wrong": "الزبد", "note": "customers who leave"}])
    assert "- churn (customers who leave): معدل التسرب" in glossary("What is the churn by plan?", own)
    assert term_problems("ارتفع الزبد هذا الشهر", "churn by plan", own)
    as_csv = tmp_path / "terms.csv"
    as_csv.write_text("english,arabic,wrong,note\nchurn,معدل التسرب,الزبد; الخض,customers who leave\n", encoding="utf-8")
    assert read_terms(str(as_csv)) == [{"english": "churn", "arabic": "معدل التسرب", "wrong": ["الزبد", "الخض"], "note": "customers who leave"}]
    with pytest.raises(ArrawiProblem, match="english and its arabic"):
        read_terms([{"english": "churn"}])


def test_the_writer_is_given_the_arabic_term_and_its_words_are_steadied():
    seen = []

    def model(system, message, form, step=None):
        seen.append(message)
        return {"title": "الشقق على الخارج أغلى", "subtitle": "متوسط السعر بالدرهم",
                "text": "متوسط سعر الشقق على الخريطة أعلى من الجاهزة.", "unit": ""}
    arrawi.use(model=model)
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION, terms=TERMS)
    card = table.ask("Are off-plan flats dearer than ready flats?", answer_in="ar",
                     sql="SELECT registration_type, AVG(amount_aed) AS average FROM sales GROUP BY registration_type")
    assert "off-plan" in seen[0] and "على الخارطة" in seen[0]
    assert card.title == "الشقق على الخارطة أغلى" and "على الخارطة" in card.text and missing(card) == []


# ---------------------------------------------------------------------------------------------------------------------
# The narrative
SMOOTH = {"title": "", "subtitle": "",
          "opening": "Over three months, 2,031 flats changed hands.",
          "items": [{"title": "Al Waha sold the most flats, 420 of 2,031", "subtitle": "Number of flat sales by area, August to October 2026",
                     "text": "Al Waha led with 420 flats, ahead of Creek Side with 330 and Harbour Point with 260."},
                    {"title": "September dipped, then October was the busiest month", "subtitle": "Number of property sales per month, 2026",
                     "text": "Sales fell from 793 in August to 704 in September, then rose to 874 in October."},
                    {"title": "", "subtitle": "", "text": "Villas are next."},
                    {"title": "250 villas sold over the same months", "subtitle": "Villa sales, August to October 2026",
                     "text": "Beside the flats, 250 villas sold over the same three months."}],
          "closing": "A few areas led, and October was the busiest month."}


def cards():
    arrawi.use(model=RECORDED)
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION, terms=TERMS)
    return [table.ask("Which areas sold the most flats?"), table.ask("How did the number of sales change from month to month?"),
            arrawi.TextCard("Villas are next."), table.ask("How many villas were sold?")]


def narrator(reply, seen=None):
    def model(system, message, form, step=None):
        if step != "narrator":
            return RECORDED(system, message, form)
        if seen is not None:
            seen.append(system + "\n" + message)
        return copy.deepcopy(reply)
    return model


def test_a_narrative_is_one_piece_of_text_unless_charts_are_asked_for():
    made = cards()
    words = arrawi.Narrative(title="Flats", cards=made, file=None)
    page = words.html()
    assert "<figure" not in page and "ar-lede" not in page and "<h2" not in page         # no charts, subtitles or card headings
    assert "<details" not in page and "class='ar-n " not in page                         # no workings, no marks: plain words
    assert made[0].title not in page and made[0].text in page and "Villas are next." in page
    assert words.text == "\n\n".join(["Flats", made[0].text, made[1].text, "Villas are next.", made[3].text])
    assert "<details" in arrawi.Narrative(title="Flats", cards=made, file=None, workings=True).html()
    with_charts = arrawi.Narrative(title="Flats", cards=made, file=None, charts=True).html()
    assert "<figure" in with_charts and "ar-lede" in with_charts and "<h2" in with_charts and "<details" in with_charts
    assert "<details" not in arrawi.Narrative(title="Flats", cards=made, file=None, charts=True, workings=False).html()
    with pytest.raises(ArrawiProblem, match="charts=True"):
        arrawi.Narrative(title="Flats", cards=made, file=None, charts="yes")


def test_the_text_of_a_narrative_goes_on_a_dashboard():
    made = cards()
    story = arrawi.Narrative(title="Flats", cards=[arrawi.TextCard("**Three** months of sales."), made[0]], file=None)
    assert story.text.startswith("Flats\n\nThree months of sales.\n\n")
    page = arrawi.Dashboard(title="Page", layout="A A B", cards={"A": arrawi.TextCard(story.text), "B": made[0]}, file=None)
    assert "Three months of sales." in page.html()


def test_an_item_with_no_words_is_left_out_of_a_words_only_narrative_and_said(capsys):
    made = cards()
    story = arrawi.Narrative(title="Flats", cards=[made[0], made[1].chart], file=None)
    assert "left out" in capsys.readouterr().out and "<figure" not in story.html() and "left out" in repr(story)
    assert "<figure" in arrawi.Narrative(title="Flats", cards=[made[0], made[1].chart], file=None, charts=True).html()


def test_reword_keeps_words_only_and_tells_the_model():
    seen = []
    story = arrawi.Narrative(title="Flats", cards=cards(), file=None)
    arrawi.use(model=narrator(SMOOTH, seen))
    after = story.reword(file=None)
    assert "The page shows only the texts" in seen[0] and after.charts is False and "<figure" not in after.html()
    seen.clear()
    arrawi.use(model=RECORDED)
    with_charts = arrawi.Narrative(title="Flats", cards=cards(), file=None, charts=True)
    arrawi.use(model=narrator(SMOOTH, seen))
    assert "The page shows only the texts" not in seen[0] if with_charts.reword(file=None) else False


def test_an_opening_sentence_cannot_put_numbers_from_two_cards_together():
    story = arrawi.Narrative(title="Flats", cards=cards(), file=None)
    mixed = copy.deepcopy(SMOOTH)
    mixed["opening"] = "Al Waha sold 420 flats while October saw 874 sales."             # 420 is one card's number, 874 another's
    arrawi.use(model=narrator(mixed))
    after = story.reword(file=None)
    assert not getattr(after.cards[0], "by_model", False)                                # the opening was left out
    assert any("numbers of one card only" in check for check in after.changes[-1]["checks"])
    apart = copy.deepcopy(SMOOTH)
    apart["opening"] = "Al Waha sold 420 flats. October saw 874 sales."                  # one card to a sentence is fine
    arrawi.use(model=narrator(apart))
    after = story.reword(file=None)
    assert after.cards[0].by_model and after.changes[-1]["checks"] == []


ARABIC = {"title": "الشقق من أغسطس إلى أكتوبر 2026", "subtitle": "", "opening": "", "closing": "",
          "items": [{"title": "الواحة في الصدارة بـ 420 شقة", "subtitle": "عدد الشقق المباعة حسب المنطقة",
                     "text": "تصدرت الواحة بـ 420 شقة، تلتها كريك سايد بـ 330 شقة ثم هاربر بوينت بـ 260 شقة."},
                    {"title": "تراجع في سبتمبر ثم ذروة في أكتوبر", "subtitle": "عدد المبيعات في كل شهر",
                     "text": "انخفضت المبيعات من 793 في أغسطس إلى 704 في سبتمبر، ثم ارتفعت إلى 874 في أكتوبر."},
                    {"title": "", "subtitle": "", "text": "ننتقل الآن إلى الفلل."},
                    {"title": "بيعت 250 فيلا في الأشهر نفسها", "subtitle": "مبيعات الفلل",
                     "text": "إلى جانب الشقق، بيعت 250 فيلا خلال الأشهر الثلاثة نفسها."}]}


def test_a_translated_title_and_the_authors_words_must_keep_their_numbers():
    made = cards()
    made[2] = arrawi.TextCard("Villas are next: 250 of them.")
    story = arrawi.Narrative(title="Flats, August to October 2026", cards=made, file=None)
    good = copy.deepcopy(ARABIC)
    good["items"][2]["text"] = "ننتقل الآن إلى الفلل: 250 فيلا."
    arrawi.use(model=narrator(good))
    after = story.reword(answer_in="ar", file=None)
    assert after.title == "الشقق من أغسطس إلى أكتوبر 2026" and after.lang == "ar" and "250" in after.cards[2].text
    wrong_title = copy.deepcopy(good)
    wrong_title["title"] = "الشقق من أغسطس إلى أكتوبر 2025"
    arrawi.use(model=narrator(wrong_title))
    with pytest.raises(ArrawiProblem, match="numbers unchanged"):
        story.reword(answer_in="ar", file=None)
    wrong_words = copy.deepcopy(good)
    wrong_words["items"][2]["text"] = "ننتقل الآن إلى الفلل: 520 فيلا."
    arrawi.use(model=narrator(wrong_words))
    with pytest.raises(ArrawiProblem, match="the author's own words"):
        story.reword(answer_in="ar", file=None)
    assert quantities("2.1 million and 45%") == quantities("45٪ و2.1 مليون") != quantities("2.1 and 45%")


def test_a_wrong_arabic_word_for_a_known_term_is_asked_for_again_and_then_said():
    story = arrawi.Narrative(title="Flat sales, August to October 2026", cards=cards(), file=None)
    stagnant = copy.deepcopy(ARABIC)
    stagnant["title"] = "مبيعات الشقق الراكدة من أغسطس إلى أكتوبر 2026"
    calls = []

    def model(system, message, form, step=None):
        if step != "narrator":
            return RECORDED(system, message, form)
        calls.append(message)
        return copy.deepcopy(stagnant if len(calls) == 1 else {**ARABIC, "title": "مبيعات الشقق من أغسطس إلى أكتوبر 2026"})
    arrawi.use(model=model)
    after = story.reword(answer_in="ar", file=None)
    assert len(calls) == 2 and "Arabic wording" in calls[1] and "مبيعات الشقق" in calls[0]   # the term is given, then asked for again
    assert after.title == "مبيعات الشقق من أغسطس إلى أكتوبر 2026" and after.changes[-1]["checks"] == []
