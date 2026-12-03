"""Read-only query execution. Always connects as copilot_ro (DATABASE_URL_RO)."""

from __future__ import annotations

import datetime as dt
import decimal
import uuid
from dataclasses import dataclass
from typing import Any

import psycopg

from sql_copilot.db.catalog import Catalog, load_catalog


class QueryError(Exception):
    """A database error that the agent may repair by rewriting the SQL."""


@dataclass
class Plan:
    total_cost: float
    plan_rows: int


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool


def jsonable(v: Any) -> Any:
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dt.datetime | dt.date | dt.time):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, bytes | memoryview):
        return "<binary>"
    if isinstance(v, list | tuple):
        return [jsonable(x) for x in v]
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    return v


class Database:
    def __init__(self, url_ro: str, max_rows: int = 500):
        self.url = url_ro
        self.max_rows = max_rows
        self._catalog: Catalog | None = None

    def _connect(self) -> psycopg.Connection:
        conn = psycopg.connect(self.url, autocommit=True)
        conn.read_only = True
        return conn

    @property
    def catalog(self) -> Catalog:
        if self._catalog is None:
            self._catalog = load_catalog(self.url)
        return self._catalog

    def explain(self, sql: str) -> Plan:
        try:
            with self._connect() as conn:
                row = conn.execute("EXPLAIN (FORMAT JSON) " + sql).fetchone()
        except psycopg.Error as e:
            raise QueryError(str(e).strip().splitlines()[0]) from e
        assert row is not None
        plan = row[0][0]["Plan"]
        return Plan(float(plan["Total Cost"]), int(plan["Plan Rows"]))

    def execute(self, sql: str) -> QueryResult:
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(sql)  # type: ignore[call-overload]
                cols = [d.name for d in cur.description or []]
                fetched = cur.fetchmany(self.max_rows + 1)
        except psycopg.Error as e:
            raise QueryError(str(e).strip().splitlines()[0]) from e
        truncated = len(fetched) > self.max_rows
        rows = [[jsonable(v) for v in r] for r in fetched[: self.max_rows]]
        return QueryResult(cols, rows, len(rows), truncated)
