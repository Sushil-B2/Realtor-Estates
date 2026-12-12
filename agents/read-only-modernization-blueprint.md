# Realtor Estates — Read-only modernization blueprint

**Prepared for:** The repository on branch `arena/4aa0b8d4-realtor-estates`  
**Status:** Draft for discussion and approval  
**Scope:** Product, user experience, architecture, security, PWA, integrations, QA, and agent-assisted development

> Agent reading note: Read this blueprint and `read-only-screen-and-journey-inventory.md` before planning further project development. These documents are planning references, not authorization to implement changes. Follow the existing repository `AGENTS.md`, current user instructions, and any higher-priority instructions. Do not assume a task, deployment, external action, or production access is approved. The original review was read-only; findings and historical claims must be independently verified against the current branch and environment.

## 1. Executive direction

Realtor Estates should evolve into a secure, reliable, easy-to-use real-estate CRM where:

- A field agent can quickly identify the next useful action.
- A manager can see exceptions and approvals without navigating technical screens.
- An owner can understand team activity, business health, integrations, and cost.
- An administrator can operate the platform without unnecessary access to customer data.
- The system clearly distinguishes **live**, **simulated**, **offline**, **failed**, and **awaiting approval** states.
- AI assists with analysis and drafting but cannot bypass permissions or silently perform consequential actions.

**Central recommendation:** Stabilize → simplify → standardize → automate → continuously improve.

Do not begin with a full rewrite or a large team of autonomous agents. The repository already has considerable functionality; the first challenge is making its current capabilities consistent, safe, and understandable.

**Recommended first product journey:** Website enquiry → new lead → assignment → follow-up → site visit → deal progression. This journey crosses the public website, CRM, messaging, scheduling, permissions, offline behavior, and reporting. Improving it produces a reusable foundation for the rest of the product.

## 2. What this blueprint is based on

### Repository observations

| Area | Repository evidence | Blueprint implication |
|---|---|---|
| CRM backend | Python modules under `app/` and route layer in `app/api.py` | Preserve business rules while making boundaries and tests easier to understand. |
| CRM interface | PWA assets under `web/` and JavaScript modules under `web/js/` | Build consistency around the existing interface before deciding on a frontend rewrite. |
| Marketing | Separate React/Vite project under `marketing-site/` and assets under `web/website/` | Clarify ownership, build output, branding, and enquiry integration. |
| Data | JSON and PostgreSQL-backed paths in `app/store.py` and `app/db.py` | Separate demo behavior from production requirements; validate consistency and tenant isolation. |
| PWA | `web/sw.js` and `web/manifest.webmanifest` | Define offline promises precisely and improve update/sync reliability. |
| Integrations | `app/connectors.py`, `app/channels.py`, and `functions/` | Standardize configuration, status, authorization, retry, and audit behavior. |
| Agent infrastructure | `docs/48-MCP-OPENAPI-OAUTH2-PKCE-AND-MULTI-LANGUAGE-SDKS.md` | Assess and govern existing capabilities before adding MCP servers or plugins. |
| Navigation | `docs/52-SIMPLE-NAVIGATION-TODAY-QUEUE-AND-PLAIN-LANGUAGE.md` | Use the intended eight-hub structure as a starting hypothesis, then verify it. |
| Redesign | `docs/53-REDESIGN-PHASE-1-TODAY-NAV-AND-AUTOMATION-UX.md` | Do not treat documented plans as implemented features. |
| Deployment | `api/index.py` and `vercel.json` | Validate deployment separately; configuration is not proof of a working live system. |
| Quality controls | Existing tests, security scripts, and GitHub Actions workflow | Retain and strengthen them, but do not equate test counts with production readiness. |

### Confidence and limitations

This is a tailored planning blueprint, not a completed inventory or certification. The original review did not interactively inspect every screen, verify every permission, run tests or scanners, inspect cloud settings or production data, conduct usability studies, or perform penetration testing. Historical tests and cloud proofs in repository documentation remain historical claims until independently verified.

## 3. Product outcomes and success measures

The product team should approve measurable targets after gathering a baseline. The following are proposed starting measures, not claims of current performance.

