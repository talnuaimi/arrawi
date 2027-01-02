"""Where a column of a result comes from in the query: which columns of the table it is worked out from, and how.

The query is read as a tree, step by step through every WITH part and inner query, so a name is followed to the thing
it really is: in  WITH c AS (SELECT sales AS customer_id FROM data) SELECT customer_id AS sales FROM c  the result's
sales is the table's sales, whatever it was called on the way. The steps that check the words, mark the numbers and
choose the chart all ask here, so they agree.
"""
import collections
import functools
import math
import re
import threading

import sqlglot
from sqlglot import exp
from sqlglot.lineage import lineage
from sqlglot.optimizer import qualify
from sqlglot.optimizer.scope import build_scope

from . import words


class Trace:
    """One result column followed back through the query.

    expressions  how it is worked out at each step, outermost first, as SQL text
    columns      the table's columns it comes from, as the table names them
    as_is        True when no step does anything to it but pass it on or rename it; then it is columns[0]
    """

    def __init__(self, expressions, columns, as_is):
        self.expressions, self.columns, self.as_is = expressions, columns, as_is


def trace(sql, table, name, position=None):
    """The Trace of one result column, or None when there is no query, no table or the query cannot be followed.
    position: where the column stands in the result, for a column the query gave no name (AVG(rate) with no AS)."""
    if not sql or table is None:
        return None
    return _trace(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position)


_SETS = getattr(exp, "SetOperation", exp.Union)             # UNION, INTERSECT, EXCEPT
_ONE_AT_A_TIME = threading.RLock()                          # one tree is read for all the columns of a query: one reader at a time


def _sides(tree):
    """The plain queries a query is made of: itself, or every side of a UNION, INTERSECT or EXCEPT."""
    while isinstance(tree, exp.Subquery):
        tree = tree.this
    if isinstance(tree, _SETS):
        return _sides(tree.this) + _sides(tree.expression)
    return [tree]


@functools.lru_cache(maxsize=64)
def _read(sql, table_name, columns):
    """The query read once, for all of its columns: (its tree with every name resolved, the tree's scope, whether a
    side of it takes columns with a star, the table as the reader is told of it), or None when it cannot be read.
    A whole query written inside brackets is the query."""
    schema = {table_name: {c: "text" for c in columns}}
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
        while isinstance(tree, exp.Subquery) and not tree.alias and not any(v for k, v in tree.args.items() if k != "this"):
            tree = tree.this
        star = any(e.is_star for side in _sides(tree) for e in getattr(side, "expressions", []))
        if any(part.args.get("by_name") for part in tree.find_all(_SETS)):     # sides matched by name, not by place: not followed
            return None
        tree = qualify.qualify(tree, dialect="duckdb", schema=schema, validate_qualify_columns=False, identify=False)
        scope = build_scope(tree)
        return (tree, scope, star, schema) if scope is not None else None
    except Exception:
        return None


@functools.lru_cache(maxsize=512)
def _top(sql, table_name, columns, name, position, starred=False):
    """The result column as the start of its tree of steps, or None when the query cannot be followed. A column is
    found by its name; one the query did not name, or named twice, is found by where it stands. A query of several
    sides (UNION) names its columns as its first side does. Where a side takes columns with a star, a place is
    trusted only when the caller has seen that the columns the reader lists are the result's own (starred)."""
    read = _read(sql, table_name, columns)
    if read is None:
        return None
    tree, scope, star, schema = read
    try:
        with _ONE_AT_A_TIME:
            return lineage(name, tree, schema=schema, dialect="duckdb", scope=scope, trim_selects=False, copy=False)
    except Exception:
        pass
    try:
        chosen = scope.expression.selects
        if position is None or position >= len(chosen) or (star and not starred) or not isinstance(chosen[position], exp.Alias):
            return None
        given, was = f"arrawi_column_{position}", chosen[position].args["alias"]
        with _ONE_AT_A_TIME:
            chosen[position].set("alias", exp.to_identifier(given))       # for the time of this one reading
            try:
                return lineage(given, tree, schema=schema, dialect="duckdb", scope=scope, trim_selects=False, copy=False)
            finally:
                chosen[position].set("alias", was)
    except Exception:
        return None


@functools.lru_cache(maxsize=512)
def _trace(sql, table_name, columns, name, position=None):
    known = {c.lower(): c for c in columns}
    top = _top(sql, table_name, columns, name, position)
    if top is None:                                         # a query the reader cannot follow: read as written instead
        expressions = _written_as(sql, name)
        if not expressions:
            return Trace([], [known[name.lower()]] if name.lower() in known else [], name.lower() in known)
        found = [known[w.lower()] for e in expressions for w in re.findall(r"[^\W\d]\w*", e) if w.lower() in known]
        bare = [m.group(1).strip().lower() for m in map(_BARE.match, expressions) if m]
        return Trace(expressions, list(dict.fromkeys(found)), bool(bare) and bare[0] in known)
    expressions, leaves, as_is, waiting = [], [], True, [top]
    while waiting:
        node = waiting.pop(0)
        if isinstance(node.expression, exp.Table):          # the table itself: node.name is table.column
            column = known.get(str(node.name).split(".")[-1].strip('"').lower())
            if column is not None and column not in leaves:
                leaves.append(column)
            continue
        inner = node.expression.this if isinstance(node.expression, exp.Alias) else node.expression
        if not isinstance(inner, exp.Column):
            as_is = False
            expressions.append(inner.sql(dialect="duckdb"))
        waiting += node.downstream
    return Trace(expressions, leaves, as_is and len(leaves) == 1)


# ---------------------------------------------------------------------------------------------------------------------
# What a result column is, followed through the query. A column of the table stays what it is (an identifier, a
# year) however the query hands it on: through a WITH or a query in FROM, under another name, retyped by a CAST,
# on one side of a JOIN. So two queries that give the same rows in two spellings are read the same way.

_SAME_VALUE = (exp.Paren, exp.Cast, exp.TryCast)                         # the value as it is, perhaps retyped
_ONE_OF_THE_VALUES = (exp.Min, exp.Max, exp.AnyValue, exp.First, exp.Last, exp.ArgMax, exp.ArgMin, exp.IgnoreNulls, exp.RespectNulls)
_YEAR_PARTS = {"year", "years", "y", "yr", "yrs", "isoyear"}
_PART_FUNCTIONS = {"date_part", "datepart"}


def _year_of_a_date(node):
    """The expression takes the year out of a date: YEAR(day), EXTRACT(YEAR FROM day), date_part('year', day), strftime(day, '%Y')."""
    if isinstance(node, exp.Year):
        return True
    if isinstance(node, exp.Extract):
        return str(node.this.name if hasattr(node.this, "name") else node.this).lower() in _YEAR_PARTS
    if isinstance(node, exp.Anonymous) and str(node.this).lower() in _PART_FUNCTIONS and node.expressions:
        return isinstance(node.expressions[0], exp.Literal) and str(node.expressions[0].this).lower() in _YEAR_PARTS
    if isinstance(node, exp.TimeToStr):
        return isinstance(node.args.get("format"), exp.Literal) and str(node.args["format"].this) == "%Y"
    return False


_SEVERAL_KEYS = tuple(kind for kind in (getattr(exp, name, None) for name in ("Rollup", "Cube", "GroupingSets", "Tuple")) if kind)


def _as_it_is(node):
    """The expression without what leaves its value as it is: brackets, a CAST."""
    while isinstance(node, _SAME_VALUE):
        node = node.this
    return node


def _grouped_here(select, item):
    """The query groups by this one of its columns: named, by its place, by its expression, or by GROUP BY ALL; the
    column may be retyped where it is chosen or where it is grouped (CAST(id AS BIGINT) ... GROUP BY id).
    SELECT DISTINCT a is GROUP BY a, and DISTINCT ON (a) groups by a. DISTINCT over several columns is not read as a
    grouping: it is most often written where no row repeats, and then the rows are the table's own."""
    if not isinstance(select, exp.Select):
        return False
    group, distinct = select.args.get("group"), select.args.get("distinct")
    inner = _as_it_is(item.unalias())
    plain = not any(True for _ in inner.find_all(exp.AggFunc))
    keys = []
    if distinct is not None and group is None:
        on = distinct.args.get("on")
        if on is None:                                      # the rows are the different values of the one column it chooses
            return plain and len(select.expressions) == 1
        keys = list(on.expressions) if isinstance(on, exp.Tuple) else [on]
    elif group is None:
        return False
    else:
        if group.args.get("all"):
            return plain
        keys = list(group.expressions)
        for more in ("rollup", "cube", "grouping_sets"):
            for holder in (group.args.get(more) or []) if isinstance(group.args.get(more), list) else []:
                keys += list(holder.find_all(exp.Column))
        keys += [column for key in group.expressions for column in key.find_all(exp.Column)
                 if isinstance(key, _SEVERAL_KEYS)]
    place = next((i for i, e in enumerate(select.expressions) if e is item), None)
    for key in keys:
        if isinstance(key, exp.Literal) and key.is_int and place is not None and int(key.this) == place + 1:
            return True
        key = _as_it_is(key)
        if key == inner:
            return True
        if isinstance(key, exp.Column) and not key.table and item.alias and str(key.name).lower() == str(item.alias).lower():
            return True
        if isinstance(key, exp.Column) and isinstance(inner, exp.Column) and str(key.name).lower() == str(inner.name).lower() \
                and (not key.table or not inner.table or str(key.table).lower() == str(inner.table).lower()):
            return True
    return False


