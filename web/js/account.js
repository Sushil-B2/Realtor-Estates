/* Account UI (docs/58): password checklist, six-box code input, two-step sign-in set-up,
   password change and the My account profile. Loaded after core.js and views-platform.js.

   The password rules mirror app/security.py (password_problems). A test compares the
   blocklist below with the server list, so the two cannot drift apart silently.
   Icons are from the Lucide set already in core.js (ISC licence, see the note there). */

const PW_MIN = 15;
const PW_BLOCKLIST = new Set([
  'passwordpassword', 'password1234', 'password12345', '123456789012345',
  '1234567890123456', '12345678901234567890', 'qwertyuiopasdfg', 'qwertyuiop1234',
  'iloveyouiloveyou', 'letmeinletmein', 'letmein1234567', 'welcomewelcome',
  'welcome1234567', 'abcdefghijklmnop', 'correcthorsebatterystaple', 'trustno1trustno1',
  'monkeymonkeymonkey', 'changemechangeme', 'realestateagent', 'realestate1234',
  'realtorestates1', 'propertydealer', 'qazwsxedcrfvtgb', '1q2w3e4r5t6y7u8i',
  'passw0rdpassw0rd', 'hello123hello123', 'superman12345678', 'administrator123',
]);
const PW_RULE_TEXT = {
  length: 'At least 15 characters',
  email: 'Not your email address or part of it',
  common: 'Not a commonly used or leaked password',
  repeated: 'Not one or two characters repeated',
};

/* Each rule with its result. `applicable` is false when a rule cannot be checked on this
   page (for example the email rule on the reset page, where the email is not known). */
function pwRules(pw, email) {
  const v = String(pw || '');
  const cps = [...v].length;
  const addr = String(email || '').trim().toLowerCase();
  const local = addr.split('@')[0] || '';
  const low = v.toLowerCase();
  const emailHit = !!addr && (low.includes(addr) || (local.length >= 4 && low.includes(local)));
  return [
    { id: 'length', ok: cps >= PW_MIN, applicable: true, count: `${Math.min(cps, PW_MIN)} of ${PW_MIN}` },
    { id: 'email', ok: !emailHit, applicable: !!addr },
    { id: 'common', ok: !PW_BLOCKLIST.has(low), applicable: true },
    { id: 'repeated', ok: !(v.length > 0 && new Set([...v]).size < 3), applicable: true },
  ];
}

function pwUnmet(pw, email) {
  return pwRules(pw, email).filter((r) => r.applicable && !r.ok);
}

/* The checklist. Before anything is typed every line is neutral; after that each line is
   green when met and red when not. Colour is never the only cue: each line has an icon and
   a screen-reader word. */
function pwChecklistHtml(id, { withEmail = true } = {}) {
  return `<div class="pw-rules" id="${id}" data-with-email="${withEmail ? '1' : '0'}">
    <p class="pw-rules-title">Your password must have:</p>
    <ul class="pw-rules-list" aria-label="Password rules">${pwRowsHtml('', '', withEmail, false)}</ul>
    <p class="pw-summary" aria-live="polite"></p>
  </div>`;
}

function pwRowsHtml(pw, email, withEmail, touched) {
  return pwRules(pw, email)
    .filter((r) => r.id !== 'email' || withEmail)
    .map((r) => {
      let state = 'idle';
      if (touched || pw) state = !r.applicable ? 'idle' : (r.ok ? 'ok' : 'bad');
      const word = state === 'ok' ? 'Met' : state === 'bad' ? 'Not met' : 'Not checked yet';
      const mark = state === 'ok' ? icon('check', 'pw-icon') : state === 'bad' ? icon('x', 'pw-icon') : '<span class="pw-dot" aria-hidden="true"></span>';
      const count = r.id === 'length' && pw ? ` <span class="pw-count">${esc(r.count)}</span>` : '';
      return `<li class="pw-rule is-${state}" data-rule="${r.id}">
        <span class="pw-mark" aria-hidden="true">${mark}</span>
        <span class="pw-text">${esc(PW_RULE_TEXT[r.id])}${count}</span>
        <span class="sr-only">${word}.</span></li>`;
    }).join('');
}

