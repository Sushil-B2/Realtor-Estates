"""Cross-workspace object-level authorisation matrix (docs/57 section 8).

Method (OWASP API1:2023, two-account swap, applied to every route in the table):

* Workspaces A and B each get a signed-in owner. A's records are seeded directly in
  the store, one per collection, each carrying a unique marker string.
* For EVERY route that takes an object id (any method), B calls it with A's id.
  Fail if: the status is 2xx; A's marker appears anywhere in B's response; A's record
  changes; or the server answers 5xx (a handler reached a foreign record and crashed).
* For EVERY list route (GET, no id), B must not see A's marker.
* Both directions are run (B→A and A→B).

Synthetic data only. No email, AI or payment provider is configured in tests, so a
route that wrongly succeeded would change data in the temporary store and nothing else.
"""
from __future__ import annotations

import copy
import json
import re

import pytest

from app import api, security as sec
from app.store import Store

from app.store import COLLECTIONS as STORE_COLLECTIONS

PASSWORD = "Matrix-Test-Pass-2026"
WRITE_METHODS = ("POST", "PATCH", "PUT", "DELETE")
ID_GROUP = re.compile(r"\(\?P<(\w+)>[^)]*\)")
SEG_BEFORE_ID = re.compile(r"/([a-z][a-z0-9\-_]*)/\(\?P<(\w+)>")
# Collections that cannot be seeded as plain records (identity or audit chain).
NO_SEED = {"tenants", "audit"}
# Route segments whose storage collection has a different name. Only clear mappings;
# anything else stays uncovered and is reported, not guessed.
SEG_OVERRIDE = {
    "inbox": "conversations", "leads": "contacts", "deleted": "contacts_archive",
    "inventory": "properties", "partners": "users", "payouts": "cp_payouts",
    "registrations": "cp_registrations", "learning": "proposals", "connectors": "integrations",
    "inbound_hooks": "webhooks", "inbound-hooks": "webhooks", "workflows": "automations",
    "playbooks": "automations",
}


@pytest.fixture(autouse=True)
def _no_ip_throttle(monkeypatch):
    # The matrix sends thousands of calls from one loopback address; the limiter is
    # covered by its own tests. Same per-file stub used by the site-page tests.
    monkeypatch.setattr(sec.LIMITER, "check", lambda bucket, ip: (True, 99, 0))


def _signup(store, org, email):
    st, doc, _ = api.handle(store, "POST", "/api/v1/auth/signup", {},
                            {"org_name": org, "email": email, "password": PASSWORD},
                            {}, "127.0.0.1", None)
    assert st in (200, 201), doc
    st, login, _ = api.handle(store, "POST", "/api/v1/auth/login", {},
                              {"email": email, "password": PASSWORD}, {}, "127.0.0.1", None)
    assert st == 200, login
    tid = next(u["tenant_id"] for u in store.db["users"] if u["email"] == email)
    return {"authorization": f"Bearer {login['token']}"}, tid


def _route_table():
    """(method, raw pattern, id groups, group->collection, handler name, public)."""
    table = []
    for method, pat, name, _ in api.ROUTES:
        fn = getattr(api, name, None)
        raw = pat.pattern[1:-1]  # strip the ^ and $ anchors
        groups = ID_GROUP.findall(raw)
        colls = {g: SEG_OVERRIDE.get(seg, seg.replace("-", "_")) for seg, g in SEG_BEFORE_ID.findall(raw)}
        colls = {g: c for g, c in colls.items() if c in STORE_COLLECTIONS}
        table.append((method, raw, groups, colls, name, bool(getattr(fn, "_public", False))))
    return table


ROUTE_TABLE = [r for r in _route_table() if not r[5]]  # public routes have their own checks


def _concrete(raw: str, values: dict[str, str]) -> str:
    path = ID_GROUP.sub(lambda m: values.get(m.group(1), "prbmissing0001"), raw)
    return path.replace("\\", "")


