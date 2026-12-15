# 57 — Security review, verification and harness fixes (2026-12-14)

Scope: the release `fce5936` (marketing honesty, site pages, public site route, 15-character
sign-up, forgot-password flow) and the controls that existed before it. This document is
append-only. It does not change docs 13, 14, 35, 47, 51 or 53.

Method: read-only review of the code paths that handle authentication, authorisation,
public input, webhooks, headers and secrets; re-run of the repo's own security harnesses
against a fresh local instance; dependency audits; passive header and exposure checks on
production (plain GET requests, no attack traffic). No production login, no write to any
database, no provider call.

## 1. Results

| Check | Result |
|---|---|
| `scripts/security_audit.py` | 34 passed, 0 failed, 3 skipped (database checks need `DATABASE_URL`) |
| `sentinel/agent.py --deep` against a fresh local instance | 0 findings. One check (SEN-C801, "database configured") fails only because the sandbox has no `DATABASE_URL` |
| `sentinel/agent.py --self-test` (policy gate) | pass |
| `redline/redline.py` against a fresh local instance | **100/100**, 52 passed, 0 failed, 1 skipped (kill-switch step-up, see §3) |
| `scripts/proof_security_hardening_v136.py` (F-01 .. F-10) | **6/6 passed** (was failing, see §3) |
| `npm audit --omit=dev --audit-level=high` | 0 vulnerabilities |
| `pip-audit -r requirements.txt` | no known vulnerabilities (`psycopg[binary]==3.2.10`) |
| Live production headers (`realtor-estates`, `fce5936`) | CSP with `script-src 'self'`, HSTS with preload, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, COOP/CORP `same-origin`, COEP `require-corp`, restrictive Permissions-Policy, `Referrer-Policy strict-origin-when-cross-origin` |
| Live production exposure | `/.env`, `/.git/config`, `/docs`, `/openapi.json` return 404. `/api/v1/tenant` and `/api/v1/security/hardening-status` return 401 without a session |

Earlier redline and proof results in the working notes were not evidence about this release:
the redline run pointed at a stale server from another tree, and the proof script used a
legacy funnel path. Both are corrected in §3.

## 2. What was checked in the code (and holds)

- **Tenant isolation.** Every site-page handler (`pages_list`, `pages_create`, `pages_patch`,
  `pages_delete`) reads `ctx.tid` from the verified session and looks records up by that
  workspace only. Public `/site/<workspace id>/<slug>` serves only that workspace's published
  page and returns the same generic 404 for anything else.
- **Output encoding.** Public page title, body, SEO fields and nav are escaped with
  `sec.esc`. Admin UI page titles and bodies are escaped with `esc`. The CSP blocks inline
  script, so an injected script tag would not run even if one got through.
- **Input bounds.** Site pages: title 3–120, slug pattern, body ≤20,000, SEO fields bounded,
  60 pages per workspace. Request bodies are capped at 1 MB (`MAX_BODY`).
- **CSRF and origin.** Cookie-authenticated writes need a session-bound CSRF token; the API
  design notes say an `Origin` header, when present, must be same-origin.
- **Cookies.** Session cookie `HttpOnly; SameSite=Strict`, `Secure` in production. The refresh
  cookie is scoped to `/api/v1/auth`.
- **Passwords.** scrypt N=2^15, r=8, p=1, per-user salt. New accounts need 15 characters
  (`NEW_PASSWORD_MIN`). Reset tokens are stored only as a hash, are single-use, expire, and
  revoke all sessions on use.
- **Login.** Throttled per account (hashed key) before the account lookup, and per IP. Six
  wrong passwords lock the account for 15 minutes, and the lock expires by itself. Unknown
  emails do the same password-hashing work as known ones.
- **Webhooks.** WhatsApp, SMS, voice, payment and consent-manager webhooks verify an HMAC
  over the raw body with a constant-time compare. Empty secrets fail closed.
- **Secrets.** `check_secrets.py` is unchanged and still flags tracked 64-hex keys
  (verified in `cdaa82b`). Scanner not weakened.
- **Kill switch.** Engaging it needs a step-up confirmation (423 `STEP_UP_REQUIRED`). When
  engaged, `run_agent` returns `blocked` before any tool or model call. Covered by
  `tests/test_api.py::test_kill_switch_halts_agents`.
- **Super Admin setup.** `/api/v1/platform/setup-super-admin` returns 404 unless
  `RE_SUPERADMIN_SETUP_CODE` is set, refuses once a Super Admin exists, and compares the code
  in constant time.

## 3. Defects found in the verification tools (fixed)

These were in the test harnesses, not in the application.

