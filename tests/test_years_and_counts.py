"""Which numbers of a text the result accounts for, and what the note under a number says, as rules:

- a year is let through only when it is a year of the rows the query takes, and only where the words say it as a date.
  It is never a quantity ("2018 units", "AED 2018", "2,018"), never a year the rows do not have (a gap, another
  filter, another column), and never a number that may be used again elsewhere in a narrative;
- an identifier is a name written in digits: nothing is measured from it (no total, no difference, no growth), whether
  the table knows it by its name or by its documentation, and whatever the query calls it;
- a number is said to be a count of rows only when it is one: the rows of the whole result (also of a long result of
  text only), and the rows of the table only when nothing else lets the number through;
- a narrative keeps the card's own rules: the sign of a number, percentage points, an identifier's digits;
- documentation the model is not sent changes nothing the model is told;
- a query that failed leaves nothing of the earlier one on the new card.
The model step is a stand-in, so these tests need no key."""
import json
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import narrative_words, number_sources, steps, words  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def ask(frame, sql, text, documentation=None, title="Results", answer_in="en", **more):
    def model(system, message, form, step=None):
        return {"title": title, "subtitle": "", "text": text, "unit": ""}
    table = arrawi.Table(pd.DataFrame(frame), name="t", documentation=documentation)
    card = table.ask("What happened?", sql=sql, chart_type="table", answer_in=answer_in, model=model, **more)
    assert card.status == "answered", (card.status, card.reason)
    return card


def narrative(card, title, text, opening=""):
    arrawi.use(model=lambda system, message, form, step=None: {
        "title": "", "subtitle": "", "opening": opening, "closing": "", "items": [{"title": title, "subtitle": "", "text": text}]})
    return arrawi.Narrative(title="Findings", cards=[card], file=None).reword(file=None)


def note(card, written):
    return next(found for found in number_sources.sources(card) if found["written"] == written)


def flagged(card):
    return [str(item) for check in card.checks if code_of(check) == "numbers" for item in check.items]


YEARS = {"year": [2017, 2018, 2019], "units": [18, 21, 24]}
AVERAGE = "SELECT AVG(units) AS average FROM t"
BRANCHES = {"id": [120, 340], "sales": [900, 780]}


# ---- a year: of the rows the query takes, and said as a date

@pytest.mark.parametrize("text", ["In 2018 the average was 21.", "The average was 21 between 2017 and 2019.", "The average was 21 in 2019 and 2017.",
                                  "Average units, 2017 to 2019: 21.", "The average was 21 (2017–2019).", "The average was 21 in 2017, 2018 and 2019.",
                                  "The average was 21 during the year 2018.", "بلغ المتوسط 21 في عام 2018.", "بلغ المتوسط 21 من 2017 إلى 2019.",
                                  "بلغ المتوسط 21 خلال 2019."])
def test_a_year_of_the_rows_said_as_a_date_is_let_through(text):
    arabic = text[0] > "z"
    card = ask(YEARS, AVERAGE, text, answer_in="ar" if arabic else "en", title="النتائج" if arabic else "Results")
    assert not flagged(card), card.checks
    assert card.told["years"] == {"year": [2017, 2018, 2019]}


@pytest.mark.parametrize("text, written", [("Sales reached 2018 units.", "2018"), ("Sales reached AED 2018.", "2018"), ("Sales reached 2,018.", "2,018"),
                                           ("Sales rose 2018%.", "2018%"), ("Sales reached 2018 million.", "2018 million"),
                                           ("Sales reached 2018.5 on average.", "2018.5"), ("بلغت المبيعات 2018 وحدة.", "2018")])
def test_a_quantity_is_not_a_year_however_it_is_written(text, written):
    arabic = text[0] > "z"
    card = ask({"year": YEARS["year"], "sales_aed": YEARS["units"]}, "SELECT AVG(sales_aed) AS price FROM t", text,
               answer_in="ar" if arabic else "en", title="النتائج" if arabic else "Results")
    assert written in flagged(card), card.checks


