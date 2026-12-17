"""Two queries that give the same rows are read the same way.

A column of the table stays what it is (an identifier, a year, the column a query groups by) however the query
hands it on: through a WITH or a query in FROM, under another name, retyped by a CAST, beside a JOIN that only
filters. Each case is one table, several spellings of one query, a claim the result supports and one it does not.
Every spelling must give the same rows, accept the first claim, flag the second, ask the writer the same number of
times and tie the numbers to the same cells.

Small made-up tables and a stand-in function instead of a model: no key, no network."""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import lineage, number_sources  # noqa: E402
from arrawi.checks import code_of  # noqa: E402


@pytest.fixture(autouse=True)
def default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def observe(frame, sql, claim):
    calls = []

    def reply(system, message, form, step=None):
        calls.append(step)
        return {"title": "Results", "subtitle": "", "text": claim, "unit": ""}
    table = arrawi.Table(pd.DataFrame(frame), name="t")
    card = table.ask("What happened?", sql=sql, chart_type="table", answer_in="en", model=reply)
    assert card.status == "answered", (card.status, card.reason, sql)
    flagged = sorted(str(v) for check in card.checks if code_of(check) == "numbers" for v in check.items)
    notes = [(note["written"], note["kind"], sorted(tuple(cell) for cell in note["cells"])) for note in number_sources.sources(card)]
    rows = [tuple(row) for row in card.result.itertuples(index=False, name=None)]
    return {"rows": rows, "flagged": flagged, "calls": len(calls), "notes": notes}


CUSTOMERS = {"customer_id": [100, 100, 300, 300], "region": ["A", "B", "A", "B"], "v": [7] * 4}
BY_BOTH = "SELECT customer_id, region, SUM(v) AS revenue FROM t GROUP BY customer_id, region"
BY_ONE = "SELECT customer_id, SUM(v) AS revenue FROM t GROUP BY customer_id"
AMOUNTS = {"region": ["a", "b", "c"], "number": [10, 25, 10]}
KEEP = "SELECT region FROM t WHERE region <> 'c' GROUP BY region"
BRANCHES = {"id": [120, 340], "sales": [900, 780]}
CODES = {"id": ["12345", "67890"], "sales": [900, 780]}
YEARS = {"year": [2017, 2018, 2019], "units": [18, 21, 24]}
DAYS = {"day": pd.to_datetime(["2019-01-01", "2019-06-01"]), "units": [18, 24]}
STATUS = {"status": ["A"] * 60 + ["P"] * 30 + ["R"] * 10}