| Outcome | Proposed measure | Initial acceptance direction |
|---|---|---|
| Easier daily work | Completion rate for lead-to-visit journey | Test with representative users and improve against the measured baseline. |
| Faster task completion | Time and steps to log a follow-up and book a visit | Establish a baseline; remove avoidable steps without hiding consent or permissions. |
| Fewer lost changes | Offline changes lost or silently discarded | Zero known silent losses in agreed test scenarios. |
| Clear integrations | Users correctly identify live versus practice mode | All tested critical integration states visibly labeled. |
| Accessibility | Keyboard and assistive-technology completion of key journeys | Target WCAG 2.2 AA and manually test critical paths. |
| Security | Cross-tenant access tests and high-risk findings | No unresolved release-blocking isolation or authorization failures. |
| Reliability | Failed and delayed automation jobs | Define a service objective and alert thresholds after measuring baseline behavior. |
| Agent quality | Unsupported completion claims | Every deliverable identifies evidence, uncertainty, and untested areas. |
| Operational recovery | Backup restoration | Restore an isolated backup and validate representative tenant data. |

## 4. Current product and interface map

### Documented primary navigation

The navigation contract describes these hubs. This is a documented starting map, not proof that every tab behaves as specified.

| Hub | Documented areas | Modernization focus |
|---|---|---|
| Today | My day, Approvals | Prioritized actions, role relevance, accurate counts, clear ownership. |
| Messages | Inbox | Conversation continuity, consent, provider status, failed sends. |
| Contacts | All contacts, Need a reply | Search, assignment, privacy, follow-up history, duplicate handling. |
| Deals | Deal board, Site visits, Paperwork | Stage clarity, server-validated transitions, accessible Kanban alternatives. |
| Properties | Listings, Plots & flats, Land papers | Availability accuracy, documents, photos, inventory status. |
| Marketing | Website & forms, Ads, Social posts, Partners, Research | Distinguish drafts, simulated functions, live publishing, and spending. |
| Reports | Overview, Forecast | Definitions, data freshness, drill-down, forecast limitations. |
| Settings | Account, Team & billing, Connections, AI helpers, Automations, AI test lab, Security | Reduce complexity; group advanced controls by task and risk. |

Documentation describes a phone bar for Today, Messages, Deals, Properties, and More.

### Other important surfaces

| Surface | Reference | Questions to validate |
|---|---|---|
| Public website and forms | `web/website/`, `marketing-site/` | Which source is authoritative? How are builds published and consent captured? |
| Funnel pages | Documented public `/f/...` routes | Do submissions reach the correct tenant? What happens on failure or duplicate submission? |
| Vertical CRM desk | `web/crm.html`, `web/js/crm.js` | Is this a distinct workflow or duplicate navigation? Can users move between surfaces without confusion? |
| Channel-partner portal | `web/cp.html`, `web/js/cp.js` | What can partners see, submit, and edit? How is access isolated? |
| Key setup | `web/keysetup.html` | Who can access it? Are keys protected, masked, rotated, and audited? |
| Platform administration | Administration modules and documented workspace views | Can operators manage service health without unnecessary access to tenant records? |

For every menu, submenu, tab, panel, dialog, and significant action, inventory: screen name, route and owning module; user role and server-side permission; entry and exit; purpose and primary action; data sensitivity and source; loading, empty, error, offline and success states; device and accessibility behavior; API dependencies; tests and gaps; screenshot and verification date; and whether the feature is live, simulated, planned, or unknown.

## 5. User roles and needs

Exact permission details must be verified from the running system and server-side policy.

| Role | Primary need | First experience to optimize | Critical boundary |
|---|---|---|---|
| Owner | Understand business, team, connections, and risk | Business summary and urgent exceptions | Sensitive settings and financial actions require explicit authorization. |
| Manager | Support agents, monitor leads, approve important actions | Team queue and approvals | Customer details and approvals must match granted permissions. |
| Agent | Follow up, record activity, and schedule visits | Personal Today queue | Only permitted customer data and actions should be available. |
| Viewer | Review permitted information | Read-only overview | UI and server must both prevent unauthorized changes. |
| Platform administrator | Operate tenant provisioning and platform health | Workspace and operational status | Administration must not imply unrestricted customer-data access. |
| Channel partner | Submit and track permitted referrals | Partner-specific portal | Partner and tenant information must remain isolated. |
| Buyer | Submit an enquiry and receive relevant follow-up | Accessible public page or form | Consent, privacy notice, and handling must be clear. |

Validate whether roles need different home pages or a shared Today page with role-specific sections. User testing should inform the decision.

