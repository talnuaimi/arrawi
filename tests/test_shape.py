"""The shape of a table, told to the model: empty rows, what one row is, names written more than one way; and the
writer may name a currency only when the data gives it. Each test is a case where a true number got a wrong meaning.

Small made-up tables and a stand-in function instead of a model: no key, no network."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi.checks import currencies_in, unsourced_currencies  # noqa: E402
from arrawi.shape import describe_lines, one_spelling, shape  # noqa: E402


class StandIn:
    """Gives the query it was made with and, one after another, the words it was made with; keeps what it was sent."""
    name = "stand-in replies"

    def __init__(self, sql, words):
        self.sql, self.words, self.sent = sql, list(words), []

    def __call__(self, system, message, schema, step=None):
        self.sent.append((step, message))
        if step == "analyst":
            return {"possible": True, "outline": ["plan"], "sql": self.sql, "task": None}
        title, text = self.words.pop(0) if len(self.words) > 1 else self.words[0]
        return {"title": title, "subtitle": "", "text": text, "highlight": None, "unit": None}

    def messages(self, step):
        return [m for s, m in self.sent if s == step]


@pytest.fixture(autouse=True)
def default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def with_empty_rows():
    filled = pd.DataFrame({"name": [f"P{i}" for i in range(8)], "type2": ["Fire", None, "Water", None, "Grass", "Fire", None, None]})
    empty = pd.DataFrame({"name": [None] * 2, "type2": [None] * 2})
    return pd.concat([filled, empty], ignore_index=True)


def hourly():
    hours = np.repeat(np.arange(1, 7), 3)
    return pd.DataFrame({"hour_id": hours, "incident_type": ["Crash", "Breakdown", "Hazard"] * 6,
                         "incidents": [5, 2, 1, 6, 3, 0, 4, 2, 2, 7, 1, 1, 3, 3, 0, 5, 2, 1]})


def test_empty_rows_are_counted_and_told_to_both_steps():
    table = arrawi.Table(with_empty_rows())
    found = shape(table)
    assert found["empty_rows"] == 2 and found["rows_with_data"] == 8
    assert "2 of the 10 rows are empty in every column, so 8 rows hold data" in table.describe()
    model = StandIn("SELECT COUNT(type2) AS value FROM data", [("4 of the 8 have a second type", "That is 50% of the 8.")])
    arrawi.use(model=model)
    card = table.ask("How many have a second type?")
    assert "2 of these rows are empty in every column (8 rows hold data)" in model.messages("writer")[0]
    assert not [c for c in card.checks if getattr(c, "code", None) == "numbers"]        # 8 and a share of 8 tie to the table


def test_a_table_with_no_empty_rows_says_nothing_about_them():
    table = arrawi.Table(hourly())
    assert shape(table)["empty_rows"] == 0 and "empty in every column" not in table.describe()


def test_one_row_per_pair_is_found_and_said():
    table = arrawi.Table(hourly())
    found = shape(table)
    assert found["key"] == ["hour_id", "incident_type"] and found["per_value"] == {"column": "hour_id", "rows": 3.0}
    lines = " ".join(describe_lines(table))
    assert "One row is one pair of hour_id and incident_type" in lines and "one row is not one hour_id" in lines
    model = StandIn("SELECT MEDIAN(incidents) AS value FROM data", [("Median 2", "The median is 2.")])
    arrawi.use(model=model)
    table.ask("What is the median number of incidents per hour?")
    assert "One row of the table is one pair of hour_id and incident_type, so a row is not one hour_id." in model.messages("writer")[0]


def test_an_id_on_every_row_is_said_and_a_count_that_differs_by_chance_is_not_an_id():
    frame = pd.DataFrame({"book_id": [10, 11, 12, 13], "pop": [101, 202, 303, 404], "lang": ["ar", "en", "ar", "en"]})
    found = shape(arrawi.Table(frame))
    assert found["key"] == ["book_id"]
    found = shape(arrawi.Table(frame.drop(columns="book_id")))
    assert found["key"] is None                   # pop differs on every row, but a count is not what a row is


def test_an_almost_unique_number_column_says_how_many_values_repeat():
    numbers = [f"T{i}" for i in range(300)] + ["T1", "T2"]
    frame = pd.DataFrame({"transaction_number": numbers, "price": np.arange(302) * 10.5})
    table = arrawi.Table(frame)
    assert shape(table)["near_key"] == {"column": "transaction_number", "repeated": 2, "values": 2}
    assert "2 of its values appear on more than one row" in table.describe()


def test_names_written_more_than_one_way_are_flagged_on_their_column():
    frame = pd.DataFrame({"area": ["BUSINESS BAY"] * 5 + ["Business Bay"] * 2 + ["Marina", " Marina", "JVC"], "price": range(10)})
    table = arrawi.Table(frame)
    found = shape(table)["spellings"]["area"]
    assert found["names"] == 2
    text = table.describe()
    assert "2 names are written in more than one way" in text and "'BUSINESS BAY' / 'Business Bay'" in text
    advice = one_spelling('"area"')                            # the advice is the expression the finding was made with
    assert advice in text
    assert table.connection.execute(f"SELECT COUNT(DISTINCT {advice}) FROM {table.quoted_name}").fetchone()[0] == 3


def test_stats_off_sends_no_shape():
    model = StandIn("SELECT COUNT(*) AS value FROM data", [("Ten rows", "There are 10 rows.")])
    arrawi.use(model=model)
    table = arrawi.Table(with_empty_rows())
    card = table.ask("How many rows?", stats=False)
    sent = model.messages("analyst")[0] + model.messages("writer")[0]
    assert "empty in every column" not in sent and "hold data" not in sent
    assert not any("shape" in item for item in card.context["sent"]["analyst"] + card.context["sent"]["writer"])


def test_currency_words_are_read_in_english_and_arabic():
    def codes(text):
        return set().union(*currencies_in(text).values()) if currencies_in(text) else set()
    assert codes("Median price is AED 470,000") == {"AED"}
    assert "SAR" in codes("متوسط السعر 470,000 ريال") and "SAR" in codes("بالريال السعودي")
    assert codes("$19.7 billion") == {"USD"}
    assert codes("amount_aed") == {"AED"}
    assert codes("the average reading") == set() and codes("shared areas") == set()


def test_a_currency_the_data_does_not_give_is_sent_back_and_dropped():
    frame = pd.DataFrame({"city": ["Riyadh", "Jeddah"], "price": [470000.0, 520000.0]})
    documentation = {"price": {"description": "Sale price", "notes": "بالريال السعودي"}}
    model = StandIn("SELECT city, price FROM data ORDER BY price DESC",
                    [("Jeddah leads at AED 520,000", "Jeddah is AED 520,000 and Riyadh AED 470,000."),
                     ("Jeddah leads at 520,000 riyals", "Jeddah is 520,000 riyals and Riyadh 470,000.")])
    arrawi.use(model=model)
    card = arrawi.Table(frame, documentation=documentation).ask("Which city has the highest price?")
    writer = model.messages("writer")
    assert len(writer) == 2 and "Currency not in the data: AED" in writer[1]
    assert card.title == "Jeddah leads at 520,000 riyals" and not [c for c in card.checks if c.startswith("Currency")]


def test_a_currency_in_a_column_name_or_the_question_is_allowed():
    assert unsourced_currencies("AED 1.2 million", "amount_aed")[0] == []
    assert unsourced_currencies("$5 million", "What is the total gross in dollars?")[0] == []
    assert unsourced_currencies("AED 1.2 million", "price Sale price")[0] == ["AED"]


def test_a_currency_still_named_after_the_retry_is_kept_on_the_card_for_the_author():
    frame = pd.DataFrame({"film": ["A", "B"], "gross": [19.7e9, 18.7e9]})
    model = StandIn("SELECT film, gross FROM data ORDER BY gross DESC", [("A leads with $19.7 billion", "A has $19.7 billion.")])
    arrawi.use(model=model)
    card = arrawi.Table(frame).ask("Which film grossed most?")
    assert [c for c in card.checks if c.startswith("Currency not in the data: $. The data names no currency")]
