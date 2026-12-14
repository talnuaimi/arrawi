"""The word lists live in one file, arrawi/words.yaml, and nowhere else in the code."""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from arrawi import checks, words  # noqa: E402
from arrawi.charts.columns import calendar_order, column_type  # noqa: E402

import pandas as pd  # noqa: E402

PACKAGE = os.path.join(os.path.dirname(HERE), "arrawi")


def test_no_module_spells_out_a_word_list_of_its_own():
    """One word from each list. Found in a .py file, a list has crept back into the code."""
    marks = re.compile(r"riyal|يناير|تراجع|\bpct\b|shortfall|postcode|حوالي\"|\"قرابة|\"ملايين|\"varchar")
    found = [f"{os.path.relpath(path, PACKAGE)}:{number}" for path in glob.glob(os.path.join(PACKAGE, "**", "*.py"), recursive=True)
             for number, line in enumerate(open(path, encoding="utf-8"), 1) if marks.search(line)]
    assert found == []


def test_a_column_name_is_read_one_word_at_a_time():
    assert words.words_of("saleYear") == ["sale", "year"] and words.words_of("Sale Year") == ["sale", "year"]
    assert words.column_says("sale_year", "year") and words.column_says("Years", "year") and words.column_says("السنة", "year")
    assert not words.column_says("yearly_bonus", "year")
    assert words.column_says("growth_rate", "share") and words.column_says("share %", "share") and words.column_says("x%", "share")
    assert not words.column_says("moderate", "share") and not words.column_says("generated", "share")     # rate inside another word
    assert words.column_says("licence_no", "identifier") and words.column_says("id_card", "identifier")
    assert not words.column_says("number_of_rooms", "identifier")
    assert words.column_says("خط العرض", "latitude") and words.column_says("LNG", "longitude")


def test_the_lists_in_the_file_are_the_ones_the_checks_use():
    assert checks.currencies_in("1,200 dirhams")["dirhams"] == {"AED", "MAD"}
    assert words.FALL.search("sales dropped by 120") and words.FALL.search("تراجعت المبيعات") and not words.FALL.search("sales rose")
    assert [n[1] for n in checks.numbers_in("JOD1,200 and 3 million")] == [1200.0, 3000000.0]     # every code in the file may sit against a number
    assert calendar_order(["March", "January"]) == ["January", "March"] and calendar_order(["آذار", "شباط"]) == ["شباط", "آذار"]


def test_a_documented_data_type_is_read_from_the_file_too():
    assert [words.data_type(w) for w in ("Year", "timestamp", "BIGINT", "category", "نسبة", "خط العرض", "banana")] == \
        ["year", "date", "number", "text", "percentage", "latitude", None]
    frame = pd.DataFrame({"period": [2019, 2020], "n": [1, 2]})
    assert column_type(frame, "period") == "N" and column_type(frame, "period", {"period": {"dataType": "year"}}) == "T"