## 6. Detailed first journey: enquiry to site visit

| Step | User and surface | Desired experience | Required safeguards and verification |
|---|---|---|---|
| Discover | Buyer on website or funnel | Accurate property information and a clear enquiry action | Accessible form, current or indicative details; mobile and desktop review. |
| Submit | Buyer completes form | Short form, clear confirmation, no duplicate confusion | Consent, validation, rate limits, safe retry and duplicate tests. |
| Receive | CRM receives enquiry | Correct workspace sees a new lead | Server-validated tenant attribution, durable write, isolation and persistence tests. |
| Assign | Owner or manager | Clear owner and assignment status | Permission, audit trail, concurrency and reassignment tests. |
| Prioritize | Agent opens Today | Sees why the lead needs attention | Explainable counts and freshness; data-to-screen consistency. |
| Review | Agent opens contact | Need, consent, history, and next action | Mask data according to actual policy; role and privacy tests. |
| Follow up | Agent logs a call or sends an approved message | One clear action and honest provider status | Consent, quiet hours, permission, live/practice label and provider-failure tests. |
| Schedule | Agent books a visit | Simple date, time, location, and confirmation | Time zone, conflicting updates, customer-contact rules and calendar tests. |
| Work offline | Agent records permitted work without signal | Explicit saved-on-device state | No silent queue loss or cross-account sync; storage and account-switch tests. |
| Complete | Agent records visit outcome | Clear next step | Idempotent sync, conflict handling, retry and duplicate tests. |
| Review | Manager sees progress | Understands events and attention needed | Accurate reporting, appropriate access, audit and reconciliation. |

Pilot completion requires representative user testing; explicit loading, empty, error and success states; server-side role checks; no silent offline loss in agreed scenarios; honest simulated-provider labeling; keyboard and touch alternatives; appropriate auditability; and a traceable result from UI to record.

## 7. Information architecture and layout

Retain the eight-hub model as a starting point and validate it with users. Organize navigation around daily work, growth, and setup; preserve existing deep links where practical; use consistent labels; avoid unnecessary tab depth; do not hide critical actions; and enforce permissions on the server.

A standard screen should convey location, purpose, primary action, search and filters, content, status and feedback, and contextual help.

| Interface | Phone | Tablet | Desktop |
|---|---|---|---|
| Navigation | Bottom bar plus labeled More menu | Adapt to available space | Persistent sidebar or equivalent |
| Contact list | Readable cards or compact list | List with optional detail panel | Table/list with side panel |
| Contact details | Full-screen detail or accessible sheet | Detail panel where space allows | Side panel with history and actions |
| Deal board | One column at a time or accessible list/step picker | Reduced-column board | Multi-column board |
| Filters | Accessible sheet and applied-filter summary | Compact panel | Inline filters and saved views |
| Forms | Single column and safe keyboard behavior | Mostly single column | Wider only where useful |
| Security settings | Plain-language summaries and explicit confirmation | Same task flow | More detail without different permissions |

Dragging may be a shortcut, but must not be the only way to move a deal or arrange content.

## 8. Design-system blueprint

Define and review color roles, typography, spacing, focus indicators, interaction states, status text and icons, reduced motion, touch targets, responsive breakpoints, and terminology. Maintain design tokens separately from credentials and authentication tokens.

Start with buttons, links, action menus, form fields and validation, status banners and badges, and empty/loading/error/success states. Follow with tables, cards, filters, pagination, tabs, dialogs, drawers, timeline, Kanban and accessible alternatives, then automation-builder patterns.

Use clear labels such as “Saved on this device,” “Waiting to sync,” “Could not sync,” “Practice mode,” “Needs your approval,” and “Connection needs attention.” Do not hide security-critical detail behind overly simple wording; supply optional detail.

## 9. Technical modernization

Logical target: accessible CRM PWA and public website → authenticated API and authorization → CRM business domains and adapters → durable tenant-aware database and object storage → managed jobs, webhooks, monitoring, and recovery. AI and external tools should pass through policy and permission checks before approved adapters and audited results or human approval.

