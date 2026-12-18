"""Every different value of a column of categories is told to a model (with stats on), up to a limit the author sets."""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import table as table_module  # noqa: E402


@pytest.fixture(autouse=True)
def default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def frame(areas=25, rows=500, long=False):
    name = (lambda i: f"Area {i:03d}" + (" with a very long name that goes on and on " * 3 if long and i == 0 else ""))
    return pd.DataFrame({"area": [name(i % areas) for i in range(rows)], "kind": [["flat", "villa", "shop"][i % 3] for i in range(rows)],
                         "ref": [f"R{i:05d}" for i in range(rows)], "price": range(rows)})


def line_of(table, column, **switches):
    text = table.describe(**switches)
    return text.split(f"- {column} (")[1].split("\n- ")[0]


@pytest.mark.parametrize("areas", [3, 11, 25, 40, 41, 120, 200])
def test_every_value_of_a_column_of_categories_is_told_with_its_count(areas):
    data = frame(areas=areas, rows=1000)
    line = line_of(arrawi.Table(data, name="t"), "area")
    counts = data["area"].value_counts()
    assert "values: " in line and "most common" not in line and "..." not in line
    for value, count in counts.items():
        assert f"'{value}' ({count:,})" in line
    assert line.count("'Area ") == areas


def test_a_column_with_more_values_than_the_limit_gets_its_most_common_only():
    line = line_of(arrawi.Table(frame(areas=201, rows=2000), name="t"), "area")
    assert "values: " not in line and "most common: " in line and line.count("'Area ") == 5


@pytest.mark.parametrize("limit, listed", [(0, False), (10, False), (24, False), (25, True), (500, True)])
def test_the_limit_is_the_authors_to_set(limit, listed):
    line = line_of(arrawi.Table(frame(areas=25), name="t", max_unique_values=limit), "area")
    assert ("values: " in line and line.count("'Area ") == 25) is listed
    if not listed:
        assert line.count("'Area ") == 5


def test_zero_lists_no_column_in_full_even_a_small_one():
    table = arrawi.Table(frame(), name="t", max_unique_values=0)
    assert table.listed_values() == {} and "values: " not in table.describe()


@pytest.mark.parametrize("wrong", [-1, 2.5, "200", None, True])
def test_a_limit_that_is_not_a_whole_number_is_refused_in_plain_words(wrong):
    with pytest.raises(arrawi.ArrawiProblem, match="max_unique_values is a whole number"):
        arrawi.Table(frame(), name="t", max_unique_values=wrong)


def test_a_column_different_on_nearly_every_row_is_not_a_list_of_categories():
    table = arrawi.Table(frame(rows=500), name="t")
    assert "ref" not in table.listed_values()
    assert "R00000" not in table.describe()                       # the rows' own references are never sent


def test_a_short_table_of_names_is_listed_whole():
    data = pd.DataFrame({"branch": [f"Branch {i}" for i in range(12)], "sales": range(12)})
    line = line_of(arrawi.Table(data, name="t"), "branch")
    assert line.count("'Branch ") == 12 and "..." not in line


def test_a_column_with_a_value_too_long_to_give_whole_is_not_listed_so_no_cut_value_looks_like_a_real_one():
    table = arrawi.Table(frame(areas=25, long=True), name="t")
    line = line_of(table, "area")
    assert "area" not in table.listed_values()
    assert line.count("'Area ") == 10 and line.rstrip().endswith(" ...")        # the short line as before, marked as not whole
    assert "' ...' (" not in line and "g ...' (20)" in line                       # the cut value shows that it is cut


@pytest.mark.parametrize("made", ["email", "phone", "note"])
def test_a_mostly_empty_column_with_a_value_a_row_is_not_a_list_of_categories(made):
    value = {"email": lambda i: f"user{i}@example.com", "phone": lambda i: f"+971 50 {i:07d}", "note": lambda i: f"called back about item {i}"}[made]
    data = pd.DataFrame({made: [value(i) if i < 150 else None for i in range(1000)], "group": ["a", "b"] * 500})
    table = arrawi.Table(data, name="t")
    assert made not in table.listed_values() and "group" in table.listed_values()
    assert table.describe().count(value(0)[:4]) <= 5


@pytest.mark.parametrize("different, rows, listed", [(200, 225, False), (41, 46, False), (41, 82, True), (180, 1000, True), (100, 199, False)])
def test_a_column_is_a_list_of_categories_when_its_values_are_on_two_filled_rows_each_or_more(different, rows, listed):
    data = pd.DataFrame({"name": [f"Name {i % different}" for i in range(rows)], "n": range(rows)})
    assert ("name" in arrawi.Table(data, name="t").listed_values()) is listed


def test_a_value_that_runs_over_a_line_keeps_its_column_out_of_the_whole_list():
    data = pd.DataFrame({"s": ["first\n- made_up (number)", "second"] * 300, "n": range(600)})
    assert "s" not in arrawi.Table(data, name="t").listed_values()


def test_the_limit_may_come_as_a_numpy_whole_number():
    import numpy as np
    assert arrawi.Table(frame(), name="t", max_unique_values=np.int64(30)).max_unique_values == 30


def test_the_model_call_that_writes_the_query_is_told_which_lists_are_whole():
    from arrawi import prompts
    assert "values:" in prompts.ANALYST and "most common:" in prompts.ANALYST


def test_values_are_sent_only_with_stats_on():
    table = arrawi.Table(frame(), name="t")
    for documentation in (True, False):
        assert "Area 0" not in table.describe(stats=False, documentation=documentation)
        assert "Area 024" in table.describe(stats=True, documentation=documentation)


def test_all_the_listed_columns_together_stay_within_the_tables_share_and_the_shortest_lists_come_first():
    data = pd.DataFrame({f"c{k}": [f"c{k} value {i % 150}" for i in range(2000)] for k in range(9)})
    data["small"] = [["a", "b"][i % 2] for i in range(2000)]
    table = arrawi.Table(data, name="t")
    listed = table.listed_values()
    assert "small" in listed
    assert sum(len(v) for v in listed.values()) <= table.max_unique_values * table_module.VALUES_IN_ALL
    assert len(listed) == 1 + 6                                   # 2 + 6 x 150 fit in 1,000; a seventh would not
    left = [c for c in data.columns if c not in listed]
    for column in left:
        assert "most common: " in line_of(table, column)


def test_empty_cells_are_not_a_value_and_values_keep_their_spelling():
    data = pd.DataFrame({"status": ["Active", "active ", None, "Under construction", "O'Neil & Sons"] * 20, "n": range(100)})
    table = arrawi.Table(data, name="t")
    values = [v for v, _ in table.listed_values()["status"]]
    assert sorted(values) == sorted(["Active", "active ", "Under construction", "O'Neil & Sons"])


def test_an_ask_sends_the_whole_list_to_the_model_call_that_writes_the_query():
    seen = []

    def model(system, message, form, step=None):
        seen.append(message)
        raise RuntimeError("stop here")
    table = arrawi.Table(frame(areas=60, rows=1200), name="t")
    arrawi.use(model=model)
    try:
        table.ask("How many sales in Area 059?")
    except Exception:
        pass
    assert seen and "'Area 059' (20)" in seen[0]
