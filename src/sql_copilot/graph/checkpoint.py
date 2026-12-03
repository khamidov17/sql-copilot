from __future__ import annotations

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def postgres_checkpointer(url: str) -> PostgresSaver:
    """Long-lived PostgresSaver backed by a connection pool (owner URL). Calls setup()."""
    pool = ConnectionPool(
        url,
        max_size=5,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    saver = PostgresSaver(pool)  # type: ignore[arg-type]
    saver.setup()
    return saver