| Decision | Recommendation |
|---|---|
| Full rewrite | Not initially; stabilize and improve incrementally. |
| Frontend framework | Evaluate using one real journey and measurable criteria, not popularity alone. |
| Backend structure | Clarify domain boundaries and contracts gradually around the existing Python application. |
| Data access | Prefer transactional, tenant-scoped operations for shared production state. |
| Jobs | Use durable scheduling and workers rather than relying on an in-process worker in serverless environments. |
| Integrations | Standardize status, permissions, timeouts, retries, and audit behavior. |
| AI routing | Enforce provider, residency, sensitivity, and fallback policy at the actual outbound boundary. |
| Observability | Surface health, job, sync and integration failures without exposing sensitive data. |
| APIs | Maintain versioned contracts and compatibility tests for SDKs and integrations. |

Separate demo from production: a production system needs a required durable database and fail-closed configuration, no publicly usable demo credentials, clear live/simulated integration states, appropriate shared controls for multiple instances, durable job execution, and controlled customer data, retention, backups and privacy processes.

## 10. Security and reliability workstreams

The earlier review identified these code-review findings; independently reproduce and assess them before implementation.

| Priority | Workstream | Reason | Proposed completion evidence |
|---|---|---|---|
| P0 | Production storage and demo separation | Container/store paths can fall back to local storage under certain conditions. | Image-level test proves production refuses unsafe fallback and demo seeding. |
| P0 | Offline data preservation | Client removes submitted items without checking every result. | Partial failures remain visible and recoverable; no silent loss in tests. |
| P0 | AI provider policy | Documented residency routing is not visibly enforced at every outbound call. | Disallowed provider, region, and fallback paths are blocked in tests. |
| P1 | Durable automations | Vercel entry point disables in-process automation tick. | Scheduler/worker ownership and monitoring demonstrated. |
| P1 | Offline idempotency | Deduplication and mutations are not visibly one transaction. | Concurrent retry and crash-recovery tests pass. |
| P1 | Payment webhooks | Body buffering and reconciliation need independent review. | Limits, replay, amount, tenant, and order tests pass. |
| P1 | Photo processing | Derived names can collide. | Collision test and migration assessment completed. |
| P1 | Tenant isolation and privileged access | Runtime includes privileged database operations. | Real database role and cross-tenant tests independently reviewed. |
| P2 | PWA upgrades and device privacy | Service-worker installation and local outbox need improvement. | Upgrade, rollback, shared-device, and storage-failure tests pass. |
| P2 | CI and supply chain | Some CI inputs are not fully pinned. | Reproducible build and dependency-review policy. |

P0 means resolve before trusting the affected workflow with real customer data, not that a live exploit has been demonstrated.

## 11. AI capabilities for the CRM

Use the lowest autonomy level that solves the problem: explain existing information; suggest actions; prepare drafts; act only with approval; or perform limited low-risk pre-approved automation. Require permission-aware source access, clear draft labels, exact-parameter approval for consequential actions, monitoring, rollback, and override.

Enforce server-side permissions independently of the model; approved provider, region, data-use and fallback policy; minimum data sharing; source references where feasible; per-tenant cost limits; human approval for external, financial, destructive, or legally significant actions; versioned prompts and evaluations; and safe treatment of instructions in untrusted documents, messages, pages and tool results. Redaction cannot be assumed complete.

Before expanding existing MCP capabilities documented in `docs/48`, inventory tools and profiles, verify tenant boundaries and confirmations, review permissions, test untrusted inputs and outputs, assess protocol compatibility, and distinguish real from simulated functionality.

## 12. Multi-agent delivery model

Recommended roles: coordinator, product analyst, UX/design reviewer, accessibility reviewer, architecture reviewer, frontend engineer, backend engineer, security reviewer, QA reviewer, operations reviewer, and independent critic. Each role needs a bounded scope and cannot approve its own completion or actions outside its authority.

Each task should specify objective, permitted scope, inspectable/changeable files or systems, dependencies and shared contracts, required evidence, stop conditions, external-action approvals, and handoff recipient.

Assign one implementation owner to a shared area; parallelize independent analysis; agree API/design contracts before implementation; reconcile conflicts; require independent review; and stop and escalate repeated failures rather than retrying indefinitely.

Every report should label claims **Observed**, **Tested**, **Inferred**, **Proposed**, or **Unknown**. Do not claim “fixed,” “secure,” “deployed,” or “verified” without relevant evidence. In this session, work remains on the current branch, subject to the active user's permissions and platform rules.

## 13. Skills, references, and tool governance

Proposed skills: CRM journey review; design-system review; PWA/offline review; tenant-isolation review; webhook review; AI integration review; and release review. Each skill needs scope, checklist, evidence requirements, and stop conditions.