@pytest.mark.parametrize("rows, sql, year", [
    ({"year": [2017, 2019], "units": [100, 300]}, AVERAGE, 2018),
    ({"year": [2017, 2019], "units": [100, 300], "region": ["N", "S"]}, AVERAGE + " WHERE region = 'N'", 2019),
    ({"year": [2017, 2019], "units": [100, 300]}, AVERAGE + " WHERE units > 200", 2017),
    ({"admission_year": [2017, 2018, 2019], "graduation_year": [2018, 2019, 2020], "units": [76, 50, 40]}, AVERAGE + " WHERE admission_year = 2017", 2019),
    ({"admission_year": [2017, 2018, 2019], "graduation_year": [2018, 2019, 2020], "units": [76, 50, 40]}, AVERAGE + " WHERE graduation_year = 2020", 2017),
    ({"year": [1990, 2005], "units": [99, 77]}, "SELECT v FROM t AS z(y, v) WHERE y = 1990", 2005),
    ({"year": [2017, 2018, 2019], "units": [18, 21, 24]}, AVERAGE + " WHERE year = 2019", 2020),
    ({"year": [2017, 2018, 2019], "units": [18, 21, 24]}, AVERAGE + " WHERE year = 2019", 2018),
    ({"year": [2017, 2018, 2019], "units": [18, 21, 24]}, AVERAGE + " WHERE year BETWEEN 2017 AND 2018", 2019),
], ids=["a gap", "another filter", "a filter on the measure", "another year column", "the other year column", "columns renamed by position",
        "the next year", "a year filtered out", "outside the filter"])
def test_a_year_the_rows_do_not_have_is_looked_at(rows, sql, year):
    card = ask(rows, sql, f"The observations were made in {year}.")
    assert str(year) in flagged(card), (card.told.get("years"), card.checks)


@pytest.mark.parametrize("sql", ["WITH a AS (SELECT year, units FROM t WHERE year < 2019) SELECT AVG(units) AS average FROM a",
                                 "SELECT AVG(units) AS average FROM (SELECT * FROM t WHERE year < 2019) AS a",
                                 "SELECT AVG(a.units) AS average FROM t AS a JOIN t AS b ON a.year = b.year AND b.units > 22",
                                 "SELECT AVG(units) AS average FROM (SELECT units FROM t ORDER BY year LIMIT 2) AS a",
                                 "SELECT units AS average FROM t QUALIFY ROW_NUMBER() OVER (ORDER BY year) = 1",
                                 "SELECT AVG(units) AS average FROM t GROUP BY year HAVING AVG(units) > 22",
                                 "SELECT units AS average FROM t ORDER BY year LIMIT 1",
                                 "SELECT AVG(units) AS average FROM t TABLESAMPLE 50 PERCENT"])
def test_a_query_whose_rows_cannot_be_named_for_certain_gives_no_years(sql):
    """Only one plain SELECT from the table says for certain which rows it takes. Anything else may take fewer rows
    than its WHERE says, so no year is claimed for it: a right year is then looked at, never a wrong one let through."""
    card = ask(YEARS, sql, "In 2018 the average was high.")
    assert steps.covered_years(card) == set()
    assert "2018" in flagged(card)


@pytest.mark.parametrize("kept", [{"year": [1, 10 ** 12]}, {"year": [2017, 2019, "2031"]}, {"year": [2031.0]}, {"year": list(range(1900, 2101)) * 3},
                                  {"year": None}, [2031], 2031, None, {"year": [True, 2031.5]}])
def test_a_saved_file_cannot_make_a_year_up(tmp_path, kept):
    card = ask(YEARS, AVERAGE, "The average was 21.")
    card.save(str(tmp_path / "card.json"))
    saved = json.loads((tmp_path / "card.json").read_text(encoding="utf-8"))
    saved["told"]["years"] = kept
    saved["told"]["year_spans"] = {"year": [1, 10 ** 12]}        # what an earlier working copy kept: read by nothing now
    (tmp_path / "card.json").write_text(json.dumps(saved), encoding="utf-8")
    again = arrawi.Card.load(str(tmp_path / "card.json")).reword(text="In 2031 the average was 21.")
    assert "2031" in flagged(again), again.checks


@pytest.mark.parametrize("claim, written", [("Sales reached 2,018 units.", "2,018"), ("Sales reached 2018 units.", "2018"),
                                            ("In 2020 the average was 21.", "2020"), ("The average of 2018 was 21.", "2018")])
def test_a_year_a_card_said_is_not_a_number_a_narrative_may_use_again(claim, written):
    card = ask(YEARS, AVERAGE, "In 2018 the average was 21.")
    assert written in steps.missing_numbers(claim, card)
    assert claim not in narrative(card, "Average sales", claim).text
    assert claim.rstrip(".") not in narrative(card, "Average sales", "The average was 21.", opening=claim).text