# (name, table, the spellings of one query, a claim the rows support, a claim they do not)
CASES = [
    ("grouped by two columns", CUSTOMERS,
     [BY_BOTH + " ORDER BY 1, 2",
      f"WITH g AS ({BY_BOTH}) SELECT customer_id, region, revenue FROM g ORDER BY 1, 2",
      f"SELECT * FROM ({BY_BOTH}) AS g ORDER BY 1, 2",
      "SELECT customer_id, region, SUM(v) AS revenue FROM t GROUP BY 1, 2 ORDER BY 1, 2",
      "SELECT customer_id, region, SUM(v) AS revenue FROM t GROUP BY ALL ORDER BY 1, 2",
      f"WITH g AS ({BY_BOTH}), h AS (SELECT * FROM g) SELECT customer_id, region, revenue FROM h ORDER BY 1, 2",
      f"SELECT g.customer_id, g.region, g.revenue FROM ({BY_BOTH}) AS g WHERE g.revenue > 0 ORDER BY 1, 2",
      f"SELECT CAST(customer_id AS BIGINT) AS customer_id, region, revenue FROM ({BY_BOTH}) AS g ORDER BY 1, 2"],
     "Revenue per customer and region was 7.", "Revenue rose by 200%."),
    ("grouped by two columns, the gap between two ids", CUSTOMERS,
     [BY_BOTH + " ORDER BY 1, 2", f"WITH g AS ({BY_BOTH}) SELECT * FROM g ORDER BY 1, 2", f"SELECT * FROM ({BY_BOTH}) ORDER BY 1, 2"],
     "Customer 300 had revenue of 7 in each region.", "The gap between the customers is 200."),
    ("one row of a grouped query", CUSTOMERS,
     [BY_ONE + " ORDER BY customer_id LIMIT 1", f"WITH g AS ({BY_ONE}) SELECT customer_id, revenue FROM g ORDER BY customer_id LIMIT 1",
      f"SELECT * FROM ({BY_ONE}) ORDER BY customer_id LIMIT 1", f"SELECT customer_id AS customer_id, revenue FROM ({BY_ONE}) AS g ORDER BY 1 LIMIT 1"],
     "Revenue was 14.", "Revenue was 86."),
    ("a grouped query that only filters", AMOUNTS,
     [f"SELECT region, number FROM t WHERE region IN ({KEEP}) ORDER BY 1",
      f"SELECT t.region, t.number FROM t SEMI JOIN ({KEEP}) s USING (region) ORDER BY 1",
      "SELECT t.region, t.number FROM t ANTI JOIN (SELECT region FROM t WHERE region = 'c' GROUP BY region) s USING (region) ORDER BY 1",
      f"SELECT t.region, t.number FROM t INNER JOIN ({KEEP}) s USING (region) ORDER BY 1",
      f"WITH s AS ({KEEP}) SELECT t.region, t.number FROM t JOIN s ON t.region = s.region ORDER BY 1",
      f"SELECT region, number FROM t WHERE EXISTS (SELECT 1 FROM ({KEEP}) s WHERE s.region = t.region) ORDER BY 1",
      "SELECT region, number FROM t WHERE region <> 'c' ORDER BY 1"],
     "The two regions have 35 in total.", "The two regions have 47 in total."),
    ("two columns under one name", BRANCHES,
     ["WITH g AS (SELECT id, sales FROM t) SELECT sales AS choice, id AS choice FROM g ORDER BY 1 DESC",
      "WITH g AS (SELECT * FROM t) SELECT sales AS choice, id AS choice FROM g ORDER BY 1 DESC",
      "SELECT sales AS choice, id AS choice FROM t ORDER BY 1 DESC",
      "SELECT sales AS choice, id AS choice FROM (SELECT * FROM (SELECT * FROM t)) ORDER BY 1 DESC"],
     "Sales totalled 1,680.", "Sales totalled 460."),
    ("a code kept as text under another name", CODES,
     ["SELECT id, sales FROM t ORDER BY 2 DESC", "SELECT id AS label, sales FROM t ORDER BY 2 DESC",
      "WITH g AS (SELECT id AS branch, sales FROM t) SELECT branch AS label, sales FROM g ORDER BY 2 DESC",
      "SELECT CAST(id AS VARCHAR) AS label, sales FROM t ORDER BY 2 DESC"],
     "The first branch code is 12345.", "The first branch code is 12,300."),
    ("a year retyped or renamed", YEARS,
     ["SELECT year, units FROM t ORDER BY 1 DESC LIMIT 1", "SELECT CAST(year AS BIGINT) AS year, units FROM t ORDER BY 1 DESC LIMIT 1",
      "SELECT year::INTEGER AS year, units FROM t ORDER BY 1 DESC LIMIT 1", "SELECT TRY_CAST(year AS BIGINT) AS y, units FROM t ORDER BY 1 DESC LIMIT 1",
      "SELECT year AS period, units FROM t ORDER BY 1 DESC LIMIT 1", "WITH g AS (SELECT year AS y, units FROM t) SELECT y AS period, units FROM g ORDER BY 1 DESC LIMIT 1",
      "SELECT (year) AS year, units FROM t ORDER BY 1 DESC LIMIT 1"],
     "In 2019, sales reached 24.", "In 2020, sales reached 24."),
    ("the latest year picked by the query", YEARS,
     ["SELECT MAX(year) AS latest, MAX(units) AS units FROM t", "SELECT year AS latest, units FROM t ORDER BY year DESC LIMIT 1",
      "WITH g AS (SELECT MAX(year) AS latest, MAX(units) AS units FROM t) SELECT * FROM g"],
     "In 2019, sales reached 24.", "In 2020, sales reached 24."),
    ("the year of a date", DAYS,
     ["SELECT YEAR(day) AS year, SUM(units) AS sales FROM t GROUP BY 1", "SELECT EXTRACT(YEAR FROM day) AS year, SUM(units) AS sales FROM t GROUP BY 1",
      "SELECT date_part('year', day) AS year, SUM(units) AS sales FROM t GROUP BY 1", "SELECT YEAR(day) AS y, SUM(units) AS sales FROM t GROUP BY 1",
      "WITH g AS (SELECT YEAR(day) AS y, units FROM t) SELECT y AS period, SUM(units) AS sales FROM g GROUP BY y",
      "SELECT CAST(EXTRACT(YEAR FROM day) AS INTEGER) AS year, SUM(units) AS sales FROM t GROUP BY 1"],
     "In 2019, sales reached 42.", "In 2020, sales reached 42."),
    ("one value written as a list", STATUS,
     ["SELECT COUNT(*) AS n FROM t WHERE status = 'R'", "SELECT COUNT(*) AS n FROM t WHERE status IN ('R')",
      "WITH r AS (SELECT * FROM t WHERE status = 'R') SELECT COUNT(*) AS n FROM r"],
     "There were 10 rejected applications.", "There were 17 rejected applications."),
    # queries of several sides (UNION), DISTINCT, a CAST where the column is chosen, a join that repeats no row
    ("a count named like an identifier, from two sides", {"region": ["n"] * 4 + ["s"] * 4, "number": list(range(5001, 5009))},
     ["SELECT region, COUNT(*) AS number FROM t GROUP BY region ORDER BY region",
      "SELECT region, COUNT(*) AS number FROM t GROUP BY region UNION ALL SELECT region, COUNT(*) FROM t WHERE FALSE GROUP BY region ORDER BY region",
      "SELECT region, COUNT(*) AS number FROM t WHERE region = 'n' GROUP BY region UNION ALL SELECT region, COUNT(*) FROM t WHERE region = 's' GROUP BY region ORDER BY region",
      "(SELECT region, COUNT(*) AS number FROM t GROUP BY region ORDER BY region)",
      "SELECT region, COUNT(*) AS number FROM t GROUP BY region EXCEPT SELECT region, 0 FROM t ORDER BY region"],
     "North is 50% of the total of 8.", "North is 70% of the total."),
    ("a total named like an identifier or a year, from two sides", {"id": [120, 340, 560], "sales": [900, 780, 100], "year": [2017, 2018, 2019]},
     ["SELECT * FROM (SELECT SUM(sales) + 239 AS year, SUM(sales) AS id FROM t UNION ALL SELECT SUM(sales), SUM(sales) + 239 FROM t) ORDER BY 1",
      "SELECT SUM(sales) + 239 AS year, SUM(sales) AS id FROM t UNION ALL SELECT SUM(sales), SUM(sales) + 239 FROM t ORDER BY 1",
      "WITH u AS (SELECT SUM(sales) + 239 AS year, SUM(sales) AS id FROM t UNION ALL SELECT SUM(sales), SUM(sales) + 239 FROM t) SELECT year, id FROM u ORDER BY 1"],
     "The totals were 2,019 and 1,780, roughly 2020 and 1,800.", "The totals were 3,500 and 1,780."),
    ("an identifier read through two sides", {"region": ["n", "n", "s", "s"], "number": [5002, 5001, 5006, 5008], "amount": [2000, 5, 3000, 4000]},
     ["SELECT number, amount FROM t WHERE amount > 1000 ORDER BY number",
      "SELECT number, amount FROM t WHERE amount > 1000 AND region = 'n' UNION ALL SELECT number, amount FROM t WHERE amount > 1000 AND region = 's' ORDER BY number",
      "SELECT * FROM (SELECT number, amount FROM t WHERE amount > 1000 AND region = 'n' UNION ALL SELECT number, amount FROM t WHERE amount > 1000 AND region = 's') ORDER BY number",
      "WITH u AS (SELECT number, amount FROM t WHERE amount > 1000 AND region = 'n' UNION ALL SELECT number, amount FROM t WHERE amount > 1000 AND region = 's') SELECT number, amount FROM u ORDER BY number",
      "WITH u AS (SELECT number AS ref, amount FROM t WHERE amount > 1000 AND region = 'n' UNION SELECT CAST(number AS BIGINT), amount FROM t WHERE amount > 1000 AND region = 's') SELECT ref AS number, amount FROM u ORDER BY 1"],
     "The largest amount was 4,000.", "The gap between the two is 6."),
    ("groups of an identifier, however the grouping is written", {"number": [120, 130, 120, 150, 170, 130], "sales": [5, 6, 7, 8, 9, 10]},
     ["SELECT number, SUM(sales) AS s FROM t GROUP BY number ORDER BY 1",
      "SELECT CAST(number AS BIGINT) AS number, SUM(sales) AS s FROM t GROUP BY number ORDER BY 1",
      "SELECT (number) AS number, SUM(sales) AS s FROM t GROUP BY t.number ORDER BY 1",
      "SELECT number::BIGINT AS number, SUM(sales) AS s FROM t GROUP BY CAST(number AS BIGINT) ORDER BY 1",
      "WITH g AS (SELECT CAST(number AS BIGINT) AS number, SUM(sales) AS s FROM t GROUP BY number) SELECT * FROM g ORDER BY 1",
      "SELECT a.number, b.s FROM (SELECT DISTINCT number FROM t) a JOIN (SELECT number, SUM(sales) AS s FROM t GROUP BY number) b ON a.number = b.number ORDER BY 1",
      "SELECT a.number, b.s FROM (SELECT DISTINCT ON (number) number FROM t) a JOIN (SELECT number, SUM(sales) AS s FROM t GROUP BY number) b USING (number) ORDER BY 1"],
     "The largest total was 16.", "The spread between the numbers is 50."),
    ("groups of two columns beside a join that repeats no row", CUSTOMERS,
     [BY_BOTH + " ORDER BY 1, 2",
      f"SELECT a.customer_id, a.region, a.revenue FROM ({BY_BOTH}) a CROSS JOIN (SELECT 1 AS one) b ORDER BY 1, 2",
      f"SELECT a.customer_id, a.region, a.revenue FROM ({BY_BOTH}) a LEFT JOIN (SELECT 1 AS one) b ON TRUE ORDER BY 1, 2",
      f"SELECT a.customer_id, a.region, a.revenue FROM ({BY_BOTH}) a, (SELECT 1 AS one) b ORDER BY 1, 2",
      f"SELECT a.customer_id, a.region, a.revenue FROM ({BY_BOTH}) a JOIN ({BY_BOTH}) b ON a.customer_id = b.customer_id AND a.region = b.region ORDER BY 1, 2"],
     "Revenue per customer and region was 7.", "The gap between the customers is 200."),
    ("every column taken with a star, from two sides", BRANCHES,
     ["SELECT id, sales FROM t WHERE id < 200 UNION ALL SELECT id, sales FROM t WHERE id >= 200 ORDER BY 1",
      "SELECT * FROM t WHERE id < 200 UNION ALL SELECT * FROM t WHERE id >= 200 ORDER BY 1",
      "SELECT * FROM t WHERE id < 200 UNION ALL SELECT id, sales FROM t WHERE id >= 200 ORDER BY 1",
      "SELECT t.* FROM t WHERE id < 200 UNION ALL SELECT * FROM (SELECT * FROM t) AS u WHERE id >= 200 ORDER BY 1",
      "WITH u AS (SELECT * FROM t WHERE id < 200 UNION ALL SELECT * FROM t WHERE id >= 200) SELECT * FROM u ORDER BY 1",
      "(SELECT * FROM t WHERE id < 200 UNION ALL SELECT * FROM t WHERE id >= 200 ORDER BY 1)"],
     "Revenue was 1,680.", "Revenue was 460."),
    ("a year taken with a star, from two sides", {"year": [2019, 2019], "units": [18, 24]},
     ["SELECT year, units FROM t WHERE units < 20 UNION ALL SELECT year, units FROM t WHERE units >= 20 ORDER BY 2",
      "SELECT * FROM t WHERE units < 20 UNION ALL SELECT * FROM t WHERE units >= 20 ORDER BY 2",
      "SELECT * FROM (SELECT * FROM t WHERE units < 20 UNION ALL SELECT * FROM t WHERE units >= 20) ORDER BY 2"],
     "In 2019, units reached 24.", "In 2020, units reached 24."),
]
SPELLINGS = [(name, frame, queries[0], other, good, bad) for name, frame, queries, good, bad in CASES for other in queries[1:]]


