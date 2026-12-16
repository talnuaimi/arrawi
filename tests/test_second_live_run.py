"""What the live run of 16 December showed, as rules:

- a column of the table that is a name written in digits (an identifier, a code), taken as it is, is never given as
  where a number comes from: not as a cell near it, not as a total, not as a difference;
- a number nothing in the result accounts for, and that is a count of rows (of a long result before it was cut for
  drawing, of the table), is said to be that count;
- everything else is tied as before: a cell near a rounded number, a total and a difference all come before a count
  of rows of the table, and a column the query works out is a measurement whatever it is called;
- the years of a column of years that the query did not use are years the data covers, for a number written as a
  year and for nothing else: "2,005 units" is not the year 2005, and a query that filters by year says its own years;
- a title that says "fell 6.7%" over a text that says "a change of -6.7%" has not left its number to the title;
- the writer and the narrator are told to keep a name in the letters the result writes it in.
The model step is a stand-in, so these tests need no key."""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import narrative_words, number_sources, prompts  # noqa: E402
from arrawi.checks import code_of  # noqa: E402
from arrawi.narrative_words import _leaning  # noqa: E402


@pytest.fixture(autouse=True)
def _default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


NAME_COLUMNS = ["id", "player_id", "plot_code", "licence_number", "رقم"]


def readings(rows, name_column="id"):
    """rows readings in two groups, with a column of identifiers that run close to the number of rows."""
    return arrawi.Table(pd.DataFrame({name_column: range(rows), "grp": ["A" if i % 2 == 0 else "B" for i in range(rows)],
                                      "m": [0 if i % 2 == 0 else 100 for i in range(rows)]}), name="readings")


def ask(table, sql, text, title="T", subtitle="", answer_in="en"):
    arrawi.use(model=lambda system, message, form, step="?": {"title": title, "subtitle": subtitle, "text": text, "unit": ""})
    return table.ask("q?", sql=sql, answer_in=answer_in)


def notes(card):
    return {found["written"]: found for found in number_sources.sources(card)}


def codes(card):
    return [code_of(check) for check in card.checks]


# ---- a count of rows is a count of rows

@pytest.mark.parametrize("name_column", NAME_COLUMNS)
@pytest.mark.parametrize("rows", [137, 2000, 20000])
def test_the_number_of_rows_is_never_matched_to_cells(rows, name_column):
    table = readings(rows, name_column)
    assert table.kinds[name_column][0] == "identifier"
    written = f"{rows:,}"
    card = ask(table, f'SELECT "{name_column}", grp, m FROM readings ORDER BY 1', f"The readings come to {written} rows in all.")
    found = notes(card)[written]
    assert found["say"] == number_sources.WORDS["en"]["rows"] and found["cells"] == []
    assert "numbers" not in codes(card)


@pytest.mark.parametrize("name_column", NAME_COLUMNS)
def test_no_number_is_said_to_come_from_a_column_of_identifiers(name_column):
    table = readings(300, name_column)
    position = 0
    card = ask(table, f'SELECT "{name_column}", m FROM readings WHERE "{name_column}" BETWEEN 40 AND 70 ORDER BY 1',
               "The 31 readings shown average about 50, reading 51 holds 100 and reading 64 holds 0.")
    for written, found in notes(card).items():
        assert all(column != position for _, column in found["cells"]), written
        assert name_column not in found["say"], written


def test_a_long_result_cut_for_drawing_still_says_its_own_number_of_rows():
    card = ask(readings(20000), "SELECT id, grp, m FROM readings ORDER BY id",
               "The readings add up to 1,000,000 in total, giving an average of 50 per reading across all 20,000 rows.")
    assert len(card.result) < 20000 and card.facts["rows_before_cut"] == 20000
    found = notes(card)
    assert found["20,000"]["say"] == "The number of rows in the result."
    assert all(not entry["cells"] for entry in found.values())