def test_a_narrative_may_still_say_the_year_as_a_date():
    card = ask(YEARS, AVERAGE, "In 2018 the average was 21.")
    assert "During 2018 the average stood at 21." in narrative(card, "Average sales", "During 2018 the average stood at 21.").text


# ---- an identifier is a name written in digits

@pytest.mark.parametrize("written_type", sorted(words.IDENTIFIER_TYPES))
def test_a_column_the_documentation_calls_an_identifier_is_one(written_type):
    table = arrawi.Table(pd.DataFrame({"shop": [120, 340], "sales": [900, 780]}), name="t", documentation={"shop": {"dataType": written_type}})
    assert table.kinds["shop"] == ("identifier", "documentation")


@pytest.mark.parametrize("sql, documentation", [("SELECT id, sales FROM t", None), ("SELECT id AS ref, sales FROM t", None),
                                                ("SELECT sales AS choice, id AS choice FROM t", None),
                                                ("SELECT id AS choice, sales AS choice FROM t", None),
                                                ("SELECT shop, sales FROM t", {"shop": {"dataType": "identifier"}}),
                                                ("SELECT shop AS place, sales FROM t", {"shop": {"dataType": "Identifier"}})])
def test_an_identifier_is_never_where_a_number_comes_from(sql, documentation):
    frame = {("shop" if documentation else "id"): [120, 340], "sales": [900, 780]}
    card = ask(frame, sql, "Branch 120 sold 900.", documentation=documentation)
    assert note(card, "120")["cells"] == [] and note(card, "120")["kind"] == "checked"
    assert not flagged(card)


@pytest.mark.parametrize("frame, sql, text", [
    ({"id": [120, 340], "sales": [50, 70]}, "SELECT id, sales FROM t", "Branch 120 sold 50."),                  # 50 + 70 is 120 too
    ({"id": list(range(120, 240)), "sales": [900] * 120}, "SELECT id, sales FROM t ORDER BY id LIMIT 1", "Branch 120 sold 900."),   # and so is the table
    ({"id": [120, 340, 460], "sales": [50, 70, 9]}, "SELECT id, sales FROM t", "Branch 120 sold 50."),          # 460 - 340 as well
])
def test_an_identifier_said_in_the_words_gets_no_sum_made_up_for_it(frame, sql, text):
    assert note(ask(frame, sql, text), "120")["kind"] == "checked"


@pytest.mark.parametrize("text, written", [("Sales increased by 200%.", "200%"), ("The branches sold 400 in all.", "400"), ("Sales rose by 200.", "200"),
                                           ("The average was 200.", "200")])
def test_nothing_is_measured_from_identifiers(text, written):
    card = ask({"id": [100, 300]}, "SELECT id FROM t", text)
    assert written in flagged(card), card.checks


# ---- a count of rows is said when the number is one

def test_the_rows_of_a_long_result_of_text_only_are_counted():
    card = ask({"grp": ["A"] * 12345 + ["B"] * 3000}, "SELECT grp FROM t WHERE grp = 'A'", "There are 12,345 entries.")
    assert card.facts["rows_before_cut"] == 12345 and card.facts["whole_result"] == {}
    assert note(card, "12,345")["say"] == number_sources.WORDS["en"]["rows"] and not flagged(card)
    assert "The result had 12,345 rows;" in card.log[-1]["message"]              # and the writer is told the count is one


def test_the_count_of_a_long_result_comes_before_a_sum_of_the_rows_kept():
    card = ask({"grp": ["A"] * 20000, "units": [2] * 20000}, "SELECT grp, units FROM t", "There were 20,000 rows, and 40,000 units.")
    assert card.facts["whole_result"]["units"]["total"] == 40000 and len(card.result) < 20000
    assert note(card, "20,000")["say"] == number_sources.WORDS["en"]["rows"]       # the 10,000 rows kept add up to 20,000 as well
    total = note(card, "40,000")
    assert "20,000" in total["say"] and "units" in total["say"] and total["cells"] == []      # the total of every row, not of the rows drawn


def test_a_long_result_that_could_not_be_counted_claims_no_count_and_no_total():
    card = ask({"grp": ["A"] * 20000, "units": [2] * 20000}, "SELECT grp, units FROM t", "There were 20,000 rows.")
    card.facts = {key: value for key, value in card.facts.items() if key != "whole_result"}
    assert note(card, "20,000")["say"] != number_sources.WORDS["en"]["rows"]     # (it is the number of rows of the table here)