@pytest.mark.parametrize("name,frame,first,other,good,bad", SPELLINGS, ids=lambda v: v[:60] if isinstance(v, str) and v.startswith(("SELECT", "WITH")) else None)
def test_another_spelling_of_the_query_changes_nothing(name, frame, first, other, good, bad):
    for claim, supported in ((good, True), (bad, False)):
        one, two = observe(frame, first, claim), observe(frame, other, claim)
        assert one["rows"] == two["rows"], "the two spellings must give the same rows"       # a fault of the case, not of Arrawi
        assert bool(one["flagged"]) == (not supported), (first, claim, one)
        assert bool(two["flagged"]) == (not supported), (other, claim, two)
        assert one["flagged"] == two["flagged"] and one["calls"] == two["calls"] and one["notes"] == two["notes"], (claim, one, two)


# ---------------------------------------------------------------------------------------------------------------------
# Where two queries are NOT the same, the reading differs too.
def keys(frame, sql):
    table = arrawi.Table(pd.DataFrame(frame), name="t")
    return table.ask("q", sql=sql, model=lambda s, m, f, step=None: {"title": "R", "subtitle": "", "text": "Done.", "unit": ""}).told


NUMBERS = {"number": [120, 130, 120, 150, 170, 130], "code": [1, 1, 2, 2, 3, 3], "sales": [5, 6, 7, 8, 9, 10]}


