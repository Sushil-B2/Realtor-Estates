"""Each person can choose what Today shows and in what order (version 1.41.8, docs/53 section 18).

Rules under test:
  1. The layout is saved per person. Another person's layout is not changed.
  2. Only the seven known Today cards can be ordered or hidden. Anything else is refused (422).
  3. A card can appear once in the order (422 otherwise).
  4. The saved layout comes back on /api/v1/auth/me, with any missing card added at the end.
  5. "Put back the standard layout" is the undo: an empty layout means the standard order, all shown.
  6. Every signed-in role can save its own layout (a viewer can), because it changes only the display.
"""
from __future__ import annotations

import pytest

from conftest import BASE, Session, step_up_headers  # noqa: F401

STANDARD = ["tq-reply", "tq-overdue", "tq-missed", "tq-visits", "tq-hot", "tq-wait", "tq-todo"]


@pytest.fixture()
def viewer_session():
    s = Session()
    s.login("viewer@realtorestates.app")
    return s


def _me_layout(session):
    status, body, _ = session.call("GET", "/api/v1/auth/me")
    assert status == 200, body
    return body["user"]["home_layout"]


def test_owner_saves_order_and_hidden_cards_and_gets_them_back(owner):
    status, body, _ = owner.call("PUT", "/api/v1/me/home-layout",
                                 {"order": ["tq-hot", "tq-reply"], "hidden": ["tq-missed"]})
    assert status == 200, body
    layout = body["home_layout"]
    assert layout["order"][:2] == ["tq-hot", "tq-reply"]
    assert set(layout["order"]) == set(STANDARD), "missing cards are added at the end"
    assert layout["hidden"] == ["tq-missed"]
    assert _me_layout(owner) == layout
    owner.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": []})


def test_unknown_card_names_are_refused(owner):
    status, body, _ = owner.call("PUT", "/api/v1/me/home-layout",
                                 {"order": ["tq-reply", "tq-secret-report"], "hidden": []})
    assert status == 422, body
    assert body["error"]["code"] == "VALIDATION_FAILED"
    status, body, _ = owner.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": ["<script>"]})
    assert status == 422, body


def test_a_card_cannot_appear_twice(owner):
    status, body, _ = owner.call("PUT", "/api/v1/me/home-layout",
                                 {"order": ["tq-reply", "tq-reply"], "hidden": []})
    assert status == 422, body


def test_lists_are_required(owner):
    status, body, _ = owner.call("PUT", "/api/v1/me/home-layout", {"order": "tq-reply", "hidden": []})
    assert status == 422, body


def test_put_back_the_standard_layout_is_the_undo(owner):
    owner.call("PUT", "/api/v1/me/home-layout", {"order": ["tq-todo"], "hidden": ["tq-hot"]})
    status, body, _ = owner.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": []})
    assert status == 200, body
    assert body["home_layout"] == {"order": STANDARD, "hidden": []}


def test_a_viewer_can_save_their_own_layout(viewer_session):
    status, body, _ = viewer_session.call("PUT", "/api/v1/me/home-layout",
                                          {"order": ["tq-wait"], "hidden": ["tq-visits"]})
    assert status == 200, body
    assert body["home_layout"]["hidden"] == ["tq-visits"]
    viewer_session.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": []})


def test_one_persons_layout_does_not_change_anothers(owner, viewer_session):
    owner.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": ["tq-hot"]})
    assert "tq-hot" not in _me_layout(viewer_session)["hidden"]
    owner.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": []})


def test_a_session_is_required(owner):
    s = Session()
    status, _, _ = s.call("PUT", "/api/v1/me/home-layout", {"order": [], "hidden": []})
    assert status in (401, 403)


def test_home_page_uses_the_saved_layout():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "web" / "js" / "views-workspaces.js").read_text(encoding="utf-8")
    assert "home-customise" in js and "home-save" in js and "home-reset" in js
    assert "shownSections" in js and "homeLayout()" in js
    assert "/api/v1/me/home-layout" in js