@pytest.mark.parametrize("frame, sql, text, written", [
    ({"road": ["Route 66"] + ["Other"] * 65}, "SELECT road FROM t", "Route 66 stood out.", "66"),
    ({"sales": [120, 80] + [1] * 98}, "SELECT sales FROM t ORDER BY sales DESC LIMIT 2", "The top two averaged 100.", "100"),
    ({"sales": [60, 40] + [1] * 98}, "SELECT sales FROM t ORDER BY sales DESC LIMIT 2", "The top two came to 100 together.", "100"),
])
def test_a_number_with_another_reading_is_not_said_to_be_a_count_of_rows(frame, sql, text, written):
    said = note(ask(frame, sql, text), written)["say"]
    assert "rows in the" not in said


def test_a_real_count_of_rows_is_said():
    card = ask({"sales": [70] * 137}, "SELECT AVG(sales) AS average FROM t", "The 137 rows averaged 70.")
    assert note(card, "137")["say"] == number_sources.WORDS["en"]["table_rows"]
    card = ask({"area": [f"a{i}" for i in range(45)], "sales": [70.5] * 45}, "SELECT area, sales FROM t", "The 45 areas each sold 70.5.")
    assert note(card, "45")["say"] == number_sources.WORDS["en"]["rows"]


# ---- a narrative keeps the card's own rules

def test_a_gain_is_not_a_loss_of_the_same_size():
    card = ask({"branch": ["North", "South"], "net": [-120, 120]}, "SELECT branch, net FROM t", "North lost 120 and South gained 120.")
    assert "North" in narrative(card, "North recorded -120", "South recorded 120.").text
    assert narrative_words._leaning("Sales fell 6.7%", "Sales changed by -6.7%.") == []
    assert narrative_words._leaning("انخفض المعدل بنحو 6.7%", "تغير المعدل بنسبة -6.7%.") == []
    assert narrative_words._leaning("North recorded -120", "South recorded 120.") != []


@pytest.mark.parametrize("opening, kept", [("The rate rose by 0.3%.", False), ("The rate rose by 0.3 percentage points.", True)])
def test_an_opening_gives_a_change_in_points_as_points(opening, kept):
    right = "The rate rose by 0.3 percentage points."
    card = ask({"rate": ["5.2%"], "last": ["4.9%"]}, "SELECT AVG(rate) - AVG(last) AS change FROM t", right)
    assert not card.checks
    story = narrative(card, "Rates", right, opening=opening)
    assert (opening in story.text.split("\n\n")[1:2]) == kept, story.text


@pytest.mark.parametrize("name, values, text", [("id", [12345, 67890], "Branch 12345 sold 900."), ("year", [2017, 2018], "2017 was the peak."),
                                                ("branch_code", [12345, 67890], "Branch 12345 sold 900.")])
def test_a_narrative_leaves_the_digits_of_a_name_as_they_are(name, values, text):
    card = ask({name: values, "sales": [900, 780]}, f"SELECT {name} AS label, sales FROM t", text)
    assert card.text == text
    assert text in narrative(card, "Results", text).text


# ---- what a model that is not sent the documentation is told

@pytest.mark.parametrize("column, values, entry", [("z", [2017, 2018], {"dataType": "year"}), ("z", [0.2, 0.4], {"dataType": "percentage"}),
                                                   ("z", [12, 14], {"dataType": "identifier"}), ("year", [2017, 2018], {"dataType": "number"}),
                                                   ("z", [0.2, 0.4], {"description": "Share of sales, in percent"}),
                                                   ("code", [12, 14], {"dataType": "number", "notes": "a count"})])
def test_documentation_that_is_not_sent_changes_nothing_the_analyst_is_told(column, values, entry):
    def message(documentation, sent):
        refuse = lambda system, message, form, step=None: {"possible": False, "reason": "No."}     # noqa: E731
        table = arrawi.Table(pd.DataFrame({column: values}), name="t", documentation=documentation)
        return table.ask("What is it?", model=refuse, documentation=sent, stats=True, answer_in="en").log[0]["message"]
    assert message({column: entry}, False) == message(None, False)
    assert message({column: entry}, True) != message(None, True)                 # and when it is sent, it is used


