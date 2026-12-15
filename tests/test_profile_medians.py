"""The table summary's middle value is the exact median: the same as MEDIAN(column) in a query, the same on every
load, with its fraction kept, and left out when a column has no values.

The last three tests run only when ARRAWI_PILOT_TABLES names a folder of prepared Parquet files; no data is kept here.
"""
from decimal import Decimal
import os
from pathlib import Path

import pandas as pd
import pytest

from arrawi.table import Table, quote


def middle(t, column):
    return t.summary().set_index("column").at[column, "middle"]


def native_median(t, column):
    return t.connection.execute(
        f"SELECT MEDIAN({quote(column)}) FROM {t.quoted_name}"
    ).fetchone()[0]


def test_even_count_with_null_and_quoted_column():
    column = 'net "amount"'
    df = pd.DataFrame({column: pd.array([1, None, 2], dtype="Int64")})
    with Table(df) as t:
        assert native_median(t, column) == 1.5
        assert middle(t, column) == 1.5
        assert "median 1.5" in t.describe()
        assert "median " not in t.describe(documentation=False, stats=False)


def test_estimated_quantile_cannot_supply_the_reported_median(monkeypatch):
    # A real estimate may coincide with the median on small inputs or other DuckDB releases.
    # Disturb only the old estimate if the implementation still collects it.
    original = getattr(Table, "_summarize", None)
    if original is not None:
        def altered_summary(self):
            result = original(self)
            if isinstance(result, pd.DataFrame) and "q50" in result:
                result = result.copy()
                result["q50"] = "98765"
            return result
        monkeypatch.setattr(Table, "_summarize", altered_summary)
    with Table(pd.DataFrame({"amount": [2, 4, 8]})) as t:
        assert middle(t, "amount") == 4
        assert "98765" not in t.describe()


def test_large_fraction_survives_the_analyst_description():
    # All three values are equal, so this isolates the display boundary.
    with Table(pd.DataFrame({"boardings": [337108.5] * 3})) as t:
        assert middle(t, "boardings") == 337108.5
        assert "median 337108.5" in t.describe().replace(",", "")


def test_unavailable_numeric_summary_is_not_printed_as_a_number():
    with Table(pd.DataFrame({"amount": pd.array([None, None], dtype="Int64")})) as t:
        assert pd.isna(middle(t, "amount"))
        description = t.describe().lower()
        assert "empty on 100%" in description
        for label in ("min", "median", "max"):
            for invalid in ("none", "nan", "null"):
                assert f"{label} {invalid}" not in description


def test_decimal_and_tiny_values():
    amounts = [Decimal("1250.74"), Decimal("1250.75"), Decimal("1250.76")]
    df = pd.DataFrame({"amount": amounts, "rate": [0.00042, 0.00063, 0.00084]})
    with Table(df) as t:
        assert Decimal(str(middle(t, "amount"))) == native_median(t, "amount")
        assert "median 1250.75" in t.describe().replace(",", "")
        assert "min 0.00042, median 0.00063, max 0.00084" in t.describe()


def test_text_only_table_keeps_its_summary():
    with Table(pd.DataFrame({"category": ["A", "B", "A"]})) as t:
        assert "2 different values" in t.describe()
        assert "median " not in t.describe()


@pytest.mark.parametrize("dataset,column,expected", [
    ("metro", "Value", "337108.5"),
    ("transactions", "actual_worth", "1500000"),
    ("transactions", "procedure_area", "94.49"),
])
def test_optional_dubai_extracts(dataset, column, expected):
    folder = os.getenv("ARRAWI_PILOT_TABLES")
    if not folder:
        pytest.skip("Local Dubai research extracts are optional")
    path = Path(folder) / f"{dataset}.parquet"
    # Make fresh objects to exercise real profiling, without the pilot cache helper.
    descriptions = []
    for _ in range(2):
        with Table(path) as t:
            assert native_median(t, column) == Decimal(expected)
            assert Decimal(str(middle(t, column))) == Decimal(expected)
            description = t.describe()
            line = description.split(f"- {column} (", 1)[1].split("\n- ", 1)[0]
            token = line.split("median ", 1)[1].split(", max ", 1)[0]
            assert Decimal(token.replace(",", "")) == Decimal(expected)
            descriptions.append(description)
    assert descriptions[0] == descriptions[1]


