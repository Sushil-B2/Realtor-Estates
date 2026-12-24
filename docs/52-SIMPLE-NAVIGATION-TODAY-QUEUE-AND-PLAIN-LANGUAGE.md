# Simple navigation, the Today queue and plain language (v1.41.0)

**Goal.** A new, non-technical person can open the CRM and know what to do next without a guide,
a training video or a glossary. The test we hold every screen to: *could a ten-year-old find the
next step?*

This document is the contract for the v1.41.0 "simple UI" work. It changes the shell, the home
screen and the words on the screens. It does **not** change route ids, permissions, data models,
consent rules or any outbound behaviour, with the one exception recorded in §5 (the contact
panel's call button).

---

## 1. Rules every screen follows

1. **One question per screen.** The header says what the screen is for in one short sentence.
2. **Work order.** Menus follow the order of a working day: reply → follow up → visit → close →
   grow → set up.
3. **At most three buttons in a header.** Everything else goes under **More**. On a phone, the
   main button plus **More**.
4. **Plain words first, details one tap away.** Technical explanations are not deleted; they move
   into a collapsed **More info** box (`moreInfo()` in `web/js/core.js`).
5. **Nothing pretends.** A service that is not connected says **Practice mode**, never "live".
   Numbers stay masked. Nothing is sent without consent and outside quiet hours.
6. **The server decides.** Menus are filtered by role for clarity only. Every route still checks
   the role, consent and stage gates on the server.

## 2. The eight hubs

Grouped as **Daily work**, **Grow** and **Setup**. Route ids are unchanged, so old links and
bookmarks still work.

| Hub | Tabs (route id) | Who sees the tab |
|---|---|---|
| Today | My day (`dashboard`) · Approvals (`learning`) | Approvals: manager and above |
| Messages | — (`inbox`) | everyone |
| Contacts | All contacts (`leads`) · Need a reply (`sla`) | everyone |
| Deals | Deal board (`pipeline`) · Site visits (`visits`) · Paperwork (`closing`) | everyone |
| Properties | Listings (`properties`) · Plots & flats (`units`) · Land papers (`vault`) | everyone |
| Marketing | Website & forms (`funnels`) · Ads (`ads`) · Social posts (`social`) · Partners (`partners`) · Research (`research`) | as before |
| Reports | Overview (`overview`) · Forecast (`analytics`) | as before |
| Settings | My account (`settings`) · Team & billing (`owner`) · Connections (`integrations`) · AI helpers (`agents`) · Automations (`automation`) · AI test lab (`ailab`) · Security (`security`) | owner / admin / manager as before |

**Phone bar:** Today, Messages, Deals, Properties, More. **New** menu (top bar): lead, site visit,
to-do. **Account menu:** dark mode, larger text, solid backgrounds, install, sign out. These
display preferences are stored on the device only (`re_theme`, `re_text`, `re_transparency`).

**Header contract** (`renderShell` → `pageHeaderHtml` + `placeHeaderActions`): a view may still
render its own `.page-head`; the shell removes its heading and long subtitle, shows the hub name as
the only `h1` plus the hub's one-sentence hint, and moves the view's buttons into the header
(≤ 3 visible, the rest under **More**).

**Deal steps (display names):** New, Contacted, Interested, Site visit, Negotiating, Token paid,
Agreement, Registration, Booked, Lost. Stored stage ids are unchanged.

## 3. The Today queue

`GET /api/v1/bootstrap?include=today` adds a `today` object, computed by `app/today.py` from
documents the bootstrap request has already loaded (no extra database round trip).

```json
{
  "today": {
    "hot_leads": [{ "id": "…", "name": "…", "city": "…", "requirement": "…", "stage": "…",
                    "score": 84, "source": "…", "last_activity_at": 1764000000 }],
    "hot_count": 10,
    "waiting_deals": [{ "id": "…", "title": "…", "stage": "…", "value": 0, "contact_id": "…",
                        "contact_name": "…", "last_touch_at": 0, "idle_sec": 0 }],
    "waiting_count": 20,
    "missed_calls": [{ "id": "…", "contact_id": "…", "contact_name": "…", "at": 0, "outcome": "no_answer" }],
    "missed_count": 1,
    "rules": { "hot_score": 75, "wait_hours": 48, "missed_lookback_days": 7 }
  }
}
```

- **Hot lead:** score ≥ 75 and not won or lost; highest score first.
- **Waiting deal:** open deal with no stage change and no buyer activity for ≥ 48 hours; longest
  wait first.
- **Missed call:** inbound call in the last 7 days with outcome missed / no answer / voicemail /
  busy, and no outbound call or message to that contact at or after that moment (a follow-up in the
  same second counts).
- Lists are capped at 8 rows; the `*_count` fields carry the full totals.
- Rows carry no phone number, e-mail address or message body.

**Page order on My day:** Reply now → Missed calls → New leads → Site visits today → Hot leads →
Deals waiting → To-do. Each row has one button (**Reply now**, **Open**, **View**).

## 4. Deal board

- Move a deal by **dragging the card** or by **picking a step** from the card's menu.
- Nothing moves until the server agrees. If the server refuses (for example, a token without a
  cost sheet), the card goes back to its column and a message says why.
- Opening the step menu without choosing sends nothing (this used to fire a request).
- Phones: columns snap one at a time; the page never scrolls sideways.

## 5. Contact side panel

Quick actions: **I called**, **Message**, **Book visit**, **Move step**; a consent strip
("Said yes to being contacted" / "They said stop"); details; a note box; history in plain words
("You called · no answer").

**Behaviour change, needs human review:** the old **Call** button opened a `tel:` link only when
consent was granted *and* the number was unmasked. The button is replaced by **I called**, which
records the outcome of a call the agent made from their own phone (`POST /api/v1/contacts/{id}/calls`
with `{ "direction": "out", "outcome": "answered" | "no_answer" | "busy" | "voicemail" }`). The app
never dials.

**Full number on request:** owners and managers see a masked phone and email. They can press the
eye icon (**Show phone and email**) to see the full values, with a copy icon beside each one, and
press it again to hide them. Each reveal calls `GET /api/v1/contacts/{id}/reveal` and is written to
the audit log as `contact.pii_revealed` (field names only, never the values). Agents and viewers
never see a reveal button and always see masked values. A logged outbound call clears that buyer from
**Missed calls** on Today.

## 6. Plain-language pass

Every screen body was rewritten in short sentences. Examples:

| Before | After |
|---|---|
| Zero-blockage Local Twin active — attach any provider anytime | Works in practice mode now. Connect a real service any time. |
| `local-twin` / `simulated` | Practice mode |
| Human guardrail queue | Waiting for your OK |
| Engage kill switch | Pause everything |
| tenant-level feature flags | Turn parts of the app on or off |
| Dead-Letter Queue | Failed sends |
| Dynamic SSRF-Safe Egress Allowlist | Safe web addresses |
| Try a payload (prompt injection, jailbreak, data exfiltration, PII) | Type a message to test it |
| audit chain verified · key rotation 90d | Change log intact · Keys renewed every 90 days |
| recordings 365d · chat 540d | recordings 1 year · chats 18 months |

The original technical sentence is kept in the **More info** box wherever it carries real
information (compliance, security, data handling). Server-provided content (deal titles, AI
suggestions, posts) is shown as written.

## 7. Accessibility

`a11yEnhance()` runs after every page, dialog and side-panel render:

- links each `.field` label to its control (many older forms had no ids);
- gives scrollable areas (tables, inbox panes, deal board) a tab stop;
- makes clickable rows and cards keyboard-operable (Enter / Space). Table rows keep their row
  role and only get a tab stop; elements that contain their own controls are left alone.

Other fixes: the search button and avatar have accessible names that match their visible text; the
word "Search" stays available to screen readers on phones; sold plot tiles no longer use opacity
(contrast); dark-mode red, violet and blue chips and the red button meet 4.5:1.

**Evidence (local, demo data):** axe-core 4 (WCAG 2.0/2.1/2.2 A and AA rules) on 25 screens ×
desktop/phone × light/dark = 100 page views: 220 violating nodes before the fixes, 0 after.
`scripts/check_a11y.py` still passes for `index.html`, `/site` and published funnels. An automated
scan is not a WCAG conformance claim; a manual screen-reader pass is still recommended.

## 8. Bugs found and fixed during this work

1. 28 dialog **Save** buttons did nothing: their forms had no id, so the footer buttons were not
   connected (cost sheet, new to-do, funnels, campaigns, invite user and others).
2. **Move step** from a contact sent a PATCH to `/deals/{contact id}`. It now updates the contact.
3. Channel-partner accounts showed **Owner** in the Team role list (their role was not in the
   list). They now show a fixed "Channel partner" label; the server already forbids converting them.
4. The deal board made the whole page scroll sideways on phones (923 px). Fixed.
5. Toasts covered the side panel's buttons. They now sit beside the panel (desktop) or at the top
   (phone).

## 9. Tests

- `tests/test_today_queue.py` (9 tests): thresholds, ordering, caps, the same-second follow-up rule,
  and that rows carry no contact details.
- `tests/test_workspace_bootstrap.py`: unchanged contract, still green.
- Browser checks (Playwright, outside the repo): 27 end-to-end checks (menus by role, Today → panel,
  I called, step picker, drag and refused drag, cost sheet and to-do saves, dark mode, larger text,
  keyboard rows, phone bar and More menu, no sideways scroll), all passing; a screenshot tour of every
  route on desktop and phone with no page errors and ~0.4 s per route locally.

## 10. Not changed, and known limits

- No route, permission, consent, quiet-hours or RERA rule changed. No database migration.
- The test browser has no Devanagari font, so Marathi text appears as boxes in local screenshots
  only; real devices render it.
- Live Preview verification is still pending; local results do not prove the deployed Preview.
- Real click-to-call (a telephony bridge that never reveals the number) is not built.