@pytest.mark.parametrize("sql,key", [
    ("SELECT number, sales FROM t", False),                                                        # a measure by its name alone
    ("SELECT number, SUM(sales) AS s FROM t GROUP BY number", True),
    ("SELECT number, s FROM (SELECT number, SUM(sales) AS s FROM t GROUP BY number)", True),
    ("SELECT number + 0 AS number, SUM(sales) AS s FROM t GROUP BY 1", False),                     # worked out: no column of the table
    ("SELECT MAX(number) AS number, code FROM t GROUP BY code", False),                            # picked, and not what is grouped by
    ("SELECT a.number, b.sales FROM (SELECT number FROM t GROUP BY number) a JOIN t b ON a.number = b.number", False),   # the join repeats the groups
    ("SELECT a.number, a.s FROM (SELECT number, SUM(sales) AS s FROM t GROUP BY number) a JOIN (SELECT code FROM t GROUP BY code LIMIT 1) b ON TRUE", True),
    ("SELECT t.number, t.sales FROM t JOIN (SELECT code FROM t GROUP BY code) g ON t.code = g.code", False),
    ("SELECT number, sales FROM t WHERE code IN (SELECT code FROM t GROUP BY code)", False),
    ("SELECT number, sales FROM t WHERE number IN (SELECT number FROM t GROUP BY number)", False),  # grouped only inside the filter
])
def test_a_column_is_a_key_only_where_the_results_rows_are_its_groups(sql, key):
    assert (keys(NUMBERS, sql)["key_columns"] == ["number"]) == key, sql


