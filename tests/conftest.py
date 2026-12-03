from __future__ import annotations

import os

import pytest

from sql_copilot.config import Settings
from sql_copilot.db import Database, dbname_of, ensure_database, with_dbname
from sql_copilot.db.seed import seed

BASE_OWNER = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/sql_copilot_test"
)
BASE_RO = os.environ.get(
    "TEST_DATABASE_URL_RO", "postgresql://copilot_ro:copilot_ro@localhost:5433/sql_copilot_test"
)


def assert_test_db(url: str) -> None:
    if not dbname_of(url).endswith("_test"):
        raise RuntimeError(f"refusing to run tests against non-test database {dbname_of(url)!r}")


@pytest.fixture(scope="session")
def test_urls() -> tuple[str, str]:
    owner = with_dbname(BASE_OWNER, dbname_of(BASE_OWNER))
    ro = with_dbname(BASE_RO, dbname_of(BASE_RO))
    assert_test_db(owner)
    assert_test_db(ro)
    ensure_database(owner)
    seed(owner)
    return owner, ro


@pytest.fixture(scope="session")
def settings(test_urls: tuple[str, str]) -> Settings:
    owner, ro = test_urls
    return Settings(
        database_url=owner, database_url_ro=ro, llm_provider="fake", llm_cache=False, _env_file=None
    )  # type: ignore[call-arg]


@pytest.fixture(scope="session")
def db(settings: Settings) -> Database:
    assert_test_db(settings.database_url_ro)
    return Database(settings.database_url_ro, settings.row_limit)