class Role:
    """What one result column is, as the query hands it on from the table:
    source    the table's column it comes from, when it comes from one column only
    kept      its values are that column's own, as they are (also under another name, retyped, through inner queries)
    picked    its values are some of that column's own (MIN, MAX, ANY_VALUE), or kept
    year      the query takes the year out of a date for it
    grouped   a query it passes through groups by it, and no query further out joins other rows to those groups:
              the result's rows are then the groups, or some of them, and the column names them
    joined    a query it passes through groups by it, and a query further out joins other rows to the groups: the
              column still names the result's rows only if it is different on every one of them"""

    def __init__(self, source=None, kept=False, picked=False, year=False, grouped=False, joined=False, within=None):
        self.source, self.kept, self.picked, self.year, self.grouped, self.joined = source, kept, picked, year, grouped, joined
        self.within = within                                # for a joined column, the grouped query it comes from


def role(sql, table, name, position=None, starred=False):
    """The Role of one result column, or None when the query cannot be followed. starred: see _top."""
    if not sql or table is None:
        return None
    return _role(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position, bool(starred))


_STILL_ITS_AMOUNT = tuple(kind for kind in (getattr(exp, name, None) for name in (
    "Alias", "Paren", "Cast", "TryCast", "Round", "Abs", "Avg", "Min", "Max", "Sum", "Median", "Quantile", "PercentileCont",
    "PercentileDisc", "AnyValue", "First", "Last", "Floor", "Ceil", "Column", "Identifier", "DataType", "Literal")) if kind)


def amount_of(sql, table, name, position=None, starred=False):
    """The one column of the table a result column is an amount of, in that column's own unit: its total, its average,
    its middle, its highest, rounded or retyped, through any number of inner queries (SUM(sales) AS total is an
    amount of sales). None for anything else: a count, a sum of two columns, a ratio, a column times a number."""
    if not sql or table is None:
        return None
    known = {str(c).lower(): str(c) for c in table.columns}
    with _ONE_AT_A_TIME:
        node = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position, bool(starred))
        while node is not None:
            if isinstance(node.expression, exp.Table):
                return known.get(str(node.name).split(".")[-1].strip('"').lower())
            if len(node.downstream) != 1 or isinstance(node.source, _SETS):
                return None
            parts = list(node.expression.walk())
            parts = [part[0] if isinstance(part, tuple) else part for part in parts]       # older versions walk in triples
            if any(not isinstance(part, _STILL_ITS_AMOUNT) for part in parts) or sum(isinstance(part, exp.Column) for part in parts) != 1:
                return None
            node = node.downstream[0]
    return None


_AGGREGATES = tuple(kind for kind in (exp.AggFunc, exp.Window, getattr(exp, "WithinGroup", None)) if kind)
_SAME_SUM = tuple(kind for kind in (getattr(exp, name, None) for name in ("Alias", "Paren", "Cast", "TryCast", "Round", "Filter", "Floor", "Ceil")) if kind)


def adds_up(sql, table, name, position=None, starred=False):
    """Whether the numbers of a result column may be added together over its rows, by what the query does: True for
    totals and counts, False for averages, middles, highest values and ratios, None when the query does not say (a
    column passed on as it is, or a query that cannot be followed)."""
    if not sql or table is None:
        return None
    with _ONE_AT_A_TIME:
        node = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position, bool(starred))
        return _adds_up_of(node, table) if node is not None else None


def _adds_up_of(node, table):
    if isinstance(node.expression, exp.Table):
        return None
    if isinstance(node.source, _SETS) or isinstance(node.expression, _SETS):
        sides = {_adds_up_of(inner, table) for inner in node.downstream}
        return False if False in sides else sides.pop() if len(sides) == 1 else None
    return _adds_up(node.expression, node, table)


def _adds_up(expression, node, table):
    if isinstance(expression, _SAME_SUM + (exp.Neg,)):
        return _adds_up(expression.this, node, table)
    if isinstance(expression, exp.Column):
        inner = _step_inside(expression, node)
        if inner is not None:
            return _adds_up_of(inner, table)
        sides = node.downstream                              # a step that is itself a UNION: what every side makes of it
        if len(sides) > 1 and all(str(side.name).isdigit() for side in sides) and len(list(node.expression.find_all(exp.Column))) == 1:
            made = {_adds_up_of(side, table) for side in sides}
            return False if False in made else made.pop() if len(made) == 1 else None
        return None
    if isinstance(expression, exp.Count):
        return not isinstance(expression.this, exp.Distinct) or _never_repeats(expression.this, node, table)
    if isinstance(expression, exp.Sum):
        return not isinstance(expression.this, exp.Distinct)
    if type(expression).__name__ == "CountIf":
        return True
    if isinstance(expression, exp.Window) and isinstance(expression.this, (exp.Sum, exp.Count)) and not expression.args.get("order") \
            and not expression.args.get("alias"):
        return None                                          # the total of a group, written beside its rows
    if isinstance(expression, _AGGREGATES):                  # AVG, MEDIAN, MAX, a running total ...
        return False
    if isinstance(expression, exp.Coalesce) or isinstance(expression, (exp.Greatest, exp.Least)) and not expression.find(*_AGGREGATES):
        made = {_adds_up(part, node, table) for part in [expression.this, *expression.expressions] if not isinstance(part, exp.Literal)}
        return False if False in made else made.pop() if len(made) == 1 else None
    if isinstance(expression, (exp.Add, exp.Sub)):
        sides = {_adds_up(expression.this, node, table), _adds_up(expression.expression, node, table)}
        return False if False in sides else True if sides == {True} else None
    if isinstance(expression, exp.Mul):
        for one, other in ((expression.this, expression.expression), (expression.expression, expression.this)):
            if _is_constant(other, node, table):
                return _adds_up(one, node, table)
    if isinstance(expression, (exp.Div, exp.IntDiv)) and _is_constant(expression.expression, node, table):
        return _adds_up(expression.this, node, table)               # over one number for every row: a share of the whole, or thousands
    if isinstance(expression, (exp.Mul, exp.Div, exp.IntDiv)):   # a total over another total is a rate
        if any(_adds_up(side, node, table) is not None and not _is_row_ratio(side, node, table) for side in (expression.this, expression.expression)):
            return None if _over_its_group(expression) else False
        return False if _is_row_ratio(expression, node, table) else None
    if isinstance(expression, (exp.Case, exp.If)):           # what it gives, not what it asks
        given = [part.args.get("true") for part in expression.args.get("ifs") or [expression]]
        given += [expression.args.get("default") or expression.args.get("false")]
        made = {_adds_up(part, node, table) for part in given if part is not None and not isinstance(part, (exp.Literal, exp.Null))}
        return False if False in made else made.pop() if len(made) == 1 else None
    if type(expression).__name__ in ("Abs", "Trunc") or str(expression.this).lower() == "trunc":
        parts = list(expression.expressions) if isinstance(expression, exp.Anonymous) else [expression.this]
        return _adds_up(parts[0], node, table) if parts else None
    if expression.find(*_AGGREGATES):                         # LN(SUM(x)), GREATEST(AVG(x), 1)
        return False
    grouped = expression.find_ancestor(exp.Select)
    return False if isinstance(expression, exp.Anonymous) and grouped is not None and grouped.args.get("group") is not None else None


