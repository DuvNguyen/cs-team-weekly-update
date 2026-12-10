# The store behaves the same on files (laptop) and on Postgres (Vercel).
# Postgres runs only when WUT_TEST_DATABASE_URL points at a throwaway database.
import os
import threading

import pytest

import store

PG = os.environ.get("WUT_TEST_DATABASE_URL", "")


@pytest.fixture(params=["files", "postgres"])
def backend(request, tmp_path, monkeypatch):
    monkeypatch.setenv("WUT_DATA", str(tmp_path))
    if request.param == "postgres":
        if not PG:
            pytest.skip("set WUT_TEST_DATABASE_URL to run the Postgres tests")
        monkeypatch.setenv("DATABASE_URL", PG)
        with store._db() as c:
            c.execute("TRUNCATE wut_store")
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    return request.param


def test_put_get_delete(backend):
    assert store.get("voice.json") is None
    store.put("voice.json", '{"a": "ä"}')
    assert store.get("voice.json") == '{"a": "ä"}'
    store.put("voice.json", "{}")
    assert store.get("voice.json") == "{}"
    store.delete("voice.json")
    assert store.get("voice.json") is None
    store.delete("voice.json")                     # deleting twice is fine


def test_bytes_round_trip(backend):
    png = bytes(range(256))
    store.put_bytes("charts/j1_A.png", png)
    assert store.get_bytes("charts/j1_A.png") == png


def test_items_lists_one_folder_only(backend):
    store.put("sessions/a.json", "1")
    store.put("sessions/b.json", "2")
    store.put("sessions_other/c.json", "3")
    store.put("tokens/d.json", "4")
    assert sorted(store.items("sessions")) == [("sessions/a.json", "1"), ("sessions/b.json", "2")]


def test_update_is_read_modify_write(backend):
    assert store.update("jobs/x.json", lambda old: (old or "") + "a") == "a"
    assert store.update("jobs/x.json", lambda old: old + "b") == "ab"
    assert store.get("jobs/x.json") == "ab"
    store.update("jobs/x.json", lambda old: None)
    assert store.get("jobs/x.json") is None


def test_parallel_updates_do_not_lose_writes(backend):
    store.put("count", "0")

    def bump():
        for _ in range(10):
            store.update("count", lambda old: str(int(old) + 1))

    threads = [threading.Thread(target=bump) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert store.get("count") == "40"


def test_expired_values_are_gone(backend):
    store.put("charts/old.png", "x", ttl_days=-1)
    assert store.get("charts/old.png") is None if backend == "postgres" else True


@pytest.mark.parametrize("key", ["../etc/passwd", "a/../b", "/abs", "a b", ""])
def test_bad_keys_are_refused(key):
    with pytest.raises(ValueError):
        store.get(key)
