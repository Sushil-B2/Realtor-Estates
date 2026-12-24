"""A contact that moves past "New" must show on the Deal board (one deal per buyer)."""


def _board(owner):
    _, body, _ = owner.call("GET", "/api/v1/pipeline")
    return {stage: [d for d in cards if d.get("contact_id")] for stage, cards in body["columns"].items()}


def _deals_for(owner, cid):
    board = _board(owner)
    return [(stage, d) for stage, cards in board.items() for d in cards if d["contact_id"] == cid]


def test_stage_move_creates_one_deal_on_the_board(owner):
    status, body, _ = owner.call("POST", "/api/v1/contacts", {"name": "Board Buyer", "phone": "+919812345601", "budget_max": 5000000})
    assert status in (200, 201), body
    cid = body["contact"]["id"]
    assert _deals_for(owner, cid) == []  # "New" alone is not a deal

    status, body, _ = owner.call("PATCH", f"/api/v1/contacts/{cid}", {"stage": "qualified"})
    assert status == 200, body
    found = _deals_for(owner, cid)
    assert [s for s, _ in found] == ["qualified"]
    assert found[0][1]["value"] == 5000000 and found[0][1]["contact_name"] == "Board Buyer"

    # Moving again updates the same deal; it does not add a second card.
    status, _, _ = owner.call("PATCH", f"/api/v1/contacts/{cid}", {"stage": "negotiation"})
    assert status == 200
    found = _deals_for(owner, cid)
    assert [s for s, _ in found] == ["negotiation"]


def test_move_back_to_new_keeps_the_deal_and_lost_creates_none(owner):
    _, body, _ = owner.call("POST", "/api/v1/contacts", {"name": "Back Forth", "phone": "+919812345602"})
    cid = body["contact"]["id"]
    owner.call("PATCH", f"/api/v1/contacts/{cid}", {"stage": "contacted"})
    assert len(_deals_for(owner, cid)) == 1
    owner.call("PATCH", f"/api/v1/contacts/{cid}", {"stage": "new"})
    assert [s for s, _ in _deals_for(owner, cid)] == ["new"]

    _, body, _ = owner.call("POST", "/api/v1/contacts", {"name": "Lost Early", "phone": "+919812345603"})
    lost_id = body["contact"]["id"]
    status, _, _ = owner.call("PATCH", f"/api/v1/contacts/{lost_id}", {"stage": "lost"})
    assert status == 200
    assert _deals_for(owner, lost_id) == []
