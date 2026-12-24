# Realtor Estates — Agent Vision and Document Map

**Purpose:** Give an agent a clear, structured starting point for understanding the product and finding the right Markdown reference before planning a task.

**Status:** Reference and planning guide, not an implementation specification or permission to change, deploy, connect, or operate the product. Prepared from the existing repository guidance and earlier source-only review; recheck relevant evidence against the current branch before relying on it.

> **Important distinction:** The AI Auditor, AI Copilot, SLOSHED framework, Supabase schema, scraping pipeline and other specifics in the user's example demonstrate the desired **documentation style**. They are not established requirements or verified features of Realtor Estates. Do not import them as product decisions without explicit confirmation.

---

## 🎯 Core product direction

**Realtor Estates** is a real-estate CRM and PWA repository with public property/enquiry surfaces and tools for agents and teams. The existing modernization blueprint proposes a secure, reliable, simple-to-use system that helps people move from a buyer enquiry to follow-up, visit and deal, with honest status and human control over consequential actions.

| Question | Current reference | Confidence / boundary |
|---|---|---|
| Who is it for? | Buyers, agents, managers, owners, administrators and channel partners are described in the blueprint. | Role names and actual permissions require verification in server policy and the running system. |
| Main business journey? | Enquiry → lead → assignment → follow-up → site visit → deal. | Recommended first journey, not the entirety of the product. |
| AI's role? | Assist analysis and drafting; do not bypass permissions or silently perform consequential actions. | A design direction, not proof that any particular AI capability is live or approved. |
| What matters most? | Tenant isolation, truthful status, consent, auditability, data preservation and usable recovery. | Binding existing rules and user conditions must be checked in their authoritative context. |
| Is everything described here implemented? | No. | Documentation, source observations, proposals and unverified behavior are different evidence categories. |

---

## 🗺️ Document hierarchy and reading route

1. **Instruction and safety first:** [`../AGENTS.md`](../AGENTS.md), applicable higher-priority instructions and the user's latest request. Follow secret-handling, contract, testing and deployment rules. Do not interpret documentation as permission.
2. **Product and architecture context:** [`read-only-modernization-blueprint.md`](read-only-modernization-blueprint.md) — product direction, source map, roles, navigation, risks and proposed roadmap.
3. **Specific screens and reliability conditions:** [`read-only-screen-and-journey-inventory.md`](read-only-screen-and-journey-inventory.md) — 17-screen pilot inventory, source observations, G01–G12 user conditions and open decisions.
4. **Visual and UX references:** [`design-references/README.md`](design-references/README.md) — methodology and index; then [`01-annotated-benchmarks.md`](design-references/01-annotated-benchmarks.md), [`02-patterns-and-screen-specs.md`](design-references/02-patterns-and-screen-specs.md) and [`reference.html`](design-references/reference.html), as relevant.
5. **Current evidence:** inspect only the task-relevant code, tests and product documents referenced by the inventory. Treat line numbers and observations as historical until rechecked.

### Choose by task

| If working on… | Start with… | Then verify… |
|---|---|---|
| Strategy, roles or architecture | Blueprint, sections 1–5 | Current scope, actual permissions and operational evidence. |
| Enquiry, lead or visit | Inventory screen and G01–G12 sections | Relevant public form, API, persistence, permissions and tests. |
| Layouts, menus, tabs or components | Design-reference patterns and benchmark notes | User task, applicable current UI, accessibility and real system states. |
| AI or integrations | Blueprint's AI/integration guidance; repository `AGENTS.md` | Actual provider mode, consent, authority, secret safety, audit and human approval. |
| Offline/PWA | Blueprint and inventory offline notes, especially G03 | Actual service-worker/storage behavior and approved action/retention scope. |
| Security, release or deployment | Repository `AGENTS.md` | Task authorization, current environment, required gates and evidence; never expose secrets. |

If documents conflict, follow applicable higher-priority instructions and the latest explicit user decision; raise unresolved conflicts rather than silently choosing a convenient interpretation. This map does **not** change existing `AGENTS.md`; automatic discovery is not guaranteed.

---

## 🏗️ System architecture overview

The following summarizes paths identified in the prior source review, not a verified production topology.

| Layer | Observed repository references | Questions before any change |
|---|---|---|
| CRM interface / PWA | `web/`, `web/js/`, `web/sw.js`, `web/manifest.webmanifest` | Which view and build are authoritative? What works offline and for which users? |
| Public marketing and enquiries | `marketing-site/`, `web/website/`, public funnel routes | Which surface is published? How does a submission reach the correct tenant? |
| API and business rules | `app/api.py`, domain modules under `app/` | What are the current request/response contracts, permissions and transaction boundaries? |
| Storage | `app/store.py`, `app/db.py` | Which storage path applies in the selected environment? How is isolation enforced? |
| Integrations | `app/connectors.py`, `app/channels.py`, `functions/` | Is a provider connected? What constitutes an authenticated, verified external event? |
| Deployment | `api/index.py`, `vercel.json`, repository deployment guidance | Configuration alone does not prove an environment is deployed or healthy. Obtain explicit authorization. |

```text
Buyer-facing surface → enquiry / lead → authorized CRM user
                               ↓
                   assignment and follow-up
                               ↓
                   visit request / scheduling
                               ↓
                        deal progression
```

This is a **conceptual journey**, not a claim about exact runtime components or completed integrations. The [pilot inventory](read-only-screen-and-journey-inventory.md) identifies source-level uncertainties at these handoffs.

---

## 📊 Documented navigation and users