@pytest.mark.parametrize("expression,year", [
    ("YEAR(day)", True), ("EXTRACT(YEAR FROM day)", True), ("EXTRACT('year' FROM day)", True), ("date_part('year', day)", True),
    ("datepart('year', day)", True), ("strftime(day, '%Y')", True), ("CAST(YEAR(day) AS BIGINT)", True), ("MAX(YEAR(day))", True),
    ("MONTH(day)", False), ("EXTRACT(MONTH FROM day)", False), ("date_part('month', day)", False), ("strftime(day, '%m')", False),
    ("YEAR(day) + 1", False), ("YEAR(day) - 2000", False), ("units", False), ("COUNT(*)", False),
])
def test_the_year_of_a_date_is_a_year_however_it_is_taken(expression, year):
    table = arrawi.Table(pd.DataFrame(DAYS), name="t")
    found = lineage.role(f"SELECT {expression} AS something FROM t", table, "something")
    assert found is not None and found.year is year, expression


@pytest.mark.parametrize("sql,expected", [
    ("SELECT MAX(year) AS top FROM t", ["top"]), ("SELECT MIN(year) AS first, MAX(year) AS last FROM t", ["first", "last"]),
    ("SELECT year + 1 AS next FROM t", []), ("SELECT AVG(year) AS middle FROM t", []), ("SELECT COUNT(year) AS n FROM t", []),
    ("SELECT units AS year FROM t", []),                                                           # a name the query gives decides nothing
])
def test_a_year_column_is_one_by_what_it_holds_never_by_the_name_the_query_gives(sql, expected):
    assert keys(YEARS, sql)["year_columns"] == expected, sql


