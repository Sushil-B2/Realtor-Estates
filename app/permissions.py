"""Team roles and the permission table (version 1.42.3, docs/01-PRD.md sections 11.1 and 11.3, docs/53 section 24).

Three layers decide what a team member may do:

1. The role's ceiling. Each role has a default set of permissions. The Owner may lower or raise a role's
   ceiling in the workspace's permission table (`tenant.permission_table`). The Owner is never restricted.
   Only the Owner changes a team member's role or department (1.42.4).
2. The member's own setting (`user.permissions`). It can only narrow the ceiling: a member can be given
   less than the role allows, never more.
3. Who may change a setting. An Owner, Admin or Manager may customise a team member's settings, but:
   * only a person with the permission can give it to someone else;
   * only someone of higher rank can change a member (no changing a peer or a superior);
   * nobody customises their own settings, except the Owner.

Departments (Sales, Marketing, HR and others) are a label on a sign-in in this version. Their exact
permission sets are a draft in docs/53 section 24 and need the owner's confirmation (docs/01 section 11.9).
"""
from __future__ import annotations

from typing import Any

# The capabilities the table governs. Keys are stable: they are stored on tenants and users.
CAPABILITIES: dict[str, str] = {
    "records.edit": "Edit leads and contacts",
    "records.delete": "Move leads and contacts to Deleted leads",
    "records.restore": "Restore leads and contacts from Deleted leads",
    "records.undo": "Undo the last change to a lead or contact",
    "team.create": "Create sign-in accounts for the team",
    "team.customise": "Change a team member's permissions and department",
}

# 1.42.4: Admin is removed from the workspace hierarchy. Its rights are Manager's. A stored "admin" (older
# data) is read as "manager" by normalise_role(); nothing is rewritten in the database.
ROLES = ("manager", "agent", "viewer")  # the Owner's ceiling applies to these
LEGACY_ROLE_MAP = {"admin": "manager"}


def normalise_role(role: Any) -> str:
    r = str(role or "viewer")
    return LEGACY_ROLE_MAP.get(r, r)
DEPARTMENTS = ("sales", "marketing", "hr", "other")
DEPARTMENT_LABELS = {"sales": "Sales", "marketing": "Marketing", "hr": "HR", "other": "Other"}

_ALL = {c: True for c in CAPABILITIES}
_NONE = {c: False for c in CAPABILITIES}

# Defaults before the Owner changes anything. They match the PRD: Admin and Manager may edit, delete,
# restore and undo leads and contacts, and create and customise sign-ins. Agents may edit leads and
# contacts (as before this version); undo for agents is off until the Owner turns it on (1.42.4).
ROLE_DEFAULTS: dict[str, dict[str, bool]] = {
    "owner": _ALL,
    "manager": {**_NONE, "records.edit": True, "records.delete": True, "records.restore": True,
                "records.undo": True, "team.create": True, "team.customise": True},
    "agent": {**_NONE, "records.edit": True},
    "viewer": dict(_NONE),
    "channel_partner": dict(_NONE),
}

RANK = {"channel_partner": 0, "viewer": 1, "agent": 2, "manager": 3, "owner": 4}


def ceiling(tenant: dict[str, Any] | None, role: str) -> dict[str, bool]:
    """What the role may do in this workspace, after the Owner's table is applied."""
    role = normalise_role(role)
    if role == "owner":
        return dict(_ALL)
    out = {c: bool(ROLE_DEFAULTS.get(role, _NONE).get(c, False)) for c in CAPABILITIES}
    for cap, value in (((tenant or {}).get("permission_table") or {}).get(role) or {}).items():
        if cap in out:
            out[cap] = bool(value)
    return out


def effective(tenant: dict[str, Any] | None, user: dict[str, Any] | None) -> dict[str, bool]:
    """The final answer for one person. The member's own setting can only narrow the ceiling."""
    role = normalise_role((user or {}).get("role"))
    if role == "owner":
        return dict(_ALL)
    own = (user or {}).get("permissions") or {}
    out = ceiling(tenant, role)
    for cap in CAPABILITIES:
        if cap in own and own[cap] is False:
            out[cap] = False
    return out


def allowed(tenant: dict[str, Any] | None, user: dict[str, Any] | None, cap: str) -> bool:
    return bool(effective(tenant, user).get(cap, False))


def clean_table(rows: Any) -> tuple[dict[str, dict[str, bool]], list[str]]:
    """Check the Owner's table. Returns (clean table, problems in plain words)."""
    if not isinstance(rows, dict):
        return {}, ["Send the table as roles with permissions turned on or off."]
    problems: list[str] = []
    out: dict[str, dict[str, bool]] = {}
    for role, caps in rows.items():
        if role not in ROLES:
            problems.append(f"'{role}' is not a role you can set. Choose manager, agent or viewer.")
            continue
        if not isinstance(caps, dict):
            problems.append(f"The {role} permissions must be on or off for each item.")
            continue
        clean: dict[str, bool] = {}
        for cap, value in caps.items():
            if cap not in CAPABILITIES:
                problems.append(f"'{cap}' is not a permission in this list.")
                continue
            if not isinstance(value, bool):
                problems.append(f"{role}: {cap} must be on or off.")
                continue
            clean[cap] = value
        out[role] = clean
    return out, problems


def clean_member(rows: Any) -> tuple[dict[str, bool], list[str]]:
    """A member's own settings: only known permissions, on or off."""
    if not isinstance(rows, dict):
        return {}, ["Send the permissions as items that are on or off."]
    out: dict[str, bool] = {}
    problems: list[str] = []
    for cap, value in rows.items():
        if cap not in CAPABILITIES:
            problems.append(f"'{cap}' is not a permission in this list.")
        elif not isinstance(value, bool):
            problems.append(f"{cap} must be on or off.")
        else:
            out[cap] = value
    return out, problems


def may_customise(tenant: dict[str, Any] | None, actor: dict[str, Any], target: dict[str, Any],
                  wants: dict[str, bool]) -> str | None:
    """Why `actor` may not give `target` these settings, in plain words, or None when it may."""
    actor_role = normalise_role(actor.get("role"))
    target_role = normalise_role(target.get("role"))
    if actor_role == "owner":
        return None
    if not allowed(tenant, actor, "team.customise"):
        return "You do not have permission to change team members."
    if actor.get("id") and actor.get("id") == target.get("id"):
        return "Nobody can change their own permissions. Ask someone with more access."
    if RANK.get(target_role, 0) >= RANK.get(actor_role, 0):
        return "You can only change people with a lower role than yours."
    mine = effective(tenant, actor)
    for cap, value in wants.items():
        if value and not mine.get(cap, False):
            return f"You cannot give '{CAPABILITIES.get(cap, cap)}' because you do not have it yourself."
    return None
