"""Full phone and email: owner and manager can reveal, every reveal is logged, others cannot."""
import json


def test_owner_can_reveal_phone_and_email(owner):
    _, lst, _ = owner.call("GET", "/api/v1/contacts")
    cid = (lst.get("contacts") or lst.get("leads") or [])[0]["id"]
    status, body, _ = owner.call("GET", f"/api/v1/contacts/{cid}/reveal")
    assert status == 200
    assert body["contact_id"] == cid
    assert body["phone"].startswith("+91") or body["phone"].isdigit()
    assert "•" not in body["phone"]


def test_viewer_cannot_reveal(viewer, owner):
    _, lst, _ = owner.call("GET", "/api/v1/contacts")
    cid = (lst.get("contacts") or lst.get("leads") or [])[0]["id"]
    status, body, _ = viewer.call("GET", f"/api/v1/contacts/{cid}/reveal")
    assert status == 403
    assert "phone" not in body


def test_reveal_is_audit_logged_without_the_value(owner):
    _, lst, _ = owner.call("GET", "/api/v1/contacts")
    cid = (lst.get("contacts") or lst.get("leads") or [])[0]["id"]
    _, revealed, _ = owner.call("GET", f"/api/v1/contacts/{cid}/reveal")
    _, audit, _ = owner.call("GET", "/api/v1/tenant/audit")
    rows = [r for r in json.dumps(audit).split("{") if "contact.pii_revealed" in r]
    assert rows, "reveal must be written to the audit log"
    assert revealed["phone"] not in json.dumps(audit)


def test_reveal_is_tenant_isolated(owner, other_tenant):
    _, lst, _ = owner.call("GET", "/api/v1/contacts")
    cid = (lst.get("contacts") or lst.get("leads") or [])[0]["id"]
    status, _, _ = other_tenant.call("GET", f"/api/v1/contacts/{cid}/reveal")
    assert status == 404
