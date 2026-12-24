"""Listing sync from the owner's website (ui-design/listing-sync-design-2026-12-18.md, round 2).

One public source: `/listings.json` (schema realtor-estates-nagpur-listings-v1). Every plot has its
status (`available` | `sold` | `reserved`) and its details (area, facing, road, rate, indicative price),
including sold plots. Its own summary counts are checked against the rows; a mismatch is refused.

Rules (owner decisions):
1. The website adds new projects and plots, and updates the details of open plots.
2. A plot the website marks `sold` becomes Sold in the CRM, with the note "Sold on website"
   (owner decision, 2026-12-18). A plot that LEAVES the feed is WITHDRAWN with the note
   "Sold or removed on website" for a person to review. Leaving the feed never marks a plot Sold
   by itself. An owner or manager can still mark Sold or Booked by hand.
3. A plot the website shows as available again is reinstated, but only if the sync withdrew it
   and nobody has edited it since.
4. A value a person edited in the CRM is never overwritten (`crm_edited`). The sync holds it.
5. A plot a deal holds (booked, blocked, or sold through a deal) is never touched by the sync.
6. An empty, unreadable, or inconsistent feed is refused. Nothing is written in that case.
7. A project that disappears from the website is archived, not deleted.

Pure planning in `plan()`; `apply()` writes through the store. Only `fetch_catalog()` uses the
network; the endpoints call it and tests replace it.
"""
from __future__ import annotations

import json
import re
import urllib.request

from . import inventory as ivt
from . import security as sec

SOURCE_HOST = "realtor-estates-property-ngp.vercel.app"  # the owner's own website (fixed, not user input)
LISTINGS_URL = f"https://{SOURCE_HOST}/listings.json"
SOURCE_URL = LISTINGS_URL  # kept for the preview response
SCHEMA = "realtor-estates-nagpur-listings-v1"
SYNC_NOTE = "Sold or removed on website"
SOLD_NOTE = "Sold on website"
MARK = "Synced from website"
MAX_BYTES = 4_000_000
SITE_STATUS = {"available": "available", "sold": "sold"}  # anything else (e.g. reserved) is held
CRM_HELD = ("available", "sold", "withdrawn")  # statuses the sync is allowed to move between


