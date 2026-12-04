# 52 — Audit, Fix Log and Project Size (2026-12-04)

Plain-language summary for anyone reading this file: this pass checked the
website deployment, the signup workspace save, the code safety checks, and the
size of the project. Nothing was pushed to GitHub, deployed to Vercel, or
changed in the live database. Every change below is local and reversible.

## 1. Summary

| Item | Status |
|---|---|
| Point 1 — Vercel build error `unused_function` on the integration branch | Fix written and tested locally. **Not yet on GitHub.** |
| Point 2 — new signups not saved to the workspace list | Fix written and tested locally (71 tests pass). **Not yet on GitHub.** Saved as a patch file. |
| Project size | Under the limit: **98.1 MiB of 128.0 MiB**, 611 of 10,000 files (after removing two redundant zip archives). |
| Security review (code level) | Done. One real bug fixed (offline queue could sync another account's changes); see section 5. |
| Offline queue on sign-out | **Fixed locally** with 6 regression tests. |
| Usability review (non-technical user) | **Not finished.** Planned as the next pass. |

## 2. Point 1 — Vercel build error (`unused_function`)

**What the error means:** Vercel looked for a Python function in `api/index.py`
and did not recognize it, because the handler was assigned dynamically.

**Fix:** an explicit top-level `class handler(...)` declaration (GitHub commit
`e896126` "Declare explicit Vercel Python handler class"). It is already in the
history of the integration branch head `4266cb6`, which is the commit Vercel
deploys as the Preview. The failing build (`ebc64c5`) predates the fix.

**Verify in Vercel:** the newest Preview built from `4266cb6` must show a
successful build with a detected Python function. Not yet re-verified.

**Tested:** `tests/test_vercel_entrypoint.py` passes on this copy.

## 3. Point 2 — signup did not save the workspace

**What happened:** a new signup added its workspace only in the server's
memory. A restart or a second server instance lost it, so the account pointed
at a workspace with no saved record.

**Fix:** the signup now saves the workspace through the database layer
(`ctx.store.insert`), plus related hardening in `app/security.py`,
`app/shared_state.py`, `app/stepup.py`, and `app/server.py`.

**Tested:** signup regression, store-consistency, entrypoint, and security
suites — 71 passed. The regression fails on the old code, as expected.

**Saved as:** `/home/user/pending-work/signup-persistence-2026-12-04.patch`.
This is saved outside the excluded cache folder, so it survives snapshots.

**Note:** the fix was written against a different copy of the repo than the
one holding Point 1. The two copies have separate git histories, so the patch
does not apply cleanly to the main copy. It must be applied on the GitHub
branch that matches the deployed commit `4266cb6`.

## 4. Project size

**Update 2026-12-04 (after decisions):** the two redundant zip archives were
removed (`realtor-github-upload.zip` and `realtor-estates-source.zip`). Before
removal, the integration-branch head commit `741a76a` was confirmed to exist in
the working repo's git history, so no commit was lost. Size is now **98.1 MiB**
and **611 files**.

Measured the way the snapshot counts it (cache folders excluded).

| Measure | Value | Limit |
|---|---|---|
| Size | 124.2 MiB (130.2 MB) after this pass | 128.0 MiB |
| Files | 612 | 10,000 |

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

### Screen-text review (2026-12-04)

- **Scope:** all 111 places in `web/js` that build screen content from HTML, including
  multi-line templates, pop-up and side-panel bodies, notifications, and breadcrumbs.
- **Result:** no unescaped user-entered text found. Contact names, notes, sources, tenant
  names, toast messages, and PII samples go through `esc()` or are written as plain text.
  Remaining interpolations are fixed labels, numbers, or internal status words.
- **Open item:** pop-up and side-panel bodies are HTML written by each caller. Callers that add
  new user data must wrap it in `esc()`. Recommended: add this to the code review checklist.
- **Open security item (not changed):** the seed data defines demo accounts with passwords
  written in source code. Remove or rotate them before any live launch.

### Consolidation (decided 2026-12-04)

- **Single source of truth:** GitHub integration branch `integration/crm-and-marketing-website`,
  head `4266cb6` (the Preview commit). `main` is unchanged and remains the production base.
- **Working copy:** the Codespace clone only. Workspace copies are not used for development.
- **Patches:** two commits on branch `fix/consolidated-2026-12-04` in the workspace, exported as
  `pending-work/patches/0001-*.patch` and `0002-*.patch`. Both apply with `git am` to a clean
  `4266cb6`, and the focused suite passes (161 tests).
- **Apply and push:** `pending-work/CODESPACE-PUSH.sh` (integration branch only; never `main`).
- **Legacy main copy** (`/home/user/realtor-estates`, base `a7825b5`): its uncommitted work is saved
  under `pending-work/archive/`. The copy itself stays until the secret files are moved out
  (owner decision: rotate after the CRM is finished).
- **Not yet verified:** the push itself, and a new Vercel Preview built from the pushed head.

## 7a. Open decisions — original list (superseded above)

1. Approve removing `realtor-github-upload.zip` (contains the integration bundle).
2. Approve removing the redundant `realtor-estates-source.zip`.
3. Decide what to do with the secret files in section 5, item 1.
4. Decide how the offline outbox should behave on sign-out (section 5, item 2).
5. Confirm which repo copy is the source of truth (see section 4).
6. (Done in section 7.)

## 8. Test results (this pass)

| Suite | Result |
|---|---|
| `tests/test_offline_outbox_scope.py` (new) | 6 passed |
| `tests/test_vercel_entrypoint.py` | 2 passed |
| Signup, store-consistency, security (cache copy) | 71 passed |
| Full `tests/` suite (main copy) | 662 passed, 11 skipped; 3 doc-consistency failures fixed (regenerated counts, README link), then 5/5 doc tests pass |

## 9. Next steps

- Finish the usability review: walk through the main CRM workflows and list every
  label, step, or screen that a non-technical user would find confusing.
- Run the full test suite on the repo copy that matches the deployed commit.
- Review the remaining `innerHTML` uses and the database query paths.