Before creating additional reference material, review existing `docs/`, `AGENTS.md`, and related material to avoid duplication or contradiction. Useful references include product journeys and role matrices, design tokens and components, architecture decisions and data flows, security controls and threat models, integration/API contracts, testing and release standards, runbooks, and agent roles/skills/handoffs.

Default tool policy: public documentation and repository reading when relevant; connected service configuration only with appropriate reason and authorization; customer/production data only with explicit scope and approval; plugin or MCP installation only after review and approval; and explicit human approval for provider settings, secrets, external messages, payments, deletion, or deployment. Keep credentials in approved secret management, not prompts, design-token files, references, or screenshots.

## 14. QA and release gates

For every changed journey require evidence for product acceptance, functional happy/failure paths, server-side permissions, tenant isolation, accessibility including manual review, responsive behavior, PWA/offline behavior, integration states and failures, independent security review for high-risk changes, operations and rollback, and recorded test environment, results, limitations and reviewer.

Stop a critical release if data can be silently lost, tenants can cross access, unauthorized consequential actions are possible, simulated actions appear real, payment or customer communication can duplicate without safeguards, migration lacks tested recovery, required jobs cannot be monitored, or a critical accessibility barrier prevents task completion.

## 15. Phased roadmap

1. **Verify the baseline:** inventory screens, roles, routes, integrations and deployments; reproduce findings in isolation if authorized; identify production, preview, demo and simulated capabilities. Exit: approved baseline and prioritized risk list.
2. **Make critical foundations trustworthy:** storage/demo separation, offline acknowledgment and idempotency, AI routing policy, scheduler ownership, isolation and recovery. Exit: critical failure scenarios tested and reviewed.
3. **Define the design system:** approve principles and language; inventory components; define tokens and accessible interaction patterns. Exit: reviewed components documented for pilot.
4. **Deliver the lead-to-visit pilot:** improve enquiry, queue, contact, follow-up and visit; verify consent, provider state, offline and roles; test usability/accessibility. Exit: journey and underlying records demonstrated.
5. **Expand across CRM:** messages and history; deals; properties and inventory; connections and automation; reports/team/billing/security; partner and public journeys. Exit: each meets common gates.
6. **Introduce supervised continuous improvement:** approve agent roles, skills and tools; start read-only; add narrowly scoped capabilities only with permission; track evidence, decisions, outcomes and reversions. Exit: agents consistently work within authority.

## 16. Initial prioritized backlog

| ID | Item | Priority | Dependency | Acceptance summary |
|---|---|---|---|---|
| B01 | Verify screen and role inventory | P0 | None | Every identified surface has an owner and verification status. |
| B02 | Separate production and demo storage | P0 | Deployment decision | Unsafe production fallback rejected. |
| B03 | Prevent silent offline queue loss | P0 | Offline requirements | Rejected and unsaved items remain visible. |
| B04 | Transactional, idempotent offline replay | P1 | B03, data design | Concurrent retry and crash scenarios pass. |
| B05 | Enforce AI provider/residency policy | P0 | Product/legal policy | Disallowed outbound routes fail closed. |
| B06 | Define durable automation execution | P1 | Hosting decision | Ownership, retries, and alerts demonstrated. |
| B07 | Review webhook/payment reconciliation | P1 | Provider contract | Forged, duplicate, delayed, and oversized events handled safely. |
| B08 | Fix photo-derived-key collisions | P1 | Storage migration review | Distinct sources produce distinct objects. |
| B09 | Define design foundations/components | P1 | B01 | Approved tokens and core patterns support pilot. |
| B10 | Deliver enquiry-to-visit pilot | P1 | Applicable B02–B09 | End-to-end acceptance criteria pass. |
| B11 | Audit existing MCP/tool permissions | P1 | Tool inventory | Each tool has documented scope, authorization, and approval rules. |
| B12 | Establish release and recovery gates | P1 | Hosting/operations decisions | Rollback and restore demonstrated in isolation. |

## 17. Decisions originally identified

Confirm the primary deployment environment; first user group; first journey; visual identity direction; AI autonomy; and next audit scope. The user subsequently approved a read-only pilot screen and journey inventory, recorded in the companion document. Subsequent task permissions and decisions must be checked with the current user rather than inferred from this blueprint.
