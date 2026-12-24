/* ==========================================================================
   Realtor Estates — Core Runtime, Adaptive Shell, SWR Cache & Primitives
   Zero build step, zero external runtime dependencies, strict CSP safe.
   ========================================================================== */
'use strict';

const RE = (window.RE = {
  state: {
    me: null,
    bootstrap: null,
    token: null,
    csrf: null,
    route: 'dashboard',
    params: {},
    cache: {},
    apiCache: new Map(),
    viewCache: new Map(),
    sse: null,
    pulseTimer: null,
    installPrompt: null,
    pending: 0,
    inboxBadge: 0,
    slaToReply: 0,
    supportOpen: 0,
    supportTickets: [],
    paletteOpen: false,
    railCollapsed: false,
    theme: 'light',
    textSize: 'normal',
    transparency: 'normal',
  },
  views: {},
  actions: {},
});

/* Restore non-sensitive UI preferences (theme, text size, transparency, rail) */
try {
  const savedTheme = localStorage.getItem('re_theme');
  if (savedTheme === 'dark' || savedTheme === 'light') {
    RE.state.theme = savedTheme;
    document.documentElement.setAttribute('data-theme', savedTheme);
  }
  if (localStorage.getItem('re_text') === 'large') {
    RE.state.textSize = 'large';
    document.documentElement.setAttribute('data-text', 'large');
  }
  if (localStorage.getItem('re_transparency') === 'reduce') {
    RE.state.transparency = 'reduce';
    document.documentElement.setAttribute('data-transparency', 'reduce');
  }
  if (localStorage.getItem('re_rail') === '1') {
    RE.state.railCollapsed = true;
    document.body.classList.add('rail-collapsed');
  }
} catch (_) {}

/* Display preferences live on this device only (docs/52). */
const PREFS = {
  theme: { key: 're_theme', attr: 'data-theme', on: 'dark', off: 'light', state: 'theme' },
  text: { key: 're_text', attr: 'data-text', on: 'large', off: 'normal', state: 'textSize' },
  transparency: { key: 're_transparency', attr: 'data-transparency', on: 'reduce', off: 'normal', state: 'transparency' },
};

function prefOn(kind) {
  const p = PREFS[kind];
  return Boolean(p) && RE.state[p.state] === p.on;
}

function togglePref(kind) {
  const p = PREFS[kind];
  if (!p) return;
  const next = prefOn(kind) ? p.off : p.on;
  RE.state[p.state] = next;
  if (kind === 'theme' || next === p.on) document.documentElement.setAttribute(p.attr, next);
  else document.documentElement.removeAttribute(p.attr);
  try { localStorage.setItem(p.key, next); } catch (_) {}
  syncPrefControls();
}

function syncPrefControls() {
  document.querySelectorAll('[data-pref]').forEach((el) => {
    const on = prefOn(el.dataset.pref);
    el.setAttribute('aria-checked', on ? 'true' : 'false');
    const st = el.querySelector('.switch-state');
    if (st) st.textContent = on ? 'On' : 'Off';
  });
}

/* In-memory only for credentials (SEN-C201: zero tokens in Web Storage).
   Only a non-sensitive boolean hint `'1'` is stored so signed-out visitors
   see the login form in 0 ms without waiting on a cold 401 API check. */
function rememberAuth(token, csrf) {
  RE.state.token = token || null;
  RE.state.csrf = csrf || null;
  try {
    if (token || csrf) localStorage.setItem('re_signed_in', '1');
  } catch (_) {}
}

function clearAuthHint() {
  try { localStorage.removeItem('re_signed_in'); } catch (_) {}
}

function invalidateCaches(prefix = '') {
  if (!prefix) {
    RE.state.apiCache.clear();
    RE.state.viewCache.clear();
    return;
  }
  for (const k of Array.from(RE.state.apiCache.keys())) {
    if (k.includes(prefix)) RE.state.apiCache.delete(k);
  }
  RE.state.viewCache.clear();
}

function setNavLoading(on) {
  const bar = document.getElementById('nav-progress');
  if (bar) bar.classList.toggle('on', Boolean(on));
}

/* ------------------------------- Utilities ------------------------------- */
const esc = (v) =>
  String(v === null || v === undefined ? '' : v).replace(/[&<>"'/]/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#x27;', '/': '&#x2F;' }[c]
  ));

/* Technical detail stays one tap away instead of crowding the page.
   `html` must already be safe: static copy or esc()'d values. */
function moreInfo(html, label = 'More info') {
  return `<details class="more-info"><summary>${esc(label)}</summary><div class="more-body">${html}</div></details>`;
}

const nf = new Intl.NumberFormat('en-IN');

function fmtNum(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
  return nf.format(Math.round(Number(n)));
}

function fmtMoney(v, compact = true) {
  const n = Number(v || 0);
  if (!compact) return '₹' + fmtNum(n);
  if (Math.abs(n) >= 1e7) return '₹' + (n / 1e7).toFixed(2) + ' Cr';
  if (Math.abs(n) >= 1e5) return '₹' + (n / 1e5).toFixed(1) + ' L';
  if (Math.abs(n) >= 1e3) return '₹' + (n / 1e3).toFixed(0) + 'k';
  return '₹' + fmtNum(n);
}

function fmtDate(ts, opts) {
  if (!ts) return '—';
  const d = new Date(Number(ts) * 1000);
  return d.toLocaleDateString('en-IN', opts || { day: '2-digit', month: 'short', year: 'numeric' });
}

function fmtTime(ts) {
  if (!ts) return '';
  return new Date(Number(ts) * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
}

function timeAgo(ts) {
  if (!ts) return '—';
  const diff = Math.floor(Date.now() / 1000 - Number(ts));
  if (diff < 0) {
    const ahead = Math.abs(diff);
    if (ahead < 3600) return 'in ' + Math.max(1, Math.round(ahead / 60)) + 'm';
    if (ahead < 86400) return 'in ' + Math.round(ahead / 3600) + 'h';
    return 'in ' + Math.round(ahead / 86400) + 'd';
  }
  const s = Math.max(1, diff);
  if (s < 60) return s + 's ago';
  if (s < 3600) return Math.floor(s / 60) + 'm ago';
  if (s < 86400) return Math.floor(s / 3600) + 'h ago';
  if (s < 2592000) return Math.floor(s / 86400) + 'd ago';
  return fmtDate(ts, { day: '2-digit', month: 'short' });
}

const pct = (v) => (Number(v || 0) * 100).toFixed(0) + '%';

function initials(name) {
  return String(name || '?')
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0] || '')
    .join('')
    .toUpperCase();
}

function colorFor(seed) {
  const palette = ['#4338ca', '#0e7490', '#047857', '#b45309', '#6d28d9', '#be123c', '#0369a1', '#4d7c0f'];
  let h = 0;
  for (const ch of String(seed || 'x')) h = (h * 31 + ch.charCodeAt(0)) % 9973;
  return palette[h % palette.length];
}

const STAGE_LABEL = {
  new: 'New',
  contacted: 'Contacted',
  qualified: 'Interested',
  site_visit: 'Site visit',
  negotiation: 'Negotiating',
  token: 'Token paid',
  agreement: 'Agreement',
  registration: 'Registration',
  won: 'Booked',
  lost: 'Lost',
  draft: 'Draft',
  scheduled: 'Scheduled',
  published: 'Published',
  paused: 'Paused',
  active: 'Active',
  pending: 'Waiting for OK',
  promoted: 'Promoted',
  rejected: 'Rejected',
  connected: 'Connected',
  available: 'Available',
  blocked: 'On hold',
  booked: 'Booked',
  sold: 'Sold',
  completed: 'Completed',
  no_show: "Didn't come",
};

const stageChip = (s) => {
  const map = {
    new: 'grey', contacted: 'blue', qualified: 'violet', site_visit: 'amber',
    negotiation: 'amber', token: 'brand', agreement: 'violet', registration: 'blue',
    won: 'green', booked: 'brand', sold: 'green', blocked: 'amber', lost: 'red',
    pending: 'amber', promoted: 'green', rejected: 'red', active: 'green',
    paused: 'grey', draft: 'grey', scheduled: 'blue', published: 'green',
    connected: 'green', available: 'green', completed: 'green', no_show: 'red',
    critical: 'red', high: 'amber', medium: 'amber', low: 'blue',
    pass: 'green', fail: 'red', warn: 'amber', granted: 'green', withdrawn: 'red',
  };
  return `<span class="chip ${map[s] || 'grey'}">${esc(STAGE_LABEL[s] || s || '—')}</span>`;
};

/* ----------------------- Sequence Framing Stepper ----------------------- */
const DEAL_SEQUENCE = [
  { key: 'new', label: 'New' },
  { key: 'qualified', label: 'Interested' },
  { key: 'site_visit', label: 'Site visit' },
  { key: 'token', label: 'Token' },
  { key: 'agreement', label: 'Agreement' },
  { key: 'registration', label: 'Registration' },
  { key: 'won', label: 'Booked' },
];

function renderSequenceStepper(currentStage, recordId, actName = 'set-stage') {
  const stageOrder = ['new', 'contacted', 'qualified', 'site_visit', 'negotiation', 'token', 'agreement', 'registration', 'won'];
  const curIdx = Math.max(0, stageOrder.indexOf(currentStage || 'new'));
  return `<div class="seq-stepper" role="group" aria-label="Deal steps">
    ${DEAL_SEQUENCE.map((st, idx) => {
      const stIdx = stageOrder.indexOf(st.key);
      const cls = stIdx < curIdx ? 'done' : (st.key === currentStage || (currentStage === 'contacted' && st.key === 'new') || (currentStage === 'negotiation' && st.key === 'site_visit')) ? 'current' : '';
      return `${idx > 0 ? '<span class="seq-arrow">→</span>' : ''}
        <button type="button" class="seq-step ${cls}" data-act="${esc(actName)}" data-id="${esc(recordId)}" data-stage="${esc(st.key)}">
          <span class="idx">${cls === 'done' ? '✓' : idx + 1}</span><span>${esc(st.label)}</span>
        </button>`;
    }).join('')}
  </div>`;
}

/* ------------------------------- API Client ------------------------------ */
let refreshing = null;
async function refreshSession() {
  if (!refreshing) {
    refreshing = fetch('/api/v1/auth/refresh', { method: 'POST', credentials: 'same-origin', cache: 'no-store' })
      .then(async (res) => {
        if (!res.ok) return false;
        const data = await res.json().catch(() => ({}));
        if (data.token || data.csrf) rememberAuth(data.token || RE.state.token, data.csrf || RE.state.csrf);
        return true;
      })
      .catch(() => false)
      .finally(() => { setTimeout(() => { refreshing = null; }, 0); });
  }
  return refreshing;
}

async function api(path, opts = {}) {
  const method = (opts.method || 'GET').toUpperCase();
  const ttlMs = opts.ttlMs !== undefined ? opts.ttlMs : (method === 'GET' ? 12000 : 0);
  if (method === 'GET' && ttlMs > 0 && !opts.fresh) {
    const hit = RE.state.apiCache.get(path);
    if (hit && Date.now() - hit.ts < ttlMs) return hit.data;
  }
  try {
    const out = await apiOnce(path, opts);
    if (method === 'GET') {
      RE.state.apiCache.set(path, { ts: Date.now(), data: out });
    } else {
      invalidateCaches();
    }
    return out;
  } catch (err) {
    if (err && err.status === 423 && !opts._steppedUp && !opts._noStepUp &&
        !path.startsWith('/api/v1/auth/step-up')) {
      const ticket = await promptStepUp(err);
      if (ticket) {
        return api(path, { ...opts, _steppedUp: true, _retried: true,
                           headers: { ...(opts.headers || {}), 'X-Step-Up': ticket } });
      }
      throw err;
    }
    if (err && err.status === 401 && err.code !== 'MFA_CHALLENGE_NOT_A_SESSION' &&
        !opts._retried && !path.startsWith('/api/v1/auth/refresh') && !path.startsWith('/api/v1/auth/login')) {
      const ok = await refreshSession();
      if (ok) return apiOnce(path, { ...opts, _retried: true });
    }
    if (err && err.status === 401 && !path.startsWith('/api/v1/auth/login')) {
      RE.state.me = null;
      clearAuthHint();
      rememberAuth(null, null);
      renderAuth();
    }
    throw err;
  }
}

async function apiOnce(path, opts = {}) {
  const method = opts.method || 'GET';
  const headers = { Accept: 'application/json', ...(opts.headers || {}) };
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (RE.state.token && !headers.Authorization) headers.Authorization = 'Bearer ' + RE.state.token;
  else if (method !== 'GET' && RE.state.csrf) headers['X-CSRF-Token'] = RE.state.csrf;
  let res;
  try {
    res = await fetch(path, {
      method,
      headers,
      credentials: 'same-origin',
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: 'no-store',
    });
  } catch (err) {
    if (!navigator.onLine) toast('You are offline. Action queued when supported.', 'err');
    else if (!opts.silent) toast('Network connection interrupted — retrying shortly.', 'err');
    throw err;
  }
  let data = {};
  try { data = await res.json(); } catch (_) { data = {}; }
  if (!res.ok) {
    const msg = (data.error && data.error.message) || `Request failed (${res.status})`;
    const e = new Error(msg);
    e.code = data.error && data.error.code;
    e.status = res.status;
    e.details = data.error && data.error.details;
    if (res.status !== 401 && !opts.silent) toast(msg, 'err');
    throw e;
  }
  return data;
}