/* Wire a password field to its checklist. `getEmail` returns the address to check against
   (or '' when unknown). `form._pwSubmitted` turns the neutral lines into met/not-met after
   a submit attempt, even if the field is still empty. */
function pwBind(form, { pwId, rulesId, getEmail = () => '' }) {
  const input = form.querySelector('#' + pwId);
  const box = form.querySelector('#' + rulesId);
  if (!input || !box) return;
  const withEmail = box.dataset.withEmail === '1';
  const paint = () => {
    const pw = input.value;
    const email = getEmail();
    box.querySelector('.pw-rules-list').innerHTML = pwRowsHtml(pw, email, withEmail, !!form._pwSubmitted);
    // Count every line on screen, so the total matches what the user sees. A rule that
    // cannot be checked yet (the email rule before an email is typed) is said in words.
    const shown = pwRules(pw, email).filter((r) => withEmail || r.id !== 'email');
    const met = shown.filter((r) => r.ok && r.applicable).length;
    const waiting = withEmail && !String(email || '').trim();
    const summary = box.querySelector('.pw-summary');
    summary.textContent = pw || form._pwSubmitted
      ? `${met} of ${shown.length} rules met${waiting && pw ? '. The email rule is checked once you type your email address.' : ''}`
      : '';
  };
  form._pwPaint = paint;
  input.addEventListener('input', paint);
  // The email rule depends on the email field too, so it must re-check when the email changes
  // (a user may type the password first).
  const emailField = form.querySelector('input[name="email"]');
  if (emailField && withEmail) emailField.addEventListener('input', paint);
  paint();
}

/* Six boxes for a one-time code. The hidden field carries the joined value, so the form
   reads it like any other input. Typing advances, Backspace goes back, paste fills all six,
   and a full code fires `otp-complete` (the form then submits itself). */
function otpHtml(name, label) {
  const boxes = [0, 1, 2, 3, 4, 5].map((i) => `<input class="otp-box" type="text" inputmode="numeric"
      autocomplete="${i === 0 ? 'one-time-code' : 'off'}" maxlength="1" aria-label="Digit ${i + 1} of 6" data-otp-box="${i}">`).join('');
  return `<div class="otp" data-otp="${esc(name)}" role="group" aria-label="${esc(label)}">${boxes}<input type="hidden" name="${esc(name)}" value=""></div>`;
}

function otpBind(root) {
  (root || document).querySelectorAll('[data-otp]').forEach((group) => {
    const boxes = [...group.querySelectorAll('[data-otp-box]')];
    const hidden = group.querySelector('input[type=hidden]');
    const sync = () => {
      hidden.value = boxes.map((b) => b.value).join('');
      if (hidden.value.length === 6) group.dispatchEvent(new CustomEvent('otp-complete', { bubbles: true }));
    };
    const fill = (digits, from) => {
      let k = from;
      for (const ch of digits) { if (k > 5) break; boxes[k].value = ch; k += 1; }
      sync();
      boxes[Math.min(k, 5)].focus();
    };
    boxes.forEach((box, i) => {
      box.addEventListener('input', () => {
        const d = box.value.replace(/\D/g, '');
        if (d.length > 1) { fill(d, i); return; }
        box.value = d;
        sync();
        if (d && i < 5) boxes[i + 1].focus();
      });
      box.addEventListener('keydown', (e) => {
        if (e.key === 'Backspace' && !box.value && i > 0) {
          boxes[i - 1].value = ''; boxes[i - 1].focus(); sync(); e.preventDefault();
        } else if (e.key === 'ArrowLeft' && i > 0) { boxes[i - 1].focus(); e.preventDefault(); }
        else if (e.key === 'ArrowRight' && i < 5) { boxes[i + 1].focus(); e.preventDefault(); }
      });
      box.addEventListener('paste', (e) => {
        const text = ((e.clipboardData || window.clipboardData).getData('text') || '').replace(/\D/g, '');
        if (text) { e.preventDefault(); fill(text, i); }
      });
    });
    group.addEventListener('otp-complete', () => {
      const form = group.closest('form');
      if (form && !form.dataset.busy) form.requestSubmit();
    });
  });
}

