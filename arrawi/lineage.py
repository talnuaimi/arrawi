"""Where a column of a result comes from in the query: which columns of the table it is worked out from, and how.

The query is read as a tree, step by step through every WITH part and inner query, so a name is followed to the thing
it really is: in  WITH c AS (SELECT sales AS customer_id FROM data) SELECT customer_id AS sales FROM c  the result's
sales is the table's sales, whatever it was called on the way. The steps that check the words, mark the numbers and
choose the chart all ask here, so they agree.
"""
import functools
import re

from sqlglot import exp
from sqlglot.lineage import lineage


class Trace:
    """One result column followed back through the query.

    expressions  how it is worked out at each step, outermost first, as SQL text
    columns      the table's columns it comes from, as the table names them
    as_is        True when no step does anything to it but pass it on or rename it; then it is columns[0]
    """

    def __init__(self, expressions, columns, as_is):
        self.expressions, self.columns, self.as_is = expressions, columns, as_is


def trace(sql, table, name):
    """The Trace of one result column, or None when there is no query, no table or the query cannot be followed."""
    if not sql or table is None:
        return None
    return _trace(str(sql).strip().rstrip(";"), str(table.name), tuple(str(c) for c in table.columns), str(name))


@functools.lru_cache(maxsize=512)
def _trace(sql, table_name, columns, name):
    known = {c.lower(): c for c in columns}
    try:
        top = lineage(name, sql, dialect="duckdb", schema={table_name: {c: "text" for c in columns}})
    except Exception:                                       # a query the reader cannot follow: read as written instead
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
