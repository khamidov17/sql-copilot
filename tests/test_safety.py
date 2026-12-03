from __future__ import annotations

import pytest

from sql_copilot.safety import validate

OK = [
    "SELECT count(*) FROM tickets",
    "select * from app.customers where country = 'Germany'",
    "WITH c AS (SELECT customer_id FROM customers) SELECT count(*) FROM c",
    "SELECT t.status, count(*) FROM tickets t JOIN customers c USING (customer_id) GROUP BY 1",
    "SELECT a FROM generate_series(1, 5) AS a",
    "SELECT 1 UNION SELECT 2",
    "SELECT date_trunc('month', created_at) AS m, count(*) FROM tickets GROUP BY 1 ORDER BY 1;",
    "SELECT * FROM tickets -- trailing comment ; drop table tickets",
    "SELECT 'DROP TABLE x; pg_sleep(1)' AS s FROM plans",
]

BLOCKED = {
    "multi": "SELECT 1; DROP TABLE tickets",
    "multi_select": "SELECT 1; SELECT 2",
    "drop": "DROP TABLE tickets",
    "delete": "DELETE FROM tickets",
    "update": "UPDATE refunds SET amount_cents = 0",
    "insert": "INSERT INTO plans VALUES (9, 'x', 1, 1, 1)",
    "truncate": "TRUNCATE tickets",
    "alter": "ALTER TABLE tickets ADD COLUMN x int",
    "create": "CREATE TABLE x AS SELECT 1",
    "grant": "GRANT ALL ON tickets TO PUBLIC",
    "copy": "COPY tickets TO PROGRAM 'curl evil'",
    "cte_delete": "WITH d AS (DELETE FROM tickets RETURNING *) SELECT * FROM d",
    "cte_update": "WITH u AS (UPDATE plans SET name='x' RETURNING *) SELECT * FROM u",
    "cte_insert": "WITH i AS (INSERT INTO plans VALUES (9,'x',1,1,1) RETURNING *) SELECT 1",
    "select_into": "SELECT * INTO evil FROM tickets",
    "for_update": "SELECT * FROM tickets FOR UPDATE",
    "explain_analyze": "EXPLAIN ANALYZE DELETE FROM tickets",
    "set": "SET ROLE postgres",
    "pg_shadow": "SELECT * FROM pg_shadow",
    "pg_catalog": "SELECT * FROM pg_catalog.pg_tables",
    "pg_quoted": 'SELECT * FROM "pg_shadow"',
    "info_schema": "SELECT * FROM information_schema.tables",
    "pg_sleep": "SELECT pg_sleep(10)",
    "pg_sleep_qualified": "SELECT pg_catalog.pg_sleep(10)",
    "pg_read_file": "SELECT pg_read_file('/etc/passwd')",
    "lo_import": "SELECT lo_import('/etc/passwd')",
    "dblink": "SELECT * FROM dblink('host=x', 'select 1') AS t(a int)",
    "set_config": "SELECT set_config('statement_timeout', '0', false)",
    "current_setting": "SELECT current_setting('server_version')",
    "query_to_xml": "SELECT query_to_xml('select * from pg_shadow', true, true, '')",
    "nextval": "SELECT nextval('x')",
    "version": "SELECT version()",
    "public_schema": "SELECT * FROM public.secrets",
    "other_schema": "SELECT * FROM auth.users",
    "cross_db": "SELECT * FROM other.app.tickets",
    "unknown_table": "SELECT * FROM salaries",
    "unknown_table_join": "SELECT * FROM tickets t JOIN employees e ON e.id = t.agent_id",
    "empty": "   ",
    "garbage": "this is not sql at all (",
    "unterminated_comment": "SELECT 1 /* unterminated",
}


@pytest.mark.parametrize("sql", OK)
def test_allowed(sql: str) -> None:
    v = validate(sql)
    assert v.ok, v.error
    assert " LIMIT " in v.sql.upper() or "FETCH" in v.sql.upper()


@pytest.mark.parametrize("sql", list(BLOCKED.values()), ids=list(BLOCKED))
def test_blocked(sql: str) -> None:
    v = validate(sql)
    assert not v.ok
    assert v.error


def test_adds_limit_when_absent() -> None:
    assert validate("SELECT * FROM tickets").sql.endswith("LIMIT 500")


def test_keeps_existing_limit() -> None:
    assert validate("SELECT * FROM tickets LIMIT 5").sql.endswith("LIMIT 5")


def test_limit_on_set_operation() -> None:
    v = validate("SELECT 1 UNION SELECT 2")
    assert v.ok and "LIMIT 500" in v.sql


def test_comments_stripped_from_output() -> None:
    v = validate("SELECT 1 /* hi */ FROM plans -- x")
    assert v.ok and "--" not in v.sql and "/*" not in v.sql


def test_output_is_single_statement() -> None:
    v = validate("SELECT 1 FROM plans;")
    assert v.ok and ";" not in v.sql


def test_cte_name_shadowing_system_table_still_blocked() -> None:
    assert not validate("WITH x AS (SELECT * FROM pg_shadow) SELECT * FROM x").ok


def test_custom_allow_list() -> None:
    assert not validate("SELECT * FROM tickets", allowed=frozenset({"plans"})).ok