function otpClear(form) {
  form.querySelectorAll('[data-otp-box]').forEach((b) => { b.value = ''; });
  const first = form.querySelector('[data-otp-box="0"]');
  if (first) first.focus();
  const h = form.querySelector('input[type=hidden]'); if (h) h.value = '';
}

/* ---------------------------- profile & security ---------------------------- */

function accountInitials(name) {
  const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
  return ((parts[0] || '?')[0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

function accountProfileViewHtml(me) {
  const u = me.user;
  const title = u.job_title ? `<p class="muted small" style="margin:2px 0 0">${esc(u.job_title)}</p>` : '<p class="muted small" style="margin:2px 0 0">Add your job title</p>';
  return `<div class="profile-head">
      <span class="avatar" aria-hidden="true">${esc(accountInitials(u.name))}</span>
      <div style="min-width:0">
        <h2 style="margin:0">${esc(u.name)}</h2>
        ${title}
        <p class="small mono" style="margin:4px 0 0;word-break:break-all">${esc(u.email)}</p>
      </div>
    </div>
    <dl class="kv" style="margin-top:14px">
      <dt>Role</dt><dd>${esc(ROLE_NAMES[u.role] || u.role)}</dd>
      <dt>Business</dt><dd>${esc(me.tenant.name)}</dd>
    </dl>
    <div class="row wrap" style="margin-top:12px">
      <button class="btn sm" data-act="profile-edit">${icon('user')}Edit name and title</button>
    </div>
    <p class="xs muted" style="margin:10px 0 0">Your email is the address you sign in with. An owner changes it.</p>`;
}

function accountProfileEditHtml(me) {
  return `<form data-form="profile" novalidate>
    <div class="field"><label for="pf-name">Full name</label>
      <input class="input" id="pf-name" name="name" required maxlength="80" autocomplete="name" value="${esc(me.user.name)}" aria-describedby="pf-name-msg">
      <div class="field-msg" id="pf-name-msg" data-msg="name"></div></div>
    <div class="field"><label for="pf-title">Job title <span class="muted">(optional)</span></label>
      <input class="input" id="pf-title" name="job_title" maxlength="80" autocomplete="organization-title" value="${esc(me.user.job_title || '')}" placeholder="Sales manager">
      <div class="field-msg" id="pf-title-msg" data-msg="job_title"></div></div>
    <div class="form-summary" data-msg="summary" role="alert" hidden></div>
    <div class="row wrap">
      <button class="btn primary" type="submit">Save changes</button>
      <button class="btn ghost" type="button" data-act="profile-cancel">Cancel</button>
    </div>
  </form>`;
}

function accountSecurityRowsHtml(me) {
  const on = !!me.user.mfa_enrolled;
  return `<div class="acct-row">
      <div><div class="b">Password</div><div class="muted small">Used with your email to sign in. Changing it signs out your other devices.</div></div>
      <button class="btn sm" data-act="password-change">${icon('key')}Change password</button>
    </div>
    <div class="acct-row">
      <div><div class="b">Two-step sign-in</div>
        <div class="muted small">${on ? 'A code from your authenticator app is needed after your password.' : 'Add a code from an authenticator app after your password, so a stolen password is not enough.'}</div>
        <div style="margin-top:6px"><span class="chip ${on ? 'green' : 'amber'} xs">${on ? 'On' : 'Off'}</span></div></div>
      ${on
        ? '<button class="btn sm" data-act="mfa-regenerate">New recovery codes</button>'
        : '<button class="btn sm primary" data-act="mfa-enrol">Turn on</button>'}
    </div>`;
}

function accountProfileSectionHtml(me) {
  return `<section class="card card-pad" id="acct-profile" aria-labelledby="acct-profile-h">
    <h2 id="acct-profile-h" class="sr-only">Your profile and sign-in</h2>
    <div id="acct-profile-body">${accountProfileViewHtml(me)}</div>
    <div class="acct-section-title">Sign-in and security</div>
    ${accountSecurityRowsHtml(me)}
  </section>`;
}

RE.actions['profile-edit'] = () => {
  const me = RE.state.me; if (!me) return;
  const body = document.getElementById('acct-profile-body'); if (!body) return;
  body.innerHTML = accountProfileEditHtml(me);
  body.querySelector('#pf-name')?.focus();
};

RE.actions['profile-cancel'] = () => {
  const me = RE.state.me; const body = document.getElementById('acct-profile-body');
  if (me && body) body.innerHTML = accountProfileViewHtml(me);
};

RE.actions['form:profile'] = async (payload, form) => {
  const name = String(payload.name || '').trim();
  const title = String(payload.job_title || '').trim();
  const nameMsg = form.querySelector('[data-msg="name"]');
  if (!name) { nameMsg.textContent = 'Type your full name.'; form.querySelector('#pf-name').focus(); return; }
  nameMsg.textContent = '';
  form.dataset.busy = '1';
  try {
    await api('/api/v1/auth/me/profile', { method: 'PATCH', body: { name, job_title: title } });
    toast('Your profile is saved.', 'ok');
    await route({ force: true });
  } catch (err) {
    const sum = form.querySelector('[data-msg="summary"]');
    sum.textContent = err.message || 'We could not save your profile. Try again.';
    sum.hidden = false;
  } finally { delete form.dataset.busy; }
};

/* ------------------------------ password change ----------------------------- */

RE.actions['password-change'] = () => {
  const email = (RE.state.me && RE.state.me.user && RE.state.me.user.email) || '';
  modal({
    title: 'Change your password',
    body: `<form data-form="pw-change" novalidate>
      <div class="field"><label for="pwc-cur">Current password</label>
        <div class="pw-wrap"><input class="input" id="pwc-cur" name="current_password" type="password" required autocomplete="current-password" aria-describedby="pwc-cur-msg">
          <button type="button" class="pw-toggle" data-act="toggle-pw" aria-label="Show password">${icon('eye')}</button></div>
        <div class="field-msg" id="pwc-cur-msg" data-msg="current_password"></div></div>
      <div class="field"><label for="pwc-new">New password</label>
        <div class="pw-wrap"><input class="input" id="pwc-new" name="new_password" type="password" required autocomplete="new-password" maxlength="1024" aria-describedby="pwc-rules pwc-new-msg">
          <button type="button" class="pw-toggle" data-act="toggle-pw" aria-label="Show password">${icon('eye')}</button></div>
        <div class="field-msg" id="pwc-new-msg" data-msg="new_password"></div></div>
      ${pwChecklistHtml('pwc-rules', { withEmail: true })}
      <div class="form-summary" data-msg="summary" role="alert" hidden></div>
      <div class="wiz-foot">
        <button type="button" class="btn ghost" data-act="close-modal">Cancel</button>
        <button class="btn primary" type="submit">Change password</button>
      </div>
    </form>`,
  });
  const form = document.querySelector('#modal form[data-form="pw-change"]');
  if (form) pwBind(form, { pwId: 'pwc-new', rulesId: 'pwc-rules', getEmail: () => email });
};

RE.actions['form:pw-change'] = async (payload, form) => {
  const email = (RE.state.me && RE.state.me.user && RE.state.me.user.email) || '';
  const sum = form.querySelector('[data-msg="summary"]');
  const field = (name, text) => { const el = form.querySelector(`[data-msg="${name}"]`); if (el) el.textContent = text || ''; };
  field('current_password', ''); field('new_password', ''); sum.hidden = true;
  form._pwSubmitted = true;
  let ok = true;
  if (!payload.current_password) { field('current_password', 'Type your current password.'); ok = false; }
  const unmet = pwUnmet(payload.new_password, email);
  if (unmet.length) {
    field('new_password', 'Still needed: ' + unmet.map((r) => PW_RULE_TEXT[r.id].toLowerCase()).join('; ') + '.');
    ok = false;
  }
  if (form._pwPaint) form._pwPaint();
  if (!ok) { form.querySelector('[aria-invalid], #pwc-cur, #pwc-new')?.focus(); return; }
  form.dataset.busy = '1';
  try {
    const res = await api('/api/v1/auth/password/change', {
      method: 'POST', body: { current_password: payload.current_password, new_password: payload.new_password }, silent: true,
    });
    closeModal();
    toast(res.other_sessions_ended ? `Password changed. ${res.other_sessions_ended} other device(s) signed out.` : 'Password changed.', 'ok');
  } catch (err) {
    if (err.code === 'CURRENT_PASSWORD_WRONG') field('current_password', err.message);
    else if (err.code === 'PASSWORD_UNCHANGED') field('new_password', err.message);
    else if (err.code === 'WEAK_PASSWORD') field('new_password', err.message);
    else { sum.textContent = err.message || 'We could not change your password. Try again in a few minutes.'; sum.hidden = false; }
    const firstBad = [['current_password', 'pwc-cur'], ['new_password', 'pwc-new']]
      .find(([name]) => form.querySelector(`[data-msg="${name}"]:not(:empty)`));
    if (firstBad) form.querySelector('#' + firstBad[1])?.focus();
  } finally { delete form.dataset.busy; }
};

/* ------------------------- two-step sign-in set-up -------------------------- */

const MFA_STEPS = ['Get the app', 'Enter the code', 'Save recovery codes'];

function mfaGroupKey(secret) {
  return String(secret || '').replace(/(.{4})(?=.)/g, '$1 ');
}

RE.actions['mfa-enrol'] = async () => {
  try {
    const res = await api('/api/v1/auth/mfa/enrol', { method: 'POST', body: {} });
    RE.state.mfaWiz = {
      step: 1,
      secret: res.secret,
      uri: res.otpauth_uri,
      qr: res.qr_svg || '',
      codes: res.recovery_codes || [],
      email: (RE.state.me && RE.state.me.user && RE.state.me.user.email) || '',
      replaced: !!res.replaced_pending,
    };
    modal({ title: 'Turn on two-step sign-in', body: '<div id="mfa-wiz"></div>' });
    mfaWizRender();
  } catch (err) { toast(err.message, 'err'); }
};

function mfaWizRender() {
  const w = RE.state.mfaWiz;
  const host = document.getElementById('mfa-wiz');
  if (!w || !host) return;
  const bar = `<ol class="wiz-steps" aria-label="Setup progress">${MFA_STEPS.map((t, i) => {
      const n = i + 1;
      const cls = n < w.step ? 'done' : n === w.step ? 'current' : '';
      return `<li class="${cls}"${n === w.step ? ' aria-current="step"' : ''}><span class="wiz-num" aria-hidden="true">${n < w.step ? icon('check') : n}</span><span>${esc(t)}</span></li>`;
    }).join('')}</ol><p class="xs muted" style="margin:6px 0 4px">Step ${w.step} of 3</p>`;
  let body = '';
  if (w.step === 1) {
    body = `<h3 tabindex="-1">Add Realtor Estates to your authenticator app</h3>
      <p class="small">Use any app that makes 6-digit codes, such as Google Authenticator, Microsoft Authenticator, 1Password or Authy.</p>
      <ol class="wiz-list small">
        <li>In the app, choose <b>Add account</b> (or the <b>+</b> sign).</li>
        <li>Choose <b>Enter a setup key</b>.</li>
        <li>Type the account name and the key below.</li>
      </ol>
      ${w.qr ? `<figure class="qr-wrap">
        <div class="qr">${w.qr}</div>
        <figcaption class="small">Point your phone's camera at this code, or use <b>Scan a QR code</b> in your app.</figcaption>
      </figure>
      <p class="xs muted" style="text-align:center;margin:0 0 8px">Can't scan it? Type the setup key below instead.</p>` : ''}
      <div class="setup-key">
        <div><div class="xs muted">Account</div><div class="small">Realtor Estates · ${esc(w.email)}</div></div>
        <div><div class="xs muted">Setup key</div><code class="mono setup-key-text">${esc(mfaGroupKey(w.secret))}</code></div>
        <button class="btn sm" type="button" data-act="copy-text" data-text="${esc(w.secret)}">${icon('copy')}Copy key</button>
      </div>
      <p class="xs muted" style="margin:10px 0 0">On this phone? <a href="${esc(w.uri)}">Open it in your authenticator app</a>.</p>
      ${w.replaced ? '<p class="small" style="color:var(--danger);margin-top:8px">An earlier setup key was replaced. Only the key shown here will work now.</p>' : ''}
      <div class="wiz-foot"><button class="btn ghost" type="button" data-act="close-modal">Cancel</button>
        <button class="btn primary" type="button" data-act="mfa-wiz-go" data-step="2">I have added it</button></div>`;
  } else if (w.step === 2) {
    body = `<h3 tabindex="-1">Enter the 6-digit code</h3>
      <p class="small">Type the code your app shows for Realtor Estates. It changes every 30 seconds. If it is about to change, wait for the new one.</p>
      <form data-form="mfa-verify" novalidate>
        ${otpHtml('code', '6-digit code from your authenticator app')}
        <div class="field-msg" id="mfa-verify-msg" role="alert"></div>
        <div class="wiz-foot"><button class="btn ghost" type="button" data-act="mfa-wiz-go" data-step="1">Back</button>
          <button class="btn primary" type="submit">Verify and continue</button></div>
      </form>`;
  } else {
    body = `<h3 tabindex="-1">Save your recovery codes</h3>
      <p class="small">If you lose your phone, use one of these codes to sign in. Each code works once. We show them only now, so save them before you finish.</p>
      <ul class="code-grid" aria-label="Recovery codes">${w.codes.map((c) => `<li><code class="mono">${esc(c)}</code></li>`).join('')}</ul>
      <div class="row wrap" style="margin-top:10px">
        <button class="btn sm" type="button" data-act="copy-text" data-text="${esc(w.codes.join('\n'))}">${icon('copy')}Copy all</button>
        <button class="btn sm" type="button" data-act="codes-download">${icon('download')}Download .txt</button>
      </div>
      <label class="check-row" style="margin-top:14px"><input type="checkbox" id="codes-saved"> <span>I have saved these codes somewhere safe.</span></label>
      <div class="wiz-foot"><button class="btn primary" type="button" data-act="mfa-done" id="mfa-done" disabled>Done</button></div>`;
  }
  host.innerHTML = bar + body;
  otpBind(host);
  host.querySelector('h3')?.focus();
  host.querySelector('#codes-saved')?.addEventListener('change', (e) => {
    const done = host.querySelector('#mfa-done'); if (done) done.disabled = !e.target.checked;
  });
}

RE.actions['mfa-wiz-go'] = (el) => {
  const w = RE.state.mfaWiz; if (!w) return;
  w.step = Number(el.dataset.step) || 1;
  mfaWizRender();
};

RE.actions['form:mfa-verify'] = async (payload, form) => {
  const code = String(payload.code || '');
  const msg = form.querySelector('#mfa-verify-msg');
  if (!/^\d{6}$/.test(code)) {
    msg.textContent = 'Type all six digits from your app.';
    form.querySelector('[data-otp-box]:not([value])')?.focus?.();
    return;
  }
  msg.textContent = '';
  form.dataset.busy = '1';
  try {
    await api('/api/v1/auth/mfa/verify', { method: 'POST', body: { code }, silent: true });
    RE.state.mfaWiz.step = 3;
    mfaWizRender();
  } catch (err) {
    msg.textContent = err.code === 'MFA_NOT_STARTED'
      ? 'The setup expired. Close this window and start again.'
      : 'That code is not right. Wait for the next code in your app, then type it again.';
    otpClear(form);
  } finally { delete form.dataset.busy; }
};

RE.actions['codes-download'] = () => {
  const w = RE.state.mfaWiz; if (!w) return;
  const text = 'Realtor Estates recovery codes\nKeep these somewhere safe. Each code works once.\n\n' + w.codes.join('\n') + '\n';
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
  const a = document.createElement('a');
  a.href = url; a.download = 'realtor-estates-recovery-codes.txt';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

RE.actions['mfa-done'] = () => {
  RE.state.mfaWiz = null;
  closeModal();
  toast('Two-step sign-in is on. The next sign-in will ask for a code.', 'ok');
  route({ force: true });
};

/* Team table: cancel a reset link that was sent to a member (docs/58 §4). */
RE.actions['cancel-member-reset'] = async (el) => {
  el.disabled = true;
  try {
    const res = await api(`/api/v1/tenant/users/${encodeURIComponent(el.dataset.id)}/cancel-reset`, { method: 'POST', body: {}, silent: true });
    toast(res.message, res.cancelled ? 'ok' : '');
  } catch (err) {
    toast((err && err.message) || 'We could not cancel the reset link. Try again in a few minutes.', 'err');
  } finally { el.disabled = false; }
};