@pytest.mark.parametrize("sql,names,key", [
    ("SELECT number, SUM(sales) AS s FROM t GROUP BY number", ["number"], True),      # a bare column, grouped by the query itself
    ("SELECT number, sales FROM t", ["number"], False),
    ("SELECT SUM(sales) AS number FROM t", [], False),                                 # a name the query gives decides nothing
    ("SELECT sales * 2 AS number, sales FROM t", [], False),
    ("SELECT COUNT(*) AS number, sales FROM t GROUP BY sales", [], False),
])
def test_a_query_that_cannot_be_followed_is_read_as_it_is_written_never_by_a_name_alone(sql, names, key, monkeypatch):
    monkeypatch.setattr(lineage, "_top", lambda *given: None)                          # as when the reader cannot follow the query
    lineage._role.cache_clear(), lineage._trace.cache_clear()
    try:
        told = keys(NUMBERS, sql)
    finally:
        lineage._role.cache_clear(), lineage._trace.cache_clear()
    assert told["name_columns"] == names and (told["key_columns"] == ["number"]) == key, (sql, told)


@pytest.mark.parametrize("expression,kept,picked", [
    ("number", True, True), ("(number)", True, True), ("CAST(number AS BIGINT)", True, True), ("TRY_CAST(number AS VARCHAR)", True, True),
    ("MAX(number)", False, True), ("MIN(CAST(number AS BIGINT))", False, True), ("ANY_VALUE(number)", False, True),
    ("number + 0", False, False), ("SUM(number)", False, False), ("AVG(number)", False, False), ("COALESCE(number, 0)", False, False),
])
def test_what_keeps_a_columns_values_and_what_only_picks_among_them(expression, kept, picked):
    table = arrawi.Table(pd.DataFrame(NUMBERS), name="t")
    for sql in (f"SELECT {expression} AS something FROM t", f"WITH w AS (SELECT {expression} AS x FROM t) SELECT x AS something FROM w"):
        found = lineage.role(sql, table, "something")
        assert (found.kept, found.picked, found.source if found.picked else None) == (kept, picked, "number" if picked else None), sql


@pytest.mark.parametrize("sql,kept", [
    ("SELECT number FROM t UNION ALL SELECT number FROM t", True),
    ("SELECT number AS n FROM t UNION SELECT CAST(number AS BIGINT) FROM t", True),
    ("SELECT number FROM t UNION ALL SELECT MAX(number) FROM t", False),               # one side only picks
    ("SELECT number FROM t UNION ALL SELECT code FROM t", False),                      # two different columns
    ("SELECT number FROM t UNION ALL SELECT sales * 2 FROM t", False),
    ("SELECT number FROM t INTERSECT SELECT number FROM t EXCEPT SELECT sales FROM t", False),
])
def test_a_column_of_several_sides_is_what_every_side_makes_it(sql, kept):
    table = arrawi.Table(pd.DataFrame(NUMBERS), name="t")
    for whole in (sql, f"SELECT * FROM ({sql}) AS u", f"WITH u AS ({sql}) SELECT * FROM u"):
        found = lineage.role(whole, table, "n" if " AS n " in sql else "number", None if whole.startswith(("SELECT *", "WITH")) else 0)
        assert found is not None and found.kept is kept and (not kept or found.source == "number") and not found.grouped, whole