def test_a_scale_only_the_documentation_knows_is_not_told_on_a_retry():
    def messages(documentation, sent):
        table = arrawi.Table(pd.DataFrame({"z": [0.34]}), name="t", documentation=documentation)
        card = table.ask("Value?", sql="SELECT z FROM t", documentation=sent, stats=False, chart_type="table",
                         model=lambda *args, **more: {"title": "Result", "subtitle": "", "text": "The result was 0.34%.", "unit": ""})
        return [call["message"] for call in card.log if call["step"] == "writer"], card
    documentation = {"z": {"description": "Percentage stored as a fraction"}}
    plain, _ = messages(None, False)
    hidden, card = messages(documentation, False)
    assert hidden[0] == plain[0] and "34% (z)" not in "\n".join(hidden)
    assert "Text says 0.34%; the calculated value is 34% (z)." in [str(check) for check in card.checks]     # the author is still told
    shown, _ = messages(documentation, True)
    assert "34% (z)" in "\n".join(shown[1:])


# ---- a query that failed leaves nothing of the earlier one

@pytest.mark.parametrize("how", ["refused", "bad query", "bad query twice"])
def test_a_new_query_that_fails_keeps_nothing_of_the_old_one(how):
    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": False, "reason": "No age column."} if how == "refused" else {"possible": True, "outline": ["x"], "sql": "SELECT age FROM t", "task": "n.value"}
        return {"title": "Sales", "text": "Sales were 900.", "subtitle": "", "unit": ""}
    table = arrawi.Table(pd.DataFrame(BRANCHES), name="t")
    first = table.ask("Sales?", sql="SELECT MAX(sales) AS high FROM t", model=model, chart_type="table")
    assert first.status == "answered" and first.facts and "writer" in first.context["sent"]
    new = first.requery(sql="SELECT missing FROM t") if how == "bad query" else first.requery(prompt="Break down by age")
    assert new.status in ("cannot answer", "failed") and new.result is None and new.chart is None
    assert new.facts == {} and "writer" not in new.context["sent"] and new.sql != first.sql and not new.text
    assert first.facts and first.sql == "SELECT MAX(sales) AS high FROM t" and "writer" in first.context["sent"]     # the first card is as it was


def test_a_new_query_that_works_has_its_own_facts():
    model = lambda system, message, form, step=None: {"title": "Sales", "text": "Sales were 900.", "subtitle": "", "unit": ""}     # noqa: E731
    table = arrawi.Table(pd.DataFrame(BRANCHES), name="t")
    first = table.ask("Sales?", sql="SELECT MAX(sales) AS high FROM t", model=model, chart_type="table")
    new = first.requery(sql="SELECT id, sales FROM t")
    assert new.status == "answered" and new.facts["rows_in_result"] == 2 and "writer" in new.context["sent"] and "analyst" not in new.context["sent"]


# ---- whole numbers stay whole, the highest are the highest, and a name in the last rows is known

@pytest.mark.parametrize("ids", [[2 ** 53, 2 ** 53 + 1], [9007199254740993, 9007199254740995], [-(2 ** 53) - 1, 2 ** 53 + 1]])
def test_a_long_whole_number_beside_a_decimal_keeps_every_digit(ids):
    card = ask({"id": ids, "price": [1.5, 2.5]}, "SELECT id, price FROM t ORDER BY id", "The first price was 1.5.")
    assert [row[0].replace("\u2212", "-") for row in card.chart.content["rows"]] == [str(i) for i in sorted(ids)]
    assert all(str(abs(i)) in number_sources.result_table(card, "key") for i in ids)


@pytest.mark.parametrize("chart_type", ["bar", "column"])
def test_top_keeps_the_highest_not_the_longest_bar(chart_type):
    frame = pd.DataFrame({"area": ["A", "B", "C", "D"], "profit": [-100, 80, 50, -5]})
    for top, kept in ((1, {"B"}), (2, {"B", "C"}), (3, {"B", "C", "D"})):
        chart = arrawi.charts.draw(frame, chart_type=chart_type, top=top)
        assert {value["cat"] for value in chart.specification["data"]["values"]} == kept


def test_a_value_written_three_times_is_one_repeated_value():
    table = arrawi.Table(pd.DataFrame({"id": [1, 1, 1] + list(range(2, 200))}), name="t")
    assert "1 of its values appears on more than one row" in table.describe()
    table = arrawi.Table(pd.DataFrame({"id": [1, 1, 2, 2] + list(range(3, 300))}), name="t")
    assert "2 of its values appear on more than one row" in table.describe()


