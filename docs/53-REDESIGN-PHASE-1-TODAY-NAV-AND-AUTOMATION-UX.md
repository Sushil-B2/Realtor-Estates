# 53 — Redesign: Phase 1 (Today, navigation, home cards) and the plan after it

Status: **Phase 1, part A is built.** Parts B and C and Phase 2 are planned, not built.
Audience: non-technical owners, managers, agents and viewers. Reading level: about 8th grade.

## 1. What we researched (Nov–Dec 2026)

We looked at current CRM and dashboard design guidance and at how the automation tools handle webhooks.
Each source is a public page, and the takeaway is what we used.

| Source | Takeaway we used |
|---|---|
| [fuselabcreative: Dashboard Design Trends 2026](https://fuselabcreative.com/top-dashboard-design-trends-2025/) | Show what matters now and hide the rest (progressive disclosure). Design for the phone first, then add detail on bigger screens. |
| [designstudiouiux: CRM UX Best Practices (updated Jul 2026)](https://www.designstudiouiux.com/blog/crm-ux-design-best-practices/) | Role-based home screens. A bottom tab bar on phones. Empty states must say what to do next. Every KPI should open the list behind it. |
| [erudisi: CRM UI Design guide (Mar 2026)](https://crm.erudisi.com/crm-ui-design-a-comprehensive-guide-to-building-intuitive-customer-relationship-management-interfaces/) | Sticky headers. Customisable columns. Put "Log call" and similar actions where a thumb reaches. Show the top 3–4 numbers on mobile. |
| [mediaplus: UI Trends 2026](https://mediaplus.com.sg/ui-trends/) | Bottom navigation instead of top tabs on phones. Primary actions in the lower half of the screen. Never hide a primary action behind a gesture. |
| [sanjaydey: UI/UX Trends 2026](https://www.sanjaydey.com/ux-ui-design-trends-2026-biggest/) | Minimum 44×44 px touch targets. Single-thumb flows. Bento-style cards that stack on mobile. Dark mode designed on purpose, with contrast checked in both modes. |
| [aidxn: Make vs Zapier vs n8n (Aug 2026)](https://aidxn.com/software/make-zapier-n8n-automation-tools-2026/) | Every tool offers a webhook receiver and custom HTTP calls. Visual branching helps once workflows get complicated. |
| [Lindy: Pabbly vs Make vs Zapier (Sep 2026)](https://www.lindy.ai/blog/pabbly-make-zapier) | Zapier and Pabbly use a simple linear flow that beginners find easier. Make suits branching flows. Both use webhooks and custom API calls. |
| [zPlatform: Pabbly Connect review (Apr 2026)](https://alstonantony.com/seo-tools/pabbly-connect/) | Simple flows should stay simple. Long, branched flows get hard to read on a linear builder. |

Two standards apply to every screen: **WCAG 2.2 AA** (contrast, focus, keyboard, target size)
and the rule that **every drag action needs a button alternative**.

## 2. Principles

1. **One job per card.** Each card answers one question: who needs a reply, which visit is next, which deal is quiet.
2. **Show what needs you now.** The first screen is a short list of people to reply to. Everything else is one tap away.
3. **Plain words.** Button labels are verbs a 14-year-old knows: "Reply now", "Show number", "Move up".
4. **Thumb first, then desktop.** Design the phone layout first. Desktop adds columns, not new meanings.
5. **No invented numbers.** A number appears only when it comes from real records. Empty states say what to do next.
6. **Keyboard and touch both work.** Drag is a shortcut. Up, Down, Hide and Show are always there.
7. **Privacy is visible.** Masked values stay masked for agents and viewers. Owners and managers reveal a number on purpose, and each reveal is logged.

## 3. Who uses the app and what they do first

| Role | First screen | Typical day | What must be easy |
|---|---|---|---|
| Agent | Today → Reply now | Answers buyers, logs calls, books visits | Reply, log a call, book a visit in 2 taps |
| Manager | Today → Reply now, then Approvals | Watches the team, approves AI changes, sees full numbers | Reassign a lead, reveal a number, approve |
| Owner | Today → Reports | Checks money, team, settings and connections | Connections, team roles, revenue on one screen |
| Viewer | Today (read-only) | Looks at numbers | Nothing to fix; no buttons they can't use |
| Super Admin | Super Admin → Workspaces | Approves and bills each business workspace | Control fields only, never leads or contacts |

### Journey map: a new website enquiry (agent)

| Step | What the person sees | What they do | Our target |
|---|---|---|---|
| 1. Notice | Today → **Reply now** shows the new name, with how long they've waited | Tap the row | Visible in under 5 seconds |
| 2. Read | Name, source, requirement, next step in one card | Read | Only one call to action at the top |
| 3. Reach out | **Message**, **I called**, **Show number** (owners and managers) | Call from their own phone, then press **I called** and pick the outcome | The app never dials. The outcome is logged. |
| 4. Record | Outcome, note, next step | Save | Saved in under 3 taps |
| 5. Next | The person leaves Reply now | Move to the next name | The list shrinks on screen |

### Journey map: an automation (owner or manager)

| Step | What the person sees | What they do |
|---|---|---|
| 1. Choose | "Connect an app" with a short list of the common ones, plus "Send data to any app with a webhook" | Pick one |
| 2. Link | The one link or key they need, shown once, with a Copy button | Paste it into the other app |
| 3. Test | A sample lead is sent; the result says "Worked" or what went wrong, in plain words | Press **Send test** |
| 4. Watch | The last 20 deliveries, with status and time | Retry a failed one |

## 4. Information architecture (Phase 1)

- **Desktop sidebar:** Daily work (Today, Messages, Contacts, Deals, Properties); Grow (Marketing, Reports); Setup (Super Admin for the Super Admin only, Settings).
- **Phone bottom bar:** Today, Messages, Deals, Properties, More. "More" opens the rest.
- **Today sub-tabs:** My day (cards) and Approvals (managers and owners).
- **Today quick tabs (new, sticky):** Reply now · Visits · Hot leads · Deals waiting. Each one jumps to that card. On a phone they scroll sideways.

## 5. What Phase 1, part A changed (built)

| Change | Where | Notes |
|---|---|---|
| Sticky Today quick tabs | `web/js/views-workspaces.js` (`.tq-jump`), `web/styles.css` | Stick under the top bar. Scroll sideways on phones. Hidden when there is nothing to show. |
| **Arrange** button replaces **Customise** | Today page head | Turns Arrange mode on and off. The button shows its state with `aria-pressed`. |
| Arrange mode: drag bar, **Up**, **Down**, **Hide / Show** | Each Today card | Drag works with a mouse. Buttons work everywhere, including touch screens. Focus stays on the button you pressed. |
| Hidden cards stay visible in Arrange mode | Arrange mode only | So people can show them again. Normal mode hides them completely. |
| **Put back the standard layout** | Arrange mode footer | Uses the existing reset. |
| Save to the account | `PUT /api/v1/me/home-layout` (existing) | Saved on the server, so the layout follows the person to any device. |

Checks:
- `tests/test_today_counts.py` (6), `tests/test_home_layout.py` and `tests/test_docs.py` pass.
- Browser check (headless Chromium, desktop and phone size): Arrange on and off, Up, Hide, Put back the standard layout, and the saved `PUT` (200). No console errors.
- Drag was checked with simulated drag events. The sandbox browser does not send real mouse drags, so **please check a real mouse drag once on your own computer.**

## 6. What is still open in Phase 1 (part B)

- Desktop sidebar: done. Groups are Daily work, Grow and Setup; Super Admin shows only to the Super Admin. Checked at 861 and 1180 px: 256 px wide, no phone bar. Badges on inactive items were 4.08:1 and are now 14.33:1 (light) and 10.40:1 (dark).
- Phone "More" sheet: done. It is the same list in the same order as the sidebar, with 44 px rows on phones (they were 40 px).
- Design tokens: one type scale, one spacing scale and one colour set for light and dark mode, checked for contrast.
- Empty states on every Today card: each card says what to do next.
- Mobile Today: confirm the four quick tabs and the first two cards fit on one screen at 390 px.

## 7. Phase 2 — Connections and automation (planned, not built)

Built on the existing API and webhooks (`docs/04-API-AND-WEBHOOKS.md`). The design copies the simple flow of Zapier and Pabbly and the branching view of Make and n8n, but keeps the plain words above.

- **API keys screen (missing today):** list every key with its name, its last four characters, when it was last used, and a **Revoke** button. Today, keys can be created but not listed or revoked from the screen. Revoking is done through `DELETE /api/v1/tenant/ingest-keys/{id}`.
- **Website form:** "Connect your website form" becomes a three-step card: choose the form, copy the key once, test it.
- **Webhooks:** an incoming address per source, a signing secret shown once, the last 20 deliveries, and a Retry button.
- **Make, n8n, Zapier, Pabbly:** a "Connect an app" card with a copy-paste step. Their outgoing HTTP calls send JSON to the same ingest address, with the same key header.
- **LLM platforms (Claude, ChatGPT and others):** the key is stored on the server only. Nobody sees it again after it is saved. Only owners can create one.
- **Every connection shows its status:** Connected, Waiting for first test, or Failed (with the reason in plain words).

## 8. Phase 3 — Boards and team screens (planned)

- Deal board with keyboard moves (Move left and right buttons) as well as drag.
- Team screen: invite, change role, pause access.
- Super Admin screen: workspace status, billing and approvals.

## 9. Acceptance rules for every new screen

- Works from 360 px wide to 1920 px wide, with no sideways scrolling except the quick tabs.
- Every drag has a button alternative. Every icon-only button has a label.
- Text contrast is at least 4.5:1, and controls at least 3:1, in light and dark mode.
- Touch targets are at least 44 px tall on phones.
- Empty states say what to do next. No number appears unless it comes from a real record.
- Labels use everyday words and no more than one short sentence of help.