@pytest.mark.parametrize("sql,key", [
    ("SELECT DISTINCT number FROM t", True),
    ("SELECT DISTINCT number, sales FROM t", False),                                  # DISTINCT that may remove nothing: the table's own rows
    ("SELECT a.number, b.code FROM (SELECT number FROM t GROUP BY number) a JOIN (SELECT code FROM t GROUP BY code) b ON a.number > b.code", False),   # two grouped queries: neither's groups stay apart
    ("SELECT number, sales FROM t UNION ALL SELECT NULL, SUM(sales) FROM t", False),  # a measure by its name, with a row of totals
    ("SELECT DISTINCT ON (number) number, sales FROM t", True), ("SELECT DISTINCT ON (code) number, code FROM t", False),
    ("SELECT number FROM t GROUP BY number UNION ALL SELECT number FROM t GROUP BY number", False),   # the sides together repeat the groups
    ("SELECT a.number, b.sales FROM (SELECT DISTINCT number FROM t) a JOIN t b ON a.number = b.number", False),
    ("SELECT a.number, a.code, b.sales FROM (SELECT number, code FROM t GROUP BY number, code) a JOIN t b ON a.number = b.number", False),
    ("SELECT a.number, a.code FROM (SELECT number, code FROM t GROUP BY number, code) a JOIN (SELECT 1 AS one) b ON TRUE", True),
    ("SELECT a.number FROM (SELECT number, code FROM t GROUP BY number, code) a JOIN (SELECT 1 AS one) b ON TRUE", False),   # the result does not hold the whole group
])
def test_distinct_groups_and_a_join_keeps_a_key_only_while_the_groups_stay_apart(sql, key):
    assert ("number" in keys(NUMBERS, sql)["key_columns"]) == key, sql


IDS = {"id": [9001, 9002, 9003, 9057], "sales": [5, 6, 7, 10], "year": [2017, 2018, 2019, 2019], "day": pd.to_datetime(["2017-01-01", "2018-01-01", "2019-01-01", "2019-06-01"])}


@pytest.mark.parametrize("sql", [
    "SELECT id, sales FROM t UNION ALL SELECT NULL, SUM(sales) FROM t",
    "SELECT * FROM (SELECT id, sales FROM t UNION ALL SELECT NULL, SUM(sales) FROM t)",
    "WITH u AS (SELECT id, sales FROM t UNION ALL SELECT CAST(NULL AS BIGINT), SUM(sales) FROM t) SELECT id, sales FROM u",
    "SELECT id, SUM(sales) AS sales FROM t GROUP BY ROLLUP (id)",
])
def test_a_row_of_totals_leaves_an_identifier_an_identifier(sql):
    """A side of a UNION that gives NULL for the column adds no value to it."""
    assert observe(IDS, sql + " ORDER BY 1", "The ids add up to 36,063.")["flagged"] == ["36,063"], sql
    assert observe(IDS, sql + " ORDER BY 1", "Sales came to 28 in all.")["flagged"] == [], sql


@pytest.mark.parametrize("sql,years", [
    ("SELECT YEAR(day) AS y, COUNT(*) AS n FROM t GROUP BY 1 UNION ALL SELECT YEAR(day), COUNT(*) FROM t GROUP BY 1", ["y"]),
    ("SELECT YEAR(day) AS y, COUNT(*) AS n FROM t GROUP BY 1 UNION ALL SELECT SUM(sales) + 1991, COUNT(*) FROM t", []),   # a total stands in the column too
    ("SELECT SUM(sales) + 1991 AS y, COUNT(*) AS n FROM t UNION ALL SELECT YEAR(day), COUNT(*) FROM t GROUP BY 1", []),
    ("SELECT year AS y FROM t UNION SELECT year FROM t", ["y"]),
    ("SELECT ARG_MAX(year, year) AS y FROM t", ["y"]),
])
def test_every_side_of_a_union_decides_what_a_column_is_not_the_first_alone(sql, years):
    for whole in (sql, f"SELECT * FROM ({sql})", f"WITH u AS ({sql}) SELECT * FROM u"):
        assert keys(IDS, whole)["year_columns"] == years, whole


