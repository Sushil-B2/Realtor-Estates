# 58 — Account, password, two-step sign-in and profile (2026-12-15)

Scope: password rules for new accounts, the password change, the My account profile, the
two-step sign-in set-up screens, the reset scope for managers, the cancel-reset action, and the
rename of the role "admin" to "manager". This document is append-only. It does not change
docs 13, 14, 35, 47, 51, 53 or 57.

Status when written: built and tested in the working tree on `release` (not committed, not
deployed). The browser pass on the new screens is not yet recorded here.

## 1. Password rules

| Where | Rule |
|---|---|
| New account (sign-up), reset, temporary password, password change | At least 15 characters (code points, as counted by the browser). No more than 1,024. Not containing the email address or its local part (4+ characters). Not on the common or leaked list. Not one or two characters repeated. |
| Sign-in | No client-side length floor. Existing accounts keep working, including the demo password `Demo@12345!`. |
| Demo seed | Created with `hash_password(..., legacy_seed=True)` (floor 8). Only the seed does this. |
| Stored passwords | Never truncated. An input over 1,024 characters is refused, not shortened. |

The rules follow NIST SP 800-63B-4 §3.1.1.1–3.1.1.2 (15 characters for a password used alone,
no composition rules, no truncation, a blocklist check, and the reason given to the user).
The server rules are `password_problems` and `password_message` in `app/security.py`. The
browser list is `PW_BLOCKLIST` in `web/js/account.js`. A test fails if the two lists differ.

The checklist on sign-up and reset shows one line per rule. A line is neutral before the user
types, green when met, and red when not met after a submit attempt. Each line has an icon and
a screen-reader word, so colour is not the only cue. Errors name the rule that failed, for
example "Still needed: not your email address or part of it".

Sub-account admin passwords (`app/agency_growth_suite.py`) and superadmin set-up
(`app/superadmin_setup.py`) now use the same rule function. Both used to check length only.
The sub-account password is no longer trimmed, because sign-in does not trim either.

## 2. Change password

`POST /api/v1/auth/password/change` takes `current_password` and `new_password`.

- The current password must be right (`CURRENT_PASSWORD_WRONG`, 401).
- The new password must meet §1 (`WEAK_PASSWORD`, 422) and must differ from the current one
  (`PASSWORD_UNCHANGED`, 422).
- On success, other signed-in sessions for the account end. The response reports how many.
- Limit: 6 attempts per 15 minutes per account (`password_change` bucket).

## 3. My account

- `GET /api/v1/auth/me` returns `job_title`.
- `PATCH /api/v1/auth/me/profile` changes `name` (required, 80 characters) and `job_title`
  (optional, 80 characters). It cannot change the email, role or workspace. Those stay with an
  owner.
- The My account page shows the profile first, with an Edit button, then the sign-in and
  security rows: change password, and two-step sign-in on or off.

## 4. Reset links for members

- A member may request their own reset link (unchanged).
- An owner may send a reset link to any member except themselves (self-service is the sign-in
  help page). A manager may send a reset link only to agents and viewers: never to an owner and
  never to another manager. Cross-workspace targets are not found. The link itself never reaches
  the sender. The same rule applies to cancelling a link.
- `POST /api/v1/tenant/users/{uid}/cancel-reset` cancels an outstanding reset link for a member.
  Owners and managers may use it, but not on an owner's link. It returns `cancelled: true`
  when a link was pending, and `false` when none was.
- The team table shows "Cancel reset link" beside "Send reset link".

## 5. "Admin" becomes "manager"

The user decided this on 2026-12-15. `LEGACY_ROLE_MAP` maps stored `admin` to `manager`. The
proof seed uses `manager`. The scope string `admin` in `app/ai_governance.py` is not a role and
is not renamed.

## 6. Two-step sign-in set-up

The old one-screen dialog is replaced by a three-step flow:

1. **Get the app.** Names the apps that work. Shows the account name and the setup key, with a
   copy button. Offers an "open in your authenticator app" link for a phone.
2. **Enter the code.** Six boxes. Typing moves forward, Backspace moves back, paste fills all
   six, and the sixth digit submits. The code is checked before the set-up is saved.
3. **Save recovery codes.** Ten codes, each used once. Copy, and download as text. "Done" stays
   disabled until the user ticks "I have saved these codes somewhere safe."

The sign-in second step uses the same six boxes.

Issuer: `ISSUER` in `app/totp.py` is now `Realtor Estates` (it was `Sell.Do`). The URI encodes
the space as `%20`, not `+`.

**QR code (added 2026-12-15).** Step 1 shows a QR code for the `otpauth` URI. The server draws it
as an inline SVG (`app/qr.py`, standard library only; byte mode, level M, versions 1–10). The
enrol response carries it as `qr_svg`, so the browser needs no QR library, and the SVG holds no
script, no external reference and no secret text. The setup key stays visible beneath it for manual
entry. Checks: every test text from 1 to 213 bytes decodes back to the exact input with an
independent decoder (`zxing-cpp`, sandbox only). Texts longer than version 10 raise an error.

## 7. Verification

- `tests/test_account_password_profile_mfa_ux.py`: 36 test cases covering §1–§6, including the QR golden output and the reset scope.
- `tests/test_account_recovery.py`: the manager-reset test now follows §4.
- `tests/test_mfa.py`: the issuer and URI encoding follow §6.

## 8. Versions

`web/index.html` and `web/sw.js` move to 1.45.0 (`VERSION` and `ASSET_V`), so the browser
fetches the new scripts and the service worker replaces the old cache. `account.js` is
precached with the same version.
