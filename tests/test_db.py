from __future__ import annotations

import psycopg
import pytest

from sql_copilot.db import Database, QueryError
from tests.conftest import assert_test_db


def test_refuses_non_test_database() -> None:
    with pytest.raises(RuntimeError):
        assert_test_db("postgresql://u:p@localhost:5433/sql_copilot")


def test_seed_row_counts(db: Database) -> None:
    n = db.execute("SELECT count(*) FROM tickets").rows[0][0]
    assert n > 5000
    total = sum(db.execute(f"SELECT count(*) FROM {t}").rows[0][0] for t in db.catalog.table_names)
    assert total > 45000


def test_every_table_and_column_is_documented(db: Database) -> None:
    assert len(db.catalog.tables) == 11
    for t in db.catalog.tables.values():
        assert t.comment, t.name
        for c in t.columns:
            assert c.comment, f"{t.name}.{c.name}"


def test_seed_is_deterministic(db: Database) -> None:
    a = db.execute("SELECT sum(amount_cents), count(*) FROM payments").rows
    import random

    from sql_copilot.db.seed import build

    data = build(random.Random(42))
    assert len(data["payments"]) == a[0][1]


def test_ro_role_cannot_write(db: Database, test_urls: tuple[str, str]) -> None:
    with pytest.raises(QueryError):
        db.execute("DELETE FROM tickets")
    with psycopg.connect(test_urls[1]) as conn:
        with pytest.raises(psycopg.Error):
            conn.execute("UPDATE plans SET name = 'x'")


def test_ro_role_statement_timeout(db: Database) -> None:
    with pytest.raises(QueryError, match="timeout"):
        db.execute("SELECT pg_sleep(6)")


def test_ro_role_settings(test_urls: tuple[str, str]) -> None:
    with psycopg.connect(test_urls[1]) as conn:
        assert conn.execute("SHOW search_path").fetchone() == ("app",)
        assert conn.execute("SHOW default_transaction_read_only").fetchone() == ("on",)
        assert conn.execute("SHOW statement_timeout").fetchone() == ("5s",)


def test_explain_cost(db: Database) -> None:
    p = db.explain("SELECT * FROM tickets t JOIN ticket_messages m USING (ticket_id)")
    assert p.total_cost > 0 and p.plan_rows > 0


def test_row_cap_and_truncation(db: Database) -> None:
    r = db.execute("SELECT * FROM ticket_messages")
    assert r.row_count == 500 and r.truncated