def test_the_rows_of_the_table_have_their_own_words_in_both_languages():
    table = readings(300)
    sql = "SELECT grp, AVG(m) AS average FROM readings GROUP BY grp ORDER BY grp"
    card = ask(table, sql, "Across the 300 readings, group B averages 100.")
    assert notes(card)["300"]["say"] == "The number of rows in the table."
    assert notes(card)["100"]["cells"]                                  # a number the result holds is still its cell
    arabic = ask(table, sql, "متوسط المجموعة B يساوي 100 عبر 300 قراءة.", title="ع", answer_in="ar")
    assert notes(arabic)["300"]["say"] == number_sources.WORDS["ar"]["table_rows"]
    for lang in ("en", "ar"):
        assert number_sources.WORDS[lang]["rows"] != number_sources.WORDS[lang]["table_rows"]


@pytest.mark.parametrize("rows", [137, 2000, 20000])
def test_a_cell_that_holds_exactly_the_number_is_still_its_source(rows):
    card = ask(readings(rows), "SELECT COUNT(*) AS n FROM readings", f"There are {rows:,} readings.")
    found = notes(card)[f"{rows:,}"]
    assert found["cells"] == [(0, 0)] and "n" in found["say"]


def test_a_rounded_number_that_is_no_count_of_rows_is_still_matched_to_its_cell():
    table = arrawi.Table(pd.DataFrame({"area": list("abcdefghijkl"), "sales": [19850 + 7 * i for i in range(12)]}), name="t")
    card = ask(table, "SELECT area, sales FROM t ORDER BY sales DESC LIMIT 11", "The top area sold about 20,000.")
    assert notes(card)["20,000"]["cells"]


# ---- nothing that was tied before is tied to a count of rows now

def areas(rows, sales):
    return arrawi.Table(pd.DataFrame({"area": [f"a{i}" for i in range(rows)], "sales": [sales(i) for i in range(rows)]}), name="t")


@pytest.mark.parametrize("rows, written, cell", [(100, "100", 99.6), (300, "300", 298.0), (1000, "1,000", 1004.0), (10000, "10,000", 9950.0)])
def test_a_rounded_number_near_a_cell_is_its_cell_even_when_the_table_has_that_many_rows(rows, written, cell):
    card = ask(areas(rows, lambda i: cell + i), "SELECT area, sales FROM t ORDER BY sales LIMIT 3", f"Area a0 sold about {written} units.")
    found = notes(card)[written]
    assert (0, 1) in found["cells"] and all(column == 1 for _, column in found["cells"]) and "sales" in found["say"]


def test_a_number_written_with_decimals_near_a_cell_is_its_cell_in_a_result_of_that_many_rows():
    card = ask(areas(20, lambda i: 20.04 + i), "SELECT area, sales FROM t ORDER BY sales", "The lowest area sold 20.0 units.")
    assert notes(card)["20.0"]["cells"] == [(0, 1)]


def test_a_total_and_a_difference_come_before_the_rows_of_the_table():
    card = ask(areas(1000, lambda i: 250 if i < 4 else 7), "SELECT area, sales FROM t ORDER BY sales DESC LIMIT 4", "Sales came to 1,000 in all.")
    assert "total" in notes(card)["1,000"]["say"] and len(notes(card)["1,000"]["cells"]) == 4
    card = ask(areas(50, lambda i: 250 - i * 50 if i < 2 else 3), "SELECT area, sales FROM t ORDER BY sales DESC LIMIT 2", "The gap between the two is 50.")
    assert len(notes(card)["50"]["cells"]) == 2


@pytest.mark.parametrize("alias", ["number", "num", "total_number", "sales_no", "sale_key", "count_id", "الرقم"])
def test_a_column_the_query_works_out_is_a_measurement_whatever_it_is_called(alias):
    table = arrawi.Table(pd.DataFrame({"bedrooms": [0] * 80 + [1] * 50 + [2] * 50 + [3] * 50, "price": range(230)}), name="flats")
    card = ask(table, f'SELECT bedrooms, COUNT(*) AS "{alias}", SUM(price) AS "sum_{alias}" FROM flats GROUP BY bedrooms ORDER BY 2 DESC, 1',
               "Studios lead with 80 sales worth about 3,200, while each other size has 50 sales.")
    found = notes(card)
    assert card.told["name_columns"] == []
    assert found["80"]["cells"] == [(0, 1)] and found["3,200"]["cells"] == [(0, 2)] and found["50"]["cells"]


