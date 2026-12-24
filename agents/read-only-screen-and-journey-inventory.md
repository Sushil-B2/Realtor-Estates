# Read-only screen and journey inventory
## Pilot: website enquiry → follow-up → site visit → deal progression

**Reviewed repository branch:** `arena/4aa0b8d4-realtor-estates`  
**Review type:** Source-code and existing-test inspection  
**Status:** Findings and proposed plan—not implementation

> Agent reading note: Read this inventory alongside `read-only-modernization-blueprint.md` and the existing repository `AGENTS.md` before planning related work. The original review did not modify the repository, run tests, access production or perform live penetration testing. Findings are historical source-review observations, not proof of current deployment behavior. Verify the current branch and implementation before acting. This document does not authorize code changes, deployments, external messages or access to production data.

## Executive summary

The pilot journey has recognizable screens and supporting APIs, but several handoffs need attention before a visual redesign:

1. A repeat website enquiry can be acknowledged without preserving its new request details.
2. The public visit form collects more information than the website-to-CRM bridge preserves.
3. A simulated message can appear as sent and stop the first-response clock.
4. Offline synchronization can discard rejected changes.
5. The contacts screen searches only the first 200 contacts returned to it.
6. Public funnel submission does not visibly use the assignment path implemented for other lead-ingestion flows.

Useful foundations include a focused Today queue, contact drawer, consent indicators, server-side checks, a non-drag Kanban alternative, and a confirmation page stating a requested visit is not yet confirmed.

### Review limits

The original review inspected source files and existing test definitions but did not run the application or tests, inspect Vercel or customer data, send messages, examine actual user behavior, or test live accessibility/device behavior. The inventory covers the pilot, not every screen. Screen appearance, permissions and deployment routing remain to be verified.

## 1. Pilot journey map

Buyer: public property page → enquiry form or visit-request form → enquiry confirmation.

CRM: public funnel submission and contact record → assignment/visibility in Today → contact drawer and follow-up → message or call outcome → book and manage site visit → deal board and next stage.

The main issue is that information and status do not always carry reliably across the boundaries between these screens.

## 2. Screen-by-screen inventory

### S01 — Public property page and enquiry entry

- **User:** prospective buyer.
- **Evidence:** `marketing-site/src/pages/ProjectLandingPage.tsx`, `marketing-site/src/pages/HomePage.tsx`, and shipped assets in `web/website/`.
- **Observed:** The marketing site has project pages and buyer-facing actions; the repository also has server-rendered funnel pages. They should not be assumed to be the same implementation.
- **Validate:** authoritative website source/build, correct funnel selection on entry links, current versus indicative property details, slow-mobile usability, keyboard, screen reader, zoom and reduced motion.
- **Desired outcome:** one clear action, truthful availability/pricing, and a predictable route into enquiry.

### S02 — General enquiry form

- **User:** buyer; component `marketing-site/src/components/LeadCaptureModal.tsx`.
- **Observed:** The form collects contact and project/interest details, sends `/api/leads`, and is bridged to a CRM funnel. Consent starts selected. `marketing-site/src/platformBridge.ts` requires a selected funnel and forwards a narrower set of fields.
- **Gaps:** Preselected consent needs legal/product review; persona, budget or loan preference are not all forwarded separately; missing funnel context can block submission; interrupted-connection recovery is untested.
- **Desired outcome:** deliberate consent choice, preservation of agreed information, actionable errors, and no CRM setup language shown to buyers.

### S03 — Public site-visit request

- **User:** buyer; component `marketing-site/src/components/SiteVisitBookingModal.tsx`.
- **Observed:** Requirements → date/slot → visitor details. The form gathers project, goal, plot size, timeline, funding, requested date/time, visit mode, visitor details and notes. It builds a text message marked pending confirmation and submits a lead.
- **Gaps:** `marketing-site/src/platformBridge.ts:28–33` combines fields into a `requirement` string truncated to 200 characters. It does not create a structured site-visit record. Date/time are text rather than a structured request. Consent starts selected. Availability and multi-user behavior were not tested.
- **Desired outcome:** buyer requests a visit and sees pending confirmation; CRM retains agreed requested fields without silent truncation.

### S04 — Enquiry confirmation

- **User:** buyer; component `marketing-site/src/pages/ThankYouPage.tsx`.
- **Positive:** Source states enquiry received, requested time not confirmed, no email/WhatsApp delivery implied, and merely opening the page does not confirm submission.
- **Gap:** The separate public funnel API returns text claiming a document pack is on its way on WhatsApp, although the shown handler (`app/api.py:9229–9231`) does not itself perform that send. Another process was not verified.
- **Desired outcome:** confirmations describe only a known event: request received, appointment pending, or verified delivery.

### S05 — Website & forms management

