"""Undo history across two instances on one PostgreSQL database (step 3 review, L4).

Each `Store` below has its own backend connection and its own in-process lock, as two server instances do. Before the
compare-and-set (`Store.update_if`), two saves that read the same history each wrote back their own copy, so one undo
entry was lost. These tests fail on that code and pass with the fix.

Skipped unless RE_TEST_DATABASE_URL points at a privileged connection to a *disposable* server and
RE_TEST_DB_DISPOSABLE=1. The test creates and drops its own database there. Never point it at a shared database.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse

import pytest

psycopg = pytest.importorskip("psycopg")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = os.environ.get("RE_TEST_DATABASE_URL", "").strip()
DISPOSABLE = os.environ.get("RE_TEST_DB_DISPOSABLE", "").strip().lower() in ("1", "true", "yes")
pytestmark = pytest.mark.skipif(
    not (URL and DISPOSABLE),
    reason="needs RE_TEST_DATABASE_URL for a disposable server and RE_TEST_DB_DISPOSABLE=1")

T = "tnt_pg_l4"


def _database(url: str, name: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(parts._replace(path="/" + name))


@pytest.fixture(scope="module")
def pg_stores():
    """Two stores on one fresh database, with stateless reads and a seeded contact that has no history."""
    sys.path.insert(0, ROOT)
    from app import db as dbmod

    name = "re_l4_" + secrets.token_hex(4)
    server = psycopg.connect(dbmod.normalise_dsn(URL), autocommit=True, prepare_threshold=None)
    saved = {k: os.environ.get(k) for k in ("DATABASE_URL", "RE_DB", "RE_DB_STRICT", "RE_STATELESS_READS",
                                            "RE_SKIP_BOOT_MIGRATE", "RE_ENV")}
    try:
        server.execute(f'create database "{name}"')
        privileged = _database(URL, name)
        with psycopg.connect(dbmod.normalise_dsn(privileged), prepare_threshold=None) as conn:
            dbmod.migrate(conn, include_rls=False, verbose=False)
        os.environ.update({"DATABASE_URL": privileged, "RE_DB": "postgres", "RE_DB_STRICT": "1",
                           "RE_STATELESS_READS": "1", "RE_SKIP_BOOT_MIGRATE": "1", "RE_ENV": "development"})
        from app.store import Store

        data_dir = os.path.join(os.environ.get("TMPDIR", "/tmp"), name)
        os.makedirs(data_dir, exist_ok=True)
        a = Store(path=os.path.join(data_dir, "a.json"))
        b = Store(path=os.path.join(data_dir, "b.json"))
        assert a.backend_name == "postgres" and b.backend_name == "postgres"
        assert a.stateless_reads and b.stateless_reads
        row = a.insert("contacts", T, {"name": "Asha Kulkarni", "city": "Nanded", "_history": []}, prefix="ct")
        yield a, b, row["id"]
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        try:
            server.execute(f'drop database if exists "{name}" with (force)')
        finally:
            server.close()


class Ctx:
    def __init__(self, store, body, email, cid):
        self.store, self.tid, self.params, self.body = store, T, {"cid": cid}, body
        self.user = {"id": f"usr_{email}", "email": email, "tenant_id": T}

    def require(self, capability):
        pass

    def can(self, capability):
        return True

    def audit(self, action, target="", meta=None):
        pass


def _slow_reads(store, delay):
    real_get = store.get

    def get(coll, tid, rid):
        row = real_get(coll, tid, rid)
        if coll == "contacts":
            time.sleep(delay)
        return row

    store.get = get


def _run_save(store, cid, body, email, errors):
    from app import api
    try:
        api.contacts_patch(Ctx(store, body, email, cid))
    except Exception as exc:
        errors.append(exc)


def test_stale_history_write_from_another_instance_is_refused(pg_stores):
    a, b, cid = pg_stores
    before = b.get("contacts", T, cid)["_history"]          # B has read the history, A has not saved yet
    snap = {"at": 1, "by": "a@team.example", "before": {"name": "Asha"}, "deal_stages": {}}
    assert a.update_if("contacts", T, cid, {"name": "Asha K.", "_history": [snap]}, {"_history": before})[0] == "ok"
    status, current = b.update_if("contacts", T, cid, {"city": "Pune", "_history": []}, {"_history": before})
    assert status == "conflict", "B's write built on a stale history must be refused"
    assert current["name"] == "Asha K." and len(current["_history"]) == 1
    assert a.get("contacts", T, cid)["city"] == "Nanded", "the refused write must not change any field"


def test_saves_from_two_instances_at_the_same_moment_keep_both_undo_entries(pg_stores):
    a, b, cid = pg_stores
    # Reset to a known state with no history, whatever the test above left behind.
    a.update("contacts", T, cid, {"name": "Asha Kulkarni", "city": "Nanded", "_history": []})
    _slow_reads(a, 0.25)
    errors: list = []
    first = threading.Thread(target=_run_save, args=(a, cid, {"name": "Asha K."}, "a@team.example", errors))
    second = threading.Thread(target=_run_save, args=(b, cid, {"city": "Pune"}, "b@team.example", errors))
    first.start()
    time.sleep(0.05)
    second.start()
    first.join()
    second.join()
    assert errors == []
    final = a.get("contacts", T, cid)
    assert final["name"] == "Asha K." and final["city"] == "Pune"
    history = final["_history"]
    assert sorted(h["by"] for h in history) == ["a@team.example", "b@team.example"], json.dumps(history)[:400]


def test_sequential_repro_from_the_review_keeps_both_entries(pg_stores):
    """The two-instance repro from the review. B reads first, A saves, then B saves from its stale read.
    B's first attempt is refused and it re-reads, so name and city both survive and both history entries stay."""
    a, b, cid = pg_stores
    a.update("contacts", T, cid, {"name": "Asha Kulkarni", "city": "Nanded", "_history": []})
    stale = b.get("contacts", T, cid)
    from app import api
    api.contacts_patch(Ctx(a, {"name": "Asha K."}, "a@team.example", cid))
    real_get = b.get
    calls = {"n": 0}

    def get_first_stale(coll, tid, rid):
        if coll == "contacts":
            calls["n"] += 1
            if calls["n"] == 1:
                return stale
        return real_get(coll, tid, rid)

    b.get = get_first_stale
    try:
        api.contacts_patch(Ctx(b, {"city": "Pune"}, "b@team.example", cid))
    finally:
        b.get = real_get
    assert calls["n"] >= 2, "B should have re-read after the refused first attempt"
    final = a.get("contacts", T, cid)
    assert (final["name"], final["city"], len(final["_history"])) == ("Asha K.", "Pune", 2)
