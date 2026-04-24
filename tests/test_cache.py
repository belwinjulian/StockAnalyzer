"""Tests for the DuckDB cache layer."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from stock_research.cache import Cache


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now = self.now + timedelta(**kwargs)


def _make_cache(tmp_path: Path, clock: FakeClock) -> Cache:
    return Cache(db_path=tmp_path / "test.duckdb", clock=clock)


def test_put_then_get_roundtrip(tmp_path: Path) -> None:
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    cache = _make_cache(tmp_path, clock)
    cache.put("k", "src", {"a": 1}, ttl_seconds=60)
    got = cache.get("k")
    assert got is not None
    payload, fetched_at = got
    assert payload == {"a": 1}
    assert fetched_at == clock.now
    cache.close()


def test_get_returns_none_when_miss(tmp_path: Path) -> None:
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    cache = _make_cache(tmp_path, clock)
    assert cache.get("nope") is None
    cache.close()


def test_get_returns_none_when_expired(tmp_path: Path) -> None:
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    cache = _make_cache(tmp_path, clock)
    cache.put("k", "src", "v", ttl_seconds=60)
    clock.advance(seconds=61)
    assert cache.get("k") is None
    cache.close()


def test_put_overwrites_existing_key(tmp_path: Path) -> None:
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    cache = _make_cache(tmp_path, clock)
    cache.put("k", "src", "v1", ttl_seconds=60)
    clock.advance(seconds=10)
    cache.put("k", "src", "v2", ttl_seconds=60)
    got = cache.get("k")
    assert got is not None
    assert got[0] == "v2"
    cache.close()