- **Users/navigation:** authorized CRM user; Marketing → Website & forms; `web/js/views-growth.js:7–65`.
- **Observed:** Funnel status and metrics, marketing website selector, preview, edit, publish/unpublish and website pages. Copy broadly describes buyer-facing surfaces as server-rendered and JavaScript-free, while a separate React marketing site also exists.
- **Validate:** applicable permissions and whether claims describe the actual surface.
- **Desired outcome:** show which website/funnel is connected, published and reachable; receiving workspace; test enquiry result; and live, preview, unavailable or setup status.

### S06 — Contact creation and repeat enquiries

- **Evidence:** public `public_funnel_submit` in `app/api.py`; manual `POST /api/v1/contacts` in `app/api.py:1964–2028`.
- **Observed:** A published funnel resolves a tenant; a new contact receives a contact record and created activity. On matching an existing phone, the handler uses the existing ID. In the existing-contact branch, new requirement and visit details are not visibly stored as a new enquiry/activity before success (`app/api.py:9195–9231`).
- **Gap:** A repeat buyer may receive confirmation without their new request being preserved by this handler.
- **Desired outcome:** preserve each distinct enquiry while linking to the appropriate contact; retries must not create duplicates.

### S07 — Lead assignment and first-response queue

- **Users:** manager and agent.
- **Observed:** Separate ingestion logic calculates an owner around `app/api.py:3641–3685`. The public funnel's new-contact record does not visibly set `owner_id` or call that assignment function. A downstream automation was not established.
- **Gap:** Do not assume public funnel enquiries are automatically assigned like other ingested leads.
- **Desired outcome:** every enquiry is assigned or explicitly visible in an unassigned queue; show responsibility and due time.

### S08 — Today → My day

- **Users/navigation:** authorized CRM users; Today → My day.
- **Evidence:** `web/js/views-workspaces.js:237–354`; `GET /api/v1/bootstrap?include=today`.
- **Observed:** Reply now, overdue to-dos, missed calls, site visits today/next visits, hot leads, waiting deals, to-do, and arrangement controls. Rules are in `app/today.py`; selected tests exist in `tests/test_today_queue.py`.
- **Validate:** personal/team/workspace ownership, counts after real or simulated replies and offline sync, complete “See all” results, time zones, and viewer controls.
- **Desired outcome:** clearly communicate what needs attention, why, and who is responsible.

### S09 — Contacts → Need a reply

- **Evidence:** `web/js/views-workspaces.js:356–365`; `app/api.py:4351–4379`.
- **Observed:** Buyer/source/status and “I replied”; confirmation before recording; the endpoint requires write permission.
- **Validate:** read-only user behavior, opening contact context, accuracy of recorded `call` channel, and distinction from a CRM send.
- **Desired outcome:** open the contact, record the actual response, and understand queue changes.

### S10 — Contacts → All contacts

- **Evidence:** `web/js/views-ops.js:195–281`; `app/api.py:1943–1961`.
- **Observed:** Search, stage filters, consent, score, budget, last activity. Screen requests `limit=200`; client filters returned contacts; API sorts and truncates before returning its count.
- **Gap:** Local search/filtering covers only the returned subset; a contact beyond it may appear absent and the count reflects the truncated response.
- **Desired outcome:** server search/filter over the full authorized dataset, understandable pagination/incremental loading, and true total.

### S11 — Contact detail drawer

- **Evidence:** `web/js/views-ops.js:882–943`; entry from Today, Contacts, Messages and deal detail.
- **Observed:** I called, Message, Book visit, Move step, consent, notes and history; permission-based reveal; practice call is labeled pretend.
- **Gaps:** Repeat enquiry may be absent from history; drawer shows only first ten timeline entries; manually asserted consent needs appropriate evidence/purpose; feasibility of agent calling with masked numbers needs workflow review.
- **Desired outcome:** latest enquiry, requested visit, responsible agent, consent purpose and next step in a clear order.

### S12 — Call outcome

- **Evidence:** contact drawer → I called; `web/js/views-ops.js:997–1021`.
- **Observed:** choices include talked, no answer, busy and voicemail. Dialog says the app does not dial.
- **Validate:** response clock consistency with “I replied”; next-action capture; retry duplicates; role and consent expectations for outside calls.
- **Desired outcome:** record an honest outcome and offer a suitable next action without implying the CRM dialed.

### S13 — Messages and AI draft