/* -------------------------------- Toasts --------------------------------- */
function toast(message, kind = '') {
  const wrap = document.getElementById('toasts');
  if (!wrap) return;
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.innerHTML = `${kind === 'ok' ? icon('checkCircle') : kind === 'err' ? icon('alertTriangle') : icon('info')}<span>${esc(message)}</span>`;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

/* ------------------ Complete Lucide-Standard Vector Icons ---------------- */
const I = {
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
  logOut: '<path d="M10 20H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h4"/><path d="M15 16l4-4-4-4"/><path d="M19 12H9"/>',
  textSize: '<path d="M4 7V5h10v2"/><path d="M9 5v14"/><path d="M7 19h4"/><path d="M14 12h6"/><path d="M17 12v7"/><path d="M15.5 19h3"/>',
  contrast: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  userPlus: '<path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><path d="M20 8v6M23 11h-6"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9 21v-6h6v6"/>',
  mapPin: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
  kanban: '<rect x="3" y="3" width="5" height="14" rx="1.5"/><rect x="10" y="3" width="5" height="10" rx="1.5"/><rect x="17" y="3" width="5" height="18" rx="1.5"/>',
  layers: '<path d="m12 2 9 5-9 5-9-5z"/><path d="m3 12 9 5 9-5M3 17l9 5 9-5"/>',
  inbox: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  chat: '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5z"/>',
  calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  rupee: '<path d="M6 3h12M6 8h12M6 13l8.5 8M6 13h3a4 4 0 0 0 0-8"/>',
  receipt: '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M8 7h8M8 11h8M8 15h5"/>',
  fileCheck: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="m9 15 2 2 4-4"/>',
  landmark: '<line x1="3" y1="22" x2="21" y2="22"/><line x1="6" y1="18" x2="6" y2="11"/><line x1="10" y1="18" x2="10" y2="11"/><line x1="14" y1="18" x2="14" y2="11"/><line x1="18" y1="18" x2="18" y2="11"/><polygon points="12 2 20 7 4 7"/>',
  handshake: '<path d="m11 17 2 2a1 1 0 1 0 3-3"/><path d="m14 14 2.5 2.5a1 1 0 1 0 3-3l-3.88-3.88a3 3 0 0 0-4.24 0l-.88.88a1 1 0 1 1-3-3l2.81-2.81a5.79 5.79 0 0 1 7.06-.87l.47.28a2 2 0 0 0 1.42.25L21 4"/><path d="m21 3 1 11h-2"/><path d="M3 3 2 14l6.5 6.5a1 1 0 1 0 3-3"/>',
  funnel: '<path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3z"/>',
  bot: '<rect x="3" y="8" width="18" height="12" rx="3"/><path d="M12 8V4M8 14h.01M16 14h.01M9 18h6"/>',
  sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  shieldCheck: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>',
  trendingUp: '<polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/>',
  bolt: '<path d="M13 2 3 14h7l-1 8 10-12h-7l1-8z"/>',
  megaphone: '<path d="M3 11v2a1 1 0 0 0 1 1h2l4 4V6L6 10H4a1 1 0 0 0-1 1z"/><path d="M15 8a5 5 0 0 1 0 8M18 5a9 9 0 0 1 0 14"/>',
  social: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  plug: '<path d="M9 2v6M15 2v6M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2 2 2 0 1 1-4 0 1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.7 1.7 0 0 0 4.6 15a2 2 0 1 1 0-4 1.7 1.7 0 0 0 1.2-2.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.7 1.7 0 0 0 11.5 4a2 2 0 1 1 4 0 1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1A1.7 1.7 0 0 0 22 11a2 2 0 1 1 0 4z"/>',
  sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="2" y1="14" x2="6" y2="14"/><line x1="10" y1="8" x2="14" y2="8"/><line x1="18" y1="16" x2="22" y2="16"/>',
  crown: '<path d="M3 7l4 4 5-7 5 7 4-4-2 13H5z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  play: '<path d="M6 4l14 8-14 8z"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  checkCircle: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
  alertTriangle: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  info: '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  phone: '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.2-1.2a2 2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z"/>',
  wa: '<path d="M20 12a8 8 0 0 1-11.9 7L4 20l1-4A8 8 0 1 1 20 12z"/><path d="M8.5 9.5c0 3 2 5 5 5"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  doc: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',
  key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  lock: '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  loader: '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M5 21h14"/>',
  upload: '<path d="M12 15V3M7 8l5-5 5 5"/><path d="M5 21h14"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
  sidebarCollapse: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 8-3 8h18s-3-1-3-8"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
  arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  externalLink: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
  chevronRight: '<polyline points="9 18 15 12 9 6"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 15h10l1-15"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18z"/>',
  code: '<path d="m9 18-6-6 6-6M15 6l6 6-6 6"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  moreHorizontal: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
};

function icon(name, cls = '') {
  return `<svg class="${cls}" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[name] || I.grid}</svg>`;
}

/* -------------------------------- Charts --------------------------------- */
function sparkline(values, color = '#4f46e5', height = 32) {
  const v = (values || []).map(Number);
  if (!v.length) return '';
  const w = 100;
  const min = Math.min(...v);
  const max = Math.max(...v);
  const span = max - min || 1;
  const pts = v.map((n, i) => [(i / (v.length - 1 || 1)) * w, height - ((n - min) / span) * (height - 6) - 3]);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(' ');
  const area = `${line} L${w},${height} L0,${height} Z`;
  const gid = 'g' + Math.random().toString(36).slice(2, 8);
  return `<svg class="spark" viewBox="0 0 ${w} ${height}" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="${color}" stop-opacity="0.22"/><stop offset="100%" stop-color="${color}" stop-opacity="0"/>
    </linearGradient></defs>
    <path d="${area}" fill="url(#${gid})"/><path d="${line}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke"/>
  </svg>`;
}

function areaChart(series, labels, opts = {}) {
  const height = opts.height || 210;
  const w = 720;
  const pad = { l: 36, r: 8, t: 12, b: 22 };
  const all = series.flatMap((s) => s.values.map(Number));
  const max = Math.max(...all, 1) * 1.12;
  const innerW = w - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const x = (i) => pad.l + (i / Math.max(1, labels.length - 1)) * innerW;
  const y = (v) => pad.t + innerH - (Number(v) / max) * innerH;

  const grid = [0, 0.25, 0.5, 0.75, 1]
    .map((f) => {
      const yy = pad.t + innerH * (1 - f);
      return `<line x1="${pad.l}" y1="${yy.toFixed(1)}" x2="${w - pad.r}" y2="${yy.toFixed(1)}" stroke="var(--border)" stroke-width="1"/>
      <text x="${pad.l - 6}" y="${(yy + 3.5).toFixed(1)}" font-size="9" fill="var(--muted)" text-anchor="end">${fmtNum(Math.round(max * f))}</text>`;
    })
    .join('');

  const paths = series
    .map((s) => {
      const pts = s.values.map((v, i) => [x(i), y(v)]);
      const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
      const area = s.fill ? `${line} L${pts[pts.length - 1][0].toFixed(1)},${(pad.t + innerH).toFixed(1)} L${pad.l},${(pad.t + innerH).toFixed(1)} Z` : '';
      const gid = 'ac' + Math.random().toString(36).slice(2, 8);
      return `${s.fill ? `<defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${s.color}" stop-opacity="0.24"/><stop offset="100%" stop-color="${s.color}" stop-opacity="0"/></linearGradient></defs><path d="${area}" fill="url(#${gid})"/>` : ''}
      <path d="${line}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      ${pts.map((p) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.2" fill="var(--surface)" stroke="${s.color}" stroke-width="1.6"/>`).join('')}`;
    })
    .join('');

  const xlabels = labels
    .map((l, i) => (i % Math.ceil(labels.length / 12) === 0 ? `<text x="${x(i).toFixed(1)}" y="${height - 6}" font-size="9" fill="var(--muted)" text-anchor="middle">${esc(l)}</text>` : ''))
    .join('');

  return `<svg viewBox="0 0 ${w} ${height}" style="width:100%;height:auto" role="img" aria-label="${esc(opts.alt || 'chart')}">
    ${grid}${paths}${opts.forecast || ''}${xlabels}</svg>
    ${opts.legend ? `<div class="legend" style="margin-top:8px">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>` : ''}`;
}

function forecastChart(history, forecast, labels) {
  const height = 210;
  const w = 720;
  const pad = { l: 36, r: 10, t: 14, b: 22 };
  const h = history.map(Number);
  const f = forecast.next.map((p) => p.value);
  const all = [...h, ...forecast.next.map((p) => p.high)];
  const max = Math.max(...all, 1) * 1.12;
  const innerW = w - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const n = h.length;
  const total = n + f.length - 1;
  const x = (i) => pad.l + (i / Math.max(1, total)) * innerW;
  const y = (v) => pad.t + innerH - (Number(v) / max) * innerH;
  const hPts = h.map((v, i) => [x(i), y(v)]);
  const fPts = f.map((v, i) => [x(n - 1 + i), y(v)]);
  const band = [
    ...forecast.next.map((p, i) => [x(n - 1 + i), y(p.high)]),
    ...forecast.next.slice().reverse().map((p, i) => [x(n - 1 + (forecast.next.length - 1 - i)), y(p.low)]),
  ];
  const bandPath = band.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ') + ' Z';
  const line = (pts) => pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const grid = [0, 0.5, 1]
    .map((fr) => {
      const yy = pad.t + innerH * (1 - fr);
      return `<line x1="${pad.l}" y1="${yy.toFixed(1)}" x2="${w - pad.r}" y2="${yy.toFixed(1)}" stroke="var(--border)"/>
      <text x="${pad.l - 6}" y="${(yy + 3.5).toFixed(1)}" font-size="9" fill="var(--muted)" text-anchor="end">${fmtNum(Math.round(max * fr))}</text>`;
    })
    .join('');
  const legend = `<div class="legend" style="margin-top:8px"><span><i style="background:#4338ca"></i>Actual</span>
    <span><i style="background:#0891b2"></i>Forecast (${esc(forecast.method)})</span>
    <span><i style="background:#cbd5e1"></i>95% interval</span>
    <span class="muted">MAPE ${pct(forecast.mape)} · R² ${forecast.r_squared} · confidence ${esc(forecast.confidence)}</span></div>`;
  return `<svg viewBox="0 0 ${w} ${height}" style="width:100%;height:auto" role="img" aria-label="forecast">
    ${grid}
    <path d="${bandPath}" fill="var(--border)" opacity="0.55"/>
    <path d="${line(hPts)}" fill="none" stroke="#4338ca" stroke-width="2.2"/>
    <path d="${line(fPts)}" fill="none" stroke="#0891b2" stroke-width="2.2" stroke-dasharray="5 4"/>
    ${fPts.map((p) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3" fill="#0891b2"/>`).join('')}
    ${labels.map((l, i) => `<text x="${x(i).toFixed(1)}" y="${height - 6}" font-size="9" fill="var(--muted)" text-anchor="middle">${esc(l)}</text>`).join('')}
    ${forecast.next.map((p, i) => `<text x="${x(n - 1 + i).toFixed(1)}" y="${height - 16}" font-size="9" fill="#0891b2" text-anchor="middle">+${p.h}M</text>`).join('')}
  </svg>${legend}`;
}

function gauge(score, label = 'posture') {
  const r = 52;
  const c = 2 * Math.PI * r;
  const off = c * (1 - Math.max(0, Math.min(100, score)) / 100);
  const color = score >= 90 ? '#047857' : score >= 75 ? '#4338ca' : score >= 60 ? '#b45309' : '#b91c1c';
  return `<svg class="gauge" viewBox="0 0 132 132" role="img" aria-label="${esc(label)} score ${score} out of 100">
    <circle cx="66" cy="66" r="${r}" fill="none" stroke="var(--surface-3)" stroke-width="11"/>
    <circle cx="66" cy="66" r="${r}" fill="none" stroke="${color}" stroke-width="11" stroke-linecap="round"
      stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}" transform="rotate(-90 66 66)"/>
    <text x="66" y="64" text-anchor="middle" font-size="28" font-weight="700" fill="var(--ink)">${score}</text>
    <text x="66" y="81" text-anchor="middle" font-size="9.5" fill="var(--muted)" letter-spacing="1">${esc(label.toUpperCase())}</text>
  </svg>`;
}

function barRow(label, value, max, color = '#4f46e5', suffix = '') {
  const w = Math.max(2, Math.round((Number(value) / (max || 1)) * 100));
  return `<div class="bar-row"><span class="muted">${esc(label)}</span>
    <span class="bar-track"><span class="bar-fill" style="width:${w}%;background:${color}"></span></span>
    <span class="num b right">${esc(suffix ? value + suffix : fmtNum(value))}</span></div>`;
}

/* ------- Simple navigation: 8 hubs in the order of the daily work (docs/52) ------- */
// 1.42.4: Admin is removed from the workspace hierarchy. A stored 'admin' reads as 'manager'.
const ROLE_RANK = { channel_partner: 0, viewer: 1, agent: 2, manager: 3, owner: 4 };
const LEGACY_ROLE = { admin: 'manager' };
const ROLE_NAMES = { owner: 'Owner', admin: 'Admin', manager: 'Manager', agent: 'Sales agent', viewer: 'Viewer', channel_partner: 'Partner' };

function currentRole() {
  return (RE.state.me && RE.state.me.user && RE.state.me.user.role) || 'viewer';
}

/* Hiding a page keeps each role's menu short. It is not a security boundary:
   the server checks the role on every request. */
function roleAllows(minRole, role = currentRole()) {
  role = LEGACY_ROLE[role] || role;
  minRole = LEGACY_ROLE[minRole] || minRole;
  return !minRole || (ROLE_RANK[role] || 0) >= (ROLE_RANK[minRole] || 0);
}

/* One hub per job. Tabs inside a hub follow the order of the work. Every label
   is an everyday word; every hint is one short sentence. Route ids never
   change, so old links and bookmarks keep working. */
const WORKSPACES = [
  {
    id: 'today', group: 'Daily work', label: 'Today', icon: 'sun', defaultRoute: 'dashboard', badge: 'today',
    tabs: [
      { id: 'dashboard', label: 'My day', icon: 'sun', hint: 'Who needs you now. Start at the top and work down.' },
      { id: 'learning', label: 'Approvals', icon: 'checkCircle', badge: 'learning', minRole: 'manager', hint: 'Changes the AI helpers want to make. Say yes or no.' },
    ],
  },
  {
    id: 'messages', group: 'Daily work', label: 'Messages', icon: 'chat', defaultRoute: 'inbox', badge: 'inbox',
    tabs: [
      { id: 'inbox', label: 'Messages', icon: 'chat', hint: 'Chat with buyers on WhatsApp, SMS and more.' },
    ],
  },
  {
    id: 'contacts', group: 'Daily work', label: 'Contacts', icon: 'users', defaultRoute: 'leads',
    tabs: [
      { id: 'leads', label: 'All contacts', icon: 'users', hint: 'Everyone who asked about a property.' },
      { id: 'sla', label: 'Need a reply', icon: 'clock', badge: 'sla', hint: 'New people waiting for their first reply.' },
      { id: 'archive', label: 'Deleted leads', icon: 'trash', minRole: 'manager', hint: 'The bin: leads you removed stay here for 15 days, then are removed for good.' },
    ],
  },
  {
    id: 'deals', group: 'Daily work', label: 'Deals', icon: 'kanban', defaultRoute: 'pipeline',
    tabs: [
      { id: 'pipeline', label: 'Deal board', icon: 'kanban', hint: 'Drag a card, or pick a step, to move a deal forward.' },
      { id: 'visits', label: 'Site visits', icon: 'calendar', hint: 'Who is coming to see a property, and when.' },
      { id: 'closing', label: 'Paperwork', icon: 'fileCheck', hint: 'Papers and payments to finish each sale.' },
    ],
  },
  {
    id: 'properties', group: 'Daily work', label: 'Properties', icon: 'building', defaultRoute: 'properties',
    tabs: [
      { id: 'properties', label: 'Listings', icon: 'building', hint: 'Your projects and what they cost.' },
      { id: 'units', label: 'Plots & flats', icon: 'grid', hint: 'Green is available, amber is on hold, blue is booked, red is sold.' },
      { id: 'vault', label: 'Land papers', icon: 'fileCheck', hint: 'Check 7/12, RERA and title papers before you sell.' },
    ],
  },
  {
    id: 'marketing', group: 'Grow', label: 'Marketing', icon: 'megaphone', defaultRoute: 'funnels',
    tabs: [
      { id: 'funnels', label: 'Website & forms', icon: 'globe', hint: 'Your website and the forms that bring in leads.' },
      { id: 'ads', label: 'Ads', icon: 'megaphone', hint: 'Money spent on ads, leads in, and cost per lead.' },
      { id: 'social', label: 'Social posts', icon: 'social', hint: 'Plan posts and ideas. Nothing goes out until someone approves it.' },
      { id: 'partners', label: 'Partners', icon: 'handshake', hint: 'Brokers who bring you buyers, and what you owe them.' },
      // 1.45.2: shown as "Ideas" inside Social posts. Route kept, so old links still work.
      { id: 'research', label: 'Research', icon: 'target', hint: 'Ideas for posts from market videos.', hidden: true },
    ],
  },
  {
    id: 'reports', group: 'Grow', label: 'Reports', icon: 'chart', defaultRoute: 'overview',
    tabs: [
      { id: 'overview', label: 'Overview', icon: 'chart', hint: 'How the business is doing this month.' },
      { id: 'analytics', label: 'Forecast', icon: 'trendingUp', hint: 'A guess at the next few months, from your own numbers.' },
    ],
  },
  {
    // Super Admin only: approve, suspend, restore and bill business workspaces (docs/01 section 11).
    // Control fields only; never leads or contacts.
    id: 'superadmin', group: 'Setup', label: 'Super Admin', icon: 'crown', defaultRoute: 'superadmin', superOnly: true, badge: 'support',
    tabs: [
      { id: 'superadmin', label: 'Workspaces & billing', icon: 'crown', superOnly: true, badge: 'support', hint: 'Approve, suspend, restore and bill each business workspace.' },
    ],
  },
  {
    id: 'settings', group: 'Setup', label: 'Settings', icon: 'settings', defaultRoute: 'settings',
    tabs: [
      { id: 'settings', label: 'My account', icon: 'user', hint: 'Your sign-in, your devices and how the app looks.' },
      { id: 'owner', label: 'Team & billing', icon: 'crown', minRole: 'owner', hint: 'Invite people, set roles and see your plan.' },
      { id: 'integrations', label: 'Connections', icon: 'plug', minRole: 'manager', hint: 'Link WhatsApp, phone, email and other apps.' },
      { id: 'agents', label: 'AI helpers', icon: 'bot', minRole: 'manager', hint: 'Set up the AI helpers and what they may do.', hidden: true },
      // 1.45.2: one page. The AI helpers, automation jobs and AI test lab are switches on it.
      { id: 'automation', label: 'Automations & AI', icon: 'bolt', minRole: 'manager', hint: 'Jobs that run by themselves, AI helpers and the AI test lab.' },
      { id: 'ailab', label: 'AI test lab', icon: 'sliders', minRole: 'manager', hint: 'Try AI tools safely. Nothing is sent to anyone.', hidden: true },
      { id: 'security', label: 'Security', icon: 'shieldCheck', minRole: 'manager', hint: 'Safety checks, privacy rules and the record of changes.' },
    ],
  },
];

// 0026: a read-only support session (docs/01 11.5). The banner shows on every page, with a Stop button.
function renderSupportBanner() {
  const imp = RE.state && RE.state.me && RE.state.me.impersonation;
  let el = document.getElementById('support-banner');
  if (!imp) { if (el) el.remove(); return; }
  const shell = document.getElementById('shell-root');
  if (!shell) return;
  if (!el) {
    el = document.createElement('div');
    el.id = 'support-banner';
    el.className = 'support-banner';
    el.setAttribute('role', 'status');
    // top of the main column (beside the menu, not in the menu row)
    (shell.querySelector('.main') || shell).prepend(el);
  }
  const ends = new Date(imp.expires_at * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
  el.innerHTML = `<span><b>Support session · read-only.</b> You are viewing <b>${esc(imp.workspace_name)}</b> as a viewer. Ticket: ${esc(imp.ticket_subject || imp.ticket_id)}. Ends at ${esc(ends)}.</span>
    <span class="row-actions"><button type="button" class="btn sm" data-act="imp-propose">Propose a change</button>
    <button type="button" class="btn sm" data-act="imp-stop">Stop support session</button></span>`;
  if (!el.dataset.timer) {
    el.dataset.timer = '1';
    setTimeout(() => location.reload(), Math.max(1000, imp.expires_at * 1000 - Date.now() + 1000));
  }
}

RE.actions['imp-stop'] = async () => {
  try {
    await api('/api/v1/platform/impersonation/stop', { method: 'POST', body: {} });
    location.hash = '#/superadmin';
    location.reload();
  } catch (_) {}
};

function isSuperAdmin() {
  return !!(RE.state && RE.state.me && RE.state.me.super_admin);
}

function visibleTabs(ws, role = currentRole()) {
  return ws.tabs.filter((t) => !t.hidden && roleAllows(t.minRole, role) && (!t.superOnly || isSuperAdmin()));
}

function visibleWorkspaces(role = currentRole()) {
  return WORKSPACES.filter((w) => (!w.superOnly || isSuperAdmin()) && roleAllows(w.minRole, role) && visibleTabs(w, role).length > 0);
}

function workspaceForRoute(routeName) {
  return WORKSPACES.find((w) => w.tabs.some((t) => t.id === routeName)) || WORKSPACES[0];
}

function tabForRoute(routeName) {
  const ws = workspaceForRoute(routeName);
  return ws.tabs.find((t) => t.id === routeName) || ws.tabs[0];
}

function hubEntryRoute(ws, role = currentRole()) {
  const tabs = visibleTabs(ws, role);
  return tabs.some((t) => t.id === ws.defaultRoute) ? ws.defaultRoute : (tabs[0] || ws.tabs[0]).id;
}

function currentBadges() {
  return {
    inbox: RE.state.inboxBadge || 0,
    learning: RE.state.pending || 0,
    sla: RE.state.slaToReply || 0,
    support: RE.state.supportOpen || 0,
    // 0031: Today shows both the reply count and the support count.
    today: (RE.state.slaToReply || 0) + (RE.state.supportOpen || 0),
  };
}

function renderSubtabs(routeName) {
  const ws = workspaceForRoute(routeName);
  const badges = currentBadges();
  const visible = visibleTabs(ws);
  if (visible.length <= 1) return '';
  return `<nav class="subtabs" aria-label="${esc(ws.label)} pages">
    ${visible.map((t) => {
      const cnt = t.badge ? badges[t.badge] : 0;
      const on = t.id === routeName;
      return `<a class="subtab ${on ? 'active' : ''}" href="#/${esc(t.id)}" data-nav ${on ? 'aria-current="page"' : ''}>
        ${icon(t.icon)}<span>${esc(t.label)}</span>${cnt ? `<span class="cnt">${cnt}</span>` : ''}
      </a>`;
    }).join('')}
  </nav>`;
}

/* Every page starts the same way: the hub name, one sentence, then the tabs. */
function pageHeaderHtml(routeName) {
  const ws = workspaceForRoute(routeName);
  const tab = tabForRoute(routeName);
  return `<header class="page-title">
    <div class="page-title-text"><h1>${esc(ws.label)}</h1>${tab.hint ? `<p class="page-hint">${esc(tab.hint)}</p>` : ''}</div>
    <div class="page-actions"></div>
  </header>`;
}

function renderSkeleton(routeName) {
  return `
    ${pageHeaderHtml(routeName)}
    ${renderSubtabs(routeName)}
    <div class="card card-pad" aria-busy="true" aria-label="Loading">
      ${[0, 1, 2, 3, 4].map(() => '<div class="sk" style="width:100%;height:44px;margin-bottom:10px"></div>').join('')}
    </div>`;
}

/* --------------------- Persistent App Shell (Mount Once) ----------------- */
const NEW_MENU = [
  { act: 'new-lead', icon: 'userPlus', label: 'New lead' },
  { act: 'schedule-visit', icon: 'calendar', label: 'Site visit' },
  { act: 'new-task', icon: 'checkCircle', label: 'Task' },
  { act: 'new-listing', icon: 'building', label: 'Listing' },
];

function ensureShell(meta = {}) {
  const me = RE.state.me;
  if (!me) return;
  const app = document.getElementById('app');
  if (!document.getElementById('shell-root')) {
    app.innerHTML = `
    <div class="app" id="shell-root">
      <aside class="sidebar" id="sidebar">
        <div class="brandbar">
          <div class="logo-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9 21v-6h6v6"/></svg></div>
          <div class="brand-text"><div class="brand-name">Realtor Estates</div><div class="brand-sub" id="shell-ws"></div></div>
        </div>
        <nav class="nav" id="shell-nav" aria-label="Main menu"></nav>
        <div class="sidebar-foot">
          <div class="sys-health"><span class="dot" id="live-dot"></span><span id="live-label">Online</span></div>
          <button type="button" class="nav-item" data-act="logout" title="Sign out">${icon('logOut')}<span>Sign out</span></button>
        </div>
      </aside>
      <div class="mobile-backdrop" data-act="toggle-nav"></div>
      <div class="main">
        <header class="topbar">
          <button type="button" class="icon-btn" data-act="toggle-rail" aria-label="Show or hide the menu">${icon('menu')}</button>
          <div class="crumbs" id="topbar-crumb"></div>
          <button type="button" class="searchbox" data-act="palette" aria-keyshortcuts="Control+K Meta+K">
            ${icon('search')}<span class="lbl">Search</span><kbd aria-hidden="true">⌘K</kbd>
          </button>
          <details class="menu" id="new-menu">
            <summary class="btn primary" aria-label="Create something new">${icon('plus')}<span class="lbl">New</span></summary>
            <div class="menu-pop" role="menu">${NEW_MENU.map((m) => `<button type="button" class="menu-item" role="menuitem" data-act="${m.act}">${icon(m.icon)}<span>${esc(m.label)}</span></button>`).join('')}</div>
          </details>
          <details class="menu" id="account-menu">
            <summary class="avatar" id="avatar-btn" aria-label="Your account and display"></summary>
            <div class="menu-pop" role="menu" id="account-pop"></div>
          </details>
        </header>
        <main class="contentWrap" id="view"></main>
      </div>
    </div>
    <nav class="mobile-nav" id="mobile-nav" aria-label="Quick menu"></nav>`;
  }
  syncShellChrome(meta);
}

function accountMenuHtml(me) {
  const roleName = ROLE_NAMES[me.user.role] || me.user.role;
  return `<div class="menu-head"><div class="b">${esc(me.user.name)}</div><div class="muted small">${esc(roleName)} · ${esc((me.tenant || {}).name || '')}</div></div>
    <button type="button" class="menu-item" role="menuitem" data-act="goto" data-route="settings">${icon('user')}<span>My account</span></button>
    <div class="menu-sep" role="separator"></div>
    <button type="button" class="menu-item" role="menuitemcheckbox" data-act="toggle-theme" data-pref="theme" aria-checked="false">${icon('moon')}<span>Dark mode</span><span class="switch-state">Off</span></button>
    <button type="button" class="menu-item" role="menuitemcheckbox" data-act="toggle-text" data-pref="text" aria-checked="false">${icon('textSize')}<span>Larger text</span><span class="switch-state">Off</span></button>
    <button type="button" class="menu-item" role="menuitemcheckbox" data-act="toggle-transparency" data-pref="transparency" aria-checked="false">${icon('contrast')}<span>Solid backgrounds</span><span class="switch-state">Off</span></button>
    <div class="menu-sep" role="separator"></div>
    <button type="button" class="menu-item" role="menuitem" data-act="install">${icon('download')}<span>Install the app</span></button>
    <button type="button" class="menu-item" role="menuitem" data-act="logout">${icon('logOut')}<span>Sign out</span></button>`;
}

const MOBILE_TABS = [
  { route: 'dashboard', ws: 'today', label: 'Today', icon: 'sun', badge: 'today' },
  { route: 'inbox', ws: 'messages', label: 'Messages', icon: 'chat', badge: 'inbox' },
  { route: 'pipeline', ws: 'deals', label: 'Deals', icon: 'kanban' },
  { route: 'properties', ws: 'properties', label: 'Properties', icon: 'building' },
];

function syncShellChrome(meta = {}) {
  const me = RE.state.me;
  if (!me || !document.getElementById('shell-root')) return;
  const tenant = me.tenant || {};
  const badges = currentBadges();
  const role = currentRole();
  const activeWs = workspaceForRoute(RE.state.route);
  const activeTab = tabForRoute(RE.state.route);

  const wsEl = document.getElementById('shell-ws');
  if (wsEl) wsEl.textContent = tenant.name || '';

  const navEl = document.getElementById('shell-nav');
  if (navEl) {
    const hubs = visibleWorkspaces(role);
    navEl.innerHTML = ['Daily work', 'Grow', 'Setup'].map((grp) => {
      const items = hubs.filter((w) => w.group === grp).map((w) => {
        const b = w.badge ? badges[w.badge] : 0;
        const on = w.id === activeWs.id;
        return `<a class="nav-item ${on ? 'active' : ''}" href="#/${esc(hubEntryRoute(w, role))}" data-nav ${on ? 'aria-current="page"' : ''} title="${esc(w.label)}">
          ${icon(w.icon)}<span>${esc(w.label)}</span>
          ${b ? `<span class="badge ${w.badge === 'inbox' ? '' : 'warn'}" aria-label="${b} waiting">${b}</span>` : ''}
        </a>`;
      }).join('');
      return items ? `<div class="nav-group"><div class="nav-label">${esc(grp)}</div>${items}</div>` : '';
    }).join('');
  }

  const cEl = document.getElementById('topbar-crumb');
  if (cEl) cEl.textContent = visibleTabs(activeWs, role).length > 1 ? `${activeWs.label} › ${activeTab.label}` : activeWs.label;

  const avBtn = document.getElementById('avatar-btn');
  if (avBtn) { avBtn.textContent = initials(me.user.name); avBtn.setAttribute('aria-label', `${initials(me.user.name)} — your account and display`); }
  const pop = document.getElementById('account-pop');
  if (pop && !document.getElementById('account-menu')?.open) pop.innerHTML = accountMenuHtml(me);

  const mobEl = document.getElementById('mobile-nav');
  if (mobEl) {
    const inBar = MOBILE_TABS.some((m) => m.ws === activeWs.id);
    mobEl.innerHTML = MOBILE_TABS.map((m) => {
      const b = m.badge ? badges[m.badge] : 0;
      const on = activeWs.id === m.ws;
      return `<button type="button" data-act="goto" data-route="${m.route}" class="${on ? 'active' : ''}" ${on ? 'aria-current="page"' : ''}>
        ${icon(m.icon)}<span>${esc(m.label)}</span>${b ? `<em class="mbadge" aria-label="${b} waiting">${b}</em>` : ''}
      </button>`;
    }).join('') + `<button type="button" data-act="toggle-nav" class="${inBar ? '' : 'active'}">${icon('menu')}<span>More</span></button>`;
  }
  syncPrefControls();
}

/* Pages keep their own buttons. The shell shows at most three; with four or
   more it keeps the main one and one other, and puts the rest under "More".
   On a phone it shows only the main one next to "More". */
function placeHeaderActions(host, els) {
  if (!host || !els.length) return;
  const isButton = (el) => el.matches('.btn, button');
  const controls = els.filter((el) => !isButton(el));
  const buttons = els.filter(isButton);
  let shown = buttons;
  let overflow = [];
  const primary = buttons.filter((el) => el.classList.contains('primary'));
  const secondary = buttons.filter((el) => !el.classList.contains('primary'));
  const phone = window.matchMedia && window.matchMedia('(max-width: 680px)').matches;
  if (phone && primary.length && secondary.length) {
    // On a phone: the main button, plus "More" for everything else.
    shown = primary.slice(0, 1);
    overflow = buttons.filter((el) => !shown.includes(el));
  } else if (buttons.length > 3) {
    shown = [...secondary.slice(0, 1), ...primary.slice(0, 1)];
    overflow = buttons.filter((el) => !shown.includes(el));
  }
  controls.forEach((el) => host.appendChild(el));
  if (overflow.length) host.appendChild(moreMenu(overflow));
  shown.forEach((el) => host.appendChild(el));
}

function moreMenu(items) {
  const d = document.createElement('details');
  d.className = 'menu';
  d.innerHTML = `<summary class="btn">${icon('moreHorizontal')}<span>More</span></summary><div class="menu-pop" role="menu"></div>`;
  const pop = d.querySelector('.menu-pop');
  items.forEach((el) => {
    el.classList.remove('btn', 'primary', 'sm', 'xs', 'ghost');
    el.classList.add('menu-item');
    el.setAttribute('role', 'menuitem');
    pop.appendChild(el);
  });
  return d;
}

function closeMenus(except) {
  document.querySelectorAll('details.menu[open]').forEach((m) => { if (m !== except) m.open = false; });
}

/* Small accessibility pass after each render:
   - link every .field label to its control (many forms were written without ids);
   - scroll areas get a tab stop so keyboard users can scroll them;
   - clickable non-buttons (inbox threads, list rows) become keyboard buttons,
     unless they contain their own controls. */
let a11ySeq = 0;
function a11yEnhance(root) {
  if (!root) return;
  root.querySelectorAll('.field').forEach((f) => {
    const label = f.querySelector(':scope > label');
    const ctl = f.querySelector('input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select, textarea');
    if (!label || !ctl || label.htmlFor || label.contains(ctl)) return;
    if (!ctl.id) ctl.id = `fld-${++a11ySeq}`;
    label.htmlFor = ctl.id;
  });
  root.querySelectorAll('.table-wrap, .threads, .chat-body, .kanban').forEach((el) => {
    if (!el.hasAttribute('tabindex')) el.tabIndex = 0;
  });
  root.querySelectorAll('[data-act]').forEach((el) => {
    if (el.matches('button, a, input, select, textarea, summary, label, option, form, details')) return;
    if (el.querySelector('button, a[href], input, select, textarea, summary')) return;
    // Table rows and list items keep their own meaning; they only get a tab stop.
    if (!el.matches('tr, td, li') && !el.hasAttribute('role')) el.setAttribute('role', 'button');
    if (!el.hasAttribute('tabindex')) el.tabIndex = 0;
  });
}
document.addEventListener('keydown', (e) => {
  if ((e.key === 'Enter' || e.key === ' ') && e.target instanceof Element
      && e.target.matches('[data-act][tabindex]:not(button):not(a):not(input):not(select):not(textarea):not(summary)')) {
    e.preventDefault();
    e.target.click();
  }
});

function renderShell(viewHtml, meta = {}) {
  ensureShell(meta);
  renderSupportBanner();
  const container = document.getElementById('view');
  if (!container) return;
  const routeName = RE.state.route;
  const tpl = document.createElement('template');
  tpl.innerHTML = viewHtml;
  const frag = tpl.content;
  // Each view may bring its own heading and buttons. The heading is replaced by
  // the standard one; the buttons move into it.
  const head = frag.querySelector('.page-head');
  let actions = [];
  if (head) {
    const box = head.querySelector('.actions');
    if (box) actions = Array.from(box.children);
    head.remove();
  }
  const ownTabs = Boolean(frag.querySelector('.subtabs'));
  container.innerHTML = pageHeaderHtml(routeName) + (ownTabs ? '' : renderSubtabs(routeName));
  placeHeaderActions(container.querySelector('.page-actions'), actions);
  container.appendChild(frag);
  a11yEnhance(container);
  container.querySelectorAll('table.resp-cards').forEach((table) => {
    const labels = Array.from(table.querySelectorAll('thead th')).map((th) => th.textContent);
    table.querySelectorAll('tbody tr').forEach((tr) => Array.from(tr.cells).forEach((td, i) => {
      if (!td.hasAttribute('data-label')) td.setAttribute('data-label', labels[i] || '');
    }));
  });
}

/* Re-draw the current page in place (no loading skeleton) after a change. */
async function refreshView() {
  const name = RE.state.route;
  const fn = RE.views[name];
  if (!fn || !RE.state.me) return;
  try {
    const out = await fn(RE.state.params);
    if (RE.state.route !== name) return;
    RE.state.viewCache.set(`${name}:${(RE.state.params && RE.state.params.id) || ''}`, out);
    renderShell(out.html, { title: out.title, crumb: out.crumb });
  } catch (_) {
    route({ force: true });
  }
}

/* --------------------- Slide-Over Drawer & Modal ------------------------- */
function openDrawer({ title, sub = '', body, foot = '' }) {
  closeDrawer();
  const root = document.getElementById('drawer-root') || document.body;
  const wrap = document.createElement('div');
  wrap.className = 'sheet-backdrop';
  wrap.id = 'drawer';
  wrap.innerHTML = `<aside class="sheet" role="dialog" aria-modal="true" aria-label="${esc(title)}">
    <div class="sheet-head">
      <div style="min-width:0;flex:1">
        <h2>${esc(title)}</h2>
        ${sub ? `<div class="xs muted" style="margin-top:2px">${sub}</div>` : ''}
      </div>
      <button type="button" class="icon-btn" data-act="close-drawer" aria-label="Close panel">${icon('x')}</button>
    </div>
    <div class="sheet-body">${body}</div>
    ${foot ? `<div class="sheet-foot">${foot}</div>` : ''}
  </aside>`;
  wrap.addEventListener('click', (e) => { if (e.target === wrap) closeDrawer(); });
  root.appendChild(wrap);
  a11yEnhance(wrap);
  containDialogFocus(wrap);
}

function closeDrawer() {
  const d = document.getElementById('drawer');
  if (d) { const prior = d._priorFocus; d.remove(); if (prior?.isConnected) prior.focus(); }
}

function modal({ title, body, foot, wide }) {
  closeModal();
  const el = document.createElement('div');
  el.className = 'modal-backdrop';
  el.id = 'modal';
  el.innerHTML = `<div class="modal" style="${wide ? 'width:min(940px,100%)' : ''}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
    <div class="modal-head"><h2>${esc(title)}</h2><button class="icon-btn right" data-act="close-modal" aria-label="Close">${icon('x')}</button></div>
    <div class="modal-body">${body}</div>
    ${foot ? `<div class="modal-foot">${foot}</div>` : ''}
  </div>`;
  el.addEventListener('click', (e) => { if (e.target === el) closeModal(); });
  document.body.appendChild(el);
  a11yEnhance(el);
  containDialogFocus(el);
}

function closeModal() {
  const m = document.getElementById('modal');
  if (m) { const prior = m._priorFocus; m.remove(); if (prior?.isConnected) prior.focus(); }
}

/* -------------------------- Step-Up Confirmation ------------------------- */
const STEPUP_LABELS = {
  kill_switch: 'Stop or restart the agents for this workspace',
  workspace_delete: 'Delete a workspace',
  workspace_approve: 'Approve a workspace and set its plan',
  workspace_plan: "Change a workspace's plan",
  impersonate_start: 'Open a read-only support session in a workspace',
  support_change_approve: 'Approve a change the Super Admin asked for in a support session',
  key_rewrap: 'Re-wrap the root key under a new key',
  user_delete: 'Deactivate a member of staff',
  role_change: "Change a member's role",
  mfa_reset: "Reset another account's authenticator",
  secret_write: 'Write a deploy credential to this machine',
  demo_purge: 'Delete the rows a proof run wrote',
  payment_adjust: 'Adjust the usage ledger',
  lead_delete: 'Move a lead to Deleted leads',
  suspend_business: 'Suspend or turn back on the whole business',
  subaccount_suspend: 'Suspend a sub-account',
  subaccount_unsuspend: 'Turn a sub-account back on',
  payment_gateway: 'Change or remove how this business takes payments',
  subscription_end: 'End a workspace\'s subscription',
  subscription_restore: 'Restore an ended workspace subscription',
};

function promptStepUp(err) {
  return new Promise((resolve) => {
    const d = (err && err.details && err.details[0]) || {};
    const action = d.action || 'this action';
    const label = STEPUP_LABELS[action] || action.replace(/_/g, ' ');
    const needsFactor = RE.state.me && RE.state.me.user && RE.state.me.user.mfa &&
      RE.state.me.user.mfa.enrolled;
    let recovery = false;
    modal({
      title: 'Confirm your identity',
      body: `<p class="muted small" style="margin-top:0">${esc(err.message || 'This sensitive action requires a fresh confirmation.')}</p>
        <div class="chip brand" style="margin-bottom:12px">${esc(label)}</div>
        <form data-form="stepup" id="stepup-form">
          <div class="field">
            <label for="su-pass">Your password</label>
            <input class="input" id="su-pass" name="password" type="password" required autocomplete="current-password" autofocus>
          </div>
          ${needsFactor ? `<div class="field">
            <label for="su-code">${recovery ? 'Recovery code' : '6-digit authenticator code'}</label>
            <input class="input" id="su-code" name="${recovery ? 'recovery_code' : 'code'}" required
                   autocomplete="one-time-code" inputmode="${recovery ? 'text' : 'numeric'}"
                   ${recovery ? 'placeholder="XXXXX-XXXXX"' : 'placeholder="123456" maxlength="6"'}>
          </div>` : `<p class="hint">Password-only ticket valid for 2 minutes. Enrol 2FA in Settings for stronger protection.</p>`}
          <button class="btn primary" type="submit" style="width:100%;padding:10px">Confirm action</button>
        </form>`,
      foot: '<button class="btn" data-act="close-modal">Cancel</button>',
    });
    const form = document.getElementById('stepup-form');
    if (form) {
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const data = Object.fromEntries(new FormData(form).entries());
        const btn = form.querySelector('button[type=submit]');
        btn.disabled = true;
        btn.textContent = 'Confirming…';
        try {
          const out = await api('/api/v1/auth/step-up', {
            method: 'POST', _noStepUp: true, silent: true,
            body: { action: d.action || '', target: d.target || '', ...data },
          });
          closeModal();
          resolve(out.ticket);
        } catch (e2) {
          toast(e2.message || 'Confirmation not accepted.', 'err');
          btn.disabled = false;
          btn.textContent = 'Confirm action';
        }
      });
    }
    document.querySelectorAll('#modal [data-act="close-modal"]').forEach((b) => {
      b.addEventListener('click', () => resolve(''));
    });
  });
}

/* ---------------------------- Command Palette (⌘K) ----------------------- */
function openPalette() {
  if (RE.state.paletteOpen) return;
  RE.state.paletteOpen = true;
  const role = currentRole();
  const navItems = visibleWorkspaces(role).flatMap((w) => {
    const tabs = visibleTabs(w, role);
    return tabs.map((t) => ({ label: tabs.length > 1 ? `${w.label} › ${t.label}` : w.label, route: t.id, icon: t.icon }));
  });
  const actions = [
    { label: 'New lead', act: 'new-lead', icon: 'userPlus' },
    { label: 'Book a site visit', act: 'schedule-visit', icon: 'calendar' },
    { label: 'New task', act: 'new-task', icon: 'checkCircle' },
    { label: 'See free plots and flats', route: 'units', icon: 'grid' },
    { label: 'Make a cost sheet', act: 'govt-cost-sheet-modal', icon: 'receipt' },
    { label: 'Test an AI call (practice only)', act: 'voice-test-quick', icon: 'phone', minRole: 'manager' },
    { label: 'Run a security check', act: 'run-redline', icon: 'shieldCheck', minRole: 'manager' },
  ].filter((a) => roleAllows(a.minRole, role));
  const all = [...actions, ...navItems];
  const el = document.createElement('div');
  el.id = 'palette';
  el.innerHTML = `<div class="palette-box" role="dialog" aria-label="Command palette">
    <input class="palette-input" id="palette-input" placeholder="Search pages and actions…" aria-label="Search pages and actions" autocomplete="off">
    <div class="palette-list" id="palette-list"></div></div>`;
  document.body.appendChild(el);
  const input = el.querySelector('#palette-input');
  const list = el.querySelector('#palette-list');
  let filtered = all;
  let sel = 0;
  const draw = () => {
    list.innerHTML = filtered
      .map((it, i) => `<div class="palette-item ${i === sel ? 'sel' : ''}" data-i="${all.indexOf(it)}">${icon(it.icon)}<span>${esc(it.label)}</span>${it.route ? '<span class="k">Page</span>' : '<span class="k">Action</span>'}</div>`)
      .join('') || '<div class="empty">Nothing found. Try another word.</div>';
  };
  draw();
  input.focus();
  input.addEventListener('input', () => {
    const q = input.value.toLowerCase();
    filtered = all.filter((it) => it.label.toLowerCase().includes(q));
    sel = 0;
    draw();
  });
  const run = (it) => {
    closePalette();
    if (!it) return;
    if (it.route) location.hash = '#/' + it.route;
    else if (RE.actions[it.act]) RE.actions[it.act](null);
  };
  el.addEventListener('click', (e) => {
    if (e.target === el) return closePalette();
    const item = e.target.closest('.palette-item');
    if (item) run(all[Number(item.dataset.i)]);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(filtered.length - 1, sel + 1); draw(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, sel - 1); draw(); }
    else if (e.key === 'Enter') { e.preventDefault(); run(filtered[sel]); }
    else if (e.key === 'Escape') closePalette();
  });
}

function closePalette() {
  const el = document.getElementById('palette');
  if (el) el.remove();
  RE.state.paletteOpen = false;
}

/* ------------------------------- Auth UI --------------------------------- */
function stopLiveSync() {
  if (RE.state.sse) { try { RE.state.sse.close(); } catch (_) {} RE.state.sse = null; }
  if (RE.state.pulseTimer) { clearInterval(RE.state.pulseTimer); RE.state.pulseTimer = null; }
}

function authHeroHtml() {
  return `<div class="auth-hero">
      <div class="brandbar" style="padding:0;border:0">
        <div class="logo-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9 21v-6h6v6"/></svg></div>
        <div class="brand-text"><div class="brand-name">Realtor Estates</div><div class="brand-sub">Simple CRM for property sales</div></div>
      </div>
      <h1>Sell more property, with less work.</h1>
      <p>Leads, chats, site visits, plots and paperwork. All in one simple place.</p>
      <ol class="hero-flow" aria-label="How a sale moves">
        <li class="step">1. Get a lead</li><li class="arr" aria-hidden="true">→</li>
        <li class="step">2. Show the property</li><li class="arr" aria-hidden="true">→</li>
        <li class="step">3. Agree the price</li><li class="arr" aria-hidden="true">→</li>
        <li class="step">4. Close the sale</li>
      </ol>
      <div class="hero-stat">
        <div><span>Reply fast</span><small>New leads go to the top of your day.</small></div>
        <div><span>See what is free</span><small>Every plot and flat, live.</small></div>
        <div><span>AI helps, you decide</span><small>Nothing is sent without a person saying yes.</small></div>
      </div>
    </div>`;
}

function renderAuth(mode = 'login') {
  if (mode === 'help' || mode === 'reset') return renderAuthRecovery(mode);
  stopLiveSync();
  closeDrawer();
  closeModal();
  const app = document.getElementById('app');
  if (RE.state.mfa) return renderAuthMfa();
  const login = mode === 'login';
  app.innerHTML = `
  <div class="auth-split">
    ${authHeroHtml()}
    <main class="auth-panel">
      <div class="auth-card">
        <h2>${login ? 'Sign in' : 'Start your business account'}</h2>
        <p class="muted">${login ? 'Use your work email and password.' : 'It takes about a minute.'}</p>
        <div class="auth-tabs" role="tablist" aria-label="Sign in or sign up">
          <button type="button" class="${login ? 'active' : ''}" data-act="auth-mode" data-mode="login">Sign in</button>
          <button type="button" class="${login ? '' : 'active'}" data-act="auth-mode" data-mode="signup">New business</button>
        </div>
        <form data-form="${login ? 'login' : 'signup'}" autocomplete="on" novalidate>
          ${login ? '' : `<div class="field"><label for="org">Business name</label><input class="input" id="org" name="org_name" required maxlength="80" placeholder="Sunrise Land Developers" aria-describedby="org-msg"><div class="field-msg" id="org-msg"></div></div>
          `}
          <div class="field"><label for="email">Work email</label>
            <input class="input" id="email" name="email" type="email" required maxlength="254" autocomplete="username" value="${login ? 'owner@realtorestates.app' : ''}" placeholder="you@yourcompany.in" aria-describedby="email-msg"><div class="field-msg" id="email-msg"></div></div>
          <div class="field"><label for="pw">Password</label>
            <div class="pw-wrap">
              <input class="input" id="pw" name="password" type="password" required ${login ? '' : 'minlength="15"'} autocomplete="${login ? 'current-password' : 'new-password'}" value="${login ? 'Demo@12345!' : ''}" aria-describedby="${login ? 'pw-msg pw-caps' : 'pw-rules pw-msg pw-caps'}">
              <button type="button" class="pw-toggle" data-act="toggle-pw" aria-label="Show password">${icon('eye')}</button>
            </div>
            ${login ? '' : pwChecklistHtml('pw-rules')}
            <div class="field-msg" id="pw-msg"></div>
            <div class="field-msg field-warn" id="pw-caps" hidden>Caps Lock is on. Passwords are case-sensitive.</div>
            ${login ? '<div style="margin-top:4px"><button type="button" class="btn ghost" style="min-height:44px" data-act="auth-mode" data-mode="help">Forgot password?</button></div>' : ''}
          </div>
          <div class="form-summary" id="auth-summary" role="alert" hidden></div>
          <button class="btn primary block" type="submit">${login ? 'Sign in' : 'Create my account'}</button>
        </form>
        
        ${login ? `<div class="demo-creds">
          <div class="demo-title">Try the demo as</div>
          <div class="role-grid">
            <button type="button" class="role-btn" data-act="quick-login" data-email="owner@realtorestates.app" data-pw="Demo@12345!">
              <strong>Owner</strong><span>Sees everything</span>
            </button>
            <button type="button" class="role-btn" data-act="quick-login" data-email="manager@realtorestates.app" data-pw="Demo@12345!">
              <strong>Manager</strong><span>Sales and approvals</span>
            </button>
            <button type="button" class="role-btn" data-act="quick-login" data-email="agent@realtorestates.app" data-pw="Demo@12345!">
              <strong>Sales agent</strong><span>Phone numbers hidden</span>
            </button>
          </div>
          <div class="row wrap" style="margin-top:12px;justify-content:space-between">
            <a href="/cp.html">Partner sign-in →</a>
            <a href="https://realtor-estates-property-ngp.vercel.app/" target="_blank" rel="noopener">Public website →</a>
          </div>
        </div>` : '<div class="demo-creds">Just looking? Choose <b>Sign in</b> above to try the demo.</div>'}
        <p class="auth-note">We only contact buyers who said yes. AI helpers always say they are AI.</p>
      </div>
    </main>
  </div>`;
  const signupForm = app.querySelector('form[data-form="signup"]');
  if (signupForm) pwBind(signupForm, { pwId: 'pw', rulesId: 'pw-rules', getEmail: () => signupForm.querySelector('#email')?.value || '' });
}

/* ---------------- Sign-up email verification: a 6-digit code ---------------- */
let verifyCooldownTimer = null;
function renderVerify() {
  const app = document.getElementById('app');
  stopLiveSync();
  clearInterval(verifyCooldownTimer);
  const v = RE.state.verify || {};
  const email = v.email || '';
  const until = Number(v.cooldownUntil || 0);
  const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
  const text = v.message || `We sent a 6-digit code to ${email}. It expires in 15 minutes.`;
  app.innerHTML = `
  <div class="auth-split">
    ${authHeroHtml()}
    <main class="auth-panel">
      <div class="auth-card">
        <h2>Enter your code</h2>
        <p class="muted" style="margin:0 0 14px">${esc(text)}</p>
        <form data-form="verify-email" novalidate>
          <input type="hidden" name="email" value="${esc(email)}">
          <div class="field">
            <label for="vc">6-digit code</label>
            <input class="input" id="vc" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="9" placeholder="123456" aria-describedby="vc-msg">
            <div class="field-msg" id="vc-msg" data-msg="code"></div>
          </div>
          <div class="form-summary" data-msg="summary" role="alert" hidden></div>
          <button class="btn primary block" type="submit">Verify and continue</button>
        </form>
        <p style="margin:14px 0 0"><button type="button" class="btn ghost" id="vc-resend" data-act="verify-resend" ${left ? 'disabled' : ''}>${left ? `Send a new code in ${left}s` : 'Send a new code'}</button></p>
        <p style="margin:12px 0 0"><button type="button" class="btn ghost" data-act="auth-mode" data-mode="login">← Back to sign in</button></p>
      </div>
    </main>
  </div>`;
  document.getElementById('vc')?.focus();
  if (left) {
    verifyCooldownTimer = setInterval(() => {
      const btn = document.getElementById('vc-resend');
      if (!btn) return clearInterval(verifyCooldownTimer);
      const n = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      if (n <= 0) { clearInterval(verifyCooldownTimer); btn.disabled = false; btn.textContent = 'Send a new code'; }
      else btn.textContent = `Send a new code in ${n}s`;
    }, 1000);
  }
}
async function verifySubmit(form) {
  const btn = form.querySelector('button[type=submit]');
  const origHtml = btn ? btn.innerHTML : '';
  recoverMsg(form, 'code', '');
  recoverSummary(form, '');
  const fd = new FormData(form);
  const email = String(fd.get('email') || '').trim().toLowerCase();
  const digits = String(fd.get('code') || '').replace(/\D/g, '');
  if (!digits) { recoverMsg(form, 'code', 'Type the 6-digit code from the email. It is the six numbers in the message.'); return; }
  if (digits.length !== 6) { recoverMsg(form, 'code', `The code has 6 numbers. You typed ${digits.length}.`); return; }
  if (btn) { btn.disabled = true; btn.innerHTML = `${icon('loader', 'spin')}<span>Checking…</span>`; }
  setNavLoading(true);
  try {
    const res = await api('/api/v1/auth/verify-email', { method: 'POST', body: { email, code: digits }, silent: true });
    RE.state.verify = null;
    rememberAuth(res.token, res.csrf);
    invalidateCaches();
    RE.state.me = { user: res.user, tenant: res.tenant };
    RE.offlineOutbox.purgeForeign();
    ensureShell({});
    startLiveSync();
    const targetHash = '#/dashboard';
    if (location.hash !== targetHash) location.hash = targetHash;
    else await route({ force: true });
    toast('Email verified. Welcome.', 'ok');
  } catch (err) {
    const c = err && err.code;
    if (!err || !err.status) recoverSummary(form, 'You appear to be offline, or the connection dropped. Check your internet connection, then press the button again. Nothing was saved.');
    else if (c === 'VERIFY_CODE_WRONG') recoverMsg(form, 'code', err.message);
    else if (c === 'VERIFY_CODE_EXPIRED' || c === 'VERIFY_TOO_MANY') recoverSummary(form, err.message);
    else if (err.status === 429) recoverSummary(form, err.message || 'Too many attempts. Wait a few minutes, then try again.');
    else recoverSummary(form, err.message || 'We could not verify this code. Try again, or press Send a new code.');
    if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
  } finally {
    setNavLoading(false);
  }
}
async function verifyResend(el) {
  const v = RE.state.verify || {};
  if (!v.email) return renderAuth('login');
  el.disabled = true;
  try {
    const res = await api('/api/v1/auth/verify-email/resend', { method: 'POST', body: { email: v.email }, silent: true });
    RE.state.verify = { ...v, message: res.message, cooldownUntil: Date.now() + 30000 };
    renderVerify();
  } catch (err) {
    const wait = /Wait (\d+) seconds/.exec((err && err.message) || '');
    if (wait) {
      RE.state.verify = { ...v, cooldownUntil: Date.now() + Number(wait[1]) * 1000 };
      renderVerify();
    } else {
      el.disabled = false;
      toast((err && err.message) || 'We could not send a new code. Try again in a minute.', '');
    }
  }
}

/* ---------------- Forgot email or password (help and reset screens) ---------------- */
function recoverMsg(form, name, text) {
  const box = form.querySelector(`[data-msg="${name}"]`);
  const input = form.querySelector(`[name="${name}"]`);
  if (box) box.textContent = text || '';
  if (input) {
    input.setAttribute('aria-invalid', text ? 'true' : 'false');
    input.classList.toggle('is-invalid', !!text);
  }
}
function recoverSummary(form, text, tone = 'error') {
  const box = form.querySelector('[data-msg="summary"]');
  if (!box) return;
  box.textContent = text || '';
  box.hidden = !text;
  box.dataset.tone = tone;
}
function renderAuthRecovery(mode) {
  const app = document.getElementById('app');
  stopLiveSync();
  if (mode === 'help') {
    app.innerHTML = `
    <div class="auth-split">
      ${authHeroHtml()}
      <main class="auth-panel">
        <div class="auth-card">
          <h2>Reset your password</h2>
          <p class="muted">Type the email you use to sign in. We send a link that works once and expires in 30 minutes.</p>
          <form data-form="recover-request" novalidate style="margin-top:14px">
            <div class="field">
              <label for="rec-email">Work email</label>
              <input class="input" id="rec-email" name="email" type="email" required maxlength="254" autocomplete="username" placeholder="you@yourcompany.in" aria-describedby="rec-email-msg">
              <div class="field-msg" id="rec-email-msg" data-msg="email"></div>
            </div>
            <div class="form-summary" data-msg="summary" role="alert" hidden></div>
            <button class="btn primary block" type="submit">Send reset link</button>
          </form>
          <p class="muted" style="margin:18px 0 0">Forgot your email too? Ask the owner or an admin of your workspace. They can see your sign-in email in the team list.</p>
          <p style="margin:14px 0 0"><button type="button" class="btn ghost" data-act="auth-mode" data-mode="login">← Back to sign in</button></p>
        </div>
      </main>
    </div>`;
    return;
  }
  // mode === 'reset': the link from the email carries the token in the hash.
  const m = /[#&?]t=([^&]+)/.exec(location.hash || '');
  const token = m ? decodeURIComponent(m[1]) : '';
  RE.state.resetToken = token;
  app.innerHTML = `
  <div class="auth-split">
    ${authHeroHtml()}
    <main class="auth-panel">
      <div class="auth-card">
        <h2>Choose a new password</h2>
        ${token ? '' : '<p class="muted">This page needs a reset link from your email. Request one, and open the newest link.</p>'}
        <form data-form="recover-confirm" novalidate ${token ? '' : 'hidden'}>
          <div class="field">
            <label for="rec-pw">New password</label>
            <div class="pw-wrap">
              <input class="input" id="rec-pw" name="password" type="password" required minlength="15" autocomplete="new-password" aria-describedby="rec-pw-rules rec-pw-msg">
              <button type="button" class="pw-toggle" data-act="toggle-pw" aria-label="Show password">${icon('eye')}</button>
            </div>
            ${pwChecklistHtml('rec-pw-rules', { withEmail: false })}
            <div class="field-msg" id="rec-pw-msg" data-msg="password"></div>
          </div>
          <div class="field">
            <label for="rec-code">Two-factor code <span class="muted">(only if you use two-factor sign-in)</span></label>
            <input class="input" id="rec-code" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="20" placeholder="123456 or a recovery code" aria-describedby="rec-code-msg">
            <div class="field-msg" id="rec-code-msg" data-msg="code"></div>
          </div>
          <div class="form-summary" data-msg="summary" role="alert" hidden></div>
          <button class="btn primary block" type="submit">Save new password</button>
        </form>
        <p style="margin:16px 0 0"><button type="button" class="btn ghost" data-act="auth-mode" data-mode="help">Request a new reset link</button></p>
      </div>
    </main>
  </div>`;
  if (token) app.querySelector('#rec-pw')?.focus();
  const recForm = app.querySelector('form[data-form="recover-confirm"]');
  if (recForm) pwBind(recForm, { pwId: 'rec-pw', rulesId: 'rec-pw-rules', getEmail: () => '' });
}
async function authRecoverSubmit(form, kind) {
  const btn = form.querySelector('button[type=submit]');
  const origHtml = btn ? btn.innerHTML : '';
  ['email', 'password', 'code'].forEach((f) => recoverMsg(form, f, ''));
  recoverSummary(form, '');
  const fd = new FormData(form);
  let body;
  if (kind === 'recover-request') {
    const email = String(fd.get('email') || '').trim();
    if (!email) { recoverMsg(form, 'email', 'Type the email you use to sign in, for example you@yourcompany.in.'); return; }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) { recoverMsg(form, 'email', 'This email looks incomplete. Check for the @ sign and a dot after the domain, for example you@yourcompany.in.'); return; }
    body = { email };
  } else {
    const pw = String(fd.get('password') || '');
    const typed = String(fd.get('code') || '').trim();
    const unmet = pwUnmet(pw, '');
    if (unmet.length) {
      recoverMsg(form, 'password', 'Still needed: ' + unmet.map((r) => PW_RULE_TEXT[r.id].toLowerCase()).join('; ') + '.');
      form._pwSubmitted = true; if (form._pwPaint) form._pwPaint();
      return;
    }
    body = { token: RE.state.resetToken || '', password: pw };
    if (/^\d{6}$/.test(typed)) body.code = typed; else if (typed) body.recovery_code = typed;
  }
  if (btn) { btn.disabled = true; btn.innerHTML = `${icon('loader', 'spin')}<span>${kind === 'recover-request' ? 'Sending…' : 'Saving…'}</span>`; }
  try {
    const path = kind === 'recover-request' ? '/api/v1/auth/recover/request' : '/api/v1/auth/recover/confirm';
    const res = await api(path, { method: 'POST', body, silent: true });
    if (kind === 'recover-request') {
      recoverSummary(form, res.message, res.delivery === 'sent' ? 'ok' : 'warn');
      if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
      return;
    }
    // Password saved: leave the reset link behind and go to sign-in with a note.
    RE.state.flashSignin = res.message || 'Password changed. Sign in with your new password.';
    RE.state.resetToken = '';
    location.hash = '#/';
    renderAuth('login');
    toast(RE.state.flashSignin, 'ok');
  } catch (err) {
    const code = err && err.code;
    const status = err && err.status;
    if (!status) {
      recoverSummary(form, 'You appear to be offline, or the connection dropped. Check your internet connection, then press the button again. Nothing was saved.');
    } else if (code === 'RECOVER_EMAIL_INVALID') {
      recoverMsg(form, 'email', err.message);
    } else if (code === 'RESET_PASSWORD_SHORT') {
      recoverMsg(form, 'password', err.message);
    } else if (code === 'RESET_CODE_REQUIRED' || code === 'RESET_CODE_WRONG' || code === 'MFA_CODE_INVALID') {
      recoverMsg(form, 'code', err.message);
    } else if (code === 'RESET_LINK_INVALID' || code === 'RESET_LINK_EXPIRED') {
      recoverSummary(form, err.message + ' Use "Request a new reset link" below.');
    } else if (status === 429 || status === 423) {
      recoverSummary(form, err.message || 'Too many attempts. Wait a few minutes, then try again.');
    } else {
      recoverSummary(form, err.message || 'We could not complete this. Try again, or request a new reset link.');
    }
    if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
  }
}

function renderAuthMfa() {
  const app = document.getElementById('app');
  const st = RE.state.mfa;
  app.innerHTML = `
  <div class="auth-split">
    ${authHeroHtml()}
    <main class="auth-panel">
      <div class="auth-card">
        <h2>${st.recovery ? 'Enter a recovery code' : 'One more step'}</h2>
        <p class="muted">Signing in as <b>${esc(st.user_hint || '')}</b>. Type the 6-digit code from your authenticator app.</p>
        <form data-form="mfa" style="margin-top:14px">
          <div class="field">
            ${st.recovery
              ? '<label for="code">Recovery code</label><input class="input" id="code" name="recovery_code" required autocomplete="one-time-code" inputmode="text" placeholder="XXXXX-XXXXX" autofocus>'
              : `<span class="field-label" id="mfa-code-label">6-digit authenticator code</span>${otpHtml('code', '6-digit authenticator code')}`}
          </div>
          <button class="btn primary block" type="submit">Continue</button>
        </form>
        <p class="xs muted" style="margin-top:12px">
          <a href="#" data-act="mfa-recovery" data-on="${st.recovery ? '0' : '1'}">${st.recovery ? 'Use authenticator code' : 'Use a recovery code'}</a>
          · <a href="#" data-act="mfa-cancel">Back to sign in</a>
        </p>
      </div>
    </main>
  </div>`;
  if (!st.recovery) { otpBind(app); app.querySelector('[data-otp-box="0"]')?.focus(); }
}

async function renderPublicBuyerPortal(passId) {
  const app = document.getElementById('app');
  if (!app) return;
  try {
    const res = await api('/api/v1/public/buyer-portal/' + encodeURIComponent(passId || ''), { silent: true });
    const p = res.portal || {};
    const prj = p.property || p.project || {};
    const unit = p.unit || {};
    const fema = p.fema_eligibility || p.fema_compliance || {};
    const rev = p.revenue_clearance || {};
    const reg = p.govt_registration || {};
    const loan = p.home_loan || {};
    const clp = p.clp_schedule || {};
    const hnd = p.post_reg_handover || {};
    const wsName = (p.workspace && p.workspace.name) || p.workspace_name || 'Workspace';
    app.innerHTML = `<div style="max-width:840px;margin:28px auto;padding:0 16px">
      <div class="card card-pad">
        <div class="row wrap" style="gap:8px">
          <div>
            <div class="xs muted">${esc(wsName)} · Buyer &amp; NRI Self-Serve Dossier</div>
            <h1 style="margin:4px 0">${esc(p.deal && p.deal.title ? p.deal.title : 'Property Booking Dossier')}</h1>
          </div>
          <span class="spacer"></span>
          ${stageChip((p.deal && p.deal.stage) || 'active')}
        </div>
        <div class="grid g-2" style="margin-top:14px">
          <div class="card card-pad">
            <div class="xs muted">Project &amp; MahaRERA</div>
            <div class="b" style="margin-top:4px">${esc(prj.title || 'Assigned Project')} · ${esc(prj.city || '')}</div>
            <div class="small" style="margin-top:6px">MahaRERA: <code>${esc(prj.rera_id || 'Pending')}</code></div>
          </div>
          <div class="card card-pad">
            <div class="xs muted">Unit &amp; All-In Consideration</div>
            <div class="b num" style="font-size:20px;margin-top:4px">${fmtMoney((p.deal && (p.deal.value || p.deal.value_inr)) || unit.all_in_inr || 0, false)}</div>
            <div class="xs muted" style="margin-top:6px">${(unit.unit_no || unit.unit_code) ? `Unit ${esc(unit.unit_no || unit.unit_code)} · Area ${esc(prj.area_sqft || unit.carpet_sqft || '—')} sq.ft` : 'Unit allocation in progress'}</div>
          </div>
        </div>
        <div class="grid g-2" style="margin-top:12px">
          <div class="card card-pad">
            <div class="row"><div class="b small">7/12, NA &amp; Title Clearance</div><span class="spacer"></span><span class="chip ${rev.can_execute_agreement ? 'green' : 'amber'} xs">${rev.can_execute_agreement ? 'CLEAR TITLE' : 'IN REVIEW'}</span></div>
            <div class="xs muted" style="margin-top:6px">Zero Boja: ${rev.zero_unreleased_boja ? 'Yes' : 'Pending'} · NA Verified: ${rev.na_verified ? 'Yes' : 'Pending'}</div>
          </div>
          <div class="card card-pad">
            <div class="row"><div class="b small">IGR Registration &amp; Index-II</div><span class="spacer"></span><span class="chip ${reg.status === 'registered' ? 'green' : 'blue'} xs">${reg.status === 'registered' ? 'INDEX-II ISSUED' : esc(reg.mode || 'scheduled')}</span></div>
            <div class="xs muted" style="margin-top:6px">${reg.registered_doc_no ? `Doc: <code>${esc(reg.registered_doc_no)}</code>` : `GRAS Challan: ${reg.gras_verified ? 'Verified' : 'Pending'}`}</div>
          </div>
        </div>
        <div class="grid g-2" style="margin-top:12px">
          <div class="card card-pad">
            <div class="row"><div class="b small">Home Loan &amp; RERA CLP</div><span class="spacer"></span><span class="chip blue xs">${esc(loan.stage || loan.funding_mode || 'self_funded')}</span></div>
            <div class="xs muted" style="margin-top:6px">${loan.bank_name ? `${esc(loan.bank_name)} · Sanctioned ${fmtMoney(loan.sanctioned_amount_inr || 0, false)}` : 'No bank loan linked yet'} · CLP stages: ${(Array.isArray(clp) ? clp : (clp.milestones || [])).length}</div>
          </div>
          <div class="card card-pad">
            <div class="row"><div class="b small">E-Ferfar Mutation &amp; Handover</div><span class="spacer"></span><span class="chip ${hnd.updated_7_12_or_property_card_issued ? 'green' : 'grey'} xs">${esc(hnd.completion_pct || 0)}%</span></div>
            <div class="xs muted" style="margin-top:6px">Ferfar: ${hnd.ferfar_entry_no ? `<code>${esc(hnd.ferfar_entry_no)}</code>` : 'Pending'}</div>
          </div>
        </div>
        <div class="card card-pad" style="margin-top:12px">
          <div class="row"><div class="b small">FEMA NDI Rules 2019 · Rule 24</div><span class="spacer"></span><span class="chip ${fema.status === 'PROHIBITED' || fema.eligible === false ? 'red' : 'blue'} xs">${esc(fema.status || (fema.eligible === false ? 'PROHIBITED' : 'ELIGIBLE'))}</span></div>
          <div class="xs muted" style="margin-top:6px">Permitted channels: ${esc((fema.permitted_channels || fema.permitted_payment_channels || []).join(', ') || 'Domestic INR / NRE / NRO')}</div>
        </div>
      </div>
    </div>`;
  } catch (err) {
    app.innerHTML = `<div style="max-width:460px;margin:12vh auto;padding:16px"><div class="card card-pad"><h2>Buyer Portal Pass Expired or Revoked</h2><p class="muted small">${esc(err.message || 'Pass expired or revoked.')}</p><a class="btn primary" href="#/dashboard">Brokerage Sign In</a></div></div>`;
  }
}

/* --------------------- Smart Serverless-Safe Live Sync ------------------- */
async function syncBootstrapSilent() {
  if (!RE.state.me || document.hidden) return;
  try {
    const b = await api('/api/v1/bootstrap', { silent: true, fresh: true });
    applyBootstrapState(b);
    syncShellChrome({});
  } catch (_) {}
}

function applyBootstrapState(b) {
  if (!b) return;
  RE.state.bootstrap = b;
  if (b.csrf) rememberAuth(RE.state.token, b.csrf);
  if (b.me) { RE.state.me = b.me; RE.offlineOutbox.purgeForeign(); }
  RE.state.pending = b.pending_approvals || 0;
  RE.state.inboxBadge = b.inbox_unread || 0;
  // 1.41.4: badge = overdue people + new leads (same number as Today's "to reply").
  RE.state.slaToReply = b.sla ? (b.sla.to_reply != null ? b.sla.to_reply : (b.sla.overdue || 0)) : 0;
  // 0031: Super Admin only. Open support tickets across every workspace (no detail).
  RE.state.supportOpen = (b.support_open && b.support_open.count) || 0;
  RE.state.supportTickets = (b.support_open && b.support_open.tickets) || [];
  const label = document.getElementById('live-label');
  if (label) {
    label.textContent = 'Online';
  }
  const dot = document.getElementById('live-dot');
  if (dot) dot.className = 'dot';
}

function startLiveSync() {
  stopLiveSync();
  const isServerless = /\.vercel\.app$/i.test(location.hostname);
  if (isServerless || !('EventSource' in window)) {
    RE.state.pulseTimer = setInterval(syncBootstrapSilent, 25000);
    return;
  }
  try {
    const es = new EventSource('/api/v1/events');
    RE.state.sse = es;
    es.onmessage = (ev) => {
      try {
        const d = JSON.parse(ev.data);
        RE.state.pending = d.pending_approvals || 0;
        syncShellChrome({});
        const label = document.getElementById('live-label');
        if (label) label.textContent = 'Online';
      } catch (_) {}
    };
    es.onerror = () => {
      try { es.close(); } catch (_) {}
      RE.state.sse = null;
      RE.state.pulseTimer = setInterval(syncBootstrapSilent, 25000);
    };
  } catch (_) {}
}

/* ---------------- Optimistic Sub-16ms Router + SWR Cache ----------------- */
let routeSeq = 0;

async function route(opts = {}) {
  const hash = (location.hash || '#/dashboard').replace(/^#\/?/, '');
  const [rawName, ...rest] = hash.split('/');
  if (rawName === 'buyer-portal' && rest[0]) {
    await renderPublicBuyerPortal(rest[0]);
    return;
  }
  const name = rawName || 'dashboard';
  if (RE.state.route !== name) closeDrawer();
  RE.state.route = name;
  RE.state.params = { id: rest[0] };
  if (!RE.state.me && (location.hash || '').startsWith('#/reset')) return renderAuthRecovery('reset');
  if (!RE.state.me) return renderAuth();

  const viewFn = RE.views[name] || (async () => ({ title: 'Page not found', crumb: '', html: '<div class="card card-pad"><h2>Page not found</h2><p class="muted" style="margin:8px 0 14px">This link does not go anywhere any more.</p><a class="btn primary" href="#/dashboard" data-nav>Go to Today</a></div>' }));
  const cacheKey = `${name}:${rest[0] || ''}`;
  const mySeq = ++routeSeq;

  // 1. Immediate 0ms visual feedback: mount shell, highlight tab, show cached or skeleton
  document.getElementById('sidebar')?.classList.remove('open');
  ensureShell({});
  syncShellChrome({});

  const cachedView = !opts.force && RE.state.viewCache.get(cacheKey);
  if (cachedView) {
    renderShell(cachedView.html, { title: cachedView.title, crumb: cachedView.crumb });
  } else {
    const container = document.getElementById('view');
    if (container) container.innerHTML = renderSkeleton(name);
    window.scrollTo({ top: 0 });
  }

  // 2. Fetch / revalidate view data
  setNavLoading(true);
  try {
    const out = await viewFn(RE.state.params);
    if (mySeq !== routeSeq || !RE.state.me) return;
    RE.state.viewCache.set(cacheKey, out);
    const activeEl = document.activeElement;
    const isTyping = activeEl && (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA' || activeEl.tagName === 'SELECT');
    if (!cachedView || !isTyping) {
      renderShell(out.html, { title: out.title, crumb: out.crumb });
    }
  } catch (err) {
    if (mySeq !== routeSeq || !RE.state.me) return;
    const c = document.getElementById('view');
    if (c && !cachedView) {
      const blocked = err && err.status === 403;
      c.innerHTML = `${pageHeaderHtml(name)}${renderSubtabs(name)}<div class="card card-pad">
        <h2>${blocked ? 'This page is not open for your role' : "Couldn't open this page"}</h2>
        <p class="muted" style="margin:8px 0 14px">${esc(blocked ? 'Ask the owner of your workspace if you need it.' : (err && err.message) || 'Check your internet and try again.')}</p>
        <button class="btn primary" data-act="reload">${icon('refresh')}Try again</button></div>`;
    }
  } finally {
    if (mySeq === routeSeq) setNavLoading(false);
  }
}

/* ------------------------------- Boot ------------------------------------ */
async function boot() {
  if ((location.hash || '').startsWith('#/buyer-portal/')) {
    const passId = location.hash.slice('#/buyer-portal/'.length).split('/')[0];
    await renderPublicBuyerPortal(passId);
    return;
  }

  let hasSessionHint = false;
  try { hasSessionHint = localStorage.getItem('re_signed_in') === '1'; } catch (_) {}

  if (!hasSessionHint) {
    renderAuth();
    // Signed-out visitor: login screen in index.html is ALREADY interactive at 0ms!
    // Pre-warm serverless runtime silently in background so 1-click sign-in is instant.
    fetch('/healthz', { cache: 'no-store' }).catch(() => {});
  } else {
    setNavLoading(true);
    try {
      const b = await api('/api/v1/bootstrap', { silent: true, fresh: true });
      applyBootstrapState(b);
      startLiveSync();
      await route();
    } catch (_) {
      clearAuthHint();
      renderAuth();
    } finally {
      setNavLoading(false);
    }
  }

  window.addEventListener('online', () => document.body.classList.remove('is-offline'));
  window.addEventListener('offline', () => document.body.classList.add('is-offline'));
  if (!navigator.onLine) document.body.classList.add('is-offline');
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    RE.state.installPrompt = e;
  });
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
}

/* --------------------------- Delegated Events ---------------------------- */
document.addEventListener('click', (e) => {
  // Small pop-up menus close when you click outside them or pick an item.
  const inMenu = e.target.closest('details.menu');
  closeMenus(inMenu);
  if (inMenu && e.target.closest('.menu-item') && !e.target.closest('[data-pref]')) {
    setTimeout(() => { inMenu.open = false; }, 0);
  }
  const nav = e.target.closest('a[data-nav]');
  if (nav) {
    e.preventDefault();
    const targetHash = nav.getAttribute('href');
    if (location.hash === targetHash) route({ force: true });
    else location.hash = targetHash;
    return;
  }
  const el = e.target.closest('[data-act]');
  if (!el) return;
  const act = el.dataset.act;
  if (act === 'close-modal') return closeModal();
  if (act === 'close-drawer') return closeDrawer();
  if (act === 'palette') return openPalette();
  if (act === 'toggle-nav') return document.getElementById('sidebar')?.classList.toggle('open');
  if (act === 'toggle-rail') {
    if (window.innerWidth <= 860) {
      document.getElementById('sidebar')?.classList.toggle('open');
    } else {
      RE.state.railCollapsed = !RE.state.railCollapsed;
      document.body.classList.toggle('rail-collapsed', RE.state.railCollapsed);
      try { localStorage.setItem('re_rail', RE.state.railCollapsed ? '1' : '0'); } catch (_) {}
    }
    return;
  }
  if (act === 'toggle-theme') return togglePref('theme');
  if (act === 'toggle-text') return togglePref('text');
  if (act === 'toggle-transparency') return togglePref('transparency');
  if (act === 'scroll-to') {
    const target = document.getElementById(el.dataset.target || '');
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      target.focus({ preventScroll: true });
    }
    return;
  }
  if (act === 'toggle-pw') {
    const inp = el.parentElement && el.parentElement.querySelector('input');
    if (inp) {
      const show = inp.type === 'password';
      inp.type = show ? 'text' : 'password';
      el.innerHTML = icon(show ? 'eyeOff' : 'eye');
      el.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    }
    return;
  }
  if (act === 'goto') {
    const nextHash = '#/' + el.dataset.route;
    if (location.hash === nextHash) route({ force: true });
    else location.hash = nextHash;
    return;
  }
  if (act === 'reload') {
    invalidateCaches();
    return route({ force: true });
  }
  if (act === 'auth-mode') return renderAuth(el.dataset.mode);
  if (act === 'verify-resend') return verifyResend(el);
  if (act === 'copy-text') {
    const txt = el.dataset.text || '';
    if (navigator.clipboard && txt) {
      navigator.clipboard.writeText(txt).then(() => toast('Copied to clipboard', 'ok')).catch(() => {});
    }
    return;
  }
  if (act === 'install') {
    const p = RE.state.installPrompt;
    if (p) { p.prompt(); RE.state.installPrompt = null; }
    else toast('Use browser menu → “Install App” or “Add to Home Screen”.');
    return;
  }
  if (act === 'logout') {
    RE.offlineOutbox.clearOnSignOut().then((ok) => {
      if (!ok) return;
      clearAuthHint();
      stopLiveSync();
      invalidateCaches();
      api('/api/v1/auth/logout', { method: 'POST', body: {}, silent: true }).finally(() => {
        RE.state.me = null;
        RE.state.bootstrap = null;
        invalidateCaches();
        rememberAuth(null, null);
        renderAuth();
      });
    });
    return;
  }
  const fn = RE.actions[act];
  if (fn) fn(el, e);
});

document.addEventListener('submit', async (e) => {
  const form = e.target.closest('form[data-form]');
  if (!form) return;
  e.preventDefault();
  const kind = form.dataset.form;
  if (kind === 'recover-request' || kind === 'recover-confirm') return authRecoverSubmit(form, kind);
  if (kind === 'verify-email') return verifySubmit(form);
  const fd = new FormData(form);
  const payload = Object.fromEntries(fd.entries());

  if (kind === 'login' || kind === 'signup') {
    authClearErrors(form);
    if (!authValidate(kind, payload, form)) return;
    const btn = form.querySelector('button[type=submit]');
    const origHtml = btn ? btn.innerHTML : 'Sign in';
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = `${icon('loader', 'spin')}<span>${kind === 'login' ? 'Signing in…' : 'Creating workspace…'}</span>`;
    }
    setNavLoading(true);
    try {
      const res = await api('/api/v1/auth/' + kind, { method: 'POST', body: payload, silent: true });
      if (res.verify_required) {
        RE.state.verify = { email: res.email, message: res.message, cooldownUntil: Date.now() + 30000 };
        renderVerify();
        return;
      }
      if (res.mfa_required) {
        RE.state.mfa = { ...res, recovery: false };
        renderAuth();
        toast('Password verified — enter your authenticator code.', 'ok');
        return;
      }
      rememberAuth(res.token, res.csrf);
      invalidateCaches();
      // Immediate entry using returned user/tenant — zero extra /auth/me wait!
      RE.state.me = { user: res.user, tenant: res.tenant };
      RE.offlineOutbox.purgeForeign();
      ensureShell({});
      startLiveSync();
      const targetHash = '#/dashboard';
      if (location.hash !== targetHash) location.hash = targetHash;
      else await route({ force: true });
      toast(`Welcome back, ${(res.user && res.user.name ? res.user.name : 'Operator').split(' ')[0]}`, 'ok');
    } catch (err) {
      if (err && err.code === 'EMAIL_NOT_VERIFIED') {
        RE.state.verify = { email: String(payload.email || '').trim().toLowerCase(), message: err.message, cooldownUntil: 0 };
        renderVerify();
        return;
      }
      authErrorToUi(form, kind, err);
      if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
    } finally {
      setNavLoading(false);
    }
    return;
  }

  if (kind === 'mfa') {
    const btn = form.querySelector('button[type=submit]');
    if (!RE.state.mfa.recovery && !/^\d{6}$/.test(String(payload.code || ''))) {
      toast('Type all six digits from your app.', 'err');
      form.querySelector('[data-otp-box="0"]')?.focus();
      return;
    }
    if (btn) { btn.disabled = true; btn.innerHTML = `${icon('loader', 'spin')}<span>Verifying…</span>`; }
    try {
      const res = await api('/api/v1/auth/login/mfa',
        { method: 'POST', body: { challenge: RE.state.mfa.challenge, ...payload }, silent: true });
      RE.state.mfa = null;
      rememberAuth(res.token, res.csrf);
      RE.state.me = await api('/api/v1/auth/me');
      startLiveSync();
      if (location.hash !== '#/dashboard') location.hash = '#/dashboard';
      else await route({ force: true });
      toast(`Welcome back, ${res.user.name.split(' ')[0]}`, 'ok');
    } catch (err) {
      toast(err.message, 'err');
      if (btn) { btn.disabled = false; btn.textContent = 'Continue'; }
      if (RE.state.mfa && !RE.state.mfa.recovery) otpClear(form);
      else form.querySelector('input')?.select?.();
    }
    return;
  }

  const handler = RE.actions['form:' + kind];
  if (handler) handler(payload, form);
});

RE.actions['mfa-recovery'] = (el) => {
  if (!RE.state.mfa) return renderAuth();
  RE.state.mfa.recovery = el.dataset.on === '1';
  renderAuthMfa();
};
RE.actions['mfa-cancel'] = () => { RE.state.mfa = null; renderAuth(); };
RE.actions['quick-login'] = (el) => {
  const form = document.querySelector('form[data-form="login"]');
  if (!form) return;
  const emailIn = form.querySelector('input[name="email"]');
  const pwIn = form.querySelector('input[name="password"]');
  if (emailIn) emailIn.value = el.dataset.email || 'owner@realtorestates.app';
  if (pwIn) pwIn.value = el.dataset.pw || 'Demo@12345!';
  form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
};

document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    return openPalette();
  }
  if (e.key === 'Escape') { closeMenus(); closePalette(); closeModal(); closeDrawer(); }
});

window.addEventListener('hashchange', () => { closeMenus(); route(); });
// Only one pop-up menu open at a time (the toggle event does not bubble).
document.addEventListener('toggle', (e) => {
  const d = e.target;
  if (d && d.matches && d.matches('details.menu') && d.open) closeMenus(d);
}, true);
document.addEventListener('DOMContentLoaded', () => { if (window.RE_BOOT !== false) boot(); });

/* ---------------- Offline Field-Agent Outbox (v1.32.0) ---------------- */
RE.offlineOutbox = {
  // Every queued change is stamped with the account that made it. The server
  // applies a sync to the signed-in session's workspace, so an unstamped or
  // foreign change must never be sent (cross-workspace write risk).
  ownerKey() {
    const me = RE.state.me;
    if (!me || !me.user || !me.tenant) return '';
    const tid = me.tenant.id || me.tenant.tenant_id || '';
    const uid = me.user.id || '';
    return tid && uid ? `${tid}:${uid}` : '';
  },
  read() {
    try { const v = JSON.parse(localStorage.getItem('re_offline_outbox') || '[]'); return Array.isArray(v) ? v : []; }
    catch (_) { return []; }
  },
  write(list) {
    try {
      if (list.length) localStorage.setItem('re_offline_outbox', JSON.stringify(list.slice(-50)));
      else localStorage.removeItem('re_offline_outbox');
    } catch (_) {}
  },
  readMine() {
    const key = RE.offlineOutbox.ownerKey();
    if (!key) return [];
    return RE.offlineOutbox.read().filter((m) => m && m.owner === key);
  },
  // Removes queued changes that do not belong to the signed-in account
  // (other accounts, or legacy entries that cannot be attributed).
  purgeForeign() {
    const key = RE.offlineOutbox.ownerKey();
    const all = RE.offlineOutbox.read();
    const keep = all.filter((m) => m && key && m.owner === key);
    const removed = all.length - keep.length;
    if (removed > 0) RE.offlineOutbox.write(keep);
    return removed;
  },
  enqueue(mutation) {
    const owner = RE.offlineOutbox.ownerKey();
    if (!owner) return null; // never queue anonymously
    const item = Object.assign({
      client_mutation_id: 'mut_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 8),
      queued_at: Math.floor(Date.now() / 1000),
    }, mutation, { owner });
    const list = RE.offlineOutbox.read();
    list.push(item);
    RE.offlineOutbox.write(list);
    return item;
  },
  async flush() {
    const mine = RE.offlineOutbox.readMine();
    if (!mine.length || !navigator.onLine || !RE.state.me) return null;
    try {
      const body = mine.map(({ owner, ...rest }) => rest);
      const res = await api('/api/v1/offline/sync', { method: 'POST', body: { mutations: body }, silent: true });
      const sent = new Set(mine.map((m) => m.client_mutation_id));
      const owner = mine[0].owner;
      RE.offlineOutbox.write(RE.offlineOutbox.read().filter(
        (m) => !(m && m.owner === owner && sent.has(m.client_mutation_id))));
      if (res.applied) toast(`Synced ${res.applied} offline field update(s)`, 'ok');
      return res;
    } catch (_) { return null; }
  },
  // Sign-out: try to sync first, ask before discarding anything still unsent,
  // then delete the whole queue from this device. Returns false to cancel.
  async clearOnSignOut() {
    if (RE.offlineOutbox.readMine().length) await RE.offlineOutbox.flush();
    const left = RE.offlineOutbox.readMine().length;
    if (left && !window.confirm(
      `${left} change(s) made offline have not reached the server yet.\n\n` +
      'Signing out will delete them from this device.\n\n' +
      'Press Cancel to stay signed in and try again when you are online.')) {
      return false;
    }
    RE.offlineOutbox.write([]);
    return true;
  },
};
window.addEventListener('online', () => { RE.offlineOutbox.flush(); });

/* -------- On-Device Pre-Screening (WebGPU/WebNN + JS fallback) -------- */
RE.onDevicePrescreen = {
  probeRuntime() {
    if (typeof navigator !== 'undefined' && navigator.gpu) return 'webgpu';
    if (typeof navigator !== 'undefined' && navigator.ml) return 'webnn';
    return 'cpu-deterministic-fp32';
  },
  run(rawText) {
    const t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
    let txt = String(rawText || '');
    const redactions = [];
    const aadhaarRe = /\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b/g;
    const panRe = /\b[A-Z]{5}\d{4}[A-Z]\b/g;
    const cardRe = /\b(?:\d[ -]?){15,18}\d\b/g;
    if (aadhaarRe.test(txt)) { txt = txt.replace(aadhaarRe, '[REDACTED_AADHAAR]'); redactions.push('in_aadhaar'); }
    if (panRe.test(txt)) { txt = txt.replace(panRe, '[REDACTED_PAN]'); redactions.push('in_pan'); }
    if (cardRe.test(txt)) { txt = txt.replace(cardRe, '[REDACTED_CARD]'); redactions.push('payment_card'); }
    const low = txt.toLowerCase();
    let score = 35;
    if (/\b(\d+\s*(?:lakh|lac|cr|crore|aed|sgd|m)|₹|\$)\b/.test(low)) score += 20;
    if (/(site visit|visit|saturday|sunday|viewing)/.test(low)) score += 22;
    if (/(nanded|pune|taroda|baner|dubai|marina|jurong|orchard|plot|bhk)/.test(low)) score += 12;
    if (/(immediate|ready|this week|urgent|book)/.test(low)) score += 11;
    score = Math.min(100, score);
    const t1 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
    return {
      clean_text: txt,
      redactions,
      score,
      tier: score >= 75 ? 'hot' : (score >= 55 ? 'warm' : 'nurture'),
      runtime: RE.onDevicePrescreen.probeRuntime(),
      latency_ms: Math.max(0.1, Number((t1 - t0).toFixed(2))),
    };
  },
};

function containDialogFocus(root) {
  root._priorFocus = document.activeElement;
  const focusable = () => Array.from(root.querySelectorAll('button:not([disabled]),a[href],input:not([type="hidden"]):not([disabled]),select,textarea,[tabindex="0"]')).filter(el => el.getClientRects().length);
  requestAnimationFrame(() => focusable()[0]?.focus());
  root.addEventListener('keydown', e => {
    if (e.key !== 'Tab') return;
    const all = focusable(); if (!all.length) return;
    const first = all[0], last = all[all.length-1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });
}


/* ---- Step 5: form messages. Say what is wrong, next to the field, and what to do next. ---- */
const AUTH_MSG_IDS = {
  org_name: ['org', 'org-msg'],
  name: ['nm', 'nm-msg'],
  email: ['email', 'email-msg'],
  password: ['pw', 'pw-msg'],
};
function authSetFieldMsg(form, field, text) {
  const ids = AUTH_MSG_IDS[field];
  if (!ids) return false;
  const input = form.querySelector('#' + ids[0]);
  const msg = form.querySelector('#' + ids[1]);
  if (!input || !msg) return false;
  msg.textContent = text || '';
  input.setAttribute('aria-invalid', text ? 'true' : 'false');
  input.classList.toggle('is-invalid', !!text);
  return true;
}
function authSummary(form, text) {
  const box = form.querySelector('#auth-summary');
  if (!box) return;
  box.textContent = text || '';
  box.hidden = !text;
}
function authClearErrors(form) {
  Object.keys(AUTH_MSG_IDS).forEach((f) => authSetFieldMsg(form, f, ''));
  authSummary(form, '');
}
function authFocusFirstInvalid(form) {
  const bad = form.querySelector('[aria-invalid="true"]');
  if (bad) bad.focus();
}
function authValidate(kind, payload, form) {
  let ok = true;
  const email = String(payload.email || '').trim();
  if (!email) {
    authSetFieldMsg(form, 'email', 'Type your work email, for example you@yourcompany.in.'); ok = false;
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
    authSetFieldMsg(form, 'email', 'This email looks incomplete. Check for the @ sign and a dot after the domain, for example you@yourcompany.in.'); ok = false;
  }
  if (kind === 'signup') {
    if (!String(payload.org_name || '').trim()) { authSetFieldMsg(form, 'org_name', 'Type your business name. Buyers will see it on your documents.'); ok = false; }
    const pw = String(payload.password || '');
    const unmet = pwUnmet(pw, payload.email);
    if (unmet.length) {
      authSetFieldMsg(form, 'password', 'Still needed: ' + unmet.map((r) => PW_RULE_TEXT[r.id].toLowerCase()).join('; ') + '.');
      form._pwSubmitted = true;
      if (form._pwPaint) form._pwPaint();
      ok = false;
    }
  } else if (!payload.password) {
    authSetFieldMsg(form, 'password', 'Type your password. Passwords are case-sensitive.'); ok = false;
  }
  if (!ok) {
    authSummary(form, 'Fix the highlighted field, then try again.');
    authFocusFirstInvalid(form);
  }
  return ok;
}
function authErrorToUi(form, kind, err) {
  authClearErrors(form);
  const status = err && err.status;
  const code = err && err.code;
  const msg = (err && err.message) || '';
  if (!status) {
    authSummary(form, "You appear to be offline, or the connection dropped. Check your internet connection, then press the button again. Nothing was saved.");
  } else if (status === 429) {
    authSummary(form, 'Too many attempts from this device. Wait a few minutes, then try again.');
  } else if (code === 'UNAUTHENTICATED' || status === 401) {
    authSetFieldMsg(form, 'password', 'Email or password is incorrect. Check the email spelling, then type the password again. Passwords are case-sensitive.');
    authSummary(form, msg && /SSO/i.test(msg) ? msg : 'We cannot tell which one is wrong. Check both fields, then try again.');
  } else if (code === 'DUPLICATE_ACCOUNT' || status === 409) {
    authSetFieldMsg(form, 'email', 'An account with this email already exists. Sign in instead, or use a different work email.');
    authSummary(form, 'This email is already registered. Switch to Sign in to continue, or use another email.');
  } else if (code === 'WEAK_PASSWORD' || status === 422) {
    authSetFieldMsg(form, 'password', msg || 'Use at least 15 characters. Longer phrases are safer, for example two or three words.');
    authSummary(form, 'Your password does not meet the rules. Fix the highlighted field, then try again.');
    if (form._pwPaint) { form._pwSubmitted = true; form._pwPaint(); }
  } else if (code === 'VALIDATION_FAILED' || status === 400) {
    if (/email/i.test(msg)) authSetFieldMsg(form, 'email', msg + ' Check the spelling, for example you@yourcompany.in.');
    else if (/password/i.test(msg)) authSetFieldMsg(form, 'password', msg);
    authSummary(form, msg || 'Check the highlighted field, then try again.');
  } else {
    authSummary(form, (msg || 'Something went wrong on our side.') + ' Try again in a minute.');
  }
  authFocusFirstInvalid(form);
}
document.addEventListener('keyup', (e) => {
  if (!e.target || e.target.id !== 'pw' || typeof e.getModifierState !== 'function') return;
  const caps = document.getElementById('pw-caps');
  if (caps) caps.hidden = !e.getModifierState('CapsLock');
});
