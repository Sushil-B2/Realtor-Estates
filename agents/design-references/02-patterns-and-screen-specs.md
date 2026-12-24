# Project-specific pattern and journey guide

**Status:** Illustrative recommendations, not approved product behavior. Read the blueprint, the screen inventory and its subsequent user conditions before use. Names and examples are fictional. Design changes and implementation require explicit permission.

## 1. Principles

1. **One primary task per view.** Begin with what needs attention, who owns it and the next action. Provide secondary detail on request, never hide critical warnings or consent.
2. **Truth over decoration.** A visual badge must describe an evidenced state. Show pending, unassigned, not sent and rejected explicitly in words, not color alone.
3. **User control.** Preserve context across navigation, make filters visible, offer a way back and distinguish cancel from destructive actions.
4. **Readable by default.** Use meaningful headings, concise labels, comfortable spacing and responsive reflow. Let text wrap; do not truncate essential content.
5. **Safe recovery.** Keep input on errors where safe; explain cause and next step without exposing secrets. Never promise offline persistence or sync before it is established.

## 2. Navigation, layouts and components

| Pattern | Recommendation | Check |
|---|---|---|
| Primary menu | Group by user intent: Today, Contacts, Messages, Visits, Deals; other modules follow existing permissions and approved information architecture. | Current location is clear and keyboard reachable; responsive navigation preserves access. |
| Tabs and sub-tabs | Use for related content at the same level (e.g. activity and enquiries within a lead). Avoid nesting beyond one level; use links when changing location and tabs only for in-place panels. | Labels explain contents, selection is visible, keyboard behavior matches chosen semantics; direct links and back behavior are tested. |
| Queue and filters | Desktop table or list with status, owner, enquiry, next action and time; mobile stacked rows. Show scope (mine/team/unassigned), active filters, loading and true server totals. | No color-only status; no assumption that loaded rows equal total. Keep search and filter on return. |
| Lead record | Header with name, owner/unassigned, current stage, next action and alert; enquiry history, activity and appointments grouped below. | Each distinct enquiry is independently visible; long structured fields remain whole; permissions apply. |
| Forms | Clear labels, required indicators, examples where needed; place messages near fields and summarize errors. Keep field values on validation errors where safe. | Keyboard order, autocomplete as appropriate, validation on submit, zoom, deliberate consent and complete payload. |
| Dialog/drawer | Reserve for focused subtask; visible title and close route; never conceal outcome or important context. | Focus moves in, stays inside modal, returns logically; Escape and close work where safe; unsaved changes are addressed. See W3C APG. |
| Status badge | Text + shape/color; source event and timestamp where useful. | Pending/failed/sent/verified are distinguishable; color contrast tested. |
| Property card | Show location, price/currency, property type, area with unit/basis, availability and data freshness if known. | Unknown is labeled unknown; no false verification, inaccessible map-only content or invented accuracy. |
| Deal board | Stages and cards summarize owner and next action, not just value. Provide list and keyboard alternatives to dragging. | Stage changes and history match permissions and auditable events; narrow screen remains usable. |
| Offline queue | Per-item status, reason when rejected and proposed next step; distinguish local pending from server applied. | No silent deletion; policy for sensitive data, storage failure, sign-out and retention remains undecided. |

### Responsive and accessibility acceptance

Use narrow layouts that reflow rather than miniaturize desktop, preserve readable text at 200% and 400% zoom, and test the equivalent of a 320 CSS-pixel viewport. Verify color contrast, visible focus, names/roles, reading order, touch targets, keyboard access, screen reader, reduced motion and text wrapping against WCAG 2.2 AA. The static illustration is not proof of compliance. Do not imply functionality merely through decorative controls.

## 3. Journey blueprints