- **Evidence:** `web/js/views-ops.js:687–752`, `1050–1055`; `app/api.py:4698–4825`.
- **Positive:** UI reflects consent, API checks consent before messaging, and AI draft is presented as a draft.
- **High-priority gap:** API can return `mode: simulated`, but UI says “Sent via…” without checking the mode. The shown API path also sets `first_response_at` after recording the outbound message without visibly distinguishing simulated delivery. Practice activity can therefore appear to contact a buyer and affect urgency.
- **Security question:** `app/api.py:4722–4728` allows `override_quiet_hours` in the local check. Other-layer restrictions and policy were not verified. This is a priority authorization/compliance test, not a proven externally exploitable bypass.
- **Desired outcome:** distinguish draft, practice—not sent, submitted to provider, delivered only with evidence, failed, and consent/window-blocked. Simulation must not count as a real first response.

### S14 — Book a site visit in the CRM

- **Evidence:** `web/js/views-workspaces.js:432–462`; `POST /api/v1/site-visits` at `app/api.py:2721–2776`.
- **Observed:** Buyer, property, date/time, duration and pickup; API checks tenant contact/property and scheduling conflict; browser converts `datetime-local` using local time.
- **Gaps:** Website request is not visibly carried forward as structured data; time zone is not displayed; selector loads up to 200 contacts with a current-contact fallback; check and insert are separate in the shown handler, so concurrency requires testing; booking versus buyer confirmation needs a clear definition.
- **Desired outcome:** show requested slot, time zone, conflict feedback and requested/scheduled/confirmed state.

### S15 — Site visits list and status changes

- **Evidence:** Deals → Site visits; `web/js/views-workspaces.js:367–371`.
- **Observed:** Buyer/property, time, status and allowed next actions; request limit 80.
- **Validate:** pagination, plain-language statuses, outcome/next follow-up capture, and complete user-facing paths to API outcome/feedback fields.
- **Desired outcome:** requested, upcoming, completed, missed and follow-up views with clear outcomes and next actions.

### S16 — Deal board and deal detail

- **Evidence:** `web/js/views-ops.js:293–350`, `390–425`.
- **Positive:** Select control offers an alternative to dragging; board refreshes after server response; deal can open its buyer.
- **Validate:** lead-to-deal creation, visit-to-stage relationship, understandable stages/probabilities, keyboard and phone use, rejected transitions and concurrent edits.
- **Desired outcome:** visit outcome leads to a human-reviewed next deal action without automatic advancement or unsupported certainty.

### S17 — Offline queue and synchronization

- **Evidence:** `web/js/core.js:1700–1761`; `app/phase3_expansion.py:598–679`.
- **Observed:** Entries are associated with tenant/user; localStorage stores at most the most recent 50; client removes all submitted entries after a successful response; server can return individual rejected entries; storage failures are suppressed.
- **Gap:** Mixed success can silently discard rejected work; older items can drop at the limit.
- **Desired outcome:** show saved on device, waiting to sync, synced and needs attention. Remove only explicitly applied or safely deduplicated entries; surface rejection reasons.

## 3. Prioritized gap report

P0 means resolve before relying on the affected workflow with real customers; it is not a claim of a live exploit.

| ID | Priority | Gap | Proposed acceptance evidence |
|---|---|---|---|
| G01 | P0 | Repeat enquiry details not visibly preserved by public handler. | Same buyer submits two distinct requests; both visible; retry does not duplicate either. |
| G02 | P0 | Simulated message presented as sent and can stop response clock. | Without provider, UI says practice/not sent; lead remains awaiting real response. |
| G03 | P0 | Offline batch removes rejected items. | Mixed applied/rejected batch retains rejected item with explanation. |
| G04 | P0 | Public visit request compressed and truncated. | Long request preserves agreed fields and displays them to agent. |
| G05 | P1 | Public funnel assignment not visibly connected to separate ingestion assignment. | Each enquiry assigned or visibly unassigned in a named responsible queue. |
| G06 | P1 | Contacts search limited to first 200 returned records. | Server search finds authorized records beyond 200 and returns true total. |
| G07 | P1 | Funnel context depends on browser session selection. | Direct entry, refresh, new tab and expired session have clear recovery. |
| G08 | P1 | Consent preselected on two public forms. | Counsel-approved wording and deliberate recorded choice. |
| G09 | P1 | Visit time zone not explicit. | Different device time zones show/save the intended appointment with named zone. |
| G10 | P1 | Quiet-hours override needs authorization review. | Full-path tests for allowed/disallowed roles, policy and audit requirements. |
| G11 | P1 | Funnel success may imply WhatsApp delivery not made by shown handler. | Confirmation matches verified event or says pending. |
| G12 | P1 | Visit request, internal scheduling and buyer confirmation not clearly separate. | Explicit, auditable states and transitions. |
| G13 | P2 | Visits list has fixed request limit. | Complete, understandable navigation for larger lists. |
| G14 | P2 | Today queue ownership/role meaning needs validation. | Distinguish personal, team and workspace queues. |
| G15 | P2 | Website documentation/copy may describe only one implementation. | Explicit source/build ownership and accurate wording. |
| G16 | P2 | Call logging, first response and sending have separate paths. | Consistent meaning and actual channel shown. |
| G17 | P2 | Pilot visual, keyboard, screen-reader and device behavior not evidenced. | Authorized browser/device review and task observations. |

