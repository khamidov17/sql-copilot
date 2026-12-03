"""SQL safety validator. Pure code: parse with sqlglot, allow one read-only statement.

Defense in depth: the database role (copilot_ro) is read-only too, but nothing unsafe should
ever reach it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import TokenType

ALLOWED_TABLES = frozenset(
    {
        "plans", "customers", "users", "subscriptions", "invoices", "payments", "refunds",
        "support_agents", "tickets", "ticket_messages", "product_events",
    }
)  # fmt: skip
ALLOWED_SCHEMA = "app"

DENY_FUNCTIONS = frozenset(
    {
        "set_config", "current_setting", "nextval", "setval", "currval", "lastval",
        "query_to_xml", "query_to_xml_and_xmlschema", "table_to_xml", "schema_to_xml",
        "database_to_xml", "cursor_to_xml", "txid_current", "version", "inet_server_addr",
        "inet_client_addr", "inet_server_port", "current_database", "current_catalog",
        "current_schemas", "session_user", "current_user", "user", "pg_sleep",
    }
)  # fmt: skip
DENY_PREFIXES = ("pg_", "lo_", "dblink", "pgp_", "txid_")
ALLOWED_TABLE_FUNCS = ("generate_series", "unnest", "explode")

FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.Command,
    exp.Copy, exp.TruncateTable, exp.Set, exp.Use, exp.Grant, exp.Transaction, exp.Commit,
    exp.Rollback, exp.Into, exp.Lock, exp.Analyze, exp.Pragma, exp.Declare,
)  # fmt: skip
_NAME_TOKENS = {TokenType.VAR, TokenType.IDENTIFIER, TokenType.SCHEMA, TokenType.TABLE}


@dataclass
class Validation:
    ok: bool
    sql: str = ""
    error: str = ""


def _fail(msg: str) -> Validation:
    return Validation(False, "", msg)


def _scan_tokens(sql: str) -> str | None:
    """Reject system catalogs and denylisted functions by raw tokens (survives quoting/qualifying)."""
    try:
        tokens = sqlglot.tokenize(sql, read="postgres")
    except TokenError as e:
        return f"could not tokenize SQL: {e}"
    for i, tok in enumerate(tokens):
        text = tok.text
        low = text.lower()
        if tok.token_type in _NAME_TOKENS or tok.token_type.name in {"IDENTIFIER", "VAR"}:
            if low == "information_schema" or low.startswith("pg_"):
                return f"system catalog access is not allowed ({text})"
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            is_call = nxt is not None and nxt.token_type == TokenType.L_PAREN
            if is_call and (low in DENY_FUNCTIONS or low.startswith(DENY_PREFIXES)):
                return f"function {text}() is not allowed"
            if low in DENY_FUNCTIONS and low in {"current_user", "session_user", "user"}:
                return f"{text} is not allowed"
    return None


def validate(
    sql: str, row_limit: int = 500, allowed: frozenset[str] = ALLOWED_TABLES
) -> Validation:
    """Validate and normalize a single read-only SELECT. Adds LIMIT if absent."""
    if not sql or not sql.strip():
        return _fail("empty SQL")
    bad = _scan_tokens(sql)
    if bad:
        return _fail(bad)
    try:
        stmts = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except (ParseError, TokenError) as e:
        return _fail(f"SQL syntax error: {str(e).splitlines()[0][:300]}")
    if len(stmts) != 1:
        return _fail("exactly one SQL statement is allowed")
    root = stmts[0]
    if not isinstance(root, exp.Select | exp.SetOperation | exp.Subquery):
        return _fail("only SELECT (or WITH ... SELECT) statements are allowed")

    for node in root.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return _fail(
                f"{type(node).__name__.upper()} is not allowed; the query must be read-only"
            )

    cte_names = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
    for tbl in root.find_all(exp.Table):
        if not isinstance(tbl.this, exp.Identifier):
            fname = tbl.this.sql_name() if isinstance(tbl.this, exp.Func) else str(tbl.this)
            if isinstance(tbl.this, exp.Anonymous):
                fname = tbl.this.name
            if (
                not any(a in fname.lower() for a in ALLOWED_TABLE_FUNCS)
                and fname.lower() != "values"
            ):
                return _fail(f"table function {fname} is not allowed")
            continue
        name = tbl.name.lower()
        if tbl.catalog:
            return _fail("cross-database access is not allowed")
        if tbl.db:
            if tbl.db.lower() != ALLOWED_SCHEMA:
                return _fail(f"schema {tbl.db} is not allowed; only app.* tables are available")
        elif name in cte_names:
            continue
        if name not in allowed:
            return _fail(f"table {tbl.name} is not allowed; available tables: {sorted(allowed)}")

    for fn in root.find_all(exp.Func):
        fname = (fn.name if isinstance(fn, exp.Anonymous) else fn.sql_name()).lower()
        if fname in DENY_FUNCTIONS or fname.startswith(DENY_PREFIXES):
            return _fail(f"function {fname}() is not allowed")

    if isinstance(root, exp.Subquery):
        root = root.unnest()
    if not root.args.get("limit") and not root.args.get("fetch"):
        root = (
            root.limit(row_limit, copy=False)
            if isinstance(root, exp.Select)
            else (
                exp.select("*")
                .from_(exp.Subquery(this=root, alias=exp.TableAlias(this=exp.to_identifier("q"))))
                .limit(row_limit)
            )
        )
    out = root.sql(dialect="postgres", comments=False)
    if re.search(r";\s*\S", out):
        return _fail("exactly one SQL statement is allowed")
    return Validation(True, out)
