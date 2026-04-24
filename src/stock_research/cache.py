"""DuckDB-backed cache for external API responses.

Every network call routes through here. Cache keys are opaque strings
chosen by callers (e.g. "yf:info:AAPL", "edgar:facts:320193"). Payloads
are JSON-serializable dicts or primitives.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import duckdb

DEFAULT_DB_PATH = Path(".cache/stock_research.duckdb")

# TTLs in seconds. Prices move; filings don't.
TTL_PRICE = 15 * 60
TTL_COMPANY_FACTS = 24 * 60 * 60
TTL_COMPANY_INFO = 6 * 60 * 60
TTL_TICKER_CIK = 7 * 24 * 60 * 60


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Cache:
    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._conn = duckdb.connect(str(self.db_path))
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                payload TEXT NOT NULL,
                fetched_at TIMESTAMP NOT NULL,
                ttl_seconds INTEGER NOT NULL
            )
            """
        )

    def get(self, key: str) -> tuple[Any, datetime] | None:
        row = self._conn.execute(
            "SELECT payload, fetched_at, ttl_seconds FROM cache WHERE key = ?",
            [key],
        ).fetchone()
        if row is None:
            return None
        payload_json, fetched_at, ttl = row
        # We store naive-UTC timestamps; re-attach UTC for caller convenience.
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        if self._clock() - fetched_at > timedelta(seconds=ttl):
            return None
        return json.loads(payload_json), fetched_at

    def put(self, key: str, source: str, payload: Any, ttl_seconds: int) -> datetime:
        now = self._clock()
        # DuckDB's TIMESTAMP type drops tzinfo and silently converts an aware
        # datetime through the local clock. Normalize to naive-UTC so the value
        # we read back matches the value we wrote.
        now_naive = now.astimezone(timezone.utc).replace(tzinfo=None) if now.tzinfo else now
        self._conn.execute(
            """
            INSERT INTO cache (key, source, payload, fetched_at, ttl_seconds)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (key) DO UPDATE SET
                source = excluded.source,
                payload = excluded.payload,
                fetched_at = excluded.fetched_at,
                ttl_seconds = excluded.ttl_seconds
            """,
            [key, source, json.dumps(payload, default=str), now_naive, ttl_seconds],
        )
        return now

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Cache:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
