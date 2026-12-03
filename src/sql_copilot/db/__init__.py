from __future__ import annotations

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from sql_copilot.db.catalog import Catalog, load_catalog
from sql_copilot.db.executor import Database, QueryError

__all__ = ["Catalog", "Database", "QueryError", "ensure_database", "load_catalog", "with_dbname"]


def with_dbname(url: str, dbname: str) -> str:
    return make_conninfo(url, dbname=dbname)


def dbname_of(url: str) -> str:
    return str(conninfo_to_dict(url).get("dbname", ""))


def ensure_database(url: str) -> None:
    """Create the database named in url if it does not exist."""
    name = dbname_of(url)
    with psycopg.connect(with_dbname(url, "postgres"), autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
