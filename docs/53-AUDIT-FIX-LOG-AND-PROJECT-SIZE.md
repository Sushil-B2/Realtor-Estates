# 53 — Audit, Fix Log and Project Size (2026-12-04)

Plain-language summary for anyone reading this file: this pass checked the
website deployment, the signup workspace save, the code safety checks, and the
size of the project. Nothing was pushed to GitHub, deployed to Vercel, or
changed in the live database. Every change below is local and reversible.

## 1. Summary

| Item | Status |
|---|---|
| Point 1 — new signups not saved to the workspace list | Fix written and tested locally. **Not yet on GitHub.** Saved in the patch file below. |
| Point 2 — Vercel build error `unused_function` on the integration branch | Fix written and tested locally. **Not yet on GitHub.** Saved in the patch file below. |
| Tenant data separation (new this pass) | Proof-workspace delete tightened so a workspace can only remove its own proof workspaces. 4 regression tests added. |
| Project size | Under the limit: **98.2 MiB of 128.0 MiB**, **618 of 10,000 files**, measured 2026-12-04 after removing two redundant zip archives. |
| Security review (code level) | Done. One real bug fixed (offline queue could sync another account's changes); see section 5. |
| Offline queue on sign-out | **Fixed locally** with 6 regression tests. |
| Usability review (non-technical user) | **Not finished.** Planned as the next pass. |

## 2. Point 2 — Vercel build error (`unused_function`)

**What the error means:** Vercel looked for a Python function in `api/index.py`
and did not find one it could recognize. The file assigned its handler in a way
Vercel could not detect.

**Fix:** `api/index.py` now declares an explicit top-level class
`handler(...)`, which Vercel can detect. The entry point still falls back to a
safe "not configured" response when required settings are missing.

**Tested:** `tests/test_vercel_entrypoint.py` — 2 passed.

**Still needed:** the file must be committed to the integration branch on
GitHub. Until that happens, the GitHub version still has the error.

## 3. Point 1 — signup did not save the workspace

**What happened:** a new signup added its workspace only in the server's
memory. A restart or a second server instance lost it, so the account pointed
at a workspace with no saved record.

**Fix:** the signup now saves the workspace through the database layer
(`ctx.store.insert`), plus related hardening in `app/security.py`,
`app/shared_state.py`, `app/stepup.py`, and `app/server.py`.

**Tested:** signup regression, store-consistency, entrypoint, and security
suites — 71 passed. The regression fails on the old code, as expected.

**Saved as:** `/home/user/pending-work/fixes-2026-12-04-on-4266cb6.patch` (one patch
for both points, plus the tenant-separation and offline-queue changes). It was
checked with `git apply --check` against a clean checkout of `4266cb6`: it applies
cleanly. This folder is outside the excluded cache folder, so it survives snapshots.
The earlier signup-only patch was removed because this patch contains it.

**Note:** the fixes were written against the `4266cb6` copy. The other local copy
(`realtor-estates`) has a separate git history, so the patch does not apply there.
It must be applied on the GitHub branch at commit `4266cb6`.

## 4. Project size

**Update 2026-12-04 (after decisions):** the two redundant zip archives were
removed (`realtor-github-upload.zip` and `realtor-estates-source.zip`). Before
removal, the integration-branch head commit `741a76ae` was confirmed to exist in
the working repo's git history, so no commit was lost. Size is now **98.2 MiB**
and **618 files**, measured 2026-12-04 with the snapshot rules.

Measured the way the snapshot counts it (cache folders excluded).

| Measure | Value | Limit |
|---|---|---|
| Size | 98.2 MiB (103.0 MB) measured 2026-12-04 | 128.0 MiB |
| Files | 618 | 10,000 |

The earlier figure of 124.2 MiB was measured before the zip removal and is out of date.

Largest contributors:

| Item | Size | Notes |
|---|---|---|
| `realtor-estates/.git` | 26 MB | Needed for history. Repacking saved only ~1.5 KB. |
| `realtor-github-upload.zip` | 25.6 MB | Contains a full git bundle of the integration branch. **Needs approval to remove.** |
| `web/website` and `marketing-site` | 25 MB and 24 MB | Duplicate image and PDF sets. Removing either needs a build check. |
| `uploads/` | 14 MB | Your own uploaded files. Left unchanged. |
| `realtor-estates-source.zip` | 1.8 MB | Archive copy of the repo. Redundant with git. |

Repository copies: there are three separate versions in the workspace (the
main copy, the cache copy at `4266cb6`, and the GitHub branch at `ebc64c5`).
Keeping one source of truth would prevent confusion and reduce size.

## 5. Security review (code level)

### Fixed in this pass: offline queue crossed account boundaries

- **Problem:** the offline queue (`re_offline_outbox`) was not tied to an
  account. The server applies a sync to the session's workspace, so if a second
  person signed in on the same browser, the first person's unsent changes would
  be written into the second person's workspace. Sign-out also left the queue
  in place.
- **Fix (`web/js/core.js`, `web/js/views-platform.js`):**
  1. Every queued change is stamped with its account (`tenant:user`).
  2. Only the signed-in account's changes are synced, and only those are removed
     after a successful sync.
  3. On sign-in, leftover changes from another account (or unattributable legacy
     entries) are removed.
  4. On sign-out, the app first tries to sync. If changes are still unsent, it
     asks the user to confirm. Cancel keeps them and keeps the user signed in.
     Confirm deletes the queue from the device.
  5. Nothing is queued when no account is signed in.
- **Tests:** `tests/test_offline_outbox_scope.py` — 6 passed. The tests run the
  shipped code in Node with mock browser storage.
- **Standard not yet met:** queued data is still stored unencrypted in local
  storage. The industry-standard next step is IndexedDB with a non-extractable
  WebCrypto key, which is planned but not built.


Checked, and looks sound:

- The login token is stored in an **HttpOnly, SameSite=Strict** cookie. Scripts
  on the page cannot read it.
- Cookies are marked **Secure** in production.
- User-entered text in the main views passes through the `esc()` escape helper.
  The unescaped HTML insertions checked were fixed text or icons.
- No `eval`, `document.write`, or `console.log` in the frontend.

Needs attention:

1. **Secret files in the persisted workspace** (all git-ignored, but saved in
   snapshots): `.env`, `.env.local`, `.secrets/dek.envelope`,
   `data/kms-kek.json`, and `workspace-recovery/local-postgres-private.tar.xz`.
   Not read or printed. **Owner decision:** keep using them for development. Rotate
   all keys and API tokens after the PWA SaaS CRM is finished and built. Snapshot
   cleanup is outside this workspace's tools and must be done by the platform.
2. **Offline outbox on shared devices:** `re_offline_outbox` stores unsent CRM
   records in the browser's local storage. Signing out does not clear it. Fix
   needs a decision: clear it on sign-out (and lose unsent records), or warn
   the user first.
3. **Possible secret strings in code:** a pattern scan flagged about 20 files,
   including scanner scripts. These are probably detection rules, not real
   secrets, but they should be confirmed with the repo's `scripts/check_secrets.py`.
4. **Auto-deploy is turned off** in `vercel.json` (`deploymentEnabled: false`).
   Deploys must be triggered on purpose. This is a safe default.

## 6. Frontend and backend notes

- 112 `innerHTML` uses in the frontend. Sampled: the ones interpolating values
  use `esc()`. A full review of all of them is still open.
- Backend `localhost` references are guarded by a production check.
- Not yet reviewed: database query performance, page load speed, dependency
  vulnerabilities (needs network access to the package registry).

## 7. Decisions (owner, 2026-12-04)

1. **Source of truth:** GitHub `main` is the production-ready base. The
   integration branch (`integration/crm-and-marketing-website`) is where
   development and testing happen. Work reaches `main` only when it is finished,
   and then it is promoted from the integration branch.
2. **Offline queue on sign-out:** follow the industry standard (see section 5).
   Implemented as described.
3. **Secret files:** keep in use during development. Rotate keys and tokens
   after the PWA SaaS CRM is finished and built. Snapshot cleanup is for the
   platform to handle.
4. **Zip archives:** removed as redundant (see section 4).

### Still open

- **GitHub access:** the GitHub connector is not available in this session, so
  nothing could be committed or pushed. Both fixes (Point 1 and Point 2) are
  ready locally and need to be committed to the integration branch from a
  machine with GitHub access.
- **Repo copies:** three copies still exist (main copy at `a7825b5`, cache copy at
  `4266cb6`, GitHub integration at `ebc64c5`). Consolidate them onto the
  integration branch before the next deployment.

## 7a. Open decisions — original list (superseded above)

1. Approve removing `realtor-github-upload.zip` (contains the integration bundle).
2. Approve removing the redundant `realtor-estates-source.zip`.
3. Decide what to do with the secret files in section 5, item 1.
4. Decide how the offline outbox should behave on sign-out (section 5, item 2).
5. Confirm which repo copy is the source of truth (see section 4).
6. (Done in section 7.)

## 8. Tenant data separation review (new this pass)

Checked every place the server reads or writes company data, to confirm a
signed-in company can only reach its own records.

- **Session list and session revoke:** limited to the signed-in user in the
  signed-in company. Another user's session id returns "not found", not a
  permission error, so ids cannot be probed.
- **Webhook endpoints (WhatsApp, SMS, payments, voice, custom inbound):** the
  signature is checked against the raw request body before any action.
- **Agency sub-accounts:** a sub-account can only be cloned from or into a
  parent agency when the link is recorded on the child workspace.
- **Proof-workspace delete (`DELETE /api/v1/demo/proof-tenants/{id}`):** the
  route needs the manage-workspace permission. The delete function refuses any
  workspace that is not marked as a proof workspace. **Fixed:** a proof
  workspace with no recorded parent used to skip the owner check. The check now
  requires the parent to match the caller. Newly created proof workspaces always
  record their parent, so normal use is unchanged. Test:
  `tests/test_tenant_data_separation.py` (4 tests).
- Store calls that pass a company id from a record (for example `run["tenant_id"]`)
  use the stored owner, not user input.

## 9. Test results (this pass)

| Copy | Suite | Result |
|---|---|---|
| `realtor-estates` (`a7825b5` lineage) | Full `tests/` | **665 passed, 11 skipped, 0 failed** |
| `4266cb6` worktree with all fixes | Full `tests/` | 722 passed, 12 skipped, 5 failed (see below) |
| Clean `4266cb6` (no fixes) | Full `tests/` | 699 passed, 12 skipped, 3 failed |
| `4266cb6` + fixes | Offline outbox, tenant separation, signup, entrypoint, store | all pass |

Failures in the `4266cb6` copy, checked against a clean checkout of `4266cb6`:

- `test_secrets_endpoint_is_owner_only_and_redacted`: **fails on clean `4266cb6` too.**
  The test expects a master key to be configured. This sandbox has none, so it is
  an environment dependency, not a fix regression. It still needs a check on a
  machine with the keys configured.
- `test_s4_chaos_sigkill_worker_dlq_billing_and_s5_attestation`: **fails on clean
  `4266cb6` too.** Attestation gate did not pass. Not investigated yet.
- `test_sessions::test_a_token_without_a_session_is_refused` and
  `test_shared_state::test_a_configured_backend_that_does_not_answer_is_fatal_in_production`:
  **order-dependent.** They pass when their file runs alone and fail in some full
  runs, on both the fixed copy and the clean copy. Shared test state is leaking
  between tests. Needs a test-isolation fix.
- `test_docs.py` (2 failures on the worktree): fixed by regenerating the README
  facts block with `scripts/doc_facts.py` (685 tests, 53 documents).

## 10. Open items

- **Point 1 and Point 2 are not on GitHub.** The GitHub connector is unavailable,
  so nothing was committed or pushed. The patch is saved (section 3).
- **Test isolation:** fix the shared state behind the two order-dependent failures.
- **Chaos and secrets tests:** investigate the two tests that fail on clean `4266cb6`.
- **Usability review (non-technical user):** not started. Planned next.
- **`innerHTML` review:** 112 uses found; sampled ones are safe, the rest are not yet reviewed.
- **Secret files:** keep in use until development is finished (decision 3). Then rotate
  keys and tokens and remove snapshot copies.
- **Live data:** the empty workspace `tnt_6e2619e528` is left alone. Recovery is not decided.
- **Production deployment:** `dpl_HbNTLtPriucuYx8CdbW3PkDqq8XU` is still in Error. Its link
  to the Production branch is unverified.

## 11. Next steps

1. Commit the patch to the integration branch from a machine with GitHub access
   (base commit `4266cb6`, not `a7825b5`).
2. Fix the test-isolation issue, then rerun the full suite.
3. Run the usability review and fix what it finds.
4. Review the remaining `innerHTML` uses and the database query paths.

## 12. Today page counts and the Preview sign-in (2026-12-06, version 1.41.2)

**Preview status.** The integration Preview `dpl_5EpN2DtCZRx69gcbDgdnRw9117vc` (commit
`df4e2ee`) is READY. The owner dashboard loads on the branch URL. The earlier 503
`PREVIEW_NOT_CONFIGURED` came from the Redis setting, which had to be a `rediss://`
address with the Upstash password included, set for Preview only. The value is kept in
Vercel and is not written in this repository.

**Count mismatch (fixed).** On the Today page the "Reply now" heading showed 16 while
the sidebar badge (`sla.overdue`) and the "to reply" chip showed 11. Cause: the heading
added overdue to-dos to the count of overdue people. Fix: the heading counts people
only; overdue to-dos sit in an "Overdue to-dos" section with their own count. The
regression test (`tests/test_today_counts.py`) reproduces 16 on the old code and 11 on
the new code.

**Demo sign-in buttons (kept for now).** The sign-in page shows Owner, Manager and Sales
agent demo buttons. They stay while the project is in development and testing. **Remove
them before the first real production deployment** (a checklist item for that move).

**Still open after this pass**
- Commit 1.41.2 to the integration branch from the Codespace (patch `0004`).
- Run the full suite once more; the last full run was on `df4e2ee` (3 known failures).
- Production (`main`) is untouched. Merging to `main` needs approval.

## 13. User-journey audit, owner controls and plan (2026-12-06, planning only)

No app code changed in this section. It records what exists, what is missing, what other
CRMs do, and the decisions needed before building.

### 13.1 What the owner can do today (checked in code)

| Need | Status | Where / note |
|---|---|---|
| Approve or manage partners (channel partners) | Exists | `/api/v1/cp/partners` (POST, PATCH); `approve_cp` for owner, admin, manager |
| Payment received, refunds | Exists | `/api/v1/payments`, `/payments/{id}/refund`, `/billing/*` |
| Change user role, deactivate user, reset MFA | Exists | `PATCH /api/v1/tenant/users/{uid}`; role change, deactivation and MFA reset need step-up confirmation |
| Pause all agents for the workspace | Exists | `POST /api/v1/tenant/kill-switch` (pauses agents; it does not block logins) |
| API keys, inbound webhooks, OAuth apps | Exists | `/tenant/ingest-keys`, `/connectors/inbound-hooks`, `/oauth/apps` (admin) |
| Delete a lead or contact (owner/manager only) | **Missing** | No route for contacts/leads delete. `POST /contacts/{cid}/erase` exists for data-protection erasure only. |
| Impersonate a user to fix a problem | **Missing** | No code. Must include consent, reason, time limit and audit. |
| Forgot password / password reset | **Missing** | No reset route in `app/api.py`. Email sending is not wired for account recovery. |
| Suspend a whole business (block all logins) | **Missing** | Kill switch pauses agents only. |
| Customisable menus, tabs and home page per user | **Missing** | Menus are fixed by hub (8 hubs). |
| Built-in how-to guide | **Missing** | No help page in `web/js`. |

### 13.2 What other CRMs do (sources checked 2026-12-06)

- **HighLevel:** only admins can delete contacts. Deletion needs a typed confirmation
  ("DELETE"). Deleted contacts can be restored for 60 days. Users have a type (agency or
  account) and a role, plus module and action permissions. Source:
  help.gohighlevel.com (articles 155000000583 and 155000002543).
- **Salesforce:** access is set by profile (object permissions, including Delete), role
  hierarchy (record visibility) and permission sets (extra rights added per user). A user
  can delete a record only if they own it, sit above its owner in the role hierarchy, or
  hold "Modify All". Source: help.salesforce.com article 000385525; crmnewstoday.com guide.
- **Impersonation best practice:** explicit consent or a stated reason, a fixed time limit
  (15–60 minutes), a separate audit trail (who, whose account, why, start and end), a
  banner while impersonating, and extra approval for the most sensitive actions. Sources:
  workos.com/blog/support-impersonation-delegated-sessions; yaro-labs.com/blog/user-impersonation-tool-saas.

### 13.3 Proposed build order (phases)

1. **Owner safety controls:** lead delete for owner and manager only. Soft delete (moves to
   "Deleted", restorable for 60 days), typed "DELETE" confirmation, audit entry. Suspend a
   business (blocks logins, reversible, reason required, owner only). Impersonation (a ticket
   raised by the Owner; read-only Super Admin session, reason required, 30-minute limit, visible
   banner, every action logged; changes only with the Owner's approval; never passwords, keys,
   payments, roles or exports).
2. **Account recovery:** forgot-password email link, only if an email sender is approved.
   Suspended or revoked accounts cannot reset themselves; the owner must approve.
3. **Customisation:** each user chooses their own home page, menu order and which tabs
   show. Hidden tabs stay reachable from search. Roles still decide what is allowed; the
   server enforces this, not the screen.
4. **Built-in guide:** a "How do I…?" page in the app, with one page per journey (sign in,
   add a lead, reply, send a quote, record a payment, add a partner, invite a team member,
   connect a webhook). The same text goes in `docs/`.
5. **Usability test:** a walk-through by someone who has never used the CRM, with the
   observed steps and time taken written into this doc.

### 13.4 Decisions needed before building

1. Lead delete: owner and manager only, soft delete with 60-day restore, typed "DELETE"?
2. Impersonation: resolved on 2026-12-19 (design section 9.6). The Owner raises the ticket; the
   Super Admin starts a read-only session only on that ticket (PRD 11.5); 30-minute limit, reason
   required, banner shown, the Owner is told on the ticket. Changes need the Owner's approval.
   Passwords, keys, tokens, payments, roles and exports are never changed in a session.
3. Forgot password: which email service should send the reset link? Until one is chosen,
   the owner resets passwords manually.
4. Suspending a business: a new "suspended" state that blocks logins (recommended), or keep
   the existing agent pause only?
5. Where the how-to guide lives: inside the app, in `docs/`, or both?
6. File limit: the project is at 623 files, over the 614 limit. Candidates to remove are in
   section 13.5. Approve which ones to delete?

### 13.5 Size note (2026-12-06)

- Snapshot measure, same exclusions as before: 623 files, 104,282,983 bytes (99.5 MiB).
  The file count is 9 over the 614 limit. The byte limit is met.
- Candidates, not deleted: `/home/user/hero_preview.png`, `/home/user/cover_check.png`,
  `/home/user/ui-verification/`, `/home/user/qa-audit/`,
  `/home/user/realtor-vercel-preview-update.zip`,
  `/home/user/pending-work/fixes-2026-12-04-on-4266cb6.patch` (superseded by `patches/`),
  and `/home/user/workspace-recovery/local-postgres-private.tar.xz` (private DB archive;
  owner decision).

## 14. Lead delete, Deleted leads, and decisions (version 1.41.3, 2026-12-06)

**Owner decision (Point 1): yes.** Owner and manager can delete a lead, with a typed
`DELETE`. For the rest, the choices below follow current industry practice (HighLevel,
Salesforce and SaaS impersonation guidance, see section 13.2).

### 14.1 What was built

| Piece | Rule | Where |
|---|---|---|
| Permission `delete_lead` | owner and manager only; admin is deliberately excluded | `app/api.py` `can()` |
| `DELETE /api/v1/contacts/{id}` | needs the typed word `DELETE` (400 `CONFIRM_REQUIRED`) | `app/api.py` `contacts_delete` |
| Step-up `lead_delete` | one lead, single use, checked after the typed word | `app/stepup.py`, `web/js/core.js` labels |
| Open-deal guard | 409 `LEAD_HAS_OPEN_DEAL` until the deal is won or lost | `contacts_delete` |
| Archive | moves the lead to `contacts_archive` with `deleted_at`, `deleted_by`, `delete_reason`, `purge_after` (+60 days). Archive copy written first, active copy removed second | `contacts_delete` |
| `GET /api/v1/leads/deleted` | lists archived leads (owner and manager); purges expired ones | `contacts_archive_list` |
| `POST /api/v1/leads/deleted/{id}/restore` | back to contacts; 409 if already active; 404 after 60 days | `contacts_restore` |
| Erasure (DPDP) | an archived lead is brought back for the erasure, then erased as usual | `contacts_erase` |
| Front end | drawer section "Delete this lead" (manager and up), tab "Deleted leads" (manager and up) | `web/js/views-ops.js`, `web/js/core.js`, `web/styles.css` |

Route note: the list lives at `/api/v1/leads/deleted`, not under `/contacts/`. Routes are
matched in order, and `/contacts/{id}` would otherwise capture the word `archive`.

### 14.2 Tests

- `tests/test_lead_delete.py`: 12 tests (role refusals, typed word, step-up, delete and restore,
  second restore refused, tenant isolation, erasure on a deleted lead, open-deal block,
  closed-deal allowed, purge window, 60-day constant).
- `tests/test_lead_delete_ui.py`: 6 static checks on the shipped JS.
- `tests/test_stepup.py`: gated-action count is now 10.

### 14.3 Known limits (to fix in a later pass)

- Messages and to-dos that belong to a deleted lead stay in the database until the lead is
  purged. The lead's name then shows as missing in those places. A later pass will hide them
  with the lead.
- Purge runs when the Deleted leads list is opened, or when a restore is attempted. It is not
  yet a scheduled job. A scheduler should be added before go-live.

### 14.4 Plan for the rest (best practice, decided by the assistant unless you change it)

| Item | Decision | Status |
|---|---|---|
| Suspend a whole business | Owner only. New state `suspended` blocks every sign-in and API call for that workspace. Reason required. Reversible. Confirmed with step-up. The existing agent pause is kept as it is. | Next build |
| Impersonate a user (support session) | Resolved 2026-12-19. The Owner raises a support ticket; only then can the Super Admin open a session, with a stated reason, step-up confirmation and a 30-minute limit that cannot be extended. A visible banner shows on every page. The Owner is told on the ticket. Reads are logged. A change needs the Owner's approval, with a fresh confirmation, and applies only if the record has not changed. Passwords, MFA, keys, tokens, payment data, roles and exports are never shown or changed; the Super Admin resets or rotates them. Every action goes to an audit log the Super Admin cannot edit. Read access built in 1.45.6; owner-approved changes built in 1.45.8. | Built (1.45.6, 1.45.8) |
| Forgot password | Single-use link, 30 minutes, token stored as a hash, same reply for every email address. Suspended or revoked accounts cannot use it; the owner must approve. Needs one email provider. Recommended: Amazon SES (Mumbai region). | Waiting for your choice of email provider |
| Customisation | Each user chooses home page, menu order and which tabs show. Hidden tabs stay reachable from search. The server still enforces roles. | After impersonation |
| How-to guide | `docs/55` is the first version. In-app help page comes with the customisation build. | Started |
| Usability test | A person who has never used the CRM follows `docs/55`. Steps and time are recorded here. | After builds |

### 14.5 Size (2026-12-06, after 1.41.3)

Limits in force: 124.1 MB / 128.0 MB and 614 / 10,000 files.

Snapshot-rule measure after 1.41.3 (`find` with the snapshot exclusions):
- before cleanup: 624 files (over the 614-file target)
- cleanup: removed the 28 default Git hook templates (`.git/hooks/*.sample`) in
  `realtor-estates/.git` and `realtor-estates-website/.git`. Git does not run them; they hold
  no history, no refs and no objects. Nothing else was deleted.
- after cleanup: 596 files, 104,237,880 bytes (99.4 MiB)

## 15. Today count: one total everywhere (version 1.41.4, 2026-12-06)

**Owner decision (B), given in chat:** the sidebar badge includes new leads.

Rule now: "people who need a reply now" = overdue people + new leads (the server's
`sla.overdue + sla.due_soon`, sent as `sla.to_reply`).

| Place | Shows |
|---|---|
| Today, top chip "N to reply" | overdue + new |
| Today, "Reply now" heading | overdue + new (same number as the chip) |
| Menu badge next to Today (and "Need a reply") | overdue + new |

Layout change: the separate "New leads" section is folded into "Reply now". Overdue people come
first (red, "Reply now" button), then new leads (blue, "Reply" button). Each section lists up to 8
people. Overdue to-dos stay in their own section and are not in the count.

Code: `web/js/views-workspaces.js` (one total, merged list), `web/js/core.js` (`slaToReply` for the
badge), `app/api.py` (`sla.to_reply`). Tests: `tests/test_today_counts.py` (6). Guide:
`docs/55` Journey 3.

Earlier rule (1.41.2, section 12: heading = overdue people only) is replaced by this section.

## 16. Suspend the business (version 1.41.5, 2026-12-06) — owner control point 2

Rules as built (decided by the assistant under "best practice", see 14.4):

| Rule | How it is enforced |
|---|---|
| Owner only | `kill_switch` permission (owner only) on both routes |
| Reason required, 10–240 characters | 400 `REASON_REQUIRED`, checked before the step-up is spent |
| Fresh confirmation each time | step-up action `suspend_business` (target `suspend` or `release`); 423 without it |
| Blocks sign-in for staff | `auth_login` refuses a non-owner of a suspended business with 403 `BUSINESS_SUSPENDED`, after the password check, before any session or MFA challenge. Audit `auth.login_blocked_suspended` |
| Stops existing sessions | the request dispatcher refuses every route for a non-owner of a suspended business with 403 `BUSINESS_SUSPENDED`. Sign-out still works |
| Owners keep access | the owner role is exempt, so the business can always reverse the suspension and cannot lock itself out |
| Reversible, nothing deleted | `POST /api/v1/tenant/unsuspend` (owner, step-up `release`). Suspending only sets flags on the workspace |
| Audited | `business.suspended` and `business.unsuspended` in the audit log, with the reason |
| Refuses duplicates | 409 `ALREADY_SUSPENDED` / `NOT_SUSPENDED` |

Routes: `POST /api/v1/tenant/suspend`, `POST /api/v1/tenant/unsuspend`. `GET /api/v1/tenant` now
returns `suspended`, `suspended_reason` and `suspended_at`.

Screen: Owner controls (`views-platform.js`). When not suspended, a card "Suspend the business"
with a required reason box. When suspended, a red banner with the reason and the button
"Turn the business back on".

Known limit: a member who is already signed in on a phone keeps the phone's copy of the app
until it next calls the server. The server refuses every call at that point, so no data moves.

Tests: `tests/test_business_suspend.py` (9): owner-only, reason, step-up, staff blocked (new and
existing sessions), owner keeps access, reversal restores access, duplicates refused.
`tests/test_stepup.py` now expects 11 gated actions.

## 17. Owner feedback on 1.41.5 and the bin (version 1.41.6, 2026-12-06)

Owner testing in the browser (screenshots `image-37` to `image-39`) found three things.

**A. Delete lead failed with "That confirmation was for a different record. Confirm again."**
- Cause: the server's 423 answer for `lead_delete` did not say which lead the confirmation was
  for. The screen therefore asked for a ticket with an empty target, and the delete check
  (correctly) refused it. The same gap affected every step-up that has a target, including the
  kill switch. Checked by reading the code and by the test
  `test_every_targeted_step_up_names_its_target` (kill switch and suspend). Not yet checked in
  the browser; the other targeted routes (role change, MFA reset, user activate and delete,
  secret write, key rewrap, demo purge) use the same server path and are covered by the same fix.
- Fix: `require_step_up` now puts `target` in the 423 details. The screen already sends it back.
- Test: `test_the_confirmation_names_the_lead_it_is_for` (fails on the old code, passes now).
- Lesson: an API test that sends the ticket by hand did not catch this. The regression test now
  follows the screen's path: 423 → read the named target → mint a ticket → retry.

**B. The bin keeps a deleted lead for 15 days (was 60).**
- `LEAD_RESTORE_DAYS = 15`. Every screen, the guide (`docs/55`) and the tests say 15.
- Leads already in the bin under the old 60-day rule are also limited to 15 days from their
  deletion date (owner decision, 1.41.7). This is code, not a database rewrite: `_bin_until` takes
  the earlier of the stored date and deleted date + 15 days. The Deleted leads list and the purge use
  the same rule, so the date shown is the date the lead is removed.
- Old entries (1.41.3, section 14) are kept as written. This section supersedes the 60-day figure.

**C. After delete the lead leaves Contacts and goes to the bin.**
- This was already the design (`contacts_archive`, shown as **Deleted leads**). It did not happen
  in the browser only because of A. Test `test_owner_deletes_then_restores` and the regression test
  check that the lead returns 404 in Contacts and is listed under Deleted leads.

**D. Suspend card was unclear (heuristics: visibility of system status, match with the real world,
error prevention).**
- The card now names the business ("Suspend Sunrise Land Developers"), says how many team members
  (not owners) will be signed out and lists them by name and role, and says how many owners keep access.
- The button opens a confirmation that repeats the business name and the effect, asks for a reason
  (10+ characters), and asks the owner to type the business name exactly. Nothing changes until then.
- The banner after suspension names the business too.
- Test: `test_suspend_screen_names_the_business_and_the_people`.

Tests: `tests/test_lead_delete.py` (14 now, incl. the regression), `tests/test_business_suspend.py` (10).

## 18. Owner decisions and the build plan (version 1.41.8, 2026-12-06)

**Owner decisions recorded (from the owner's reply):**
1. Suspension model: the owner of a parent account (for example, the company that sells the white-label
   CRM to a builder, broker or partner) suspends a sub-account when it does not pay. An owner does not
   suspend their own business from their own screen.
2. Non-payment: a sub-account is suspended **7 days after its due date** if it has not paid. Payments go
   through a payment gateway. The CRM already receives Razorpay payment events (`/api/v1/webhooks/payments`),
   so Razorpay is the expected gateway. This is to be confirmed.
3. Build order: (a) Dashboard, (b) suspension change, (c) Messages and Marketing sub-tabs, with social
   connections after them.
4. Social connections must be complete for a non-technical person. The person pastes keys or secrets
   they get from the platform into a guided screen. Each step shows where to click.
5. "Studio" means YouTube video editing and upload per channel, and Meta Business Suite-style posting
   for Instagram and Facebook (posts, reels, stories, feed updates and edits).

**Done in 1.41.8 (step a, first part):**
- Each person can hide, show, and reorder the seven Today cards (`PUT /api/v1/me/home-layout`).
  The layout is saved on the person's own record and returned by `GET /api/v1/auth/me`.
- Unknown card names, repeated cards and non-list values are refused (422).
- "Put back the standard layout" is the undo.
- Tests: `tests/test_home_layout.py` (9).

**Not done yet (planned next, in this order):**
- Dashboard (a), second part: predictive and forecast cards per person, built on the existing
  Forecast numbers. Forecasts need history, so new workspaces will show "not enough data yet".
- Suspension (b): the parent owner's Sub-accounts list with a suspend and turn-back-on control;
  payment due dates; a 7-day grace period; automatic suspension after it. Removes the own-business card
  from Team & billing. Needs the Razorpay confirmation.
- Messages (c): sub-tabs for WhatsApp, Email, SMS, Calls and Social DMs.
- Marketing (c): sub-tabs for Website & forms (connection details for a site hosted elsewhere, as for
  the Nagpur site), and Social posts (one tab per platform).
- Social connections (d): guided setup with keys or secrets. YouTube upload needs Google's sign-in
  consent, because an API key alone cannot upload a video. Instagram and Facebook publishing needs
  Meta app setup and permission review. These steps depend on accounts the owner controls.

## 19. Sub-account suspension for non-payment (version 1.41.9, 2026-12-06) — build step (b)

**What the owner asked for:** the parent owner (the business that provides the CRM to partners, brokers
or builders) can suspend a sub-account that does not pay. Not their own business. A sub-account has
7 days after its due date before it is locked. The suspension is kept with its reason and can be undone.

**Rules as built (`app/subaccount_control.py`):**
- **Paid:** today is on or before the paid-until date.
- **Grace (warning only):** 1 to 7 days after the paid-until date. Nobody is locked out.
- **Locked (`BILLING_OVERDUE`):** more than 7 days after the paid-until date. Everyone inside is locked,
  owners included, because the parent decides. Nothing is deleted. Recording a payment unlocks it.
- **Suspended by the parent (`BUSINESS_SUSPENDED`):** the parent's owner suspends it. Everyone inside is
  locked. Only the parent's owner can turn it back on. A payment does not turn it back on by itself.
- **No payment date yet:** not locked for non-payment. The first recorded payment sets the date.
- **Own business:** unchanged from 1.41.5. Owners keep access. The owner's own account cannot be
  suspended from the sub-account screen.
- The lock is checked on every request, so no scheduled job is needed. Sign-in is refused at once; an
  open session stops at its next request.

**Routes (owner of the parent business only; a manager gets 403):**
- `POST /api/v1/agency/subaccounts/{tid}/suspend`: reason of 10+ characters (400), the sub-account's
  exact name typed (422 `TYPED_NAME_MISMATCH`), fresh confirmation step-up `subaccount_suspend` (423).
  Already suspended: 409. Another business's sub-account, or the parent itself: 404.
- `POST /api/v1/agency/subaccounts/{tid}/unsuspend`: fresh confirmation `subaccount_unsuspend` (423).
  Not suspended: 409.
- `POST /api/v1/agency/subaccounts/{tid}/payments`: `{"months": 1..12}` extends the paid-until date from
  the later of today and the current date. Records who paid and when, in the audit log.
- `GET /api/v1/agency/subaccounts` now also returns `suspended`, `suspended_reason`,
  `billing_paid_until`, `billing_state` and `block_reason`.

**Screen:** Team & billing now has a "Sub-accounts you provide the CRM to" list. Each row shows the status
(Paid, Payment late: 7-day grace, Locked, Suspended by you, No payment date yet), the paid-until date,
and buttons to record a payment, suspend, or turn back on. The suspend form asks for a reason and the
sub-account's name. The old own-business suspend card is removed from this screen.

**A bug the tests caught, and the fix:** sub-account records were created without a `tenant_id` field.
The store matches scoped writes on that field, so the suspend and payment writes changed nothing and
still reported success. New sub-accounts now get the field at creation. Existing ones are healed on the
first write by `_save_subaccount`, which also returns an error (500 `SAVE_FAILED`) if no row was saved.

**Not built yet (next, in this order):**
- Razorpay keys per business: the owner enters the key ID, key secret and webhook secret in the app, sees
  the webhook address, and gets plain steps. The webhook must check each business's own signature.
  Today the code uses one platform-wide key and one webhook secret.
- Automatic payment capture: Razorpay payments recording the paid-until date. Until then, payments are
  recorded by hand with "Record payment".
- Removed in 1.41.10: the own-business suspend route `POST /api/v1/tenant/suspend` (1.41.5). The owner
  decided that suspension applies to sub-accounts only. Turning a business back on
  (`POST /api/v1/tenant/unsuspend`) stays, so an earlier suspension can still be reversed.

**Tests:** `tests/test_subaccount_control.py` (15): roles, 404 for other businesses, new sub-account not
locked, payment dates, month range, reason / typed name / confirmation, suspend and turn-back-on end to
end, a suspend confirmation not usable to turn back on, a payment not lifting a suspension, and the
7-day rule checked directly. Updated: `tests/test_business_suspend.py` (screen wording), `tests/test_stepup.py`
(13 gated actions).

## 20. Payment provider the owner chooses (version 1.41.11) — build step (c)

**What the owner asked for:** not Razorpay alone. Each business picks the company that takes its
payments and enters that company's keys in the app. Card, UPI and wallet payments happen on the
provider's own payment page, the way they do on a shop website. The CRM never sees card numbers.

**Built now (`app/payment_gateways.py`):**
- **Razorpay:** Key ID, Key secret, Webhook secret.
- **Stripe:** Secret key, Webhook signing secret, page to show after payment.
- **PhonePe:** Merchant ID, Salt key, Salt index, test or live. UPI, and cards on PhonePe's page.
- **Another provider:** owner's payment link, Webhook secret, optional thank-you page. For any
  provider that can send a signed notice.

**Deferred (not built here):** PayU and PayPal. Both need the customer to be sent back to the CRM by a
form post. `app/server.py` accepts form posts only for the public funnel form, so this needs a routing
change first. Paycash and other providers: not yet scoped. "Another provider" covers them for now.

**How it works:**
- `GET /api/v1/payment-gateway` lists the providers, the steps and the fields. It never returns a secret.
- `PUT /api/v1/payment-gateway` saves the choice (owner only, step-up `payment_gateway`). Secrets are
  sealed per business with `aad = tenant:paygw:<field>`. A blank secret box keeps the saved one.
  `POST /api/v1/payment-gateway/disconnect` removes it (same step-up).
- `POST /api/v1/agency/subaccounts/{tid}/payment-requests` makes one payment page for a sub-account
  (`months` 1–12, `amount`, `currency` INR/USD/EUR/GBP). The amount is converted to minor units (paise,
  cents). The request is stored as `pending`.
- `POST /api/v1/webhooks/payment-gateway/{tid}` is public. It checks the provider's own signature over
  the exact bytes:
  - Razorpay: HMAC-SHA256 in `x-razorpay-signature`.
  - Stripe: `Stripe-Signature` with timestamp and `v1` HMAC, five-minute window.
  - PhonePe: SHA-256 `X-VERIFY` with the salt key.
  - Another provider: HMAC-SHA256 in `X-Payment-Signature` (optional `sha256=` prefix).
  A bad or missing signature returns 401 and changes nothing.
- A verified paid message extends the sub-account only when the reference, amount and currency all
  match the request. Any mismatch is set to `needs_review` and nothing is extended. A repeat message
  for a paid request does nothing. An unknown reference is reported and changes nothing.
- `GET /api/v1/payment-requests` lists recent requests (owner). `POST .../cancel` cancels a pending one.

**Existing path kept:** `POST /api/v1/payments/order` and `POST /api/v1/webhooks/payments` (the platform
Razorpay path from earlier versions) are unchanged.

**Screens:** Team & billing has a **Payment setup** card: pick a provider, see its steps, fill its boxes,
copy the webhook address, save. Each sub-account has **Send payment page**, which shows a link to copy.

**Honest limits:**
- Tests use fake provider replies. They prove the signature rules, the request shape and the
  matching rules. They do not prove a live provider accepts the request. Each provider must be checked
  once with its own test keys before the owner relies on it.
- PhonePe's endpoints and checksum follow its published format as understood at build time. Check
  them against PhonePe's current docs with a test account first.

**Tests:** `tests/test_payment_gateways.py` (29): catalogue has no secret, plain step length, validation
in plain words, amounts, each provider's request and signature rule, the owner-only and step-up gates,
the full path (one verified payment applies once; duplicate ignored; bad signature refused; amount
mismatch held; cancel rules).

## 21. Super Admin and workspaces (version 1.42.0) — build step 1 of the 2026-11-17 plan

**Decided by the owner (docs/01-PRD.md section 11):**
- One Super Admin account sits above every workspace. It sells workspaces, approves, suspends and
  restores each one, and collects each one's subscription.
- A workspace owner has full control of its own workspace and of its own team. It cannot see or
  change the workspace list.
- The Super Admin never reads a workspace's leads, contacts or team. It works with control fields only.

**Built (`app/platform_admin.py`, `app/api.py`, `web/js/views-platform.js`):**
- The Super Admin is recorded as `super_admin_user_id` on the root tenant. Only `platform_admin.bootstrap()`
  writes it, and it refuses if a Super Admin already exists or if the user is not the root tenant's owner.
  No API route can set it: the tenant PATCH route accepts only a whitelist of settings.
- Sign-in identity (`GET /api/v1/auth/me`) returns `super_admin: true|false`.
- Workspace routes need the Super Admin, not any owner: list, sell (create), suspend, unsuspend,
  payments, payment requests (create, list, cancel), rebilling, and snapshot apply. A non-Super-Admin
  gets 403 `SUPER_ADMIN_REQUIRED`. Before this version, any owner could sell sub-accounts.
- Owner controls shows the **Workspaces you sell the CRM to** card to the Super Admin only. Other owners
  keep their own payment setup.
- The demo's root owner (`owner@realtorestates.app`) is seeded as the Super Admin so the demo shows the model.
  A real install sets it once with `bootstrap()`.
- A workspace suspended by the provider now says "Contact your provider to turn it back on." The
  workspace owner can no longer be told to turn it back on.

**Kept as built:** the owner's own payment gateway (`docs/53` section 20), the lead delete and restore
flow, the Today layout, and the own-business suspend removal from 1.41.10. The own-business removal still
holds: a workspace owner must not suspend its own business. The Super Admin suspends the workspace from the
workspace list, so no own-business route is needed.

**Not yet built (later steps):** team permission table (step 3), the Super Admin's billing gateway
subscriptions and grace automation (step 2), impersonation tickets (step 4), JEV AI and BYOK connections (step 4).

**Tests:** `tests/test_platform_super_admin.py` (10): bootstrap rules, the Super Admin check, the 403 for
other owners, the list showing control fields only, a workspace owner's own access, and settings that cannot
forge the Super Admin flag.

## 22. Super Admin billing: automatic renewal or renewal link (version 1.42.1) — build step 2

**Decided by the owner (docs/01-PRD.md section 11.2):**
- The Super Admin sells each workspace and collects its subscription through the Super Admin's own
  payment gateway. The Super Admin's BYOK covers billing.
- Automatic renewal (an e-mandate) is the default. A manual renewal link is the fallback.
- Grace is 7 days after the paid-until date. Then the workspace is locked. A payment unlocks it.
- The owner's choice of payment method for a workspace is the Super Admin's, per workspace.
  The workspace does not choose its own method in this version.

**Built (`app/platform_billing.py`, `app/api.py`):**
- Plans: `PUT /api/v1/platform/billing/plans`. Plain-language checks. A plan's provider id is kept while its
  price is unchanged, because providers do not let a price be edited.
- Per workspace: `POST /api/v1/agency/subaccounts/{tid}/billing` with `mode` `mandate` or `link` and a `plan_id`.
  `GET` on the same path returns the paid-until date, state (paid, grace, overdue, not set), mode and status.
  Both are Super Admin only.
- Renewal through the provider's webhook (`/api/v1/webhooks/payment-gateway/{root}`), after the
  signature check. Razorpay: `subscription.charged`, `subscription.halted`, `subscription.cancelled`.
  Stripe: `checkout.session.completed` (links the subscription), `invoice.paid`, `invoice.payment_failed`,
  `customer.subscription.deleted`.
- A renewal is idempotent on the provider's event id. An amount or currency mismatch is set to
  `needs_review`. A Stripe event that arrives before its link returns a 409 so Stripe sends it again.
- PhonePe and custom providers offer renewal links only. The API says so plainly.

**Before go-live (not done in this sandbox):**
- In the Razorpay dashboard, enable the subscription events above on the business's webhook.
- In Stripe, enable the four events above on the endpoint. A Stripe thank-you page address is required.
- Run one renewal with test keys end to end. The provider request shapes follow each provider's public
  API as known at build time; they have not been checked against a live account.
- Reminders (WhatsApp and e-mail before a due date) are build step 4, not this one.
- Cancelling an e-mandate from the app is not built yet. Cancel it in the provider's dashboard for now.

**Tests:** `tests/test_platform_billing.py` (19): plan checks, provider plan and subscription calls through a
fake transport, webhook message reading, renewal, duplicate, amount mismatch, link attachment, and the
Super Admin-only routes.

## 23. Free access, discounts and a customer payment menu (version 1.42.2) — build step 2 extension

- Free access: `complimentary = {granted, until}`. `until` 0 means no end date. `billing_state` returns
  `complimentary` first, so the overdue lock does not apply. A manual suspension still blocks.
- Discounts: `billing_discount = {percent, reason}`, 1 to 99, indefinite. The charge is `price_for(plan, pct)`
  (rounded half up). An existing automatic renewal keeps its old price; the response says when a restart is needed.
- Routes (Super Admin only; typed exact workspace name; reason of at least 10 characters): complimentary grant,
  complimentary end, discount set, discount end.
- Payment menu: `tenants.payment_methods` holds extra providers. `_connected_methods` lists the main provider
  first. `_pay_options` gives one link per provider and a `skipped` list for failures. Setup routes:
  `PUT /api/v1/payment-methods/{provider}`, disconnect, and `POST /api/v1/payment-menu`. All require the Owner.
- Decision (2026-12-07): only the workspace Owner sets up a payment gateway, for every provider. Admin and Manager
  are refused (403). This settles the earlier conflict in `docs/01-PRD.md` section 11.
- Known gap: `provider_plan_ids` keys changed from `provider` to `provider:price`. Plan ids saved under the old
  keys are not read, so the next start may create a new provider plan. Not migrated yet.
- PayPal is not in this build.
- Tests: `tests/test_payment_menu.py`, `tests/test_platform_billing.py` (Parts C and D), `tests/test_payment_gateways.py`.

## 24. Team roles and the permission table (version 1.42.3) — build step 3

- Module `app/permissions.py`: capabilities, `ROLE_DEFAULTS`, `ceiling` (the Owner's table, per role), `effective`
  (ceiling narrowed by the member's own settings), `allowed`, `clean_table`, `clean_member`, `may_customise`.
- Routes: `GET` and `PUT /api/v1/tenant/permissions` (Owner only; step-up `role_change`);
  `PATCH /api/v1/tenant/users/{uid}/access` (`team.customise`; step-up `role_change` when permissions change).
  `POST /api/v1/tenant/users` (invite) now needs `team.create` and accepts a department and settings. `team.create`
  and `team.customise` are on the MFA-sensitive list, as `manage_users` was.
- Rules: the Owner is never restricted. Nobody changes their own settings except the Owner. Only a higher rank can
  change a member, and only someone holding a permission can grant it. A manager cannot create an Admin.
- Undo: `_history` on each contact, last five changes, with prior values and deal stages. Erasure clears it.
- Admin may delete and restore leads (PRD section 11.1). Lead delete still needs the typed word and step-up `lead_delete`.
- Review (2026-12-07): see section 25.
- Tests: `tests/test_team_permissions.py` (31).

## 25. Review fixes for team roles (version 1.42.4)

Review of 1.42.3 (`reviews/step3-review-2026-12-07.md`, kept outside the repo). Decisions by the Owner on 2026-12-07:
- Role and department: the Owner alone. Admin is kept for now; its removal from the hierarchy is open.
- An Admin is created by the Owner only.
- Agents do not undo by default.

Changes:
- Role route: only the Owner changes a role; refused before any confirmation (H1).
- Access route: department is the Owner's; the owner, self and rank rules apply to every change on the route (H1).
- Permissions: a save changes only the keys it sends. Only narrowings are stored. Turning a narrowing on is a grant (H2).
- Undo: an empty save adds no history entry (L1). Erased-undo test asserts exactly `ERASED` (L2).
- Agent undo default off (M1). Admin creation Owner-only (M3).

Open, not changed here: the Super Admin is a separate account outside every workspace. A test confirms a
workspace owner cannot reach another user by id. The rule for the hierarchy (Admin removed, or Owner, Manager,
Sales, Marketing, HR) needs a decision first.

## 26. Admin removed from the workspace (part of version 1.42.4)

Decisions of 2026-12-07 (Owner's answers):
- Hierarchy: Owner > Manager > Agent > Viewer. Admin is removed. Manager holds the rights Admin had, except
  the items below that the Owner kept.
- Departments are labels, not ranks. Making them ranks is dropped (Owner, this round). Only the Owner changes a department.
- Existing Admin accounts read as Manager (`permissions.normalise_role`, the token and `me` paths, the server
  session check, and the MCP rank). No database rewrite. Not checked against the live Neon data.

What moved from Admin to Manager (from the code diff):
- Capabilities: `manage_tenant` (workspace settings and the usage ledger read; the security envelope status
  follows it), `manage_users` (team directory), and `run_redline`. Checked against the diff from `1bb73de`.
  `decide_learning` and `approve_cp` were already Manager-level and did not change.
- Routes (`min_role` admin to manager, six in all): hardening status (GET) and self-test (POST), workflow DAG,
  e-mail deliverability check, observability traces (GET) and OTLP (GET).
- Routes (`min_role` admin to owner): OAuth apps (GET and POST), SSO config (GET), and white-label settings (GET).
  The POST routes for SSO config, white-label and verify-DNS were already Owner-only.

Kept Owner-only (explicit owner checks, or `min_role="owner"`):
- Role changes, ownership grants, kill switch, key re-wrap, usage adjustment, payment gateway set-up, MFA reset
  on another account, and partner payouts (`pay_partner`, which moves money). Owner's decision, 2026-12-07:
  a Manager sees the payout list but cannot mark a payout paid. The payout button is hidden for non-owners,
  and the API refuses them.
- Enterprise SSO config (read and write), OAuth apps (read and write), white-label settings (read). Owner's
  answer on 2026-12-07 moved these back from Manager.

Left with Manager, for the Owner to check: partner claim approval (`approve_cp`, unchanged from before 1.42.4),
and the four route groups listed above (hardening, workflow DAG, deliverability, observability).

Owner's decision on partner payouts (2026-12-07, later in the day): `pay_partner` is the Owner's alone. The
mark-paid button is hidden for non-owners, and the API refuses them.

Team screen (web): Department column, Permissions button per person, Department on invite, and a permission-table
card. Routes used: `PATCH /api/v1/tenant/users/{uid}/access`, `GET`/`PUT /api/v1/tenant/permissions`. The server
decides every rule; the screen only sends the owner's choice.

Provider plan keys: the 1.42.1 bare keys are dropped on save (never read). One new provider plan per plan and
provider after deploy. See `reviews/step2-readback-2026-12-07.md`.

Undo history (step 3 review L3): a live test shows `_history` is absent from the contact view and the DSR export.

Review follow-up (step 3 review, last open items):
- A department change takes the `role_change` confirmation, asked after the refusal checks (`tenant_user_access`).
- L4: `contacts_patch` and `contacts_undo` write their undo history only if it is unchanged since it was read
  (`Store.update_if`; on Postgres a conditional `UPDATE` in `merge_document`). A lost race re-reads, up to five
  times. Covered in-process (`tests/test_contact_history.py`) and across two instances on PostgreSQL
  (`tests/test_postgres_contact_history.py`, disposable database). The Postgres restart test now uses its own
  database, because the shared test database held rows from earlier tests and skipped the seed.
- Super Admin and gateways: the gateway routes act on the caller's own workspace and need the Owner. A live test
  (`test_a_workspace_owner_sets_only_its_own_payment_gateway`) shows the root gateway is untouched by a workspace save.
- Tests: `tests/test_contact_history.py` (new, 3 in-process race tests); `tests/test_team_permissions.py` (38).

Billing route and webhook (step 2): `tests/test_billing_route.py` (17) calls `POST …/billing` in-process, because the
live server cannot take monkeypatches. The Razorpay subscription webhook records activation, pending, paused and
resumed as status events (`RAZORPAY_STATUS_EVENTS`); status events grant no access. A plan below one whole unit
of its currency is refused on save (Razorpay minimum).

Team screen: opening the role or department list no longer saves (both handlers act on change only).

Test fix: `test_a_token_without_a_session_is_refused` signs its legacy token at a far-future epoch. It failed after
an MFA reset in an earlier test, because epochs are per process and the test process could not see the server's.

Tests: `tests/test_team_permissions.py` (36), including the SSO, OAuth and white-label refusal for a Manager (GET
and POST) and a source check of the team screen. Full suite: 895 passed, 12 skipped, 3 known pre-existing failures.
Six other files changed expectations for the new rights (MFA, KMS, vertical CRM, payment menu, channel
partners, usage). The partner-payout test asserts that a Manager is refused. No payment is made in that test.