def ordered_by(sql, columns):
    """The result column a query's own ORDER BY names first, or None."""
    try:
        tree = sqlglot.parse_one(str(sql or "").strip().rstrip(";"), read="duckdb")
        order = tree.args.get("order")
        first = order.expressions[0].this if order is not None else None
        chosen = tree.expressions if isinstance(tree, exp.Select) else []
    except Exception:
        return None
    if first is None:
        return None
    if isinstance(first, exp.Literal) and first.is_int:
        place = int(first.this) - 1
        return columns[place] if 0 <= place < len(columns) and len(chosen) == len(columns) else None
    if isinstance(first, exp.Column):
        found = [c for c in columns if c.lower() == first.name.lower()]
        if found:
            return found[0]
    if len(chosen) == len(columns):                          # ORDER BY SUM(revenue): the column worked out the same way
        for name, part in zip(columns, chosen):
            if part.unalias().sql().lower() == first.sql().lower():
                return name
    return None


def ranks(sql, columns):
    """The result columns that are a place in an order (RANK, ROW_NUMBER, NTILE ...): never what an answer measures."""
    try:
        chosen = sqlglot.parse_one(str(sql or "").strip().rstrip(";"), read="duckdb").expressions
    except Exception:
        return []
    found = [_bare(part.unalias()) for part in chosen]
    return [name for name, part in zip(columns, found) if isinstance(part, exp.Window) and _is_a_place(part.this)] if len(chosen) == len(columns) else []


def _is_a_place(function):
    """RANK() and its like, also for a reader that has no class of its own for them."""
    name = str(function.this) if isinstance(function, exp.Anonymous) else type(function).__name__
    return name.replace("_", "").lower() in {place.lower() for place in _PLACES}


def compared_with(sql, columns, as_they_are=False):
    """as_they_are: only where the column is not multiplied or divided first. The numbers a query compares the named columns with (WHERE revenue > 200000, HAVING SUM(revenue) BETWEEN 1 AND 5)."""
    try:
        tree, wanted = sqlglot.parse_one(str(sql or "").strip().rstrip(";"), read="duckdb"), {str(c).lower() for c in columns}
    except Exception:
        return []
    found = []
    for test in tree.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE, exp.EQ, exp.NEQ, exp.Between):
        sides = [test.this, *(test.args.get(part) for part in ("expression", "low", "high") if test.args.get(part) is not None)]
        if as_they_are and any(side.find(exp.Mul, exp.Div, exp.IntDiv) for side in sides if _number(side) is None):
            continue
        if any(column.name.lower() in wanted for side in sides for column in side.find_all(exp.Column) if not column.find_ancestor(exp.Count)):
            found += [number for number in map(_number, sides) if number is not None]
    return found


_PLACES = ("Rank", "DenseRank", "RowNumber", "Ntile", "PercentRank", "CumeDist")
_KEEPS_ITS_SCALE = tuple(kind for kind in (getattr(exp, name, None) for name in (
    "Alias", "Paren", "Cast", "TryCast", "Round", "Filter", "Floor", "Ceil", "Neg", "Abs", "Sum", "Avg", "Min", "Max", "Median", "AnyValue", "First",
    "Last", "Window", "Lag", "Lead", "FirstValue", "LastValue", "Quantile", "ApproxQuantile", "PercentileCont", "PercentileDisc", "Distinct", "Trunc",
    "IgnoreNulls", "Stddev", "StddevPop", "StddevSamp", "Mode", "ArgMax", "ArgMin", "Order", "Ordered")) if kind)
_HAS_NO_SCALE = tuple(kind for kind in (getattr(exp, name, None) for name in _PLACES + ("Count", "CountIf", "ApproxDistinct", "Corr", "Sign")) if kind)
_SCALES = (1.0, 1e3, 1e6, 1e9, 1e12)


class _Sizes(dict):
    """{column: what its numbers stand for}, which remembers the columns a result was worked out from."""

    def __init__(self, sizes, named=None):
        super().__init__(sizes)
        self.read = set()
        self.named = named                                   # the scale the result column's own name gives
        self.as_units = False                                # read a 0.001 as a change of unit, not as a rate
        self.guessed = False                                 # a number in full was divided by 1000: a change of unit, or a thousandth

    def of(self, column):
        self.read.add(column)
        return self.get(column)


def times(sql, table, name, sizes, position=None, starred=False, named=None, unread=()):
    """(what one number of a result column stands for, [columns it comes from that are not kept in full]), by what the
    query does to the table's columns. sizes: {a column in lower case: what its numbers stand for}, for those that are
    known. SUM(revenue) of a column in thousands is in thousands, SUM(revenue) * 1000 is in full, and revenue / flats
    is still in thousands. None when it cannot be followed for certain. named: the scale the result column's own name
    gives. A column in full that is divided by 1000 is in thousands only when its new name says so: a price for a
    kilogram divided by 1000 is the price of a gram. unread: columns whose description mentions a scale that could not
    be read; they are listed with the others when the result uses them."""
    if not sql or table is None or not sizes and not unread:
        return None, []
    sizes = _Sizes(sizes, named)
    with _ONE_AT_A_TIME:
        node = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position, bool(starred))
        size = _times_of(node, sizes) if node is not None else None
    size = next((known for known in _SCALES if size is not None and math.isclose(size, known, rel_tol=1e-9)), None)
    scaled = sorted(column for column in sizes.read if (sizes.get(column) or 1) != 1 or column in unread)
    if sizes.guessed and size != named:
        size = None
    return size, scaled


def _times_of(node, sizes):
    if isinstance(node.expression, exp.Table):
        return sizes.of(str(node.name).split(".")[-1].strip('"').lower())
    if isinstance(node.source, _SETS) or isinstance(node.expression, _SETS):
        return _same([_times_of(inner, sizes) for inner in node.downstream])
    return _times(node.expression, node, sizes)


def _same(found):
    return found[0] if found and all(size is not None and math.isclose(size, found[0], rel_tol=1e-9) for size in found) else None


def _number(expression):
    """A number written in the query (1000, 1e3, 10 * 100, POWER(10, 3)), or None."""
    return _constant(expression, None)


def _constant(expression, node):
    """As _number, also through a step of the query that only names a number (WITH c AS (SELECT 1000 AS k))."""
    while isinstance(expression, (exp.Paren, exp.Cast, exp.TryCast, exp.Alias)):
        expression = expression.this
    try:
        if isinstance(expression, exp.Literal):
            return None if expression.is_string else float(expression.this)
        if isinstance(expression, exp.Column) and node is not None:
            inner = _step_inside(expression, node)
            return None if inner is None or isinstance(inner.expression, exp.Table) else _constant(inner.expression, inner)
        if isinstance(expression, exp.Neg):
            value = _constant(expression.this, node)
            return None if value is None else -value
        if isinstance(expression, (exp.Mul, exp.Div, exp.Pow)):
            left, right = _constant(expression.this, node), _constant(expression.expression, node)
            if left is None or right is None:
                return None
            return left * right if isinstance(expression, exp.Mul) else left / right if isinstance(expression, exp.Div) else float(left ** right)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        pass
    return None


class _Numbers:
    """The numbers written in a product or a division. up, down: the powers of ten it is multiplied and divided by;
    the rest of them (a tax, a twelfth) change nothing, unless one is over 1,000 (mixed); small: a 0.001 or a 0.000001 it is multiplied by, which is a rate (0.1%) or a
    change of unit; late: whether a power of ten multiplies something that was already divided."""

    def __init__(self):
        self.up = self.down = self.small = 1.0
        self.late = self.mixed = False
        self.parts = []                                      # [(another part, whether it divides)]


def _product(expression, node, found=None, below=False):
    """The numbers and the other parts of a product or a division (_Numbers). None when it divides by zero."""
    found = found or _Numbers()
    while isinstance(expression, (exp.Paren, exp.Cast, exp.TryCast)):
        expression = expression.this
    if isinstance(expression, (exp.Mul, exp.Div, exp.IntDiv)):
        divides = not isinstance(expression, exp.Mul)
        if _product(expression.this, node, found, below) is None:
            return None
        return _product(expression.expression, node, found, below != divides)
    number = _constant(expression, node)
    if number is None:
        found.parts.append((expression, below))
        return found
    number = abs(number)
    if number == 0:
        return None if below else found
    if below and number < 1:                                 # / 0.001 is * 1000
        number, below = 1 / number, False
    power = math.log10(number)
    if not math.isclose(power, round(power), abs_tol=1e-9):
        found.mixed = found.mixed or number >= 1e3           # / 3672.5: an exchange rate and a change of unit in one
    elif below:
        found.down *= number
    elif number >= 1:
        found.up *= number
        found.late = found.late or number > 1 and any(divides for _, divides in found.parts)
    elif round(power) % 3 == 0:
        found.small *= number
    return found