@pytest.mark.parametrize("place", [0, 250, 500])
def test_a_name_the_writer_was_shown_may_be_said_in_its_own_letters(place):
    values = [f"Branch {i}" for i in range(500)]
    values.insert(place, "Blue River Trading Company")
    card = ask({"branch": values, "seq": range(501)}, "SELECT branch FROM t ORDER BY seq", "تصدرت الشركة المبيعات هذا العام.",
               title="الصدارة Blue River Trading Company", answer_in="ar")
    assert "Blue River Trading Company" in card.title and "language" not in [code_of(check) for check in card.checks]


# ---- what a second reading of these rules found, as rules

@pytest.mark.parametrize("name", ["number", "zip", "id_count", "num"])
def test_a_column_that_repeats_its_values_is_measured_whatever_it_is_called(name):
    card = ask({"region": ["a", "b", "c"], name: [10, 25, 10]}, f'SELECT region, "{name}" FROM t', "Region b has 25, 15 more than a; 45 in total.")
    assert not flagged(card), card.checks
    assert card.told["key_columns"] == []


def test_a_documented_identifier_is_kept_out_even_when_it_repeats():
    card = ask({"shop": [120, 120, 340], "sales": [900, 780, 150]}, "SELECT shop, sales FROM t", "The shops total 580.", documentation={"shop": {"dataType": "identifier"}})
    assert flagged(card) == ["580"] and card.told["key_columns"] == ["shop"]


@pytest.mark.parametrize("text", ["بلغ المتوسط 21 وكان الإجمالي كافي 2018 وحدة.", "تبين 2018 وحدة والمتوسط 21.", "المتوسط 21 ويكفي 2018 وحدة.",
                                  "المتوسط 21 وبعدد 2018 وحدة.", "المتوسط 21 مع إضافي 2018.", "المتوسط 21 والربح الصافي 2018."])
def test_an_arabic_word_that_only_holds_the_letters_of_a_date_word_is_not_one(text):
    card = ask(YEARS, AVERAGE, text, answer_in="ar", title="النتائج")
    assert "2018" in flagged(card), card.checks


@pytest.mark.parametrize("text", ["بلغ المتوسط 21 وفي 2018 كان أعلى.", "بلغ المتوسط 21 لعام 2018.", "بلغ المتوسط 21 بين عامي 2017 و2019.", "بلغ المتوسط 21 بالعام 2018.",
                                  "بلغ المتوسط 21 حتى نهاية 2019.", "بلغ المتوسط 21 بحلول 2019.", "بلغ المتوسط 21 في مارس 2018."])
def test_an_arabic_date_word_with_a_letter_joined_in_front_is_one(text):
    card = ask(YEARS, AVERAGE, text, answer_in="ar", title="النتائج")
    assert not flagged(card), card.checks


@pytest.mark.parametrize("text", ["The average was 21 in January 2018.", "The average was 21 in Q1 2018.", "The average was 21 in early 2018.",
                                  "In fiscal 2018 the average was 21.", "The average for 2018 was 21.", "By the end of 2019 the average was 21.",
                                  "As of 2019 the average was 21.", "The average through 2019 was 21.", "The average was 21 in Sept 2018."])
def test_the_usual_ways_to_say_a_date_are_dates(text):
    assert not flagged(ask(YEARS, AVERAGE, text))


@pytest.mark.parametrize("text, written", [("A total of 2018 was sold.", "2018"), ("Sales rose by 2018.", "2018"), ("Sales rose to 2019.", "2019")])
def test_of_by_and_to_before_a_number_do_not_make_it_a_date(text, written):
    assert written in flagged(ask(YEARS, AVERAGE, text))


@pytest.mark.parametrize("measure, year", [("SUM(units) FILTER (WHERE year = 2017)", 2019), ("SUM(CASE WHEN year = 2017 THEN units END)", 2018),
                                           ("arg_max(units, year)", 2017), ("SUM(units * (year - 2016))", 2018),
                                           ("MAX(year) FILTER (WHERE units > 20)", 2017)])
def test_a_year_column_used_to_make_the_figure_gives_no_years(measure, year):
    card = ask(YEARS, f"SELECT {measure} AS s FROM t", f"The figure for {year} is shown.")
    assert steps.covered_years(card) == set() and str(year) in flagged(card)


@pytest.mark.parametrize("sql, text", [("SELECT COUNT(*) AS n, COUNT(DISTINCT year) AS years FROM t", "There are 3 records over 3 years, 2017 to 2019."),
                                       ("SELECT MIN(year) AS first, MAX(year) AS last, AVG(units) AS average FROM t", "From 2017 to 2019 the average was 21, also in 2018."),
                                       ("SELECT MAX(year) - MIN(year) AS span FROM t", "The data spans 2 years, 2017 to 2019.")])