1. **Hardening proof stopped at step 4 with HTTP 403.** The proof posted to a hard-coded
   legacy funnel path. Since workspace-scoped funnels, the anti-bot token is bound to
   `<workspace>/<slug>`, so the legacy path is refused. The real form posts to its own
   scoped action, and `tests -k funnel` passes (17 passed). Fix: the proof reads the form's
   `action` from the page and posts there. Now 6/6 passing.
2. **Redline could not hold a session.** Login sends two `Set-Cookie` headers (session and
   refresh). The harness read them into a dictionary, which kept only the last one, so the
   session cookie was lost and every probe ran unauthenticated. Fix: read every
   `Set-Cookie` header.
3. **Redline kill-switch probe reported a false failure.** The probe engaged the kill switch
   without a step-up, got 423 `STEP_UP_REQUIRED`, and then reported the agent run as "partial"
   (not blocked). The app was behaving correctly. Fix: the probe now marks the check
   *skipped*, with the reason and a pointer to the in-process test.
4. **Stale token cache.** `redline/.redline-token.json` held a session from an earlier server.
   It was deleted (not printed) and is recreated on each run.

## 4. Residual items (not fixed here, with reasons)

| # | Item | Severity | Why not changed now | Recommendation |
|---|---|---|---|---|
| R1 | **Reset-request timing.** The reset email is sent inline only when the address has an account, so response time reveals account existence. The response body is identical. | Low | A background thread after the response is not guaranteed to finish on Vercel's function runtime, so reset emails could be lost. Existing tests read the outbox immediately. | Move delivery to a durable outbox that a worker drains. Then both paths enqueue or do nothing, with the same timing. |
| R2 | **Sign-up reveals existing emails** (409 `DUPLICATE_ACCOUNT`). | Low (accepted trade-off) | Users need a clear message. Changing it affects the product flow. | Keep unless the owner wants a neutral message with email-only follow-up. |
| R3 | **Login says `ACCOUNT_LOCKED` (423) before the password check.** An attacker who already has six failures can see the account exists. | Low | Standard lockout behaviour. | Could return the generic 401 while locked. Decide with R2. |
| R4 | **Six wrong passwords lock an account for 15 minutes.** A third party can cause a short lockout. | Low (by design) | Time-based, expires on its own. | None needed beyond monitoring. |
| R5 | **Password floor in `hash_password` is 10 characters**, while sign-up and reset enforce 15. | Low (defence in depth) | The seeded demo password `Demo@12345!` is 11 characters. Raising the floor would break the demo seed. | After demo accounts are retired, raise the floor to `NEW_PASSWORD_MIN`. |
| R6 | **Voice-inbound webhook** uses `VOICE_WEBHOOK_SECRET` without the placeholder guard that the channel verifier applies. A placeholder-looking value could be guessed. | Low | Adding the guard would refuse short but real secrets. Needs a check of the configured value first (names only). | Apply `is_placeholder` after checking the length of the real secret in Vercel. |
| R7 | **Demo login is public.** `owner@realtorestates.app` with `Demo@12345!` is accepted on this build (redline RL-101 treats it as the documented demo password). Production may hold the same demo accounts. Not verified: no login was attempted against production. | High while demo exists | The owner decided the demo login stays visible until final completion (standing instruction). | Owner decision needed before public launch: retire or reset demo passwords, or hide demo login in production. |
| R8 | **Two old preview servers listen on `0.0.0.0`** (ports 8000 and 8013) from earlier sessions, running code from other trees. | Low (sandbox only) | They belong to other tooling. | Stop them when the sandbox is next cleaned. |

## 5. Decisions needed from the owner

1. R7: retire or reset the demo passwords before public launch, and whether production should show the demo login.
2. R1: approve a durable outbox for reset mail (a small worker, no new vendor).
3. R2/R3: whether sign-up and sign-in should give neutral messages.

## 6. How to re-run

```
python3 scripts/security_audit.py
python3 sentinel/agent.py --deep --base http://127.0.0.1:<port>      # local instance, RE_DATA_DIR=<empty dir>
python3 redline/redline.py --base http://127.0.0.1:<port>             # local instance only
python3 scripts/proof_security_hardening_v136.py
npm audit --omit=dev --audit-level=high
python3 -m pip_audit -r requirements.txt
```

Run redline and sentinel only against a local instance you own. Restart the instance before
each run: the login limiter is per IP, and a run's own logins can trip it.

## 7. Decisions on the open items (2026-12-14)

The owner asked for the best decision on the three open items. No application code changes.