def _times(expression, node, sizes):
    if isinstance(expression, exp.Column):
        inner = _step_inside(expression, node)
        if inner is not None:
            return _times_of(inner, sizes)
        sides = node.downstream                              # a step that is itself a UNION
        if len(sides) > 1 and all(str(side.name).isdigit() for side in sides) and len(list(node.expression.find_all(exp.Column))) == 1:
            return _same([_times_of(side, sizes) for side in sides])
        return None
    if isinstance(expression, exp.Subquery):                 # (SELECT AVG(revenue) FROM sales), written as a number
        chosen = getattr(expression.this, "selects", [])
        inner = [step for step in node.downstream if len(chosen) == 1 and step.expression.unalias().sql() == chosen[0].unalias().sql()]
        return _times_of(inner[0], sizes) if inner else _unread(expression, node, sizes)
    if isinstance(expression, _HAS_NO_SCALE) or isinstance(expression, exp.Window) and (isinstance(expression.this, _HAS_NO_SCALE) or _is_a_place(expression.this)):
        return 1.0
    if isinstance(expression, _KEEPS_ITS_SCALE) or type(expression).__name__ == "Nullif":
        inner = expression.this
        if isinstance(expression, exp.Distinct):
            inner = expression.expressions[0] if len(expression.expressions) == 1 else None
        return _times(inner, node, sizes) if isinstance(inner, exp.Expression) else None
    if type(expression).__name__ == "WithinGroup":           # QUANTILE_CONT(0.5) WITHIN GROUP (ORDER BY revenue)
        ordered = expression.expression.expressions
        return _times(ordered[0], node, sizes) if len(ordered) == 1 else None
    if isinstance(expression, (exp.Coalesce, exp.Greatest, exp.Least, exp.Case, exp.If, exp.Add, exp.Sub)):
        if isinstance(expression, (exp.Case, exp.If)):       # what it gives, not what it asks
            parts = [part.args.get("true") for part in expression.args.get("ifs") or [expression]]
            parts.append(expression.args.get("default") or expression.args.get("false"))
        elif isinstance(expression, (exp.Add, exp.Sub)):
            parts = [expression.this, expression.expression]
        else:
            parts = [expression.this, *expression.expressions]
        parts = [part for part in parts if part is not None and not isinstance(part, exp.Null)]
        known, guessed, sure = [], sizes.guessed, False
        for part in parts:
            if _constant(part, node) is None:                # a number written beside them is in the column's own scale
                sizes.guessed = False
                known.append(_times(part, node, sizes))
                sure, guessed = sure or not sizes.guessed, guessed or sizes.guessed
        if len(known) > 1 and _same(known) is None and not sizes.as_units:
            sizes.as_units = True
            again = [_times(part, node, sizes) for part in parts if _constant(part, node) is None]
            sizes.as_units = False
            known = again if _same(again) is not None else known
        sizes.guessed = guessed and not (sure and len(known) > 1)      # revenue - cost / 1000: the other side settles it
        return _same(known) if known else 1.0
    if isinstance(expression, (exp.Mul, exp.Div, exp.IntDiv)):
        numbers = _product(expression, node)
        if numbers is None:
            return None
        size = 1.0
        for part, below in numbers.parts:
            one = _times(part, node, sizes)
            size = None if one is None or size is None else size / one if below else size * one
        if size is None or numbers.mixed:
            return None
        number = numbers.up / numbers.down
        if sizes.as_units:                                   # beside an amount in thousands: cost * 0.001 is cost in thousands
            number, numbers.small = number * numbers.small, 1.0
        if numbers.small != 1 and number < 5e2:              # 0.001: with a number in full, a rate. Else 0.1% of an amount in
            if sizes.named and math.isclose(size / (number * numbers.small), sizes.named, rel_tol=1e-9):      # thousands or the
                return sizes.named                           # amount in millions: only the new name tells
            if size != 1:
                return None
        if 2e-3 < number < 5e2:
            return None if numbers.up >= 1e3 else size       # a percentage. * 1000 / 1000: a thousandth of it, or nothing at all
        if not any(math.isclose(number, known, rel_tol=1e-9) or math.isclose(number, 1 / known, rel_tol=1e-9) for known in _SCALES) or number > 1 and numbers.late:
            return None                                      # revenue / people * 1000: for each thousand people, not in full
        if number < 1:                                       # / 1000: a change of unit, or 5 in a thousand. Its new name has to say so
            sizes.guessed = True
        return size / number
    return 1.0 if _constant(expression, node) is not None else _unread(expression, node, sizes)


def money_in(sql, table, name, money, position=None, starred=False):
    """Whether a result column worked out from amounts is an amount itself: True for revenue - cost, revenue / tickets and
    price * 1.05, False for revenue / total (a share) and a count, None when it cannot be told. money: the table's
    columns that hold amounts, and False for those known to hold none, in lower case."""
    if not sql or table is None or not any(money.values()):
        return None
    with _ONE_AT_A_TIME:
        node = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position, bool(starred))
        power = _power(node, money) if node is not None else None
    return None if power is None else power == 1


def _power(node, money):
    """How many times an amount is multiplied into a step: 1 for an amount, 0 for a count or one amount over another."""
    if isinstance(node.expression, exp.Table):
        known = money.get(str(node.name).split(".")[-1].strip('"').lower())
        return None if known is None else int(known)

    def one(found):
        return found[0] if found and None not in found and len(set(found)) == 1 else None

    def of(expression):
        if _constant(expression, node) is not None:
            return 0
        if isinstance(expression, exp.Column):
            inner = _step_inside(expression, node)
            return _power(inner, money) if inner is not None else None
        if isinstance(expression, _HAS_NO_SCALE) or isinstance(expression, exp.Window) and (isinstance(expression.this, _HAS_NO_SCALE) or _is_a_place(expression.this)):
            return 0
        if isinstance(expression, _KEEPS_ITS_SCALE) or type(expression).__name__ == "Nullif":
            return of(expression.this) if isinstance(expression.this, exp.Expression) else None
        if isinstance(expression, exp.Subquery):
            chosen = getattr(expression.this, "selects", [])
            inner = [step for step in node.downstream if len(chosen) == 1 and step.expression.unalias().sql() == chosen[0].unalias().sql()]
            return _power(inner[0], money) if inner else None
        if isinstance(expression, (exp.Add, exp.Sub)):
            return one([of(side) for side in (expression.this, expression.expression) if _constant(side, node) is None])
        if isinstance(expression, exp.Coalesce):
            return one([of(side) for side in (expression.this, *expression.expressions) if _constant(side, node) is None])
        if isinstance(expression, (exp.Mul, exp.Div, exp.IntDiv)):
            left, right = of(expression.this), of(expression.expression)
            return None if left is None or right is None else left + right if isinstance(expression, exp.Mul) else left - right
        return None
    if isinstance(node.source, _SETS) or isinstance(node.expression, _SETS):
        return one([_power(inner, money) for inner in node.downstream])
    return of(node.expression)


def _unread(expression, node, sizes):
    """A step Arrawi cannot follow: the columns in it are noted, and nothing is said of its scale."""
    for column in expression.find_all(exp.Column):
        _times(column, node, sizes)
    for step in node.downstream if isinstance(expression, exp.Subquery) else ():
        _times_of(step, sizes)
    return None


def _bare(expression):
    while isinstance(expression, _SAME_SUM) or type(expression).__name__ == "Nullif":
        expression = expression.this
    return expression


def _is_row_ratio(expression, node, table):
    """orders / visits, worked out on each row from two of its own numbers: a rate, as SUM(orders) / SUM(visits) is. Not over
    a price or a rate (revenue / price is a number of things), nor over the total of a group written beside its rows."""
    expression = _bare(expression)
    if not isinstance(expression, (exp.Div, exp.IntDiv)) or _is_constant(expression.expression, node, table) or expression.expression.find(exp.Window):
        return False
    if any(_adds_up(side, node, table) is not None for side in (expression.this, expression.expression)) or not expression.this.find(exp.Column):
        return False
    above = _bare(expression.this)
    if isinstance(above, exp.Mul) and not any(_is_constant(side, node, table) for side in (above.this, above.expression)):
        return False                                         # amount * days / total: an amount shared out, or a rate. Not said
    return not _turns_amounts(expression.expression, node)