def test_counting_the_years_or_taking_the_first_and_last_claims_them_all(sql, text):
    assert not flagged(ask(YEARS, sql, text))


def test_a_limit_the_result_does_not_reach_leaves_no_row_out():
    frame = {"year": [2017, 2018, 2019, 2019], "region": ["a", "a", "b", "b"], "units": [18, 21, 24, 5]}
    card = ask(frame, "SELECT region, SUM(units) AS units FROM t GROUP BY region ORDER BY units DESC LIMIT 10", "From 2017 to 2019, a sold 39 and b sold 29.")
    assert not flagged(card) and steps.covered_years(card) == {2017, 2018, 2019}
    card = ask(frame, "SELECT region, SUM(units) AS units FROM t GROUP BY region ORDER BY units DESC LIMIT 1", "From 2017 to 2018, a sold 39.")
    assert steps.covered_years(card) == set()                                  # the limit cut a group away: nothing is claimed
    card = ask(frame, "SELECT region, SUM(units) AS units FROM t GROUP BY region ORDER BY units DESC LIMIT 10 OFFSET 1", "In 2019 b sold 29.")
    assert steps.covered_years(card) == set()


@pytest.mark.parametrize("sql, text", [("SELECT COUNT(*) AS n FROM t WHERE salary > 2000", "2 employees earn more than 2 thousand."),
                                       ("SELECT COUNT(*) AS n FROM t WHERE salary > 2000", "2 employees earn more than 2K."),
                                       ("SELECT COUNT(*) AS n FROM t WHERE salary BETWEEN 1900 AND 2100", "No employee earns between 1.9 thousand and 2.1 thousand.")])
def test_a_number_the_query_writes_may_be_said_with_a_scale_word(sql, text):
    card = ask({"name": ["a", "b", "c"], "salary": [1500, 2500, 3000]}, sql, text)
    assert not flagged(card), card.checks


@pytest.mark.parametrize("frame, sql, text, wrong", [
    ({"year": [2017, 2018, 2019], "units": [18, 21, 24]}, "SELECT year, units FROM t WHERE year >= 2018", "Units were 21 in 2018 and 24 in 2020.", "2020"),
    ({"year": [1955, 1960, 2005], "units": [1, 2, 3]}, "SELECT year, units FROM t", "Units were 3 in 2010 and 1 in 1950.", "2010"),
    ({"year": [2017, 2019], "units": [100, 300]}, "SELECT year, units FROM t", "Units were 100 in 2018.", "2018"),
])
def test_a_number_said_as_a_date_is_never_a_rounded_or_worked_out_year(frame, sql, text, wrong):
    assert wrong in flagged(ask(frame, sql, text))


def test_a_rounded_quantity_keeps_its_allowance_when_it_is_not_said_as_a_date():
    card = ask({"area": list("abc"), "units": [1998, 310, 45]}, "SELECT area, units FROM t ORDER BY units DESC", "Area a sold about 2000 units.")
    assert not flagged(card)


@pytest.mark.parametrize("sql", ["SELECT * FROM t", "SELECT t.* FROM t", "SELECT * EXCLUDE (region) FROM t"])
def test_an_identifier_of_select_star_is_one(sql):
    card = ask({"id": [120, 340, 560], "sales": [900, 780, 100], "region": ["a", "b", "b"]}, sql, "Branch 120 sold 900; ids total 1,020.")
    assert card.told["name_columns"] == ["id"] and flagged(card) == ["1,020"]
    assert note(card, "120")["cells"] == []


def test_the_sum_of_the_rows_kept_of_a_long_result_is_not_a_total():
    frame = {"g": ["a"] * 25000, "v": [2] * 25000}
    card = ask(frame, "SELECT g, v FROM t", "The values total 20,000.")
    assert flagged(card) == ["20,000"]                                          # what the 10,000 rows kept add up to
    assert not flagged(ask(frame, "SELECT g, v FROM t", "The values total 50,000 over 25,000 rows."))


@pytest.mark.parametrize("text, wrong", [("The values add up to 17333.", "17333"), ("Only 23456 sales were above the median.", "23456")])
def test_a_number_between_two_identifiers_of_a_long_result_is_not_let_through(text, wrong):
    frame = {"id": list(range(1, 25001)), "v": [(i * 37) % 1000 + 1 for i in range(1, 25001)]}
    assert wrong in flagged(ask(frame, "SELECT id, v FROM t", text))


