"""Today queue (`docs/52`): rules, privacy and isolation. Never log response payloads."""
from app import today

NOW = 1_800_000_000
HOUR = 3600
DAY = 86400


def _contact(cid, score, stage="new", active=NOW - HOUR, **extra):
    return {"id": cid, "name": f"Buyer {cid}", "score": score, "stage": stage,
            "last_activity_at": active, "phone": "+919800000000", "email": "x@example.com", **extra}


def test_hot_leads_rule_and_order():
    contacts = [
        _contact("a", 80, active=NOW - 5 * HOUR),
        _contact("b", 92),
        _contact("c", 74),                 # below the line
        _contact("d", 95, stage="won"),    # closed
        _contact("e", 80, active=NOW - HOUR),
        _contact("f", 99, stage="lost"),   # closed
    ]
    rows = today.hot_leads(contacts)
    assert [r["id"] for r in rows] == ["b", "e", "a"]
    assert all(r["score"] >= today.HOT_SCORE for r in rows)
    # Rows never carry contact details beyond what the lists show.
    assert all("phone" not in r and "email" not in r for r in rows)


def test_waiting_deals_rule_and_order():
    contacts = {
        "c1": _contact("c1", 50, active=NOW - 3 * DAY),
        "c2": _contact("c2", 50, active=NOW - HOUR),       # spoke an hour ago
        "c3": _contact("c3", 50, active=NOW - 10 * DAY),
    }
    deals = [
        {"id": "d1", "contact_id": "c1", "stage": "negotiation", "created_at": NOW - 20 * DAY, "stage_history": []},
        {"id": "d2", "contact_id": "c2", "stage": "qualified", "created_at": NOW - 20 * DAY, "stage_history": []},
        {"id": "d3", "contact_id": "c3", "stage": "site_visit", "created_at": NOW - 20 * DAY,
         "stage_history": [{"stage": "site_visit", "at": NOW - 12 * HOUR}]},  # moved today
        {"id": "d4", "contact_id": "c3", "stage": "won", "created_at": NOW - 30 * DAY, "stage_history": []},
        {"id": "d5", "contact_id": "c3", "stage": "token", "created_at": NOW - 30 * DAY, "stage_history": []},
    ]
    rows = today.waiting_deals(deals, contacts, NOW)
    assert [r["id"] for r in rows] == ["d5", "d1"]      # longest wait first
    assert rows[0]["idle_sec"] >= today.WAIT_SECONDS
    assert all(r["stage"] not in today.CLOSED_STAGES for r in rows)


def test_missed_calls_need_no_follow_up():
    contacts = {"c1": _contact("c1", 40), "c2": _contact("c2", 40), "c3": _contact("c3", 40)}
    acts = [
        {"id": "a1", "type": "call", "direction": "in", "outcome": "missed", "contact_id": "c1", "at": NOW - 2 * HOUR},
        {"id": "a2", "type": "call", "direction": "in", "outcome": "no_answer", "contact_id": "c2", "at": NOW - 3 * HOUR},
        {"id": "a3", "type": "call", "direction": "out", "outcome": "answered", "contact_id": "c2", "at": NOW - HOUR},
        {"id": "a4", "type": "call", "direction": "in", "outcome": "answered", "contact_id": "c3", "at": NOW - HOUR},
        {"id": "a5", "type": "call", "direction": "in", "outcome": "missed", "contact_id": "c3", "at": NOW - 9 * DAY},
        {"id": "a6", "type": "call", "direction": "in", "outcome": "busy", "contact_id": "c1", "at": NOW - 5 * HOUR},
        {"id": "a7", "type": "note", "contact_id": "c3", "at": NOW},
    ]
    convs = [{"contact_id": "c3", "messages": [{"dir": "out", "at": NOW - 10 * DAY}]},
             {"contact_id": "c4", "messages": [{"dir": "out", "at": NOW - 4 * HOUR}]}]
    contacts["c4"] = _contact("c4", 40)
    acts.append({"id": "a8", "type": "call", "direction": "in", "outcome": "voicemail", "contact_id": "c4", "at": NOW - 4 * HOUR})
    rows = today.missed_calls(acts, convs, contacts, NOW)
    # c2 was called back, c4 got a message in the same second, c3's only missed
    # call is too old, and c1 shows once (its latest missed call).
    assert [(r["contact_id"], r["id"]) for r in rows] == [("c1", "a1")]
    assert rows[0]["contact_name"] == "Buyer c1"


def test_build_counts_and_rules():
    contacts = [_contact(str(i), 90) for i in range(12)]
    out = today.build(contacts, [], [], [], NOW)
    assert out["hot_count"] == 12 and len(out["hot_leads"]) == today.LIMIT
    assert out["waiting_count"] == 0 and out["missed_count"] == 0
    assert out["rules"] == {"hot_score": 75, "wait_hours": 48, "missed_lookback_days": 7}


def test_bootstrap_keeps_background_refresh_light(owner):
    status, payload, _ = owner.call('GET', '/api/v1/bootstrap')
    assert status == 200
    assert 'today' not in payload


def test_bootstrap_today_block(owner):
    status, payload, _ = owner.call('GET', '/api/v1/bootstrap?include=today')
    assert status == 200
    block = payload['today']
    for key in ('hot_leads', 'waiting_deals', 'missed_calls', 'hot_count', 'waiting_count', 'missed_count', 'rules'):
        assert key in block
    assert all(r['score'] >= 75 and r['stage'] not in ('won', 'lost') for r in block['hot_leads'])
    scores = [r['score'] for r in block['hot_leads']]
    assert scores == sorted(scores, reverse=True)
    assert all(r['idle_sec'] >= 48 * 3600 for r in block['waiting_deals'])
    for rows in (block['hot_leads'], block['waiting_deals'], block['missed_calls']):
        for row in rows:
            assert not ({'phone', 'email', 'phone_enc', 'email_enc', 'messages'} & set(row))


def test_viewer_sees_today_without_contact_details(viewer):
    status, payload, _ = viewer.call('GET', '/api/v1/bootstrap?include=today')
    assert status == 200
    for row in payload['today']['hot_leads']:
        assert 'phone' not in row and 'email' not in row


def test_today_tenant_isolation(owner, other_tenant):
    _, a, _ = owner.call('GET', '/api/v1/bootstrap?include=today')
    _, b, _ = other_tenant.call('GET', '/api/v1/bootstrap?include=today')
    ids = lambda p: {r['id'] for k in ('hot_leads', 'waiting_deals') for r in p['today'][k]}
    assert ids(a).isdisjoint(ids(b))


def test_missed_call_appears_then_clears_after_call_back(owner):
    status, listing, _ = owner.call('GET', '/api/v1/contacts?limit=5')
    assert status == 200 and listing['contacts']
    cid = listing['contacts'][-1]['id']
    status, _, _ = owner.call('POST', f'/api/v1/contacts/{cid}/calls', {'direction': 'in', 'outcome': 'missed'})
    assert status == 200
    _, payload, _ = owner.call('GET', '/api/v1/bootstrap?include=today')
    assert cid in {r['contact_id'] for r in payload['today']['missed_calls']}
    status, _, _ = owner.call('POST', f'/api/v1/contacts/{cid}/calls', {'direction': 'out', 'outcome': 'answered'})
    assert status == 200
    _, payload, _ = owner.call('GET', '/api/v1/bootstrap?include=today')
    assert cid not in {r['contact_id'] for r in payload['today']['missed_calls']}