## 4. Proposed screen-level redesign sequence

1. Public enquiry and visit forms: preserve data; make consent and pending status clear; first agree the data contract.
2. Confirmation: standardize truthful receipt, booking and delivery language.
3. Contact detail: show each enquiry, requested visit, owner and next step.
4. Today and Need a reply: assignment and actual response state.
5. Messages: unmistakable provider and delivery state.
6. Book visit and visits list: carry requested details, show time zone and confirmation.
7. Deal board: link visit outcome to a human-reviewed next step.
8. Offline status: pending, synced and rejected changes backed by per-item acknowledgments.

## 5. Proposed pilot test plan — not executed in original review

**Buyer/website:** valid enquiry; no-consent rejection; distinct repeat request; retry after network interruption; direct entry without funnel; long visit request field preservation; direct confirmation-page access; slow connection, keyboard, zoom and mobile.

**Agent/manager:** assigned or unassigned visibility; open from Today/Contacts; find contact beyond 200; log call and check response clock; practice message does not count as real; consent/quiet-hour restrictions by role; appointment time zones; simultaneous booking conflict; outcome to deal action.

**Offline/multi-user:** mixed applied/rejected batch; storage failure and capacity exhaustion; sign-out/account switch with unsynced work; retry after interruption between mutation and acknowledgment; concurrent-user consistency.

**Security/evidence:** repeat in two isolated test tenants; validate runtime database role and isolation; review privacy-conscious audit records; test selected deployment without production customer data.

## 6. Existing relevant tests

- `tests/test_today_queue.py`: queue calculations and selected isolation scenarios.
- `tests/test_offline_outbox_scope.py`: account ownership and queue behavior with mocked browser storage.
- `tests/test_website_bridge_js.py` and `tests/js/test-website-bridge.cjs`: bridge mapping and selected failure cases.
- `tests/test_api.py`: includes public funnel and consent scenarios.
- `tests/test_hard_realworld_scenarios.py`: broader simulated scenarios.
- `tests/test_marketing_website.py`: marketing-site checks.

The inspected offline test mock returns a simple applied count; its presence does not establish mixed per-item rejection handling. The inspected bridge cases do not establish preservation of a full structured visit request. Test files are not evidence that the full journey passes unless actually run in a stated environment.

## 7. Product decisions identified

1. Repeat enquiries: preserve distinct requests while linking to the appropriate contact; retries idempotent.
2. Visit requests: agree required fields and who confirms a requested appointment.
3. Assignment: automatic, named unassigned queue, or tenant-configured policy.
4. First response: distinguish real outbound or honestly recorded external response from simulation and AI draft.
5. Consent: agree purposes/channels/evidence with legal review.
6. Time zone: decide workspace default and display.
7. Offline: agree supported actions, retention and shared-device privacy.

### Subsequent user-provided decisions and conditions

The user shared developer-agent consent and conditions for G01–G12:

- **G01:** Repeat enquiries must create or update the lead visibly; retries idempotent. Inspect existing-contact behavior before any fix.
- **G02:** Simulation must say “Saved. Not sent: no WhatsApp/SMS provider is connected.” A simulated send must not stop the response clock.
- **G03:** Rejected offline items remain queued with the server's reason in a needs-attention list.
- **G04:** Structured fields must be kept whole. If a request cannot be saved in full, say so rather than silently truncating it; verify the marketing-site path first.
- **G05:** Every enquiry assigned or visibly unassigned to a named queue.
- **G06:** Server search, true total, and results beyond the first 200.
- **G07:** Direct entry, refresh, new tab and expired session each provide a clear next step.
- **G08:** Consent box unticked by default; deliberate choice recorded. Do not change consent wording until counsel supplies approved text.
- **G09:** Store appointment instant with time-zone identifier and show the same time with named zone to agent and buyer.
- **G10:** The developer proposed owner/admin-only overrides with audit, but the user has not decided the authorized roles. Legal and channel-specific review remains necessary. Do not assume approval.
- **G11:** Confirmation copy matches a verified event; otherwise say pending.
- **G12:** Use explicit visit states and record transitions. Existing `confirmed` terminology may be ambiguous; validate compatibility and migration before any change.

A later assistant recommended tenant-configurable assignment, an unassigned queue, real rather than simulated response tracking, workspace time-zone default, and narrowly scoped offline actions. These were recommendations, not blanket implementation permission. The precise quiet-hours override roles and offline action/retention scope were still outstanding in the conversation. Confirm current user decisions and obtain explicit permission before writing code.