def test_sides_matched_by_name_are_not_followed_by_their_place():
    told = keys(IDS, "SELECT id AS a, sales AS b FROM t UNION ALL BY NAME SELECT id AS b, sales AS a FROM t")
    assert told["key_columns"] == [] and told["name_columns"] == []


def test_readers_in_several_threads_get_the_same_answers():
    """One tree is read for all the columns of a query; two readers at once must not see each other's work."""
    import threading
    table = arrawi.Table(pd.DataFrame({f"c{i}": [1, 2] for i in range(20)}), name="t")
    wrong = []

    def read(by_place):
        for round_ in range(15):
            sql = f"WITH w AS (SELECT * FROM t) SELECT {', '.join(f'CAST(c{i} AS BIGINT) AS c{i}' for i in range(20))} FROM w WHERE {round_} = {round_}"
            for i in range(20):
                found = lineage.role(sql, table, f"arrawi no such name {i}", i) if by_place else lineage.trace(sql, table, f"c{i}")
                if found is None or (found.source if by_place else (found.columns or [None])[0]) != f"c{i}":
                    wrong.append((by_place, i))
    readers = [threading.Thread(target=read, args=(n % 2 == 0,)) for n in range(4)]
    [r.start() for r in readers], [r.join() for r in readers]
    assert wrong == []


@pytest.mark.parametrize("sql,key", [
    ("SELECT * FROM t WHERE code = 1 UNION ALL SELECT * FROM t WHERE code > 1", False),            # number repeats in the table: a measure by its name
    ("SELECT sales, code, number FROM t UNION ALL SELECT * FROM t", False),                        # the sides give different columns at each place
    ("SELECT * EXCLUDE (code) FROM t UNION ALL SELECT number, sales FROM t", False),
])
def test_a_star_on_a_side_of_a_union_claims_nothing_the_named_columns_would_not(sql, key):
    told = keys(NUMBERS, sql)
    assert ("number" in told["key_columns"]) == key and told["year_columns"] == [], sql


def test_a_star_the_reader_cannot_write_out_is_given_no_place():
    table = arrawi.Table(pd.DataFrame(BRANCHES), name="t")
    assert lineage.columns_listed("SELECT COLUMNS('.*') FROM t", table) is None or len(lineage.columns_listed("SELECT COLUMNS('.*') FROM t", table)) != 2
    assert lineage.columns_listed("SELECT * FROM t UNION ALL SELECT * FROM t", table) == ["id", "sales"]
    assert lineage.role("SELECT * FROM t UNION ALL SELECT * FROM t", table, "arrawi no such name 0", 0) is None           # not without the caller's word
    assert lineage.role("SELECT * FROM t UNION ALL SELECT * FROM t", table, "arrawi no such name 0", 0, True).source == "id"


def test_a_wide_query_is_read_once_for_all_its_columns():
    """Reading the query (resolving every name) is the slow part: it is done once, not once for every column."""
    table = arrawi.Table(pd.DataFrame({f"c{i}": [1, 2] for i in range(60)}), name="t")
    sql = "WITH w AS (SELECT * FROM t) SELECT " + ", ".join(f"CAST(c{i} AS BIGINT) AS c{i}" for i in range(60)) + " FROM w"
    lineage._read.cache_clear()
    for position in range(60):
        assert lineage.role(sql, table, f"arrawi no such name {position}", position).source == f"c{position}"
        assert lineage.trace(sql, table, f"c{position}").columns == [f"c{position}"]
    assert lineage._read.cache_info().misses == 1


def test_a_query_that_cannot_be_followed_is_read_at_its_own_level():
    told = keys(NUMBERS, "SELECT number, SUM(sales) AS s FROM t GROUP BY number UNION ALL SELECT number, SUM(sales) FROM t GROUP BY number")
    assert isinstance(told["key_columns"], list)                                                   # no crash; nothing claimed for certain