def _turns_amounts(divisor, node):
    """Whether a divisor is a price, a rate or a factor (by its column's name at any step of the query), or 1 + tax: what it divides
    is an amount still."""
    bare = _bare(divisor)
    if isinstance(bare, (exp.Add, exp.Sub)) and any(isinstance(side, exp.Literal) for side in (bare.this, bare.expression)):
        return True
    for step in divisor.find_all(exp.Column):
        at = node
        while isinstance(step, exp.Column):
            if words.column_says(step.name, "not_additive") or words.column_says(step.name, "factor"):
                return True
            at = _step_inside(step, at)
            if at is None or isinstance(at.expression, exp.Table):
                break
            step = _bare(at.expression)
    return False


def _over_its_group(expression):
    """SUM(x) / SUM(SUM(x)) OVER (PARTITION BY year): each row's share of its own group. Whether the rows make one whole
    depends on how many groups the result has, which the query does not say."""
    if not isinstance(expression, (exp.Div, exp.IntDiv)):
        return False
    above, below = _bare(expression.this), _bare(expression.expression)
    while isinstance(above, exp.Mul) and isinstance(above.expression, exp.Literal) or isinstance(above, exp.Mul) and isinstance(above.this, exp.Literal):
        above = _bare(above.this if isinstance(above.expression, exp.Literal) else above.expression)
    return isinstance(below, exp.Window) and isinstance(below.this, exp.Sum) and not below.args.get("order") \
        and _bare(below.this.this).sql() == above.sql()


def _never_repeats(distinct, node, table):
    """COUNT(DISTINCT sale_id) of a column whose every value is on one row only: the same as counting the rows."""
    column = distinct.expressions[0] if len(distinct.expressions) == 1 else None
    select = distinct.find_ancestor(exp.Select)
    if not isinstance(column, exp.Column) or select is None or select.args.get("joins") or not any(
            isinstance(inner.expression, exp.Table) for inner in node.downstream):
        return False
    name = next((c for c in table.columns if str(c).lower() == column.name.lower()), None)
    return name is not None and table._each("COUNT(DISTINCT {})", [name])[name] == table.rows


def _step_inside(column, node):
    """The step of the query a column in this step comes from, or None."""
    wanted = (f"{column.table}.{column.name}" if column.table else column.name).lower()
    inner = [n for n in node.downstream if str(n.name).replace('"', "").lower() == wanted]
    return inner[0] if len(inner) == 1 else None


def _is_constant(expression, node, table):
    """Whether an expression is one number, the same for every row: 100, (SELECT SUM(x) FROM t), SUM(SUM(x)) OVER ()."""
    while isinstance(expression, _SAME_SUM + (exp.Neg,)) or type(expression).__name__ in ("Nullif", "IgnoreNulls"):
        expression = expression.this
    if isinstance(expression, exp.Literal):
        return not expression.is_string
    if isinstance(expression, exp.Subquery):
        select = expression.this
        if not isinstance(select, exp.Select):               # a query used as a number gives one number, unless it looks at the row outside it
            return False
        own = {source.alias_or_name.lower() for source in select.find_all(exp.Table, exp.Subquery)}
        return all(not column.table or column.table.lower() in own for column in select.find_all(exp.Column))
    if isinstance(expression, exp.Window):
        return not expression.args.get("partition_by") and not expression.args.get("order") and not expression.args.get("alias") \
            and isinstance(expression.this, (exp.Sum, exp.Count))
    if isinstance(expression, (exp.Max, exp.Min, exp.Avg, exp.AnyValue, exp.First)) and isinstance(expression.this, exp.Column):
        return _is_constant(expression.this, node, table)    # MAX(t.total) of a total that is the same beside every row
    if isinstance(expression, (exp.Mul, exp.Div, exp.Add, exp.Sub)):
        return _is_constant(expression.this, node, table) and _is_constant(expression.expression, node, table)
    if isinstance(expression, exp.Column):                   # a total worked out in a step of its own, with no groups: one row
        inner = _step_inside(expression, node)
        if inner is None or isinstance(inner.expression, exp.Table):
            return False
        if _is_constant(inner.expression, inner, table):     # SUM(SUM(x)) OVER () in the step before
            return True
        if inner.expression.find(exp.AggFunc) is None or inner.expression.find(exp.Window) is not None:
            return False                                     # passed on as it is: a step without groups can still hold a row for each group
        select = inner.source if isinstance(inner.source, exp.Select) else inner.expression.find_ancestor(exp.Select)
        return select is not None and select.args.get("group") is None and _adds_up_of(inner, table) is True
    return False


def columns_listed(sql, table):
    """The names of the result's columns as the reader lists them, every star written out (SELECT * FROM t is the
    table's columns in order), in small letters; None for a column the query gave no name. None when the query
    cannot be read or a star could not be written out."""
    if not sql or table is None:
        return None
    read = _read(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns))
    if read is None:
        return None
    with _ONE_AT_A_TIME:
        if any(e.is_star for side in _sides(read[0]) for e in getattr(side, "expressions", [])):
            return None
        chosen = read[1].expression.selects
        return [None if not isinstance(e, exp.Alias) or str(e.alias).startswith("_col_") else str(e.alias).lower() for e in chosen]


@functools.lru_cache(maxsize=512)
def _role(sql, table_name, columns, name, position=None, starred=False):
    with _ONE_AT_A_TIME:
        node = _top(sql, table_name, columns, name, position, starred)
        if node is None:
            return None
        return _followed(node, {c.lower(): c for c in columns}, Role(kept=True, picked=True), False)


def _followed(node, known, found, joined):
    """The Role of the column at this step of its way, given what the steps further out found. joined: a query
    further out joins other rows to these."""
    while True:
        if isinstance(node.expression, exp.Table):          # the table itself: node.name is table.column
            found.source = known.get(str(node.name).split(".")[-1].strip('"').lower())
            if found.source is None:
                found.kept = found.picked = False
            return found
        if isinstance(node.source, _SETS):                  # the whole query is a UNION: its sides decide, not its first side
            return _of_sides(node, known, found)
        inner = node.expression.unalias()
        if isinstance(node.expression, (exp.Alias, exp.Column)):
            try:
                here = found.kept and _grouped_here(node.source, node.expression)
                found.grouped = found.grouped or (here and not joined)
                if here and joined and not found.joined:
                    found.joined, found.within = True, node.source
            except Exception:
                pass
            joined = joined or (isinstance(node.source, exp.Select) and bool(node.source.args.get("joins")))
        while isinstance(inner, _SAME_VALUE + _ONE_OF_THE_VALUES):
            if isinstance(inner, _ONE_OF_THE_VALUES) and not isinstance(inner, (exp.IgnoreNulls, exp.RespectNulls)):
                found.kept = False
            inner = inner.this
        if _year_of_a_date(inner):
            return Role(year=True, grouped=False)
        if not isinstance(inner, exp.Column) or not node.downstream:
            return Role()
        if len(node.downstream) == 1:
            node = node.downstream[0]
            continue
        if len({(str(c.table).lower(), str(c.name).lower()) for c in node.expression.find_all(exp.Column)}) != 1:
            return Role()                                   # worked out from several columns
        return _of_sides(node, known, found)                # one column, several ways down: a UNION, INTERSECT or EXCEPT


def _of_sides(node, known, found):
    """A column that comes from the sides of a UNION, INTERSECT or EXCEPT is what every side makes it; a side that
    gives NULL there adds no value (a row of totals). The rows of the sides together are no longer the groups of any
    one side."""
    sides = [_followed(side, known, Role(kept=True, picked=True), True) for side in node.downstream
             if not isinstance(_as_it_is(side.expression.unalias()), exp.Null)]
    if sides and all(side.year for side in sides):
        return Role(year=True, grouped=False)
    if not sides or sides[0].source is None or any(side.source != sides[0].source for side in sides):
        return Role()
    found.source = sides[0].source
    found.kept = found.kept and all(side.kept for side in sides)
    found.picked = found.picked and all(side.picked for side in sides)
    return found


