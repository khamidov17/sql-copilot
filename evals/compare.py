"""Result-set comparison for execution accuracy.

Order-insensitive unless the gold query has an ORDER BY. Column names and column order are
ignored. Numbers match at 7 significant digits (about 1e-6 relative). Dates, timestamps at
midnight and YYYY-MM strings are normalized to the same date key.
"""

from __future__ import annotations

import re
from typing import Any

import sqlglot
from sqlglot import exp

_ISO_TS = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ]00:00:00(\.0+)?(\+00:00|Z)?$")
_YM = re.compile(r"^\d{4}-\d{2}$")


def norm(v: Any) -> tuple[int, Any]:
    if v is None:
        return (0, "")
    if isinstance(v, bool):
        return (1, v)
    if isinstance(v, int | float) or type(v).__name__ == "Decimal":
        return (2, float(f"{float(v):.7g}"))
    s = str(v).strip()
    m = _ISO_TS.match(s)
    if m:
        s = m.group(1)
    elif _YM.match(s):
        s = s + "-01"
    return (3, s)


def has_order_by(sql: str) -> bool:
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return "order by" in sql.lower()
    return isinstance(tree, exp.Query) and tree.args.get("order") is not None


def _rows(rows: list[list[Any]]) -> list[tuple[tuple[int, Any], ...]]:
    return [tuple(sorted((norm(v) for v in r), key=lambda t: (t[0], str(t[1])))) for r in rows]


def results_match(gold_rows: list[list[Any]], got_rows: list[list[Any]], ordered: bool) -> bool:
    if len(gold_rows) != len(got_rows):
        return False
    a, b = _rows(gold_rows), _rows(got_rows)
    if ordered:
        return a == b
    key = lambda r: [(t[0], str(t[1])) for t in r]  # noqa: E731
    return sorted(a, key=key) == sorted(b, key=key)