class SyncError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Reading the source
# ---------------------------------------------------------------------------
def _num(value, kind=int):
    try:
        return kind(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return kind(0)


def _road_m(road: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)\s*m", str(road or ""))
    return float(m.group(1)) if m else 0.0


def parse_master(text: str) -> list[dict]:
    """Projects with every plot, its status, and its details. Raises SyncError if not usable."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SyncError("CATALOG_FORMAT", "The website feed is not JSON.") from exc
    if not isinstance(data, dict) or not data.get("ok") or data.get("schema") != SCHEMA:
        raise SyncError("CATALOG_FORMAT", "The website feed is not the expected listings feed.")
    projects = data.get("projects")
    listings = data.get("listings")
    if not isinstance(projects, list) or not projects or not isinstance(listings, list) or not listings:
        raise SyncError("SOURCE_EMPTY", "The website feed has no listings. Nothing was changed.")

    # The feed's own summary must agree with its rows, or the feed is not trusted.
    summ = data.get("summary") or {}
    counts = {"available": 0, "sold": 0, "reserved": 0}
    for row in listings:
        st = str((row or {}).get("status", "")).strip().lower()
        counts[st] = counts.get(st, 0) + 1
    expect = (summ.get("totalPlots"), summ.get("availablePlots"), summ.get("soldPlots"), summ.get("reservedPlots"))
    got = (len(listings), counts["available"], counts["sold"], counts["reserved"])
    if expect != got:
        raise SyncError("CATALOG_FORMAT", f"The website summary {expect} does not match its rows {got}. Nothing was changed.")

    meta = {str(p.get("slug")): p for p in projects if isinstance(p, dict) and p.get("slug")}
    by_proj: dict[str, list[dict]] = {}
    for row in listings:
        if not isinstance(row, dict):
            raise SyncError("CATALOG_FORMAT", "A listing row is not an object.")
        slug = str(row.get("projectSlug") or "")
        no = str(row.get("plotNo") or "").strip()
        if not slug or not no:
            raise SyncError("CATALOG_FORMAT", "A listing row has no project or plot number.")
        facing = str(row.get("facing") or "").replace("-Facing", "").strip()
        by_proj.setdefault(slug, []).append({
            "unit_no": no,
            "status": SITE_STATUS.get(str(row.get("status", "")).strip().lower(), "unknown"),
            "details": {
                "area_sqft": _num(row.get("areaSqFt")),
                "facing": facing,
                "road_m": _road_m(row.get("road")),
                "category": str(row.get("category") or "").strip(),
                "rate_sqft": _num(row.get("ratePerSqFt")),
                "price": _num(row.get("indicativeBasePriceInr")),
            },
        })

    out = []
    for slug, plots in by_proj.items():
        p = meta.get(slug, {})
        name = str(p.get("name") or slug)
        out.append({
            "key": slug,
            "name": name,
            "url": str(p.get("url") or f"https://{SOURCE_HOST}/projects/{slug}"),
            "locality": str(p.get("location") or p.get("corridor") or "")[:80],
            "plots": plots,
        })
    return out


def load_projects(fetch) -> list[dict]:
    """Read the feed through `fetch(url) -> text` and parse it. Nothing is written here."""
    return parse_master(fetch(LISTINGS_URL))


def fetch_catalog(url: str = LISTINGS_URL) -> str:
    """Download the feed. Only https, only the owner's own website, bounded size, short timeout."""
    # Only this one fixed host is allowed beyond the global list; DNS must resolve to public addresses.
    ok, reason = sec.ssrf_check(url, extra_hosts=(SOURCE_HOST,), resolve_dns=True)
    if not ok:
        raise SyncError("SOURCE_BLOCKED", f"Blocked by egress policy: {reason}")
    req = urllib.request.Request(url, headers={"User-Agent": "realtor-estates-listing-sync/1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read(MAX_BYTES + 1)
    except Exception as exc:  # network errors are reported, never crash the request
        raise SyncError("SOURCE_UNAVAILABLE", f"Could not read the website data ({type(exc).__name__}).") from exc
    if len(raw) > MAX_BYTES:
        raise SyncError("SOURCE_TOO_LARGE", "The website data is too large to read safely.")
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Planning (pure)
# ---------------------------------------------------------------------------
def _prop_patch(proj: dict) -> dict:
    prices = [p["details"]["price"] for p in proj["plots"] if p["details"].get("price")]
    start = min(prices) if prices else 0
    return {
        "title": proj["name"], "city": "Nagpur", "locality": (proj["locality"] or "Nagpur")[:80],
        "source": "website", "source_key": proj["key"], "source_url": proj["url"],
        "category": "plot", "type": "residential_plot", "deal_kind": "sale",
        "price": start, "pricing": {"basis": "total", "amount": start, "note": "Starting base price, indicative"},
        "status": "available", "archived_reason": "",
    }


def _details_diff(existing: dict, details: dict) -> dict:
    """Only the details the website gives, and only where they differ."""
    return {k: v for k, v in details.items() if v not in (None, "") and existing.get(k) != v}


def _withdraw_patch(unit: dict, now: int) -> dict:
    patch = ivt.apply_manual_status(unit, "withdrawn", MARK, now)
    patch["withdrawn_reason"] = SYNC_NOTE
    return patch


def _sold_patch(unit: dict, now: int) -> dict:
    """The website says sold: a manual Sold mark with the website note (no deal needed)."""
    return ivt.apply_owner_mark(unit, "sold", MARK, SOLD_NOTE, now)


def plan(projects: list[dict], props: list[dict], units: list[dict], now: int) -> dict:
    """Decide every change without writing. Pure: same inputs, same plan."""
    by_key = {p.get("source_key"): p for p in props if p.get("source") == "website" and p.get("source_key")}
    units_by = {(u.get("property_id"), str(u.get("unit_no"))): u for u in units}
    out = {"props_create": [], "props_update": [], "props_archive": [], "units_create": [],
           "units_update": [], "units_withdraw": [], "units_reinstate": [], "units_sold": [],
           "held_crm": [], "held_deal": [], "held_unknown": [], "unchanged": 0}
    site_keys = set()

    for proj in projects:
        key = proj["key"]
        site_keys.add(key)
        prop = by_key.get(key)
        if prop is None:
            out["props_create"].append({"key": key, "fields": _prop_patch(proj)})
            prop_id = None
        else:
            prop_id = prop["id"]
            fields = _prop_patch(proj)
            changed = {k: v for k, v in fields.items() if prop.get(k) != v and k not in ("status", "archived_reason")}
            if prop.get("status") == "archived":
                changed["status"] = "available"
                changed["archived_reason"] = ""
            if changed:
                out["props_update"].append({"id": prop_id, "key": key, "patch": changed})

        feed_nos = set()
        for plot in proj["plots"]:
            no, target = plot["unit_no"], plot["status"]
            feed_nos.add(no)
            if target not in ("available", "sold"):
                out["held_unknown"].append({"unit_no": no, "status": target})
                continue
            existing = units_by.get((prop_id, no)) if prop_id else None
            if existing is None:
                status = "available" if target == "available" else "sold"
                out["units_create"].append({"prop_key": key, "unit_no": no, "status": status,
                                            "fields": plot["details"]})
                continue
            deal = ivt.deal_link(existing, now)
            cur = ivt.effective_status(existing, now)
            if deal:
                out["held_deal"].append({"id": existing["id"], "unit_no": no, "status": cur})
                continue
            diffs = _details_diff(existing, plot["details"])
            is_sync_withdrawn = cur == "withdrawn" and existing.get("withdrawn_reason") == SYNC_NOTE

            if target == "sold":
                # The website says sold. An open plot, or one the sync itself withdrew, becomes Sold.
                if cur == "available" or is_sync_withdrawn:
                    if existing.get("crm_edited"):
                        out["held_crm"].append({"id": existing["id"], "unit_no": no, "fields": ["status"]})
                    else:
                        try:
                            patch = {**_sold_patch(existing, now), **diffs, "withdrawn_reason": ""}
                        except ivt.InventoryError:
                            out["held_crm"].append({"id": existing["id"], "unit_no": no, "fields": ["status"]})
                            continue
                        out["units_sold"].append({"id": existing["id"], "unit_no": no, "patch": patch})
                    continue
                # Already sold, withdrawn, or otherwise not for sale: only details, if any.
                if diffs and not existing.get("crm_edited"):
                    out["units_update"].append({"id": existing["id"], "unit_no": no, "patch": diffs})
                else:
                    out["unchanged"] += 1
                continue

            # target == available
            if existing.get("crm_edited") and (diffs or cur != "available"):
                out["held_crm"].append({"id": existing["id"], "unit_no": no, "fields": sorted(diffs) or ["status"]})
                continue
            if cur == "available":
                if diffs:
                    out["units_update"].append({"id": existing["id"], "unit_no": no, "patch": diffs})
                else:
                    out["unchanged"] += 1
                continue
            if is_sync_withdrawn:
                try:
                    patch = ivt.apply_manual_status(existing, "available", MARK, now)
                except ivt.InventoryError:
                    out["held_crm"].append({"id": existing["id"], "unit_no": no, "fields": ["status"]})
                    continue
                patch["withdrawn_reason"] = ""
                out["units_reinstate"].append({"id": existing["id"], "unit_no": no, "patch": {**patch, **diffs}})
                continue
            # Sold or withdrawn by a person: the website says available, but a person decided. Hold it.
            out["held_crm"].append({"id": existing["id"], "unit_no": no, "fields": ["status"]})

        # Plots we had from the website that have left the feed: withdrawn for review, with a note.
        if prop_id:
            for (pid, no), u in units_by.items():
                if pid != prop_id or no in feed_nos or u.get("source") != "website":
                    continue
                cur = ivt.effective_status(u, now)
                if ivt.deal_link(u, now) or cur != "available" or u.get("crm_edited"):
                    continue
                try:
                    patch = _withdraw_patch(u, now)
                except ivt.InventoryError:
                    continue
                out["units_withdraw"].append({"id": u["id"], "unit_no": no, "patch": patch})

    for key, prop in by_key.items():
        if key not in site_keys and prop.get("status") != "archived":
            out["props_archive"].append({"id": prop["id"], "key": key,
                                         "patch": {"status": "archived", "archived_reason": "Removed from website"}})
    return out


def summary(p: dict) -> dict:
    return {
        "projects_new": len(p["props_create"]),
        "projects_changed": len(p["props_update"]),
        "projects_archived": len(p["props_archive"]),
        "plots_new": len(p["units_create"]),
        "plots_changed": len(p["units_update"]),
        "plots_sold": len(p["units_sold"]),
        "plots_withdrawn": len(p["units_withdraw"]),
        "plots_reinstated": len(p["units_reinstate"]),
        "held_for_crm_edit": len(p["held_crm"]),
        "held_for_deal": len(p["held_deal"]),
        "held_unknown_status": len(p["held_unknown"]),
        "unchanged": p["unchanged"],
    }


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def apply(store, tid: str, actor: str, p: dict, now: int) -> dict:
    """Write the plan. Caller holds the store lock."""
    prop_ids: dict[str, str] = {}
    for item in p["props_create"]:
        rec = store.insert("properties", tid, {**item["fields"], "history": [{"event": MARK, "at": now}]}, prefix="prp")
        prop_ids[item["key"]] = rec["id"]
    for item in p["props_update"]:
        store.update("properties", tid, item["id"], item["patch"])
        prop_ids[item["key"]] = item["id"]
    for item in p["props_archive"]:
        store.update("properties", tid, item["id"], item["patch"])
    for item in p["units_create"]:
        pid = prop_ids.get(item["prop_key"])
        if not pid:
            continue
        fields = {"price": 0, "area_sqft": 0, "facing": "", "road_m": 0, "category": "", "rate_sqft": 0, **item["fields"]}
        base = {**fields, "property_id": pid, "unit_no": item["unit_no"], "status": "available",
                "source": "website", "crm_edited": False, "withdrawn_reason": "",
                "label": f"{item['prop_key']} · {item['unit_no']}",
                "history": [{"event": "created", "at": now, "by": actor}]}
        if item["status"] == "sold":
            base.update(_sold_patch(base, now))
        store.insert("units", tid, base, prefix="unt")
    for bucket in ("units_update", "units_reinstate", "units_withdraw", "units_sold"):
        for item in p[bucket]:
            store.update("units", tid, item["id"], dict(item["patch"]))
    store.audit(tid, actor, "listing.synced", "website", summary(p))
    return summary(p)


def to_json(p: dict) -> str:
    return json.dumps(summary(p), ensure_ascii=False)