# ---------------------------------------------------------------------------------------------------------------------
# How a column worked out from percentages is to be read. The file writes some columns with a % sign ("0.4%"), and the
# table keeps their numbers as written: 0.4 there is 0.4 percentage points. What the query then does decides what its
# result is, step by step, from the operation itself and never from how the query happens to be spelled:
#   the same number passed on, rounded, averaged, added to its like, times 1          still points      (0.4 is 0.4%)
#   points divided by 100, or times 0.01, either way round                            a fraction        (0.004 is 0.4%)
#   one such column divided by another                                                a fraction        (0.5 is 50%)
#   a fraction times 100                                                              points again
#   points times another column and divided by that column again (a weighted average)  still points
#   a total divided by the count of the very rows it added up (an average spelled out)  what the average would be
#   any of these divided by a count of rows (a count has no unit of its own)           still what it was
# The last line is about the unit only. Which rows the count takes is a different question, about the averaging rule,
# and has its own answer (averaging, below): 0.3 is 0.3% whether the total was divided by 3 rows or by 4.
# Anything else (points times a count, points squared, a function Arrawi does not know) is left unresolved: Arrawi
# then says nothing about percentages for that column, in place of guessing.
POINTS, FRACTION, PLAIN, UNRESOLVED = "points", "fraction", "plain", "unresolved"
_PASSED_ON = tuple(kind for kind in (getattr(exp, name, None) for name in (
    "Alias", "Paren", "Neg", "Cast", "TryCast", "Round", "Abs", "Avg", "Min", "Max", "Sum", "Median", "Quantile",
    "PercentileCont", "PercentileDisc", "AnyValue", "First", "Last", "Window", "Filter", "Distinct", "Nullif", "Floor", "Ceil",
    "Lag", "Lead", "FirstValue", "LastValue", "NthValue")) if kind)


class _Amount:
    """What a step of the query holds: points to a power (1 for a percentage column, 0 once two of them are divided),
    the other columns multiplied in or divided out, and the plain number it has been multiplied by."""

    def __init__(self, points=0, others=None, times=1.0, number=False, added=1, totals=None, difference=False):
        self.points, self.others, self.times, self.number = points, collections.Counter(others or {}), times, number
        self.added = added                                  # how many of its like were added together: (a + b) / 2 is their average
        self.totals = collections.Counter(totals or {})     # the rows it was totalled over (see _rows), each with how many times
        self.difference = difference                        # one of its like taken away from another: a change, not a level

    def same_kind(self, other):
        return self.points == other.points and self._others() == other._others() and math.isclose(self.times, other.times, rel_tol=1e-9)

    def _others(self):
        """The other things still multiplied in or divided out. A count that divides a total of the same rows is gone:
        SUM(x) / COUNT(x) is the average of x, whatever the query does around the two."""
        return {k: v for k, v in self.others.items() if v and not (v < 0 and self.totals.get(k, 0) >= -v)}


_PLAIN_SUMS = tuple(kind for kind in (getattr(exp, name, None) for name in (
    "Column", "Identifier", "Literal", "Paren", "Mul", "Div", "Add", "Sub", "Neg", "Cast", "TryCast", "DataType", "Round", "Abs",
    "Star", "Table")) if kind)
_COMPARED = tuple(kind for kind in (getattr(exp, name, None) for name in ("EQ", "NEQ", "GT", "GTE", "LT", "LTE")) if kind)


def _never_empty(condition):
    """The columns a condition leaves no empty value in: every "x IS NOT NULL" and every comparison of a column
    (x > 0), joined by AND. Lower case."""
    found, waiting = set(), [condition]
    while waiting:
        part = waiting.pop()
        while isinstance(part, exp.Paren):
            part = part.this
        if isinstance(part, exp.And):
            waiting += [part.this, part.expression]
        elif isinstance(part, exp.Not) and isinstance(part.this, exp.Is) and isinstance(part.this.expression, exp.Null):
            found |= {part.this.this.name.lower()} if isinstance(part.this.this, exp.Column) else set()
        elif isinstance(part, _COMPARED) or isinstance(part, exp.Between):
            sides = [part.this] + ([part.expression] if isinstance(part, _COMPARED) else [])
            found |= {side.name.lower() for side in sides if isinstance(side, exp.Column)}
    return found


def _counted(inside, any_value=False):
    """A count written with a condition inside it: SUM(CASE WHEN c THEN 1 ELSE 0 END), SUM(IF(c, 1, 0)),
    COUNT(CASE WHEN c THEN 1 END) all count the rows where c holds, as COUNT(*) FILTER (WHERE c) does.
    Gives (c, what each such row adds, whether every other row adds 0 and not nothing), or None when the expression
    is not that: branches that add different things, a column, CASE x WHEN ..."""
    while isinstance(inside, exp.Paren):
        inside = inside.this
    if isinstance(inside, exp.Case) and inside.this is None:
        pairs = [(branch.this, branch.args.get("true")) for branch in inside.args.get("ifs") or []]
        other = inside.args.get("default")
    elif isinstance(inside, exp.If):
        pairs, other = [(inside.this, inside.args.get("true"))], inside.args.get("false")
    else:
        return None

    def number(value):
        while isinstance(value, exp.Paren):
            value = value.this
        if not isinstance(value, exp.Literal) or value.is_string:
            return None
        try:
            return float(value.name)
        except ValueError:
            return None

    if not pairs or any(when is None or then is None for when, then in pairs):
        return None
    nothing = other is None or isinstance(other, exp.Null)
    if not nothing and number(other) != 0:
        return None
    if any_value:                                           # COUNT takes any value that is there
        if any(not isinstance(then, exp.Literal) for _, then in pairs):
            return None
        adds = 1.0
    else:
        values = {number(then) for _, then in pairs}
        if len(values) != 1 or None in values or 0.0 in values:
            return None
        adds = values.pop()
    if len(pairs) == 1:
        return pairs[0][0], adds, not nothing
    return exp.paren(functools.reduce(lambda a, b: exp.Or(this=exp.paren(a.copy()), expression=exp.paren(b.copy())), [when for when, _ in pairs])), adds, not nothing


def _rows(total, when=None, every=False):
    """Which rows a SUM or a COUNT goes over, as something two of them can be compared by: the query they stand in,
    their own FILTER and OVER, and the columns that must not be empty for a row to be taken. None when that cannot
    be said (DISTINCT, or an expression that can fill an empty value in). when: a condition written inside it that
    narrows the rows as a FILTER would (see _counted); every: every row is taken, whatever is inside."""
    inside = total.this
    plain = when is None and not every
    if inside is None or (plain and any(not isinstance(part, _PLAIN_SUMS) for part in inside.walk())):
        return None
    query = total.find_ancestor(exp.Select)
    if query is None:
        return None
    needed = {column.name.lower() for column in inside.find_all(exp.Column)} if plain else set()
    where = query.args.get("where")
    if where is not None:
        needed -= _never_empty(where.this)
    around, kept = [], total.parent
    if when is not None:
        needed -= _never_empty(when)
        around.append("WHERE " + when.sql(dialect="duckdb"))
    while isinstance(kept, (exp.Filter, exp.Window)):
        if isinstance(kept, exp.Filter):
            needed -= _never_empty(kept.expression.this)
            around.append(kept.expression.sql(dialect="duckdb"))
        else:
            around.append(kept.sql(dialect="duckdb").split(" OVER ", 1)[-1])
        kept = kept.parent
    rows = query.copy()                                     # the query without what it selects: the rows are what count
    rows.set("expressions", [])
    return ("rows", rows.sql(dialect="duckdb"), tuple(around), frozenset(needed))