| Item | Decision | Reason |
|---|---|---|
| R7 demo login | **Keep the demo login visible.** Do not reset or rotate the production demo passwords. | The owner's standing instruction is that the demo login stays visible until final completion. Resetting the demo password would break that login, and it is a production change that needs explicit approval. Condition: the demo accounts must see only seeded demo data. Confirm this on production (read-only, by the owner) before launch. |
| R1 reset-mail timing | **Accept for now; no outbox built.** | The leak is small (about the SMTP round trip), limited by the per-address reset limit, and the fix needs a worker that does not exist on the Vercel runtime. Revisit when a durable mail queue exists for another reason. |
| R2 sign-up reveals existing emails | **Keep.** | Users need a clear message, and the email-verification flow depends on it. |
| R3 locked account visible before the password check | **Keep.** | Sign-up already reveals whether an email has an account (R2), so hiding the lock adds no protection. It would only confuse a real user who is locked out. |

Still open, not decided here: R5 (password floor, to revisit when demo accounts are retired), R6 (voice-webhook placeholder guard, needs the configured value checked by name only), R8 (stale preview processes in the sandbox).

## 8. Per-workspace visibility audit (2026-12-14)

Owner decision on partners and brokers: **assigned workspaces only.** A partner or broker sees nothing from a workspace they are not assigned to, and that includes property availability (available or sold out).

Findings (first pass, read-only):

- **There is no broker role.** Partners and brokers are the same `channel_partner` role, reachable only under `/api/v1/cp/*`. A partner account belongs to one workspace (`tenant_id`). No account can be assigned to two workspaces, so "assigned workspaces" maps to one workspace today. The decision therefore matches current behaviour: partners see only their own workspace's stock (`cp_inventory`, `cp_inventory_item` read with `ctx.tid`).
- **No cross-workspace listing exists.** The public site renders only that workspace's properties, pages and funnels (`render_public_site`). Partner inventory and the public buyer portal are scoped to the workspace in the token or path.
- **One raw scan of all rows:** `_ingest_key_tenant` iterates `ingest_keys` to match a presented key by a constant-time compare, then resolves the tenant from that key. It returns only the tenant the key belongs to. Accepted.
- **Workspace IDs taken from the request** (public funnel path, payment-gateway webhook paths, SSO start body) are each checked against that workspace's own records before any data is read. Sub-account access requires a Super Admin and the parent workspace.
- **Existing tests pass:** `test_tenant_data_separation.py`, `test_public_site_isolation.py`, `test_workspace_visibility.py`, `test_workspace_visibility_api.py` and the partner tests, 65 passed.

Not yet covered by this pass: a full route-by-route sweep of every handler against a second workspace, and the AI and ads modules reading across workspaces. Both are queued as the next audit step.

Action needed: none in code for the partner decision. If multi-workspace partner accounts are wanted later, that is a new feature and needs its own design and review.

## 9. Cross-workspace object matrix (2026-12-14)

Method (OWASP API1:2023, two-account swap, applied to every route in the table):

- Two workspaces, each with an owner. Workspace A's records are seeded in the store, one per collection, each with a unique marker.
- Every route that takes an object id is called by workspace B with A's id, for each write verb and for GET. Then the same in the other direction (A with B's id).
- Fail if: the status is 2xx; A's marker appears in B's response; A's record changes; or the server returns 5xx.
- Every list route (GET, no id) is called by B and must not contain A's marker.
- Denied writes are checked for side effects: A's records must be byte-identical afterwards.

File: `tests/test_cross_tenant_bola_matrix.py` (2 tests).

Results: 118 id-bearing calls per direction, all refused. No marker in any response, no change to any seeded record, no 5xx on a foreign id.

Test-artefact note: the seeded records are minimal, so the real list handlers sometimes cannot render them (7 list calls returned 5xx). That is caused by the seed, not by isolation. Confirmed separately: workspace B's list does not contain A's record. The matrix counts these 5xx and reports them, so they can't hide.

Coverage gap (not yet tested through the matrix, 9 route families, 20 routes): `agency/subaccounts` (needs an agency and a Super Admin), `automations/dead-letters`, `commerce/mandates`, `compliance/subprocessors`, `demo/proof-tenants`, `exports`, `payment-methods` (stored on the tenant record), `push/subscriptions`, `recordings`. Each needs its own targeted test with the right seed. Until then, those routes rely on the in-code scoping, not on a test.

Other changes in this step:
- `tests/test_workspace_visibility_api.py`: the stale comment ("Pages have no POST route") is removed. The test now creates the page through `POST /api/v1/pages`.
- Test count is now 966; README facts block regenerated.

Decisions on the remaining open items (research first, build what is safe to build now):
- **Ads and social connections, OAuth:** no build yet. Google Ads and Meta require the owner's developer accounts, brand verification and app review (see sources in `MARKETING-CONNECTIONS-PLAN.md`). Building without them would produce fake "connected" states, which the honesty fixes (section 3 of doc 56) forbid.
- **Neon cleanup:** no action. Decision: take a snapshot of the production root branch first, list branches read-only, and delete only preview branches after the owner names each one. Nothing is deleted without that instruction.
- **Demo login:** unchanged (section 7).
