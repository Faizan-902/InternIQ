"""Independent cache instances must share one atomic quota/interval decision."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from tools.fetchers.job_search import QueryCache

CLOCK = 1_800_000_000.0


def test_concurrent_interval_reservations_only_accept_one(tmp_path):
    caches = [QueryCache(str(tmp_path / "shared.sqlite3")) for _ in range(2)]
    start = Barrier(2)
    legacy_read = Barrier(2)
    # Deterministically expose the original read-then-update race if reintroduced.
    for cache in caches:
        read = cache.backend.fetchone
        def synchronized(sql, params=(), original=read):
            result = original(sql, params)
            if "SELECT last_call FROM provider_interval" in sql:
                legacy_read.wait(timeout=5)
            return result
        cache.backend.fetchone = synchronized

    def reserve(cache):
        start.wait(timeout=5)
        return cache.reserve("remotive", 4, 31, now=CLOCK)
    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = list(pool.map(reserve, caches))
    assert sum(accepted) == 1
    row = caches[0].backend.fetchone("SELECT * FROM source_request_reservations WHERE provider=?", ("remotive",))
    assert row["calls"] == 1 and row["last_call"] == CLOCK


def test_concurrent_daily_reservations_do_not_exceed_limit(tmp_path):
    caches = [QueryCache(str(tmp_path / "shared.sqlite3")) for _ in range(8)]
    start = Barrier(len(caches))
    def reserve(cache):
        start.wait(timeout=5)
        return cache.reserve("adzuna", 3, now=CLOCK)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, caches)) == 3


def test_rejected_interval_does_not_spend_daily_quota_or_advance_clock():
    cache = QueryCache(":memory:")
    try:
        assert cache.reserve("remotive", 2, 31, now=CLOCK)
        assert not cache.reserve("remotive", 2, 31, now=CLOCK + 30)
        assert cache.reserve("remotive", 2, 31, now=CLOCK + 31)
        assert not cache.reserve("remotive", 2, 31, now=CLOCK + 62)
        row = cache.backend.fetchone("SELECT * FROM source_request_reservations WHERE provider=?", ("remotive",))
        assert row["calls"] == 2 and row["last_call"] == CLOCK + 31
    finally:
        cache.close()


def test_new_day_resets_daily_count_but_backward_clock_is_rejected():
    cache = QueryCache(":memory:")
    try:
        assert cache.reserve("adzuna", 1, now=CLOCK)
        assert not cache.reserve("adzuna", 1, now=CLOCK - 1)
        assert not cache.reserve("adzuna", 1, now=CLOCK + 1)
        assert cache.reserve("adzuna", 1, now=CLOCK + 86400)
        assert not cache.reserve("adzuna", 1, now=CLOCK)
    finally:
        cache.close()


def test_migration_preserves_legacy_usage_and_latest_interval(tmp_path):
    path = str(tmp_path / "legacy.sqlite3")
    cache = QueryCache(path)
    day = "2027-01-15"
    from datetime import UTC, datetime
    now = datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp() + 100
    cache.backend.execute("INSERT INTO quota VALUES(?,?,?)", ("adzuna", day, 2))
    cache.backend.execute("INSERT INTO provider_interval VALUES(?,?)", ("adzuna", now))
    upgraded = QueryCache(path)
    assert not upgraded.reserve("adzuna", 2, now=now + 60)
    assert upgraded.reserve("adzuna", 2, now=now + 86400)
    reopened = QueryCache(path)
    assert not reopened.reserve("adzuna", 2, 60, now=now + 86401)


@pytest.mark.parametrize("kwargs", [{"daily_limit": 0}, {"daily_limit": True}, {"daily_limit": 1.5},
    {"min_interval_seconds": -1}, {"min_interval_seconds": float("nan")},
    {"now": float("inf")}, {"now": True}, {"now": -1}])
def test_invalid_limits_fail_before_reservation(kwargs):
    cache = QueryCache(":memory:")
    try:
        with pytest.raises(ValueError):
            cache.reserve("adzuna", **{"daily_limit": 2, "now": CLOCK, **kwargs})
        assert cache.backend.fetchone("SELECT COUNT(*) AS count FROM source_request_reservations")["count"] == 0
    finally:
        cache.close()