| Journey stage | Main view and content | Failure / recovery | Proposed evidence |
|---|---|---|---|
| Enquiry | Simple property context, contact details, structured request and counsel-approved consent control, initially unticked. | Explain missing context and preserve entered values; no silent truncation. | Submit distinct requests and retry; verify persisted fields and deliberate consent. |
| Lead | Named record with each enquiry and timestamps, status, related property and next action. | Missing owner is visibly routed to a named unassigned queue. | Authorized user sees both enquiries and source details; no duplicates after retry. |
| Assignment | Owner and queue shown near the lead header; history exposes actual changes. | No eligible agent, failed update or concurrent change: explain and offer authorized recovery. | Re-read server state; test two tenants and permissions. |
| Follow-up | Context plus real follow-up state, channel, due time and next action. | Without provider, use exact G02 message; no sent/delivered claim or clock stop. | Check event evidence, provider errors, policy, consent and clock. |
| Site visit | Requested date/time, named zone, property and complete request, followed by separate internal and buyer-facing states. | Conflicts, rejection, missing context, connectivity issues and timezone mismatch require explicit recovery. | Compare intended instant and zone across devices; audit transitions and verified notification. |
| Deal | Present stage, owner, next step and linked visit outcome; make a human-reviewed transition. | Prevent false success on failed update; preserve prior state and explain conflict. | Server-backed transition history, authorization and keyboard alternative to drag. |

## 4. Required truthfulness and reliability conditions (G01–G12)

These condense, not supersede, the inventory's exact user conditions and unresolved decisions.

| ID | Design and evidence requirement |
|---|---|
| G01 | Distinct repeat enquiries create or update the lead visibly; retries idempotent. Inspect existing-contact behavior first. |
| G02 | For simulation display exactly: **“Saved. Not sent: no WhatsApp/SMS provider is connected.”** Keep the real-response clock running. |
| G03 | Rejected offline items remain queued in needs-attention with the server reason. |
| G04 | Keep structured request fields whole; if full save is impossible, say so. Verify the marketing-site path before changes. |
| G05 | Every enquiry is assigned or visibly unassigned in a named responsible queue. |
| G06 | Search authorized records on the server, beyond 200, with a true total. |
| G07 | Direct entry, refresh, new tab and expired session each have a clear recovery step. |
| G08 | Consent starts unticked; record a deliberate choice. **Do not change consent wording without counsel-approved text.** |
| G09 | Store an instant with time-zone identifier and show the same intended time with named zone to buyer and agent. |
| G10 | Override authority is undecided. No proposed role is approved; require policy, legal/channel review, authorization and audit evidence. |
| G11 | Confirmation matches a verified event or explicitly says pending. |
| G12 | Explicit, auditable visit states and transitions; check existing `confirmed` semantics, compatibility and migration before changing anything. |

Offline permitted actions and retention are undecided; do not infer approval from these mockups. Any user-provided conditions, later decisions, security policy or legal requirements take precedence over aesthetic guidance.

## 5. State and content examples

- **First use:** “No enquiries yet” with an explanation of where enquiries will appear; only offer actions available to that role.
- **No matches:** “No enquiries match these filters” and offer a clear-filters path; this differs from no data.
- **Failure:** “Could not load enquiries” with safe retry and preservation of current filter context; avoid false empty states.
- **Offline rejected:** “Needs attention — server rejected this item: [actual safe reason]. Still queued.” Never imply a retry will succeed.
- **Pending visit:** “Visit requested — awaiting scheduling” with requested local date, time and named time zone. Do not imply the buyer has been notified.
- **Access/session:** Explain an expired session and how to sign in or recover the intended destination without leaking sensitive URLs or data.

## 6. Approval and review checklist

- [ ] Confirm scope, audience, source-of-truth screen and current workflow with the user.
- [ ] Identify data owners, role boundaries, consent text and unresolved G10/offline decisions.
- [ ] Review primary path plus loading, empty, no results, error, pending, offline, denied and conflict states.
- [ ] Check every badge and confirmation against a real event and avoid overstating guarantees.
- [ ] Test representative narrow/wide, keyboard, zoom, assistive tech and low-connectivity tasks with authorized synthetic data.
- [ ] Record evidence and remaining gaps; obtain explicit permission before product code, dependencies or changes to existing files.
