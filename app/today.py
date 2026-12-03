"""Today queue: the prioritised list on the operator's home screen (`docs/52`).

The home screen answers one question: who needs me now? Overdue and brand-new
leads already come from the speed-to-lead clock in the bootstrap payload. This
module adds the other three lists:

* hot leads: score of at least ``HOT_SCORE`` and not yet won or lost;
* waiting deals: open deals with no buyer activity or stage change for
  ``WAIT_SECONDS`` (48 hours), the longest-waiting first;
* missed calls: inbound calls in the last ``MISSED_LOOKBACK_SECONDS`` that
  nobody answered and nobody has followed up since (an outbound call or
  message to the same contact counts as a follow-up).

These are pure functions over documents the bootstrap request has already
loaded, so the queue costs no extra database round trip. Rows carry only what
the lists already show (name, city, requirement, stage, score, source and
timestamps): no phone numbers, e-mail addresses or message bodies.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

HOT_SCORE = 75
WAIT_SECONDS = 48 * 3600
MISSED_LOOKBACK_SECONDS = 7 * 86400
CLOSED_STAGES = frozenset({"won", "lost"})
# Same meaning of "missed" as the call-logging endpoint uses.
MISSED_OUTCOMES = frozenset({"missed", "no_answer", "voicemail", "busy"})
LIMIT = 8


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def hot_leads(contacts: Iterable[Mapping[str, Any]], limit: int = LIMIT) -> list[dict[str, Any]]:
    """Highest score first; ties go to the most recently active lead."""
    rows = [
        c for c in contacts
        if _int(c.get("score")) >= HOT_SCORE and c.get("stage") not in CLOSED_STAGES
    ]
    rows.sort(key=lambda c: (-_int(c.get("score")), -_int(c.get("last_activity_at"))))
    return [
        {
            "id": c.get("id"),
            "name": c.get("name"),
            "city": c.get("city"),
            "requirement": c.get("requirement"),
            "stage": c.get("stage"),
            "score": _int(c.get("score")),
            "source": c.get("source"),
            "last_activity_at": _int(c.get("last_activity_at")) or None,
        }
        for c in rows[:limit]
    ]


def last_touch(deal: Mapping[str, Any], contact: Mapping[str, Any] | None) -> int:
    """Latest of: deal created, last stage change, last activity with the buyer."""
    history = deal.get("stage_history") or []
    last_stage = max((_int(h.get("at")) for h in history if isinstance(h, Mapping)), default=0)
    return max(_int(deal.get("created_at")), last_stage, _int((contact or {}).get("last_activity_at")))


def waiting_deals(
    deals: Iterable[Mapping[str, Any]],
    contacts_by_id: Mapping[str, Mapping[str, Any]],
    at: int,
    limit: int | None = LIMIT,
) -> list[dict[str, Any]]:
    """Open deals quiet for at least 48 hours, the longest-waiting first."""
    rows = []
    for deal in deals:
        if deal.get("stage") in CLOSED_STAGES:
            continue
        contact = contacts_by_id.get(deal.get("contact_id") or "")
        touched = last_touch(deal, contact)
        if not touched or at - touched < WAIT_SECONDS:
            continue
        rows.append({
            "id": deal.get("id"),
            "title": deal.get("title"),
            "stage": deal.get("stage"),
            "value": deal.get("value"),
            "contact_id": deal.get("contact_id"),
            "contact_name": (contact or {}).get("name"),
            "last_touch_at": touched,
            "idle_sec": at - touched,
        })
    rows.sort(key=lambda r: r["last_touch_at"])
    return rows if limit is None else rows[:limit]


def missed_calls(
    activities: Iterable[Mapping[str, Any]],
    conversations: Iterable[Mapping[str, Any]],
    contacts_by_id: Mapping[str, Mapping[str, Any]],
    at: int,
    limit: int | None = LIMIT,
) -> list[dict[str, Any]]:
    """Unanswered inbound calls from the last week with no follow-up since.

    One row per contact (their latest missed call), newest first.
    """
    activities = list(activities)
    followed_up: dict[str, int] = {}

    def note(cid: Any, when: int) -> None:
        if cid:
            followed_up[cid] = max(followed_up.get(cid, 0), when)

    for conv in conversations:
        for msg in conv.get("messages") or []:
            if msg.get("dir") == "out":
                note(conv.get("contact_id"), _int(msg.get("at")))
    for act in activities:
        if act.get("type") == "call" and act.get("direction") == "out":
            note(act.get("contact_id"), _int(act.get("at")))

    rows = []
    for act in activities:
        if act.get("type") != "call" or act.get("direction") != "in":
            continue
        if act.get("outcome") not in MISSED_OUTCOMES:
            continue
        when = _int(act.get("at"))
        if not when or at - when > MISSED_LOOKBACK_SECONDS:
            continue
        cid = act.get("contact_id") or ""
        if followed_up.get(cid, 0) >= when:   # a call-back in the same second still counts
            continue
        rows.append({
            "id": act.get("id"),
            "contact_id": cid,
            "contact_name": (contacts_by_id.get(cid) or {}).get("name") or "Caller",
            "at": when,
            "outcome": act.get("outcome"),
        })
    rows.sort(key=lambda r: -r["at"])
    seen: set[str] = set()
    unique = []
    for row in rows:
        if row["contact_id"] in seen:
            continue
        seen.add(row["contact_id"])
        unique.append(row)
    return unique if limit is None else unique[:limit]


def build(
    contacts: list[Mapping[str, Any]],
    deals: list[Mapping[str, Any]],
    activities: list[Mapping[str, Any]],
    conversations: list[Mapping[str, Any]],
    at: int,
) -> dict[str, Any]:
    """The three lists plus their full counts and the rules that made them."""
    by_id = {c.get("id"): c for c in contacts if c.get("id")}
    hot_all = hot_leads(contacts, limit=len(contacts) or 1)
    waiting_all = waiting_deals(deals, by_id, at, limit=None)
    missed_all = missed_calls(activities, conversations, by_id, at, limit=None)
    return {
        "hot_leads": hot_all[:LIMIT],
        "hot_count": len(hot_all),
        "waiting_deals": waiting_all[:LIMIT],
        "waiting_count": len(waiting_all),
        "missed_calls": missed_all[:LIMIT],
        "missed_count": len(missed_all),
        "rules": {
            "hot_score": HOT_SCORE,
            "wait_hours": WAIT_SECONDS // 3600,
            "missed_lookback_days": MISSED_LOOKBACK_SECONDS // 86400,
        },
    }
