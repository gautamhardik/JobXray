"""The same store on PostgreSQL. Runs only where TEST_DATABASE_URL is set (CI)."""

import os

import pytest

from app.store import Store

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


def test_every_store_operation_on_postgresql():
    store = Store(URL)
    try:
        job = store.create([{"key": "read"}], "hash")
        assert store.save_steps(job, []) and store.get(job)["status"] == "running"
        store.finish(job, result="{}")
        copy = store.copy_recent("hash", 60)
        assert store.get(copy)["result"] == "{}"
        assert [store.count("x", 86400), store.count("x", 86400)] == [1, 2]
        store.remember("kind", "key", {"a": 1}, 60)
        store.remember("kind", "key", {"a": 2}, 60)
        assert store.recall("kind", "key") == {"a": 2}
        assert store.keyed_hash("v") == store.keyed_hash("v")
        assert store.health()["done"] == 2
        store.clean_up(every=0)
        assert store.delete(job) and not store.save_steps(job, [])
    finally:
        for table in ("investigations", "counters", "lookups"):
            store._run(f"DROP TABLE IF EXISTS {table}")
        store.close()