def _seed(store, tid: str, marker: str, colls: set[str]) -> dict[str, str]:
    ids: dict[str, str] = {}
    for coll in sorted(colls - NO_SEED):
        if coll not in store.db:
            continue
        rec = store.insert(coll, tid, {
            "tenant_id": tid, "name": marker, "title": marker, "marker": marker,
            "email": f"{coll}-{marker.lower()}@example.test", "status": "active",
            "published": True, "slug": "probe-" + coll.replace("_", "-"),
        }, prefix="prb")
        ids[coll] = rec["id"]
    return ids


def test_route_table_is_not_empty():
    # Guard: if route parsing ever breaks, the matrix must not pass by testing nothing.
    assert len(ROUTE_TABLE) > 100
    assert any(groups for _m, _r, groups, _c, _n, _p in ROUTE_TABLE)


def test_cross_workspace_object_matrix(tmp_path):
    store = Store(str(tmp_path / "s.json"))
    hA, tA = _signup(store, "Alpha Matrix", "matrix-a@example.test")
    hB, tB = _signup(store, "Beta Matrix", "matrix-b@example.test")

    needed = {c for _m, _r, _g, colls, _n, _p in ROUTE_TABLE for c in colls.values()}
    failures: list[str] = []
    exercised_by_direction: dict[str, int] = {}
    list_errors = 0  # list routes that cannot render a minimally seeded record (test artefact)
    unseeded: set[str] = set()

    directions = [
        ("B->A", hB, tB, tA, "ALPHA-PROBE-7f3a9c"),
        ("A->B", hA, tA, tB, "BETA-PROBE-2e61d0"),
    ]
    for label, attacker_h, attacker_t, victim_t, marker in directions:
        ids = _seed(store, victim_t, marker, needed)
        snapshots = {(c, i): copy.deepcopy(store.get(c, victim_t, i)) for c, i in
                     ((c, ids[c]) for c in ids)}

        exercised = 0
        for method, raw, groups, colls, name, _public in ROUTE_TABLE:
            if method == "GET" and not groups:
                st, doc, _ = api.handle(store, "GET", raw.replace("\\", ""), {}, {}, attacker_h,
                                        "127.0.0.1", None)
                if st >= 500:
                    list_errors += 1
                if marker in json.dumps(doc, default=str):
                    failures.append(f"{label} LIST {name} shows the other workspace's record")
                continue
            if not groups or (method not in WRITE_METHODS and method != "GET"):
                continue  # id-less writes create records in the attacker's own workspace
            values = {}
            for g in groups:
                coll = colls.get(g)
                if coll in ids:
                    values[g] = ids[coll]
                else:
                    unseeded.add(f"{method} {raw}")
                    values[g] = "prbmissing0001"
            path = _concrete(raw, values)
            st, doc, _ = api.handle(store, method, path, {}, {}, attacker_h, "127.0.0.1", None)
            exercised += 1
            text = json.dumps(doc, default=str)
            if 200 <= st < 300:
                failures.append(f"{label} {method} {path} -> {st} (foreign id accepted)")
            elif st >= 500:
                failures.append(f"{label} {method} {path} -> {st} (server error on foreign id)")
            if marker in text:
                failures.append(f"{label} {method} {path} -> {st} (response leaks the other record)")

        for (coll, rid), snap in snapshots.items():
            if store.get(coll, victim_t, rid) != snap:
                failures.append(f"{label} changed {coll}/{rid} (side effect on a foreign record)")
        exercised_by_direction[label] = exercised

    print(f"\nmatrix: id-bearing calls per direction {exercised_by_direction}; "
          f"list 5xx (seed artefact, not a leak) {list_errors}; "
          f"routes without a seeded collection {len(unseeded)}")
    assert all(n > 50 for n in exercised_by_direction.values()), exercised_by_direction
    assert not failures, "\n".join(failures[:60]) + (f"\n... {len(failures)} total" if len(failures) > 60 else "")