def _amount(expression, node, signed):
    """The _Amount of one expression inside one step of the query, or None when it cannot be said."""
    if isinstance(expression, exp.Literal):
        try:
            return _Amount(times=float(expression.name), number=True) if not expression.is_string else None
        except ValueError:
            return None
    if isinstance(expression, exp.Column):
        wanted = (f"{expression.table}.{expression.name}" if expression.table else expression.name).lower()
        inner = [n for n in node.downstream if str(n.name).replace('"', "").lower() == wanted]
        return _amount_of(inner[0], signed) if len(inner) == 1 else None
    if isinstance(expression, exp.Count):
        counted = _counted(expression.this, any_value=True)
        if counted is not None and not counted[2]:          # COUNT(CASE WHEN c THEN 1 END): the rows where c holds
            narrowed = _rows(expression, when=counted[0])
            if narrowed is not None:
                return _Amount(others={narrowed: 1})
        return _Amount(others={_rows(expression) or ("rows", expression.sql(dialect="duckdb")): 1})
    if isinstance(expression, (exp.Sum, exp.Avg)) and _counted(expression.this) is not None:
        when, adds, zero = _counted(expression.this)        # 1 for each row where the condition holds: a count of those rows
        narrowed = _rows(expression, when=when)
        if narrowed is None:
            return None
        if isinstance(expression, exp.Sum):
            return _Amount(others={narrowed: 1}, times=adds)
        whole = _rows(expression, every=True)               # its average over every row is that count over all of them
        return _Amount(others={narrowed: 1, whole: -1}, times=adds) if zero and whole is not None else None
    if isinstance(expression, exp.Sum):
        added = _amount(expression.this, node, signed) if expression.this is not None else None
        rows = _rows(expression)
        if added is None or rows is None:
            return added
        return _Amount(added.points, added.others, added.times, added.number, added.added, added.totals + collections.Counter({rows: 1}),
                       added.difference)
    if isinstance(expression, (exp.Mul, exp.Div)):
        a, b = _amount(expression.this, node, signed), _amount(expression.expression, node, signed)
        if a is None or b is None or (isinstance(expression, exp.Div) and b.times == 0):
            return None
        sign = 1 if isinstance(expression, exp.Mul) else -1
        others = collections.Counter(a.others)
        for name, power in b.others.items():
            others[name] += sign * power
        totals = collections.Counter(a.totals)
        for rows, power in b.totals.items():
            totals[rows] += sign * power
        return _Amount(a.points + sign * b.points, others, a.times * b.times if sign == 1 else a.times / b.times, a.number and b.number,
                       max(a.added, b.added), totals,       # a change times a weight, or over a count or a plain number, is
                       (a.difference and b.points == 0)     # still a change (its average, its weighted mean); over a
                       or (b.difference and a.points == 0 and sign == 1))   # percentage, its own start, it is a relative change
    if isinstance(expression, (exp.Add, exp.Sub)):
        a, b = _amount(expression.this, node, signed), _amount(expression.expression, node, signed)
        if a is None or b is None:
            return None
        if a.number and b.number:
            return _Amount(times=a.times + b.times if isinstance(expression, exp.Add) else a.times - b.times, number=True)
        if a.number or b.number:                            # 100 - rate, rate + 0: still what the column is
            return b if a.number else a
        if not a.same_kind(b):
            return None
        if isinstance(expression, exp.Sub):                 # one taken from the other: what is left is the change between them
            return _Amount(a.points, a.others, a.times, added=max(a.added, b.added), totals=a.totals, difference=True)
        return _Amount(a.points, a.others, a.times, added=a.added + b.added, totals=a.totals, difference=a.difference and b.difference)
    if isinstance(expression, (exp.Coalesce, exp.Case)):
        if isinstance(expression, exp.Coalesce):
            parts = [expression.this] + list(expression.expressions)
        else:
            parts = [branch.args.get("true") for branch in expression.args.get("ifs") or []] + [expression.args.get("default")]
        found = [_amount(part, node, signed) for part in parts if part is not None and not isinstance(part, exp.Null)]
        named = [a for a in found if a is not None and not a.number]
        if any(a is None for a in found) or not named or not all(a.same_kind(named[0]) for a in named):
            return None
        return named[0]
    if isinstance(expression, _PASSED_ON) and expression.this is not None:
        return _amount(expression.this, node, signed)
    return None


def _amount_of(node, signed):
    if isinstance(node.expression, exp.Table):              # a column of the table itself
        column = str(node.name).split(".")[-1].strip('"').lower()
        return _Amount(points=1) if column in signed else _Amount(others={column: 1})
    if isinstance(node.source, exp.Union) or isinstance(node.expression, exp.Union):   # the same column from several queries
        found = [_amount_of(inner, signed) for inner in node.downstream]
        return found[0] if found and all(a is not None and a.same_kind(found[0]) for a in found) else None
    return _amount(node.expression, node, signed)


def reading(sql, table, name, signed, position=None):
    """How the numbers of one result column are to be read, given the table's columns written with a % sign (signed,
    lower case): POINTS (0.4 is 0.4%), FRACTION (0.5 is 50%), PLAIN (no such column goes into it) or UNRESOLVED."""
    signed = {str(c).lower() for c in signed}
    if not signed or table is None:
        return PLAIN
    if not sql:                                             # no query: the result is the table's own columns
        return POINTS if str(name).lower() in signed else PLAIN
    found = trace(sql, table, name, position)
    if not any(str(c).lower() in signed for c in found.columns):
        return PLAIN
    top = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position)
    if top is None:                                         # the query could not be followed: only a column passed on as it is
        return POINTS if found.as_is else UNRESOLVED
    amount = _amount_of(top, signed)
    if amount is None or amount.number:
        return UNRESOLVED
    left = amount._others()
    if amount.points == 0 and left and all(_a_count(key) for key in left):
        return PLAIN                                        # counts of rows only (COUNT(rate)): no percentage is in it
    if any(not _a_count(key) or power > 0 for key, power in left.items()) or (left and amount.points != 1):
        return UNRESOLVED                                   # only a percentage divided by a count keeps its unit
    def times(wanted):                                      # as it is, or the average of the ones added together
        return math.isclose(amount.times, wanted) or math.isclose(amount.times * amount.added, wanted)
    if amount.points == 1:
        return POINTS if times(1) else FRACTION if times(0.01) else UNRESOLVED
    if amount.points == 0:
        return FRACTION if times(1) else POINTS if times(100) else UNRESOLVED
    return UNRESOLVED


def _a_count(key):
    return isinstance(key, tuple) and key[:1] == ("rows",)


def _part_of_whole(counts):
    """One count over another is a share only when the query shows the first counts some of the very rows the second
    counts: the same query, and the same rows narrowed by a FILTER or by leaving out empty values. Orders over
    stores (COUNT(*) / COUNT(DISTINCT store)) is a rate, however small the number comes out."""
    if sorted(counts.values()) != [-1, 1]:
        return False
    part = next(key for key, power in counts.items() if power == 1)
    whole = next(key for key, power in counts.items() if power == -1)
    if len(part) != 4 or len(whole) != 4:                   # DISTINCT, or an expression that cannot be compared
        return False
    return part[1] == whole[1] and set(whole[2]) <= set(part[2]) and whole[3] <= part[3]


class Described:
    """What the operations of the query leave in one result column, as far as they can be followed:

    reading     how a percentage column that goes into it is left (reading, above)
    difference  it is one value taken from another of its kind (rate - last year's rate): a change, not a level
    count       it is a count of rows (COUNT, or counts added up)
    alone       the one table column it still is, in that column's own unit: the column, its total, average, lowest ...
    ratio       like over like (a count over a count, a total over a total of the same column): 1.0 when it is the
                plain ratio, 100.0 when the query multiplied it by 100. None for anything else (km over hours)
    followed    False when the query could not be followed for this column, so nothing above is known"""

    def __init__(self, reading=PLAIN, difference=False, count=False, alone=None, ratio=None, followed=False):
        self.reading, self.difference, self.count, self.alone, self.ratio, self.followed = reading, difference, count, alone, ratio, followed


def describe(sql, table, name, signed=(), position=None):
    """See Described. signed: the table's columns that are percentages (lower case)."""
    signed = {str(c).lower() for c in signed}
    if table is None:
        return Described()
    columns = {str(c).lower(): str(c) for c in table.columns}
    if not sql:                                             # no query: the result is the table's own columns
        own = columns.get(str(name).lower())
        return Described(reading(sql, table, name, signed, position), alone=own if own and own.lower() not in signed else None,
                         followed=own is not None)
    top = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position)
    amount = _amount_of(top, signed) if top is not None else None
    read = reading(sql, table, name, signed, position)
    if amount is None or amount.number:
        return Described(read)
    left = amount._others()
    one = math.isclose(amount.times, 1) or math.isclose(amount.times * amount.added, 1)
    found = Described(read, difference=bool(amount.difference), followed=True)
    if amount.points:
        return found
    counts = {key: power for key, power in left.items() if _a_count(key)}
    def once(wanted):                                       # counted once: the same count added to itself is counted twice
        return math.isclose(amount.times * amount.added, wanted) if counts else (
            math.isclose(amount.times, wanted) or math.isclose(amount.times * amount.added, wanted))
    if len(counts) == len(left):
        if len(counts) == 1 and list(counts.values()) == [1] and once(1):
            found.count = True
        elif not counts or _part_of_whole(counts):           # the same thing over its own total, or a part of the rows
            found.ratio = 1.0 if once(1) else 100.0 if once(100) else None
    elif len(left) == 1 and not counts and one:
        (column, power), = left.items()
        if power == 1 and isinstance(column, str) and column in columns:
            found.alone = columns[column]
    return found


