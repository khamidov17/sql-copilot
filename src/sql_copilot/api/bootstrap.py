"""Container start-up helper: seed the Relay database if it is empty, with retries."""

from __future__ import annotations

import sys
import time

import psycopg

from sql_copilot.config import get_settings
from sql_copilot.db.seed import seed


def seeded(url: str) -> bool:
    with psycopg.connect(url) as conn:
        row = conn.execute("SELECT to_regclass('app.tickets')").fetchone()
        if row is None or row[0] is None:
            return False
        count = conn.execute("SELECT count(*) FROM app.tickets").fetchone()
        return bool(count and count[0] > 0)


def main() -> int:
    url = get_settings().database_url
    for attempt in range(30):
        try:
            if seeded(url):
                print("database already seeded")
            else:
                print("seeding database...", seed(url))
            return 0
        except psycopg.OperationalError as e:
            print(f"waiting for database ({attempt + 1}/30): {e}", file=sys.stderr)
            time.sleep(2)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