The blueprint describes these hubs as a starting map, **not proof that all tabs are operational or permissions verified**:

| Hub | Typical task | Reference |
|---|---|---|
| Today | Prioritize personal or team work and approvals. | Blueprint §4; inventory S08. |
| Messages | Review conversations and delivery states. | Blueprint §4; inventory messaging screens. |
| Contacts | Find leads, review enquiries and record follow-ups. | Inventory S06–S11. |
| Deals | Follow deal stages, visits and paperwork. | Blueprint §4; inventory visit/deal screens. |
| Properties | Work with listings and related records. | Blueprint §4. |
| Marketing | Manage website/forms and related marketing tools. | Inventory S05; blueprint §4. |
| Reports | Review summaries and forecasts. | Blueprint §4. |
| Settings | Manage authorized account, team, connections and security settings. | Blueprint §4; server-side permissions must be checked. |

Buyers, agents, managers, owners, viewers, platform administrators and channel partners may have different needs. Never assume a label in navigation grants a role permission or proves tenant access is safe.

---

## 🔄 Priority journey and human checkpoints

| Step | Intended experience / proposed direction | Human and reliability checkpoint |
|---|---|---|
| 1. Enquiry | Buyer submits relevant property and contact details. | Deliberate consent; preserve full structured data; show a truthful result. |
| 2. Lead | Team can see the lead and distinct requests. | Avoid duplicate retry events while preserving distinct repeat enquiries. |
| 3. Assignment | A person or a named unassigned queue is visible. | Confirm actual authorized ownership, including fallback when no agent is eligible. |
| 4. Follow-up | Agent understands next action, channel and actual message state. | Human authority, consent and policy apply; simulation is not a real send. |
| 5. Site visit | Requested time and named zone accompany explicit scheduling status. | Internal scheduling and buyer notification/confirmation are distinct events. |
| 6. Deal | Authorized person reviews the next stage and relevant history. | Server authorization, audit trail and honest success/failure states remain authoritative. |

**AI is assistive, not autonomous authority.** Human review and action boundaries must be specified for the actual feature. Do not infer scraping, scoring formulas, messaging, document generation, payments or external actions from the user's illustrative example.

---

## 🔐 Reliability, security and open decisions

The exact user-provided conditions and source context are in the inventory's **“Subsequent user-provided decisions and conditions”** section. This table is a quick index, not a substitute.

| IDs | Agent focus |
|---|---|
| G01–G04 | Distinct repeat enquiries and idempotent retries; simulated messages are not sent and do not stop the response clock; rejected offline items remain queued with server reason; structured fields must not be silently truncated. For G02 use the exact message in the inventory. |
| G05–G08 | Assigned or explicitly unassigned queue; server search with true total beyond 200; recovery for direct entry/refresh/new tab/expired session; unticked consent with deliberate choice and counsel-approved wording. |
| G09–G12 | Preserve appointment instant and named time zone; override roles remain **undecided**; confirmations match verified events or say pending; visit states and transitions are explicit and auditable. |

**Still undecided:** G10 override roles and precise offline action/retention scope. Do not invent policy, change consent wording without counsel-approved text, or treat a recommendation as an approved decision. Follow `AGENTS.md` for tenant isolation, secrets, integrations, external actions, contracts and evidence.

---

## 🧭 Agent work protocol

1. **Identify:** Repeat the actual task, intended user, scope and existing authority. Ask if a consequential decision or permission is missing.
2. **Locate:** Read the relevant documents from the map; locate the current source of truth and adjacent tests without inspecting secrets.
3. **Classify evidence:** Mark each statement **user decision**, **source observation**, **verified test result**, **proposal**, or **unknown**. Date observations and name files or tests. Never present a plan, mock, past report or code path as proof of a live system.
4. **Trace the workflow:** Record entry, user role, data and tenant, API boundary, human approval, success/failure/offline states, recovery and accessibility requirements.
5. **Respect scope:** Do not edit existing files, write project code, add integrations or deploy unless separately authorized for the specific task. This document does not grant permission.
6. **Validate when authorized:** Test normal, invalid, permission, tenant-isolation and failure paths with disposable data; record passed, failed, skipped and blocked checks. Do not claim accessibility or production readiness from static mockups.
7. **Report:** Summarize requested scope, changed files if any, evidence, untested areas, unresolved decisions and next steps. Avoid secrets and unsupported claims.

---

## 📝 Reusable structure for future agent Markdown

Use the following **documentation scheme** when a future document is explicitly requested; omit sections that do not apply. A suggested entry is not an approved feature.

```text
# [Product / Feature / Workflow] — [Document purpose]
Status: [user decision / proposal / source observation / verified result]
Scope and date: [what was examined, branch or commit where appropriate]
Authority and limitations: [what this document does and does not authorize]

1. Core identity and outcome — audience, need, desired result
2. Architecture / dependencies — components, boundaries, evidence links
3. Roles and permissions — user, authorized actions, unresolved roles
4. Workflow — entry → stages → outcome, human checkpoints and state changes
5. Data and integrations — ownership, tenant, consent, actual provider state
6. Interface — pages, menus, tabs, components, mobile and accessibility
7. Failure and recovery — loading, empty, invalid, offline, denied, retry
8. Security and reliability — relevant rules, audit and privacy boundaries
9. Acceptance evidence — checks, results, environment, skips and limitations
10. Decisions and open questions — owner, status and next step
11. References — local paths and external links with source dates and caveats
```

For each substantial claim, record **what is known, the evidence, what is proposed, and what remains unknown**. Update only the documents the user authorizes; do not make unrequested repository changes.