# ----------------------------------------------------------------------------------------------------------------------
# The same rules, wider: any column and any load, what the analyst is sent, and a table too wide for one query.

def test_every_number_column_agrees_with_a_query_on_every_load():
    import numpy
    numbers = numpy.random.default_rng(7)
    frame = pd.DataFrame({"whole": numbers.integers(0, 10 ** 6, 5001), "fraction": numbers.normal(1500, 400, 5001).round(2),
                          "skewed": numbers.lognormal(10, 2, 5001), "gaps": pd.array([None, 3, 8, None, 5] * 1000 + [1], dtype="Int64")})
    seen = []
    for _ in range(2):                                       # a fresh load each time: the same middle, never an estimate
        with Table(frame) as t:
            for column in frame.columns:
                assert float(middle(t, column)) == pytest.approx(float(native_median(t, column)), rel=0, abs=0)
            seen.append(t.describe())
    assert seen[0] == seen[1]


def test_the_analyst_is_sent_the_median_only_with_stats(monkeypatch):
    import arrawi
    sent = []

    def model(system, message, form, step="?"):
        sent.append((step, message))
        if "sql" in form.get("properties", {}):
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": [], "sql": "SELECT COUNT(*) AS n FROM data",
                    "task": "", "chart": ""}
        return {"title": "Three rows", "subtitle": "", "text": "There are 3 rows.", "unit": ""}
    arrawi.use(model=model)
    try:
        with Table(pd.DataFrame({"boardings": [337108.5, 337108.5, 400000.25]})) as t:
            t.ask("How many rows?")
            t.ask("How many rows?", stats=False)
    finally:
        arrawi.use(model="claude-haiku-5-5")
    analyst = [message for step, message in sent if step == "analyst"]
    assert "median 337,108.5" in analyst[0] and "max 400,000.25" in analyst[0]
    assert "median" not in analyst[1] and "337,108.5" not in analyst[1]


def test_a_table_wider_than_one_query_still_gets_every_median(monkeypatch):
    import arrawi.table
    monkeypatch.setattr(arrawi.table, "MEDIANS_AT_ONCE", 4)
    frame = pd.DataFrame({f"c{i}": [i, i + 1, i + 3, i + 10] for i in range(11)})
    with Table(frame) as t:
        for i in range(11):
            assert middle(t, f"c{i}") == i + 2


def test_one_column_whose_median_fails_does_not_take_the_others_with_it(monkeypatch):
    import duckdb
    with Table(pd.DataFrame({"good": [1, 2, 4], "bad": [5, 6, 7]})) as t:
        real = t.connection

        class Failing:
            def __getattr__(self, name):
                return getattr(real, name)

            def execute(self, sql, *args, **kwargs):
                if "MEDIAN(" in sql and '"bad"' in sql:
                    raise duckdb.InvalidInputException("no median for this column")
                return real.execute(sql, *args, **kwargs)
        t.connection = Failing()
        assert middle(t, "good") == 2
        assert pd.isna(middle(t, "bad"))
        line = [line for line in t.describe().split("\n- ") if line.startswith("bad")][0]
        assert "min 5" in line and "max 7" in line and "median" not in line          # what is known is said, the rest left out
        t.connection = real


@pytest.mark.parametrize("value, written", [(1200, "1,200"), (337108.5, "337,108.5"), (1250.75, "1,250.75"), (1500000.126, "1,500,000.13"),
                                            (94.49, "94.49"), (0.00042, "0.00042"), (-2500.5, "-2,500.5"), (Decimal("1250.75"), "1,250.75")])
def test_a_summary_number_keeps_its_fraction(value, written):
    from arrawi.table import _number
    assert _number(value) == written