def test_a_limit_is_judged_against_the_rows_the_query_gave_not_the_rows_kept():
    frame = {"k": list(range(100000, 125000)), "year": [2018] * 20000 + [2031] * 5000, "v": [1] * 25000}
    card = ask(frame, "SELECT k, v FROM t ORDER BY k LIMIT 20000", "These rows were recorded in 2031.")
    assert steps.covered_years(card) == set() and "2031" in flagged(card)


@pytest.mark.parametrize("frame, text", [({"g": ["a", "b"], "v": [1200, 800]}, "The two groups brought in 2000 together."),
                                         ({"g": ["a", "b"], "v": [1900, 2100]}, "On average each group brought in 2000."),
                                         ({"g": ["a", "b"], "v": [5000, 3000]}, "Group a is ahead, after 2000 more than b: 5000 against 3000."),
                                         ({"g": ["a", "b"], "v": [1200, 800]}, "بلغ مجموع المجموعتين في 2000 وحدة.")])
def test_with_no_years_to_speak_of_a_number_after_a_date_word_is_checked_as_any_number(frame, text):
    arabic = text[0] > "z"
    assert not flagged(ask(frame, "SELECT g, v FROM t", text, answer_in="ar" if arabic else "en", title="النتائج" if arabic else "Results"))


@pytest.mark.parametrize("text", ["Units did not fall 2018 times; the average was 21.", "Deliveries ran late 2019 times; the average was 21.",
                                  "Half of 2018 orders were late; the average was 21.", "After months of 2017 complaints the average was 21."])
def test_words_that_are_seldom_dates_do_not_make_a_number_one(text):
    assert flagged(ask(YEARS, AVERAGE, text))


@pytest.mark.parametrize("frame, sql, text, wrong", [
    ({"id": [120, 340, None, 560], "sales": [900, 780, 5, 100]}, "SELECT id, sales FROM t", "Branch 120 sold 900; the ids add up to 1,020.", ["1,020"]),
    ({"customer_id": [120, 340, 120, 560], "sales": [900, 780, 5, 100]}, "SELECT customer_id, SUM(sales) AS sales FROM t GROUP BY 1 ORDER BY 1",
     "Customer 340 is 220 above customer 120; ids add up to 1,020.", ["220", "1,020"])])
def test_an_identifier_with_an_empty_cell_or_one_the_query_groups_by_is_still_one(frame, sql, text, wrong):
    assert flagged(ask(frame, sql, text)) == wrong


@pytest.mark.parametrize("word", ["للعام", "للسنة", "وللعام", "فى", "فِي", "منذُ"])
def test_arabic_date_words_in_their_other_spellings(word):
    card = ask(YEARS, AVERAGE, f"بلغ المتوسط 21 {word} 2018.", answer_in="ar", title="النتائج")
    assert not flagged(card), card.checks


@pytest.mark.parametrize("sql, text", [("SELECT SUM(units) / COUNT(DISTINCT year) AS per_year FROM t", "Between 2017 and 2019 units averaged 21 a year."),
                                       ("SELECT units, units - LAG(units) OVER (ORDER BY year) AS d FROM t", "Units rose by 3 in 2018.")])
def test_the_years_counted_inside_a_sum_or_used_to_order_a_window_are_claimed(sql, text):
    assert not flagged(ask(YEARS, sql, text))


def test_distinct_on_claims_no_years():
    frame = {"year": [2017, 2018, 2019, 2019], "units": [18, 21, 24, 30], "region": ["N", "S", "N", "S"]}
    card = ask(frame, "SELECT DISTINCT ON (region) region, units FROM t ORDER BY region, year", "N recorded 18 and S 21, both in 2019.")
    assert steps.covered_years(card) == set() and "2019" in flagged(card)


def test_an_ask_without_the_documentation_asks_the_model_for_nothing_it_was_not_told():
    def calls(documentation):
        seen = []

        def model(system, message, form, step=None):
            seen.append(message)
            return {"title": "T", "subtitle": "", "text": "Shops total 1,020.", "unit": ""}
        table = arrawi.Table(pd.DataFrame({"shop": [120, 340, 560], "v": [1, 2, 3]}), name="t", documentation=documentation)
        table.ask("q?", sql="SELECT shop, v FROM t", documentation=False, chart_type="table", model=model)
        return seen
    assert calls({"shop": {"dataType": "identifier"}}) == calls(None)
