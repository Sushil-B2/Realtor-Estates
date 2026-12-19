"""Undo history under concurrent saves (step 3 review, L4).

The route functions and the real `Store` run in this process, on the JSON store (RE_DB=json). The slow-read helper
makes two saves overlap the way two requests can on a busy server: the copy is taken first, then the read is held.
Without the compare-and-set in `contacts_patch` / `contacts_undo`, both saves build on the same history and the second
write drops the first save's undo entry. The same race across several Postgres-backed instances is in
`tests/test_postgres.py`.
"""
from __future__ import annotations

import threading
import time

import pytest

import app.api as api
from app.store import Store

T = "tnt_l4"


class Ctx:
    """The fields the two contact routes read. Permissions are not under test here."""

    def __init__(self, store, body, email, *, tid=T, cid="ct_1"):
        self.store = store
        self.tid = tid
        self.params = {"cid": cid}
        self.body = body
        self.user = {"id": f"usr_{email}", "email": email, "tenant_id": tid}
        self.role = "manager"
        self.tenant = {"id": tid}
        self.headers = {}

    def require(self, capability):
        pass

    def can(self, capability):
        return True

    def audit(self, action, target="", meta=None):
        pass


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """A real store on the JSON backend, one contact, and the personal-field view replaced (not under test)."""
    monkeypatch.setenv("RE_DB", "json")
    monkeypatch.setattr(api, "out_contact", lambda c, ctx, full=False: dict(c))
    st = Store(path=str(tmp_path / "store.json"))
    assert st.backend_name == "json"
    row = st.insert("contacts", T, {"name": "Asha Kulkarni", "city": "Nanded", "_history": []}, prefix="ct")
    return st, row["id"]


def _slow_reads(st: Store, delay: float) -> None:
    """The copy is taken first, then the read is held for `delay` seconds, as on a slow or busy server."""
    real_get = st.get

    def get(coll, tid, rid):
        row = real_get(coll, tid, rid)
        if coll == "contacts":
            time.sleep(delay)
        return row

    st.get = get


def _save(st, cid, body, email, errors):
    try:
        api.contacts_patch(Ctx(st, body, email, cid=cid))
    except Exception as exc:  # reported by the test, not swallowed
        errors.append(exc)


def _undo(st, cid, errors):
    try:
        api.contacts_undo(Ctx(st, {}, "undo@team.example", cid=cid))
    except Exception as exc:
        errors.append(exc)


def test_a_stale_history_is_refused_by_the_compare_and_set(store):
    st, cid = store
    before = st.get("contacts", T, cid)["_history"]          # [] — what a slow save read
    snap = {"at": 1, "by": "a@team.example", "before": {"name": "Asha"}, "deal_stages": {}}
    assert st.update_if("contacts", T, cid, {"name": "Asha K.", "_history": [snap]}, {"_history": before})[0] == "ok"
    status, current = st.update_if("contacts", T, cid, {"city": "Pune", "_history": [snap]}, {"_history": before})
    assert status == "conflict" and current["name"] == "Asha K." and current["city"] == "Nanded"
    assert st.update_if("contacts", T, "ct_nope", {"city": "Pune"}, {})[0] == "missing"


def test_two_saves_at_the_same_moment_both_reach_the_undo_history(store):
    st, cid = store
    _slow_reads(st, 0.25)
    errors: list[Exception] = []
    first = threading.Thread(target=_save, args=(st, cid, {"name": "Asha K."}, "a@team.example", errors))
    second = threading.Thread(target=_save, args=(st, cid, {"city": "Pune"}, "b@team.example", errors))
    first.start()
    time.sleep(0.05)                        # the second save arrives while the first is still reading
    second.start()
    first.join()
    second.join()
    assert errors == []
    history = st.get("contacts", T, cid)["_history"]
    assert [sorted(h["before"]) for h in history] == [["name"], ["city"]], history
    assert [h["by"] for h in history] == ["a@team.example", "b@team.example"]


def test_three_overlapping_saves_all_reach_the_history(store):
    st, cid = store
    _slow_reads(st, 0.25)
    errors: list[Exception] = []
    threads = [threading.Thread(target=_save, args=(st, cid, {"city": f"Town {i}"}, f"s{i}@team.example", errors))
               for i in range(3)]
    for t in threads:
        t.start()
        time.sleep(0.05)
    for t in threads:
        t.join()
    assert errors == []
    history = st.get("contacts", T, cid)["_history"]
    assert sorted(h["by"] for h in history) == ["s0@team.example", "s1@team.example", "s2@team.example"]


def test_two_undos_at_the_same_moment_step_back_two_changes(store):
    """L4 on the undo path: both undos must pop their own entry, not the same one."""
    st, cid = store
    st.update("contacts", T, cid, {
        "name": "Asha K.", "city": "Pune",
        "_history": [{"at": 1, "by": "x@team.example", "before": {"city": "Nanded"}, "deal_stages": {}},
                     {"at": 2, "by": "y@team.example", "before": {"name": "Asha Kulkarni"}, "deal_stages": {}}]})
    _slow_reads(st, 0.25)
    errors: list[Exception] = []
    first = threading.Thread(target=_undo, args=(st, cid, errors))
    second = threading.Thread(target=_undo, args=(st, cid, errors))
    first.start()
    time.sleep(0.05)
    second.start()
    first.join()
    second.join()
    assert errors == []
    row = st.get("contacts", T, cid)
    assert row["_history"] == [] and row["name"] == "Asha Kulkarni" and row["city"] == "Nanded"