def test_an_identifier_said_in_the_words_gets_no_calculation_made_up_for_it():
    table = arrawi.Table(pd.DataFrame({"branch_code": [120, 340, 560], "sales": [900, 780, 500]}), name="b")
    card = ask(table, "SELECT branch_code, sales FROM b ORDER BY sales DESC", "Branch 120 leads with 900, then branch 340 with 780.")
    found = notes(card)
    assert card.told["name_columns"] == ["branch_code"]
    for written in ("120", "340"):
        assert found[written]["kind"] == "checked" and found[written]["cells"] == []
    assert found["900"]["cells"] == [(0, 1)] and "numbers" not in codes(card)


def test_a_long_result_that_was_not_counted_to_its_end_gives_no_count_of_rows():
    card = ask(readings(20000), "SELECT id, grp, m FROM readings ORDER BY id", "The readings come to 20,000 rows.")
    card.facts = {key: value for key, value in card.facts.items() if key != "whole_result"}
    assert notes(card)["20,000"]["say"] != number_sources.WORDS["en"]["rows"]


def test_a_card_saved_before_this_was_kept_is_tied_as_it_was(tmp_path):
    card = ask(readings(300), "SELECT id, m FROM readings WHERE id BETWEEN 40 AND 70 ORDER BY id", "Reading 51 holds 100.")
    card.told = {key: value for key, value in card.told.items() if key not in ("name_columns", "year_spans")}
    card.save(str(tmp_path / "card.json"))
    again = arrawi.Card.load(str(tmp_path / "card.json"))
    assert again.told["name_columns"] == [] and again.told["year_spans"] == {}
    assert notes(again)["51"]["cells"]


def test_a_number_the_query_or_a_name_writes_is_not_said_to_be_a_count_of_rows():
    table = areas(100, lambda i: 2.5 + 5 * i)
    card = ask(table, "SELECT area, sales FROM t WHERE sales > 100 ORDER BY sales LIMIT 3", "Three areas sold more than 100 units, from 102.5.")
    assert notes(card)["100"]["kind"] == "checked" and "rows" not in notes(card)["100"]["say"]
    roads = arrawi.Table(pd.DataFrame({"road": ["Route 66"] + [f"Road {chr(65 + i % 26)}" for i in range(65)], "units": [49.5] + [1.5] * 65}), name="r")
    card = ask(roads, "SELECT road, units FROM r ORDER BY units DESC LIMIT 2", "Route 66 carried 49.5 units.")
    assert notes(card)["66"]["kind"] == "checked" and "rows" not in notes(card)["66"]["say"]


# ---- the years a column of years covers

def rates():
    return arrawi.Table(pd.DataFrame({"gender": ["Total", "Females", "Males"] * 3, "rate": [0.5, 1.5, 0.2, 0.5, 1.4, 0.3, 0.5, 1.4, 0.2],
                                      "year": [2017] * 3 + [2018] * 3 + [2019] * 3}), name="rates")


BY_GENDER = "SELECT gender, AVG(rate) AS average_rate FROM rates GROUP BY gender ORDER BY average_rate DESC"


@pytest.mark.parametrize("period", ["2017 to 2019", "2017, 2018 and 2019", "between 2018 and 2019"])
def test_the_years_of_a_year_column_are_years_the_data_covers(period):
    table = rates()
    assert table.year_spans() == {"year": (2017, 2019)}
    card = ask(table, BY_GENDER, f"Females had the highest average rate, about 1.43, over {period}.", subtitle=f"Average rate, {period}")
    assert "numbers" not in codes(card)
    assert card.told["year_spans"] == {"year": [2017, 2019]}


@pytest.mark.parametrize("year", ["2015", "2016", "2020", "2031"])
def test_a_year_outside_the_column_is_still_looked_at(year):
    card = ask(rates(), BY_GENDER, f"Females had the highest average rate, about 1.43, from {year}.")
    assert "numbers" in codes(card)
    assert year in [str(item) for check in card.checks if code_of(check) == "numbers" for item in check.items]


