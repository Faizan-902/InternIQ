"""Actual quota SQL through a disposable local PG bridge, never a hosted DB."""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.fetchers.job_search import QueryCache
from tools.persistence import NeonPostgresBackend

dsn = "postgresql://synthetic@ep-test.interniq.invalid/postgres"
bridge = os.environ.get("INTERNIQ_TEST_SQL_BRIDGE", "")
if os.environ.get("DATABASE_URL") != dsn or not bridge.startswith("http://127.0.0.1:"):
    raise RuntimeError("Requires the disposable combined-test SQL bridge")


def cache():
    backend = NeonPostgresBackend(dsn)
    backend.endpoint = bridge + "/sql"
    return QueryCache(backend=backend)


caches = [cache() for _ in range(8)]
prefix = "fixture_" + uuid4().hex
clock = 1_800_000_000.0


def reservations(provider, limit, interval, count):
    gate = Barrier(count)
    def reserve(instance):
        gate.wait(timeout=10)
        return instance.reserve(provider, limit, interval, now=clock)
    with ThreadPoolExecutor(max_workers=count) as executor:
        return sum(executor.map(reserve, caches[:count]))


assert reservations(prefix + "_interval", 10, 60, 2) == 1
assert reservations(prefix + "_daily", 3, 0, 8) == 3
legacy = prefix + "_legacy"
day = datetime.fromtimestamp(clock, UTC).date().isoformat()
caches[0].backend.execute("INSERT INTO quota VALUES(?,?,?)", (legacy, day, 2))
caches[0].backend.execute("INSERT INTO provider_interval VALUES(?,?)", (legacy, clock))
upgraded = cache()
assert not upgraded.reserve(legacy, 2, now=clock + 60)
assert upgraded.reserve(legacy, 2, now=clock + 86400)
print(json.dumps({"all_passed": True, "checks": ["postgres_atomic_provider_interval", "postgres_atomic_daily_quota", "postgres_legacy_quota_migration"], "scope": "Actual local PostgreSQL through test-only Neon transport bridge; no hosted credentials"}))