def averaging(sql, table, name, position=None, scoped=False):
    """The columns whose empty values a spelled-out average counts as rows: for SUM(rate) / COUNT(*) that is ["rate"],
    because the total adds only the rows that have a rate and the count takes every row. [] for a real average
    (AVG(rate), SUM(rate) / COUNT(rate)), for a count of other rows chosen on purpose (another query, another
    filter), and for a query that cannot be followed. Whether the column has any empty value is for the caller to
    look up in the data: scoped=True gives [(column, a query that counts the rows the calculation takes and how many
    of them have no value, or None)]."""
    if not sql or table is None:
        return []
    top = _top(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name), position)
    amount = _amount_of(top, set()) if top is not None else None
    if amount is None:
        return []
    skipped = {}
    for count, power in amount._others().items():
        if not _a_count(count) or power >= 0 or len(count) != 4:
            continue
        for total in amount.totals:                         # the same query and the same FILTER: only the empty values differ
            if len(total) == 4 and total[1:3] == count[1:3] and count[3] < total[3]:
                for column in total[3] - count[3]:
                    skipped[column] = count
    known = {str(c).lower(): str(c) for c in table.columns}
    found = sorted(known[c] for c in skipped if c in known)
    return [(column, _rows_query(sql, skipped[column.lower()], column)) for column in found] if scoped else found


def _rows_query(sql, count, column):
    """A query that counts the rows one COUNT of the card's query goes over, and how many of them have no value in
    the column: the query's own FROM and WHERE (and the WITH parts it needs) and the count's own FILTER, without its
    grouping. None when that cannot be written down for certain (a count inside OVER, a HAVING)."""
    try:
        rows = sqlglot.parse_one(count[1], read="duckdb")
        if not isinstance(rows, exp.Select) or rows.args.get("having") is not None or any(" OVER " in f" {part} " or not part.upper().startswith("WHERE ")
                                                                                              for part in count[2]):
            return None
        for part in ("group", "order", "limit", "offset", "qualify", "distinct"):
            rows.set(part, None)
        for part in count[2]:
            rows = rows.where(part[len("WHERE "):], dialect="duckdb")
        name = exp.to_identifier(column, quoted=True).sql(dialect="duckdb")
        rows.set("expressions", [sqlglot.parse_one(f"COUNT(*) AS arrawi_rows", read="duckdb"),
                                 sqlglot.parse_one(f"COUNT(*) - COUNT({name}) AS arrawi_empty", read="duckdb")])
        whole = sqlglot.parse_one(str(sql).strip().rstrip(";"), read="duckdb")
        with_ = whole.args.get("with") or whole.args.get("with_")
        if with_ is not None and rows.args.get("with") is None and rows.args.get("with_") is None:
            rows.set("with_" if "with_" in whole.args else "with", with_.copy())
        return rows.sql(dialect="duckdb")
    except Exception:
        return None


def worked_out(sql, table, name):
    """How the query works a result column out: the SQL of each step that does more than pass it on. [] for a
    column taken from the table as it is, under any name."""
    found = trace(sql, table, name)
    if found is None:
        return _written_as(str(sql or ""), name)
    return found.expressions


_BARE = re.compile(r'^\s*(?:"?[\w ]+"?\.)?"?([^\W\d][\w ]*?)"?\s*$')


def _written_as(sql, name):
    """The parts of the query that work out a result column: every "<expression> AS name" in it, as text."""
    found = []
    for match in re.finditer(r"(?:\s+|(?<=\)))AS\s+\"?" + re.escape(str(name)) + r"\"?(?![\w])", sql, re.I):
        depth, at = 0, match.start()
        while at > 0:
            letter = sql[at - 1]
            if letter == ")":
                depth += 1
            elif letter == "(":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and (letter == "," or re.search(r"(?<![\w])SELECT\s*$", sql[:at], re.I)):
                break
            at -= 1
        found.append(sql[at:match.start()])
    return found


def names_every_column(sql):
    """True when the query can be read and every column it uses is written in it by name: no SELECT *, no t.*, no
    COLUMNS(...) and no column taken by its position (#1). The * of COUNT(*) is not a column. Only for such a query
    does "the query never names this column" mean that it does not use it."""
    try:
        tree = sqlglot.parse_one(str(sql).strip().rstrip(";"), read="duckdb")
    except Exception:
        return False
    if tree is None:
        return False
    for node in tree.walk():
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.AggFunc):
            return False
        if type(node).__name__ in ("Columns", "PositionalColumn"):
            return False
        if isinstance(node, exp.Anonymous) and str(node.name).lower() == "columns":      # how an older parser reads COLUMNS(...)
            return False
    return True


_PLAIN_PARTS = {"expressions", "from", "from_", "where", "group", "order", "distinct", "kind", "hint"}


def distinct_values_query(sql, table_name, column, rows=None):
    """A query for the different values of one column of the table among the rows a query takes, or None when that
    cannot be said for certain. It can be said for one plain SELECT from the table itself, with or without WHERE and
    GROUP BY, that writes every column it uses by name. Anything that chooses rows in another way (HAVING, LIMIT,
    QUALIFY, a join, an inner query, WITH, a sample, columns renamed in FROM) gives None: nothing is claimed.
    The column itself may stand in WHERE, in GROUP BY, in ORDER BY, alone in the list of columns, and counted or
    taken at its lowest or highest (COUNT(DISTINCT year), MIN(year)). Anywhere else (inside SUM(...) FILTER, CASE,
    arg_max) it picks which rows a figure is made of, so nothing is claimed either.
    rows: the number of rows the query gave. A LIMIT it did not reach left no row out, and is passed over."""
    if not sql or not names_every_column(sql):
        return None
    try:
        tree = sqlglot.parse_one(str(sql).strip().rstrip(";"), read="duckdb")
        limit = tree.args.get("limit") if isinstance(tree, exp.Select) else None
        if limit is not None and rows is not None and not tree.args.get("offset"):
            most = limit.expression
            if isinstance(most, exp.Literal) and not most.is_string and str(most.this).isdigit() and int(most.this) > rows \
                    and not any(value for key, value in limit.args.items() if key not in ("this", "expression")):
                tree.set("limit", None)
        for used in tree.find_all(exp.Column):
            if str(used.name).lower() != str(column).lower():
                continue
            parent = used.parent
            alone = isinstance(parent, (exp.Select, exp.Group)) or (isinstance(parent, exp.Alias) and isinstance(parent.parent, exp.Select)) \
                or (isinstance(parent, exp.Ordered) and isinstance(parent.parent, exp.Order) and isinstance(parent.parent.parent, exp.Select))
            counted = parent                                 # COUNT(DISTINCT year), MIN(year), MAX(year): a figure about the
            if isinstance(counted, exp.Distinct):            # years themselves, over every row taken
                counted = counted.parent
            if isinstance(counted, (exp.Count, exp.Min, exp.Max)) and counted.find_ancestor(exp.Filter, exp.Window) is None:
                above = counted.parent                       # also inside a sum: SUM(units) / COUNT(DISTINCT year)
                while isinstance(above, (exp.Div, exp.Mul, exp.Add, exp.Sub, exp.Paren, exp.Cast)):
                    above = above.parent
                alone = alone or isinstance(above, (exp.Select, exp.Alias))
            if isinstance(parent, exp.Ordered) and isinstance(parent.parent, exp.Order) and isinstance(parent.parent.parent, exp.Window) \
                    and not parent.parent.parent.args.get("partition_by") and parent.parent.parent.find_ancestor(exp.Filter) is None:
                alone = True                                 # LAG(units) OVER (ORDER BY year): an order, no row left out
            where = used.find_ancestor(exp.Where)            # the query's own WHERE, never the one of a FILTER
            if not alone and (where is None or where.parent is not tree):
                return None
        if isinstance(tree, exp.Select) and tree.args.get("distinct") is not None and tree.args["distinct"].args.get("on") is not None:
            return None                                      # DISTINCT ON keeps one row of each group and drops the rest
        if not isinstance(tree, exp.Select) or len(list(tree.find_all(exp.Select))) != 1 or tree.find(exp.Subquery) is not None:
            return None
        if any(value for key, value in tree.args.items() if key not in _PLAIN_PARTS):
            return None
        source = tree.args.get("from") or tree.args.get("from_")
        table = source.this if source is not None else None
        if not isinstance(table, exp.Table) or str(table.name).lower() != str(table_name).lower():
            return None
        alias = table.args.get("alias")
        if any(value for key, value in table.args.items() if key not in ("this", "alias")) or (alias is not None and alias.args.get("columns")):
            return None
        name = exp.to_identifier(str(column), quoted=True).sql(dialect="duckdb")
        where = tree.args.get("where")
        return f"SELECT DISTINCT {name} FROM {source.this.sql(dialect='duckdb')}" + (f" {where.sql(dialect='duckdb')}" if where is not None else "")
    except Exception:
        return None