def test_a_card_keeps_its_years_when_saved_and_opened_with_no_table(tmp_path):
    card = ask(rates(), BY_GENDER, "Females had the highest average rate, about 1.43, over 2017 to 2019.")
    card.save(str(tmp_path / "card.json"))
    again = arrawi.Card.load(str(tmp_path / "card.json"))
    assert again.told["year_spans"] == {"year": [2017, 2019]}
    reworded = again.reword(text="Females led with about 1.43 across 2017 to 2019.")
    assert "numbers" not in codes(reworded)


def years_and_sales():
    return arrawi.Table(pd.DataFrame({"region": ["north", "south"] * 31, "year": [1990 + i // 2 for i in range(62)],
                                      "sales": [2500 + i for i in range(62)]}), name="s")


@pytest.mark.parametrize("text", ["The north sold 2,005 units on average.", "The north sold 1,995 units.", "Sales reached 2005.5 units.",
                                  "Sales rose 2005%.", "Sales reached 2005 million."])
def test_only_a_number_written_as_a_year_is_a_year(text):
    card = ask(years_and_sales(), "SELECT region, AVG(sales) AS average FROM s GROUP BY region", text)
    assert "numbers" in codes(card)


@pytest.mark.parametrize("sql, year", [("SELECT region, sales FROM s WHERE year = 1990", "1985"), ("SELECT region, sales FROM s WHERE year = 1990", "2005"),
                                       ("SELECT region, SUM(sales) AS sales FROM s WHERE year >= 2015 GROUP BY region", "1995"),
                                       ("SELECT year, SUM(sales) AS sales FROM s WHERE year < 1993 GROUP BY year ORDER BY year", "2010")])
def test_a_query_that_uses_the_year_column_says_its_own_years(sql, year):
    card = ask(years_and_sales(), sql, f"In {year} the north sold the most.")
    assert year in [str(item) for check in card.checks if code_of(check) == "numbers" for item in check.items]


@pytest.mark.parametrize("sql", ["SELECT * FROM s ORDER BY sales DESC LIMIT 2", "SELECT s.* FROM s WHERE sales >= 2560",
                                 "SELECT region, sales FROM s WHERE COLUMNS('ye.*') >= 2015 ORDER BY sales LIMIT 2",
                                 "SELECT region, sales FROM (SELECT * FROM s) x WHERE #2 >= 2015 ORDER BY sales LIMIT 2"])
def test_a_query_that_may_use_the_year_column_without_naming_it_gets_no_years(sql):
    from arrawi.steps import covered_years
    card = ask(years_and_sales(), sql, "In 1995 the north sold the most.")
    if card.result is None:                                  # an older parser cannot read "#2", and the query is refused outright
        assert card.status != "answered"
        return
    assert covered_years(card) == []
    assert "1995" in [str(item) for check in card.checks if code_of(check) == "numbers" for item in check.items]


def test_a_query_that_cannot_be_read_gets_no_years():
    from arrawi.steps import covered_years
    card = ask(years_and_sales(), "SELECT region, AVG(sales) AS a FROM s GROUP BY region", "x")
    assert covered_years(card) == [(1990, 2020)]
    card.sql = "SELECT region, sales FROM s WHERE"
    assert covered_years(card) == []


@pytest.mark.parametrize("sql", ["SELECT region, COUNT(*) AS n, AVG(sales) AS a FROM s GROUP BY region",
                                 "SELECT region, 100.0 * COUNT(*) FILTER (WHERE sales > 2530) / COUNT(*) AS share FROM s GROUP BY region",
                                 "WITH a AS (SELECT region, sales FROM s) SELECT region, SUM(sales) AS total FROM a GROUP BY region"])
def test_a_query_that_names_its_columns_and_leaves_the_years_alone_covers_all_of_them(sql):
    card = ask(years_and_sales(), sql, "From 1990 to 2020 the two regions were close.")
    assert "numbers" not in codes(card)


@pytest.mark.parametrize("written, cell", [("2000", 1998), ("1990", 1986), ("2100", 2096), ("2020", 2019)])
def test_a_rounded_quantity_of_four_digits_keeps_its_allowance(written, cell):
    table = arrawi.Table(pd.DataFrame({"area": list("abc"), "units": [cell, 310, 45]}), name="u")
    for text in (f"Area a sold about {written} units.", f"باعت المنطقة a نحو {written} وحدة."):
        card = ask(table, "SELECT area, units FROM u ORDER BY units DESC", text, answer_in="ar" if text[0] > "z" else "en", title="ع" if text[0] > "z" else "T")
        assert "numbers" not in codes(card), text
        assert notes(card)[written]["cells"] == [(0, 1)]


def test_a_documented_year_column_with_odd_values_lets_no_other_number_through():
    table = arrawi.Table(pd.DataFrame({"built": [0, 1985, 2001, 9999, 2010], "price": [100.5, 200.5, 300.5, 400.5, 500.5]}), name="h",
                         documentation={"built": {"dataType": "year"}})
    card = ask(table, "SELECT AVG(price) AS p FROM h", "The average price is 300.5, compared with 777 and 4321 and 8,500 elsewhere.")
    assert [str(item) for check in card.checks if code_of(check) == "numbers" for item in check.items] == ["777", "4321", "8,500"]


@pytest.mark.parametrize("spans", [{"year": ["2017", "2019"]}, {"year": [2017.5, 2019]}, {"year": [2019]}, {"year": None}, [2017, 2019],
                                   {"year": [1, 10 ** 12]}, {"year": [2019, 2017]}, {"year": [True, 2019]}, None])
def test_a_saved_file_with_a_broken_record_of_years_is_read_without_it(tmp_path, spans):
    import json
    card = ask(rates(), BY_GENDER, "Females had the highest average rate, about 1.43.")
    card.save(str(tmp_path / "card.json"))
    saved = json.load(open(tmp_path / "card.json", encoding="utf-8"))
    saved["told"]["year_spans"] = spans
    json.dump(saved, open(tmp_path / "card.json", "w", encoding="utf-8"))
    again = arrawi.Card.load(str(tmp_path / "card.json"))
    reworded = again.reword(text="Females averaged about 1.43, and 777 elsewhere.")
    assert [str(item) for check in reworded.checks if code_of(check) == "numbers" for item in check.items] == ["777"]


def test_a_number_column_that_is_not_a_year_gives_no_years():
    table = arrawi.Table(pd.DataFrame({"area": list("abc"), "sales": [2017, 2018, 2019]}), name="t")
    assert table.year_spans() == {}
    card = ask(table, "SELECT area, sales FROM t WHERE area = 'a'", "Area a sold 2,017, as it did in 2018.")
    assert "numbers" in codes(card)


# ---- a number said with its sign

@pytest.mark.parametrize("title, text", [
    ("Female unemployment rate fell 6.7% between 2017 and 2019", "The rate fell from 1.5% to 1.4%, a change of about -6.7%."),
    ("Sales changed by -6.7%", "Sales fell by 6.7% over the year."),
    ("انخفض المعدل بنحو 6.7%", "انخفض المعدل من 1.5% إلى 1.4%، أي بنسبة تغير نحو -6.7%."),
])
def test_a_fall_said_with_or_without_its_minus_is_the_same_number(title, text):
    assert _leaning(title, text) == []


@pytest.mark.parametrize("text", ["Sales fell sharply over the year.", "Sales changed by 8.9%.", "Sales changed by -8.9%."])
def test_a_text_without_the_titles_number_still_leans_on_it(text):
    assert _leaning("Sales fell 6.7%", text) == ["6.7%"]


# ---- names stay as the result writes them

def test_the_writer_and_the_narrator_are_told_to_keep_names_in_their_own_letters():
    for told in (prompts.WRITER, narrative_words.NARRATOR):
        assert "Never respell it in another alphabet" in " ".join(told.split())
    assert "same name in the answer language" in prompts.WRITER
