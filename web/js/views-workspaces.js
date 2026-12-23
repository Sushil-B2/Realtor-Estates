'use strict';

/* Focused operational workspaces. Existing legacy routes and actions remain intact. */
function workspacePage(title, sub, body, action = '') {
  return { title, crumb: workspaceForRoute(RE.state.route).label,
    html: `<div class="page-head"><div><h1>${esc(title)}</h1><div class="sub">${esc(sub)}</div></div>${action}</div>${body}` };
}
function workspaceTable(headers, rows) {
  return `<div class="card" style="overflow:auto"><table class="data resp-cards"><thead><tr>${headers.map(h => `<th scope="col">${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.length ? rows.join('') : `<tr><td colspan="${headers.length}"><div class="empty">No records to show.</div></td></tr>`}</tbody></table></div>`;
}
RE.views.overview = RE.views.dashboard;

/* ---------------------- Today · My day (docs/52) ---------------------- */
/* One list, most urgent first: reply now, missed calls, new leads, visits,
   hot leads, waiting deals, to-dos. Every row opens the person or deal. */
const TODAY_DONE_VISITS = ['cancelled', 'completed', 'no_show'];

function greetingWord(d = new Date()) {
  const h = d.getHours();
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

function sameLocalDay(ts, ref = new Date()) {
  if (!ts) return false;
  const d = new Date(Number(ts) * 1000);
  return d.getFullYear() === ref.getFullYear() && d.getMonth() === ref.getMonth() && d.getDate() === ref.getDate();
}

function waitedFor(sec) {
  const s = Math.max(0, Number(sec) || 0);
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min`;
  if (s < 86400) return `${Math.round(s / 3600)} h`;
  const days = Math.round(s / 86400);
  return `${days} ${days === 1 ? 'day' : 'days'}`;
}

function tqRow({ openAct, openId, name, why, btn, btnAct, btnId, primary }) {
  const main = `<span class="tq-name">${esc(name)}</span><span class="tq-why">${esc(why)}</span>`;
  return `<div class="tq-row">
    ${openAct ? `<button type="button" class="tq-open" data-act="${openAct}" data-id="${esc(openId)}">${main}</button>` : `<div class="tq-open static">${main}</div>`}
    ${btn ? `<button type="button" class="btn sm ${primary ? 'primary' : ''}" data-act="${btnAct}" data-id="${esc(btnId)}">${esc(btn)}</button>` : ''}
  </div>`;
}

/* Today shows the top 3 of each queue. The rest is one click away ("See all"). */
const TODAY_ROWS_SHOWN = 3;
function tqSection({ id, tone, title, count, rows, empty, more }) {
  const shown = rows.slice(0, TODAY_ROWS_SHOWN);
  const left = Math.max(0, (count || rows.length) - shown.length);
  return `<section class="tq-sec" id="${id}" tabindex="-1" aria-labelledby="${id}-h">
    <div class="tq-head"><span class="tdot ${tone}" aria-hidden="true"></span><h2 id="${id}-h">${esc(title)}</h2>
      <span class="tq-count">${fmtNum(count)}</span>
      ${more ? `<a class="tq-more" href="#/${more}" data-nav>${left > 0 ? `See all ${fmtNum(count)}` : 'See all'}</a>` : ''}</div>
    ${shown.length ? `<div class="tq-list">${shown.join('')}</div>` : `<p class="tq-empty">${esc(empty)}</p>`}
  </section>`;
}

/* 1.41.8: each person picks which Today cards they see and in what order. */
const HOME_CARDS_DEFAULT = ['tq-reply', 'tq-overdue', 'tq-missed', 'tq-visits', 'tq-hot', 'tq-wait', 'tq-todo'];
const HOME_CARD_NAMES = {
  'tq-reply': 'Reply now', 'tq-overdue': 'Overdue to-dos', 'tq-missed': 'Missed calls',
  'tq-visits': 'Site visits', 'tq-hot': 'Hot leads', 'tq-wait': 'Deals waiting for you', 'tq-todo': 'To-do',
};
let homeDraft = null;

function homeLayout() {
  const raw = ((RE.state.me || {}).user || {}).home_layout || {};
  const order = (raw.order || []).filter((id) => HOME_CARDS_DEFAULT.includes(id));
  HOME_CARDS_DEFAULT.forEach((id) => { if (!order.includes(id)) order.push(id); });
  return { order, hidden: (raw.hidden || []).filter((id) => HOME_CARDS_DEFAULT.includes(id)) };
}

function homeDraftRows() {
  return homeDraft.order.map((id, i) => {
    const off = homeDraft.hidden.includes(id);
    const name = esc(HOME_CARD_NAMES[id]);
    return `<li style="display:flex;gap:8px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)">
      <span style="flex:1"><b>${name}</b>${off ? ' <span class="chip xs">Hidden</span>' : ''}</span>
      <button type="button" class="btn" data-act="home-move" data-id="${id}" data-dir="-1" ${i === 0 ? 'disabled' : ''} aria-label="Move ${name} up">Up</button>
      <button type="button" class="btn" data-act="home-move" data-id="${id}" data-dir="1" ${i === homeDraft.order.length - 1 ? 'disabled' : ''} aria-label="Move ${name} down">Down</button>
      <button type="button" class="btn" data-act="home-toggle" data-id="${id}">${off ? 'Show' : 'Hide'}</button>
    </li>`;
  }).join('');
}

function renderHomeDraft() {
  const el = document.getElementById('home-draft-list');
  if (el) el.innerHTML = homeDraftRows();
}

async function saveHome() {
  try {
    const res = await api('/api/v1/me/home-layout', { method: 'PUT', body: homeDraft });
    if (RE.state.me && RE.state.me.user) RE.state.me.user.home_layout = res.home_layout;
    closeModal();
    toast('Your Home is saved.');
    route();
  } catch (_) {}
}

/* Phase 1 redesign (Dec 2026): Arrange mode lets each person drag Today cards or
   move them with buttons (keyboard and touch friendly), show or hide them, and
   reset them. Every change is saved to the account, not the browser. */
function arrangeWrap(id, html, hidden) {
  const name = esc(HOME_CARD_NAMES[id] || id);
  const bar = `<div class="tq-arrange" data-card-bar="${id}">
    <span class="tq-grip" draggable="true" data-drag="${id}" aria-hidden="true">&#8942;&#8942; Drag</span>
    <span class="tq-arr-name">${name}${hidden ? ' <span class="chip xs">Hidden</span>' : ''}</span>
    <span class="tq-arr-btns">
      <button type="button" class="btn sm" data-act="home-step" data-id="${id}" data-dir="-1" aria-label="Move ${name} up">Up</button>
      <button type="button" class="btn sm" data-act="home-step" data-id="${id}" data-dir="1" aria-label="Move ${name} down">Down</button>
      <button type="button" class="btn sm" data-act="home-hide" data-id="${id}" aria-label="${hidden ? 'Show' : 'Hide'} ${name}">${hidden ? 'Show' : 'Hide'}</button>
    </span>
  </div>`;
  const i = html.indexOf('>') + 1;
  const head = html.slice(0, i).replace('class="tq-sec"', `class="tq-sec tq-arranging${hidden ? ' tq-hidden' : ''}" data-card="${id}"`);
  return head + bar + html.slice(i);
}

async function saveHomeLayout(layout, focusSel = '') {
  try {
    const res = await api('/api/v1/me/home-layout', { method: 'PUT', body: layout });
    if (RE.state.me && RE.state.me.user) RE.state.me.user.home_layout = res.home_layout;
  } catch (_) { return; }
  await route({ force: true });
  if (focusSel) { const el = document.querySelector(focusSel); if (el) el.focus(); }
}

async function moveHomeCard(fromId, toId) {
  if (!fromId || !toId || fromId === toId) return;
  const layout = homeLayout();
  const order = layout.order.filter((x) => x !== fromId);
  const from = layout.order.indexOf(fromId);
  const to = order.indexOf(toId);
  const at = from < layout.order.indexOf(toId) ? to + 1 : to;
  order.splice(at, 0, fromId);
  await saveHomeLayout({ order, hidden: layout.hidden }, `[data-drag="${fromId}"]`);
}

let homeDragId = null;
if (typeof document !== 'undefined' && document.addEventListener) {
  document.addEventListener('dragstart', (e) => {
    const g = e.target.closest && e.target.closest('.tq-grip[data-drag]');
    if (!g) return;
    homeDragId = g.dataset.drag;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', homeDragId);
    const sec = document.querySelector(`.tq-sec[data-card="${homeDragId}"]`);
    if (sec) sec.classList.add('tq-dragging');
  });
  document.addEventListener('dragover', (e) => {
    if (!homeDragId || !e.target.closest) return;
    const sec = e.target.closest('.tq-sec[data-card]');
    if (!sec) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    document.querySelectorAll('.tq-drop-over').forEach((el) => { if (el !== sec) el.classList.remove('tq-drop-over'); });
    sec.classList.add('tq-drop-over');
  });
  document.addEventListener('drop', (e) => {
    if (!homeDragId || !e.target.closest) return;
    const from = homeDragId;
    homeDragId = null;
    const sec = e.target.closest('.tq-sec[data-card]');
    document.querySelectorAll('.tq-dragging, .tq-drop-over').forEach((el) => el.classList.remove('tq-dragging', 'tq-drop-over'));
    if (!sec) return;
    e.preventDefault();
    moveHomeCard(from, sec.dataset.card);
  });
  document.addEventListener('dragend', () => {
    homeDragId = null;
    document.querySelectorAll('.tq-dragging, .tq-drop-over').forEach((el) => el.classList.remove('tq-dragging', 'tq-drop-over'));
  });
}

RE.actions['home-arrange'] = () => {
  RE.state.arrangeHome = !RE.state.arrangeHome;
  route({ force: true }).then(() => {
    const btn = document.querySelector('[data-act="home-arrange"]');
    if (btn) btn.focus();
  });
};

RE.actions['home-step'] = (el) => {
  const id = el.dataset.id;
  const dir = Number(el.dataset.dir);
  const layout = homeLayout();
  const i = layout.order.indexOf(id);
  const j = i + dir;
  if (i < 0 || j < 0 || j >= layout.order.length) return;
  const order = [...layout.order];
  [order[i], order[j]] = [order[j], order[i]];
  saveHomeLayout({ order, hidden: layout.hidden }, `[data-act="home-step"][data-id="${id}"][data-dir="${dir}"]`);
};

RE.actions['home-hide'] = (el) => {
  const id = el.dataset.id;
  const layout = homeLayout();
  const hidden = layout.hidden.includes(id) ? layout.hidden.filter((x) => x !== id) : [...layout.hidden, id];
  saveHomeLayout({ order: layout.order, hidden }, `[data-act="home-hide"][data-id="${id}"]`);
};

RE.actions['home-customise'] = () => {
  homeDraft = homeLayout();
  modal({
    title: 'Customise your Home',
    body: `<p class="small muted" style="margin-top:0">Choose what you see on Today and in what order. Only you see this. The numbers still come from the records you can already open.</p>
      <ul id="home-draft-list" class="plain-list" style="margin:8px 0 12px">${homeDraftRows()}</ul>
      <div class="modal-actions" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
        <button type="button" class="btn" data-act="home-reset">Put back the standard layout</button>
        <span><button type="button" class="btn" data-act="close-modal">Cancel</button>
        <button type="button" class="btn primary" data-act="home-save">Save my Home</button></span>
      </div>`,
  });
};

RE.actions['home-move'] = (el) => {
  const i = homeDraft.order.indexOf(el.dataset.id);
  const j = i + Number(el.dataset.dir);
  if (i < 0 || j < 0 || j >= homeDraft.order.length) return;
  [homeDraft.order[i], homeDraft.order[j]] = [homeDraft.order[j], homeDraft.order[i]];
  renderHomeDraft();
};

RE.actions['home-toggle'] = (el) => {
  const id = el.dataset.id;
  homeDraft.hidden = homeDraft.hidden.includes(id)
    ? homeDraft.hidden.filter((x) => x !== id)
    : [...homeDraft.hidden, id];
  renderHomeDraft();
};

RE.actions['home-save'] = async () => { await saveHome(); };

// The undo for a customised Home: back to the standard order with every card shown.
RE.actions['home-reset'] = async () => {
  homeDraft = { order: [...HOME_CARDS_DEFAULT], hidden: [] };
  await saveHome();
};

/* First-run guide ("Getting started"): the four things every new workspace needs.
   Counts come from the bootstrap call that Today already makes. No new request.
   Shown to roles that can act (agent and above). Hidden once all four are done,
   or when the person presses Hide (kept on this device only). */
const SETUP_STEPS = [
  { key: 'properties', label: 'Add your first project', why: 'A project is the land or flats you sell.', route: 'properties', btn: 'Open Listings' },
  { key: 'units', label: 'Add plots or flats', why: 'Each plot or flat gets a status: free, on hold, booked or sold.', route: 'units', btn: 'Open Plots & flats' },
  { key: 'contacts', label: 'Add your first contact', why: 'Anyone who asks about a property.', act: 'new-lead', btn: 'Add a lead' },
  { key: 'deals', label: 'Move a deal forward', why: 'Start a deal from a buyer and move it along the board.', route: 'pipeline', btn: 'Open Deal board' },
];

function setupGuideHtml(counts, role) {
  if (!roleAllows('agent', role)) return '';
  try { if (localStorage.getItem('re_setup_hidden') === '1') return ''; } catch (_) {}
  const done = SETUP_STEPS.map((st) => Number(counts[st.key] || 0) > 0);
  const doneCount = done.filter(Boolean).length;
  if (doneCount === SETUP_STEPS.length) return '';
  const next = done.indexOf(false);
  // withButton: only the next step gets a button, and the folded list never repeats it.
  const rowHtml = (st, i, withButton) => {
    const btn = !withButton || i !== next ? '' : st.act
      ? `<button type="button" class="btn sm primary" data-act="${esc(st.act)}">${esc(st.btn)}</button>`
      : `<button type="button" class="btn sm primary" data-act="goto" data-route="${esc(st.route)}">${esc(st.btn)}</button>`;
    return `<li class="${done[i] ? 'done' : ''}">
        <span class="setup-mark" aria-hidden="true">${done[i] ? '&#10003;' : i + 1}</span>
        <span class="setup-text"><b>${esc(st.label)}</b><span class="muted small">${esc(st.why)}</span></span>
        ${done[i] ? '<span class="chip green xs">Done</span>' : btn}
      </li>`;
  };
  const nextRow = next >= 0 ? rowHtml(SETUP_STEPS[next], next, true) : '';
  const allRows = SETUP_STEPS.map((st, i) => rowHtml(st, i, false)).join('');
  return `<section class="card card-pad setup-guide" aria-labelledby="setup-h">
    <div class="card-head"><h2 id="setup-h">Getting started</h2><span class="chip grey">${doneCount} of ${SETUP_STEPS.length} done</span>
      <div class="spacer"></div><button type="button" class="btn sm ghost" data-act="setup-hide">Hide</button></div>
    <ol class="setup-steps">${nextRow}</ol>
    <details class="setup-more"><summary class="muted small">All ${SETUP_STEPS.length} steps</summary>
      <ol class="setup-steps" style="margin-top:12px">${allRows}</ol>
    </details>
  </section>`;
}

RE.actions['setup-hide'] = () => {
  try { localStorage.setItem('re_setup_hidden', '1'); } catch (_) {}
  route({ force: true });
};

// 0031: opens the Super Admin page, where the workspace's support session is started on its ticket.
RE.actions['go-support'] = async () => { location.hash = '#/superadmin'; };

RE.views.dashboard = async () => {
  const b = await api('/api/v1/bootstrap?include=today');
  applyBootstrapState(b);
  const now = Date.now() / 1000;
  const tq = b.today || { hot_leads: [], waiting_deals: [], missed_calls: [], hot_count: 0, waiting_count: 0, missed_count: 0 };
  const sla = b.sla || {};
  const urgent = sla.urgent || [];
  const isLate = (u) => ['breached', 'overdue'].includes(u.sla && u.sla.status);
  const late = urgent.filter(isLate);
  const fresh = urgent.filter((u) => !isLate(u));
  const lateTotal = Math.max(sla.overdue || 0, late.length);
  const freshTotal = Math.max(sla.due_soon || 0, fresh.length);
  // 1.41.4 (option B): one number for everyone who needs a reply now.
  const toReply = Math.max(sla.to_reply || 0, lateTotal + freshTotal);
  const listed = new Set(urgent.map((u) => u.id));
  const hot = (tq.hot_leads || []).filter((h) => !listed.has(h.id)).slice(0, 5);
  const openTasks = (b.tasks || []).filter((t) => !t.done);
  const lateTasks = openTasks.filter((t) => t.due_at && Number(t.due_at) < now);
  const laterTasks = openTasks.filter((t) => !(t.due_at && Number(t.due_at) < now));
  const visits = (b.site_visits || []).filter((v) => !TODAY_DONE_VISITS.includes(v.status));
  const visitsToday = visits.filter((v) => sameLocalDay(v.scheduled_at));
  const visitsShown = visitsToday.length ? visitsToday : visits.filter((v) => Number(v.scheduled_at) >= now).slice(0, 3);
  const firstName = (((RE.state.me || {}).user || {}).name || '').split(' ')[0];
  const where = (...parts) => parts.filter(Boolean).join(' · ');

  // 0031: Super Admin only. Open support tickets from every workspace come first, with the session button.
  const isSuper = !!(RE.state && RE.state.me && RE.state.me.super_admin);
  const supportTickets = isSuper ? (RE.state.supportTickets || []) : [];
  const sections = [
    supportTickets.length ? tqSection({
      id: 'tq-support', tone: 'red', title: 'Support requests: open a session', count: RE.state.supportOpen || supportTickets.length,
      empty: '',
      rows: supportTickets.map((t) => tqRow({ openAct: 'go-support', openId: t.tenant_id, name: t.workspace_name,
        why: `Ticket: ${t.subject}`, btn: 'Impersonate', btnAct: 'go-support', btnId: t.tenant_id, primary: true })),
    }) : '',
    tqSection({
      id: 'tq-reply', tone: 'red', title: 'Reply now', count: toReply, more: 'sla',
      empty: 'Nobody needs a reply right now. Nice work.',
      rows: [
        ...late.slice(0, 8).map((u) => tqRow({ openAct: 'open-lead', openId: u.id, name: u.name,
          why: where(`Waiting ${waitedFor(u.sla.overdue_sec)} too long`, u.source, u.city),
          btn: 'Reply now', btnAct: 'open-lead', btnId: u.id, primary: true })),
        ...fresh.slice(0, 8).map((u) => tqRow({ openAct: 'open-lead', openId: u.id, name: u.name,
          why: where(`Reply within ${waitedFor(u.sla && u.sla.remaining_sec)}`, u.source, u.city),
          btn: 'Reply', btnAct: 'open-lead', btnId: u.id })),
      ].slice(0, 8),
    }),
    lateTasks.length ? tqSection({
      id: 'tq-overdue', tone: 'red', title: 'Overdue to-dos', count: lateTasks.length,
      empty: '',
      rows: lateTasks.slice(0, 5).map((t) => tqRow({ openAct: t.contact_id ? 'open-lead' : '', openId: t.contact_id || '',
        name: t.title, why: `To-do was due ${timeAgo(t.due_at)}`, btn: 'Done', btnAct: 'complete-task', btnId: t.id })),
    }) : '',
    (tq.missed_calls || []).length ? tqSection({
      id: 'tq-missed', tone: 'red', title: 'Missed calls', count: tq.missed_count || 0,
      empty: '',
      rows: tq.missed_calls.slice(0, 5).map((m) => tqRow({ openAct: 'open-lead', openId: m.contact_id, name: m.contact_name,
        why: `Called ${timeAgo(m.at)} · nobody answered`, btn: 'Open', btnAct: 'open-lead', btnId: m.contact_id })),
    }) : '',
    tqSection({
      id: 'tq-visits', tone: 'blue', title: visitsToday.length || !visitsShown.length ? 'Site visits today' : 'Next site visits',
      count: visitsToday.length, more: 'visits',
      empty: 'No visits booked. Open a buyer, then press Book visit to add one.',
      rows: visitsShown.map((v) => tqRow({ openAct: v.contact_id ? 'open-lead' : '', openId: v.contact_id || '', name: v.contact_name || 'Buyer',
        why: where(visitsToday.length ? fmtTime(v.scheduled_at) : `${fmtDate(v.scheduled_at, { weekday: 'short', day: 'numeric', month: 'short' })} ${fmtTime(v.scheduled_at)}`, v.property_title),
        btn: v.contact_id ? 'Open' : '', btnAct: 'open-lead', btnId: v.contact_id || '' })),
    }),
    tqSection({
      id: 'tq-hot', tone: 'green', title: 'Hot leads', count: tq.hot_count || 0, more: 'leads',
      empty: 'No hot leads yet. A buyer becomes hot when their score is high. Keep replying to new people.',
      rows: hot.map((h) => tqRow({ openAct: 'open-lead', openId: h.id, name: h.name,
        why: where(`Score ${h.score}`, h.requirement || h.city, STAGE_LABEL[h.stage] || h.stage),
        btn: 'Open', btnAct: 'open-lead', btnId: h.id })),
    }),
    tqSection({
      id: 'tq-wait', tone: 'amber', title: 'Deals waiting for you', count: tq.waiting_count || 0, more: 'pipeline',
      empty: 'Every deal has news from the last two days. Nothing to chase.',
      rows: (tq.waiting_deals || []).slice(0, 5).map((d) => tqRow({ openAct: 'open-deal', openId: d.id, name: d.contact_name || d.title,
        why: where(`Quiet for ${waitedFor(d.idle_sec)}`, STAGE_LABEL[d.stage] || d.stage, d.value ? fmtMoney(d.value) : ''),
        btn: 'Follow up', btnAct: 'open-deal', btnId: d.id })),
    }),
    tqSection({
      id: 'tq-todo', tone: 'grey', title: 'To-do', count: laterTasks.length,
      empty: 'No to-dos. Open a buyer and add one, or use New at the top.',
      rows: laterTasks.slice(0, 5).map((t) => tqRow({ openAct: t.contact_id ? 'open-lead' : '', openId: t.contact_id || '',
        name: t.title, why: t.due_at ? `Due ${fmtDate(t.due_at, { weekday: 'short', day: 'numeric', month: 'short' })}` : 'No date',
        btn: 'Done', btnAct: 'complete-task', btnId: t.id })),
    }),
  ];

  // Order and hide by the person's saved layout. Empty optional cards ('') are dropped.
  const layout = homeLayout();
  const arranging = !!RE.state.arrangeHome;
  const idOf = (html) => { const m = /id="(tq-[a-z]+)"/.exec(html || ''); return m ? m[1] : ''; };
  const shownSections = layout.order
    .filter((id) => arranging || !layout.hidden.includes(id))
    .map((id) => {
      const html = sections.find((s) => idOf(s) === id);
      if (!html) return '';
      return arranging ? arrangeWrap(id, html, layout.hidden.includes(id)) : html;
    })
    .filter(Boolean);
  const nothing = !toReply && !lateTasks.length && !visitsToday.length && !(tq.hot_count) && !(tq.waiting_count) && !(tq.missed_count) && !laterTasks.length;
  const chip = (target, tone, n, text) => `<button type="button" class="tq-chip" data-act="scroll-to" data-target="${target}"><span class="tdot ${tone}" aria-hidden="true"></span><b>${fmtNum(n)}</b> ${esc(text)}</button>`;
  return {
    title: 'Today',
    crumb: '',
    html: `
    <div class="page-head"><div><h1>Today</h1></div>
      <div class="actions"><button type="button" class="btn ${arranging ? 'primary' : ''}" data-act="home-arrange" aria-pressed="${arranging ? 'true' : 'false'}">${icon('settings')}${arranging ? 'Done arranging' : 'Arrange'}</button><button class="btn primary" data-act="new-lead">${icon('plus')}New lead</button></div></div>
    <div class="tq">
      <section class="tq-hello" aria-label="Summary">
        <h2>${esc(greetingWord())}${firstName ? `, ${esc(firstName)}` : ''}</h2>
        <p class="muted">${esc(new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' }))}</p>
        ${nothing ? '<p class="tq-allclear">All clear. Nothing needs you right now.</p>' : ''}
      </section>
      ${setupGuideHtml(b.counts || {}, currentRole())}
      ${nothing ? '' : `<nav class="tq-jump" aria-label="Jump to a part of Today">
          ${chip('tq-reply', 'red', toReply, 'to reply')}
          ${chip('tq-visits', 'blue', visitsToday.length, visitsToday.length === 1 ? 'visit today' : 'visits today')}
          ${chip('tq-hot', 'green', tq.hot_count || 0, (tq.hot_count || 0) === 1 ? 'hot lead' : 'hot leads')}
          ${chip('tq-wait', 'amber', tq.waiting_count || 0, (tq.waiting_count || 0) === 1 ? 'deal waiting' : 'deals waiting')}
        </nav>`}
      ${arranging ? `<div class="tq-arrange-foot"><p class="small muted" style="margin:0">Drag a card by its "Drag" bar, or use Up and Down. Hidden cards stay here so you can show them again. Your layout is saved to your account.</p><button type="button" class="btn" data-act="home-reset">Put back the standard layout</button></div>` : ''}
      ${shownSections.join('')}
      ${(tq.missed_calls || []).length ? '' : '<p class="tq-foot">No missed calls. They show here once a phone line is connected in Settings, or when someone logs a call.</p>'}
    </div>`,
  };
};
RE.views.sla = async () => {
  const b = await api('/api/v1/leads/sla');
  const rows = [...(b.breached || []), ...(b.open || [])];
  return workspacePage('Need a reply', '',
    workspaceTable(['Buyer', 'Came from', 'Status', ''], rows.map(r => `<tr><td>${esc(r.name)}</td><td>${esc(r.source)}</td><td>${stageChip(r.status)}</td><td><button class="btn sm" data-act="sla-reply" data-id="${esc(r.contact_id)}">I replied</button></td></tr>`)));
};
RE.actions['sla-reply'] = async el => {
  if (!confirm('Did you really reply to this buyer? This marks them as answered.')) return;
  await api('/api/v1/leads/' + encodeURIComponent(el.dataset.id) + '/respond', { method: 'POST', body: {channel:'call'} });
  await refreshView();
};
RE.views.visits = async () => {
  const b = await api('/api/v1/site-visits?limit=80');
  return workspacePage('Site visits', '',
    workspaceTable(['Buyer and property', 'When', 'Status', 'Do next'], (b.visits || []).map(v => `<tr><td>${esc(v.contact_name || v.contact_id)}<div class="muted xs">${esc(v.property_title || v.property_id)}</div></td><td>${fmtDate(v.scheduled_at)} ${fmtTime(v.scheduled_at)}</td><td>${stageChip(v.status)}</td><td>${(v.allowed_next || []).map(next => `<button class="btn sm" data-act="visit-status" data-id="${esc(v.id)}" data-status="${esc(next)}">${esc(next)}</button>`).join(' ')}</td></tr>`)),
    '<button class="btn primary" data-act="schedule-visit">Book a visit</button>');
};
RE.views.properties = async () => {
  const b = await api('/api/v1/properties');
  return workspacePage('Listings', '',
    `<div class="grid g-3">${(b.properties || b.items || []).map(p => `<article class="card card-pad${p.sold_out ? ' soldout' : ''}">${p.sold_out ? '<span class="chip red soldout-badge">Sold out</span>' : ''}${icon('building')}<h2 style="margin-top:12px">${esc(p.title)}</h2><p class="muted small">${esc(p.city)} · ${esc(p.type || p.category || '')}</p><div class="num b" style="margin:12px 0">${fmtMoney(p.price, false)}</div><a class="btn sm" href="#/units/${encodeURIComponent(p.id)}" data-nav>View units ${icon('arrowRight')}</a></article>`).join('') || '<div class="empty">No listings yet. Add your first project, then add its plots or flats.</div>'}</div>`, `${roleAllows('manager') ? '<div class="actions"><button type="button" class="btn" data-act="listing-sync-run">Sync from website</button></div>' : ''}${addButtonHtml('new-listing', 'Add a listing')}`);
};
const UNIT_STATUS = {
  available: { label: 'Available', cls: 'green' },
  blocked: { label: 'On hold (48 h)', cls: 'amber' },
  booked: { label: 'Booked', cls: 'blue' },
  sold: { label: 'Sold', cls: 'red' },
  withdrawn: { label: 'Withdrawn', cls: 'grey' },
};
const unitChip = (s) => {
  const m = UNIT_STATUS[s] || { label: s || '—', cls: 'grey' };
  return `<span class="chip ${m.cls}">${esc(m.label)}</span>`;
};
// Only the moves that make sense for the plot's current status. Same handlers as before.
const unitMoves = (u, manager) => {
  const moves = [];
  if (['available', 'blocked'].includes(u.status)) {
    moves.push(['unit-transaction:block', 'Hold 48 hours']);
    moves.push(['unit-transaction:book', 'Book (with deal)']);
  }
  if (['blocked', 'booked'].includes(u.status)) moves.push(['unit-transaction:release', 'Release']);
  if (manager && ['available', 'withdrawn'].includes(u.status)) {
    moves.push(['unit-mark:booked', 'Mark booked']);
    moves.push(['unit-mark:sold', 'Mark sold']);
  }
  if (manager && ['booked', 'sold', 'withdrawn'].includes(u.status)) moves.push(['unit-mark:available', 'Set available']);
  return moves;
};
const unitTile = (u, manager) => {
  const moves = unitMoves(u, manager);
  const id = esc(u.id);
  const control = moves.length
    ? `<div class="unit-move"><select class="input" id="unit-move-${id}" aria-label="Change status of plot ${esc(u.unit_no || u.id)}">${moves.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('')}</select><button type="button" class="btn sm primary" data-act="unit-apply" data-id="${id}">Apply</button></div>`
    : '<p class="muted xs" style="margin:8px 0 0">No change available for this plot.</p>';
  return `<article class="unit-tile ${esc(u.status)}" data-status="${esc(u.status)}">
    <div class="row between"><h2>${esc(u.unit_no || u.id)}</h2>${unitChip(u.status)}</div>
    <div class="num b" style="margin:6px 0 2px">${fmtMoney(u.price, false)}</div>
    <div class="muted xs">${esc(u.area_sqft || '—')} sq ft · ${esc(u.facing || '')}</div>
    ${control}
  </article>`;
};
RE.views.units = async params => {
  const b = await api('/api/v1/properties');
  const properties = b.properties || b.items || [];
  const pid = params?.id || properties[0]?.id;
  const data = pid ? await api('/api/v1/properties/' + encodeURIComponent(pid) + '/units') : { units: [] };
  RE.state.unitRows = data.units || [];
  const units = data.units || [];
  const manager = roleAllows('manager');
  const counts = units.reduce((acc, u) => { acc[u.status] = (acc[u.status] || 0) + 1; return acc; }, {});
  const filters = [['all', 'All', units.length], ['available', 'Available', counts.available || 0], ['blocked', 'On hold', counts.blocked || 0],
    ['booked', 'Booked', counts.booked || 0], ['sold', 'Sold', counts.sold || 0], ['withdrawn', 'Withdrawn', counts.withdrawn || 0]];
  return workspacePage('Plots & flats', '',
    `<div class="row wrap" style="margin-bottom:12px">${properties.map(p => `<a class="btn sm ${p.id === pid ? 'primary' : ''}${p.sold_out ? ' soldout-layout' : ''}" href="#/units/${encodeURIComponent(p.id)}" data-nav${p.sold_out ? ' title="Sold out: every plot in this layout is sold, booked or withdrawn"' : ''}>${esc(p.title)}${p.sold_out ? ' <span class="chip red soldout-chip">Sold out</span>' : ''}</a>`).join('')}</div>
    <div class="unit-filter" role="group" aria-label="Show plots by status">${filters.map(([k, l, n]) => `<button type="button" class="unit-filter-btn${k === 'all' ? ' is-on' : ''}" data-act="unit-filter" data-status="${k}" aria-pressed="${k === 'all'}">${esc(l)} <b>${n}</b></button>`).join('')}</div>
    <div class="unit-matrix">${units.map(u => unitTile(u, manager)).join('') || '<div class="empty">This listing has no plots or flats yet.</div>'}</div>`,
    pid ? addButtonHtml('new-unit', 'Add a plot or flat', pid) : '');
};
RE.actions['unit-filter'] = async el => {
  const want = el.dataset.status;
  document.querySelectorAll('.unit-filter-btn').forEach(b => {
    const on = b === el;
    b.classList.toggle('is-on', on);
    b.setAttribute('aria-pressed', String(on));
  });
  document.querySelectorAll('.unit-tile').forEach(t => { t.hidden = want !== 'all' && t.dataset.status !== want; });
};
RE.actions['unit-apply'] = async el => {
  const sel = document.getElementById('unit-move-' + el.dataset.id);
  if (!sel || !sel.value) return;
  const [act, op] = sel.value.split(':');
  const handler = RE.actions[act];
  if (typeof handler === 'function') await handler({ dataset: { id: el.dataset.id, op } });
};
RE.actions['unit-transaction'] = async el => {
  const op = el.dataset.op;
  if (!['block', 'book', 'release'].includes(op)) return;
  const unitId = el.dataset.id;
  const p = await api('/api/v1/pipeline');
  const deals = Object.values(p.columns || {}).flat().filter(d => !['lost','won'].includes(d.stage));
  modal({ title: op === 'release' ? 'Release unit' : op === 'book' ? 'Book unit' : 'Hold for 48 hours',
    body: `<form data-form="unit-transaction" id="unit-transaction-form"><input type="hidden" name="unit_id" value="${esc(unitId)}"><input type="hidden" name="op" value="${op}">${op !== 'release' ? `<div class="field"><label for="unit-deal">Associated deal</label><select class="input" name="deal_id" id="unit-deal" required>${deals.map(d => `<option value="${esc(d.id)}">${esc(d.title)}</option>`).join('')}</select></div>` : '<p>Release this unit back to available inventory?</p>'}<p class="muted small">Availability, permissions and business rules are rechecked before saving.</p><button type="submit" class="btn primary">Confirm ${op}</button></form>` });
};
RE.actions['form:unit-transaction'] = async payload => {
  const op = payload.op;
  if (!['block','book','release'].includes(op)) return;
  await api('/api/v1/units/' + encodeURIComponent(payload.unit_id) + '/' + op, { method: 'POST', body: op === 'release' ? {} : { deal_id: payload.deal_id, hours: 48 } });
  closeModal(); toast('Saved', 'ok'); await refreshView();
};
// Website sync: preview first, then apply. The website is the master; CRM edits are kept.
const SYNC_LABELS = [
  ['projects_new', 'Listings to add'], ['plots_new', 'Plots to add'],   ['plots_reinstated', 'Plots available again'], ['plots_changed', 'Plot details updated'],
  ['plots_sold', 'Plots the website marks sold (now Sold)'], ['plots_withdrawn', 'Plots removed from the website (withdrawn for review)'], ['held_for_crm_edit', 'Kept: edited in the CRM'],
  ['held_for_deal', 'Kept: held by a deal'], ['held_unknown_status', 'Kept: unclear status on the website'],
  ['unchanged', 'No change'],
];
RE.actions['listing-sync-run'] = async () => {
  let prev;
  try { prev = await api('/api/v1/listing-sync/preview', { method: 'POST', body: {} }); }
  catch (e) { return toast(e.message, 'bad'); }
  const rows = SYNC_LABELS.map(([k, label]) => `<tr><td>${esc(label)}</td><td class="num b" style="text-align:right">${Number(prev.summary[k] || 0)}</td></tr>`).join('');
  modal({ title: 'Sync from website',
    body: `<p class="muted small">Your website's plot list is the master. Plots you edited in the CRM are kept.</p><table class="table"><tbody>${rows}</tbody></table><p class="muted small" style="margin-top:12px">Nothing is saved until you press Apply sync.</p>`,
    foot: '<button class="btn" data-act="close-modal">Cancel</button><button class="btn primary" data-act="listing-sync-apply">Apply sync</button>' });
};
RE.actions['listing-sync-apply'] = async () => {
  try {
    await api('/api/v1/listing-sync/apply', { method: 'POST', body: { confirm: true } });
    closeModal(); toast('Website sync saved', 'ok'); await refreshView();
  } catch (e) { toast(e.message, 'bad'); }
};
// 2026-12-18: owner or manager marks a plot Booked, Sold, or Available by hand (no deal). The server enforces the role.
RE.actions['unit-mark'] = async el => {
  const op = el.dataset.op;
  if (!['booked', 'sold', 'available'].includes(op)) return;
  const unitId = el.dataset.id;
  if (op === 'available') {
    try {
      await api('/api/v1/units/' + encodeURIComponent(unitId), { method: 'PATCH', body: { status: 'available' } });
      toast('Plot set to available', 'ok');
      await refreshView();
    } catch (e) { toast(e.message, 'bad'); }
    return;
  }
  modal({ title: op === 'sold' ? 'Mark as sold' : 'Mark as booked',
    body: `<form data-form="unit-mark" id="unit-mark-form"><input type="hidden" name="unit_id" value="${esc(unitId)}"><input type="hidden" name="op" value="${op}"><div class="field"><label for="unit-mark-note">Short note</label><input class="input" id="unit-mark-note" name="note" required minlength="3" maxlength="120" placeholder="For example: buyer reference, or sold on website"></div><p class="muted small">This does not create a deal. The change is kept in the plot's history.</p><button type="submit" class="btn primary">Save</button></form>` });
};
RE.actions['form:unit-mark'] = async payload => {
  const op = payload.op;
  if (!['booked', 'sold'].includes(op)) return;
  try {
    await api('/api/v1/units/' + encodeURIComponent(payload.unit_id), { method: 'PATCH', body: { status: op, note: String(payload.note || '').trim() } });
    closeModal(); toast('Saved', 'ok'); await refreshView();
  } catch (e) { toast(e.message, 'bad'); }
};
RE.views.vault = async () => workspacePage('Land papers', '',
  '<div class="grid g-2"><article class="card card-pad"><h2>Revenue & title verification</h2><p class="muted small" style="margin:12px 0">7/12, NA clearance and title documentation tools.</p><button class="btn primary" data-act="govt-revenue-vault-modal">Open verification workspace</button></article><article class="card card-pad"><h2>Agreement readiness</h2><p class="muted small" style="margin:12px 0">Inspect deal-specific registration and handover requirements.</p><a class="btn" href="#/closing" data-nav>Open closing desk</a></article></div>');
RE.views.closing = async () => {
  const p = await api('/api/v1/pipeline');
  RE.state.pipeline = p;
  const deals = Object.entries(p.columns || {}).flatMap(([stage, rows]) => rows.map(d => ({...d, stage})));
  return workspacePage('Paperwork', '',
    workspaceTable(['Deal', 'Stage', 'Consideration', 'Next action'], deals.map(d => `<tr><td><button class="btn ghost sm" data-act="open-deal" data-id="${esc(d.id)}">${esc(d.title)}</button></td><td>${stageChip(d.stage)}</td><td class="num">${fmtMoney(d.value, false)}</td><td><button class="btn sm" data-act="govt-cost-sheet-modal" data-value="${esc(d.value)}">Cost sheet</button> <button class="btn sm" data-act="deal-govt-desk" data-id="${esc(d.id)}" data-value="${esc(d.value)}">e-Reg desk</button></td></tr>`)));
};
RE.actions['set-stage'] = async el => {
  const kind = el.dataset.kind === 'contact' ? 'contacts' : 'deals';
  try {
    await api(`/api/v1/${kind}/` + encodeURIComponent(el.dataset.id), {method:'PATCH', body:{stage:el.dataset.stage}});
    toast(`Moved to ${STAGE_LABEL[el.dataset.stage] || el.dataset.stage}`, 'ok');
  } catch (_) { /* the server said no; api() already showed why */ }
  RE.state.pipeline = null;
  closeModal(); closeDrawer(); await refreshView();
};
RE.views.ailab = async () => workspacePage('AI test lab', '',
  `<div class="grid g-3">${[
    ['Voice simulation','phone','voice-test-quick','Test a Marathi-language AI call.'],
    ['Inbound receptionist','inbox','inbound-receptionist','Inspect inbound call handling.'],
    ['On-device pre-screen','sparkles','ondevice-prescreen-modal','Redact supported PII patterns locally.'],
    ['Specialist delegation','bot','a2a-delegate','Delegate a scoped specialist task.'],
    ['Quarantined document intake','shield','dual-llm-intake','Inspect document handling boundaries.'],
    ['Pack exchange','layers','pack-exchange','Review and import governed agent packs.'],
    ['AP2 commerce','lock','ap2-commerce-modal','Review commerce authorization controls.'],
  ].map(([title,ico,act,desc]) => `<article class="card card-pad">${icon(ico)}<h2 style="margin-top:12px">${title}</h2><p class="muted small" style="margin:12px 0">${desc}</p><button class="btn" data-act="${act}">Open tool</button></article>`).join('')}</div>`);

/* Keep visit planning inside the persistent shell. All transitions remain server gated. */
RE.actions['schedule-visit'] = async (el) => {
  const pre = (el && el.dataset && el.dataset.contact) || '';
  const [contacts, listings] = await Promise.all([
    api('/api/v1/contacts?limit=200'), api('/api/v1/properties'),
  ]);
  const people = contacts.contacts || [];
  const cur = RE.state.currentLead;
  if (pre && !people.some(c => c.id === pre) && cur && cur.id === pre) people.unshift({ id: cur.id, name: cur.name });
  closeDrawer();
  modal({title:'Book a site visit', body:`<form data-form="schedule-visit">
    <div class="field"><label for="visit-buyer">Buyer</label><select class="input" id="visit-buyer" name="contact_id" required>${people.map(c => `<option value="${esc(c.id)}" ${c.id === pre ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></div>
    <div class="field"><label for="visit-listing">Property</label><select class="input" id="visit-listing" name="property_id" required>${(listings.properties || listings.items || []).map(p => `<option value="${esc(p.id)}">${esc(p.title)}</option>`).join('')}</select></div>
    <div class="field"><label for="visit-at">Date and time</label><input class="input" type="datetime-local" id="visit-at" name="scheduled_at" required></div>
    <div class="field"><label for="visit-duration">How long (minutes)</label><input class="input" type="number" id="visit-duration" name="duration_min" min="15" max="240" value="45" required></div>
    <div class="field"><label for="visit-pickup">Pickup note (optional)</label><input class="input" id="visit-pickup" name="pickup" maxlength="300"></div>
    <button class="btn primary block" type="submit">Book the visit</button></form>`});
};
RE.actions['form:schedule-visit'] = async (payload, form) => {
  const when = new Date(payload.scheduled_at).getTime();
  if (!Number.isFinite(when) || when <= Date.now()) return toast('Choose a future date and time.', 'err');
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await api('/api/v1/site-visits', {method:'POST', body:{
      contact_id:payload.contact_id, property_id:payload.property_id,
      scheduled_at:Math.floor(when/1000), duration_min:Number(payload.duration_min), pickup:payload.pickup,
    }});
    closeModal(); toast('Visit booked', 'ok'); await refreshView();
  } catch (_) { button.disabled = false; }
};
RE.actions['visit-status'] = async el => {
  if (!confirm('Mark this visit as ' + (STAGE_LABEL[el.dataset.status] || el.dataset.status).toLowerCase() + '?')) return;
  try {
    await api('/api/v1/site-visits/' + encodeURIComponent(el.dataset.id), {method:'PATCH', body:{status:el.dataset.status}});
    toast('Visit updated', 'ok'); await refreshView();
  } catch (_) {}
};

RE.views.partners = async () => {
  const [p,r,x] = await Promise.all([api('/api/v1/cp/partners'),api('/api/v1/cp/registrations'),api('/api/v1/cp/payouts')]);
  const role = RE.state.me?.user?.role;
  const decide = ['owner','manager'].includes(role);
  const pay = role === 'owner';   // money leaves the workspace: Owner only
  const claims = r.registrations || [];
  const payouts = x.payouts || [];
  return workspacePage('Partners', '',
    workspaceTable(['Partner','Commission','Registrations','Protection'], (p.partners || []).map(v => `<tr><td>${esc(v.firm || v.name)}</td><td class="num">${esc(v.commission_pct)}%</td><td>${esc(v.approved || 0)} approved</td><td>${esc(v.protection_days)} days</td></tr>`)) +
    `<h2 style="margin:20px 0 12px">Registration claims</h2>` + workspaceTable(['Buyer','Partner','State','Decision'],claims.map(v => `<tr><td>${esc(v.contact_name || v.contact_id)}</td><td>${esc(v.cp_name)}</td><td>${stageChip(v.state)}</td><td>${v.state === 'pending' && decide ? `<button class="btn sm" data-act="partner-claim" data-id="${esc(v.id)}" data-decision="approve">Approve</button> <button class="btn sm" data-act="partner-claim" data-id="${esc(v.id)}" data-decision="reject">Reject</button>` : '—'}</td></tr>`)) +
    `<h2 style="margin:20px 0 12px">Payout ledger</h2>` + workspaceTable(['Partner / deal','Amount','Status','Action'],payouts.map(v => `<tr><td>${esc(v.partner)}<div class="muted xs">${esc(v.title || v.deal_id)}</div></td><td class="num">${fmtMoney(v.amount,false)}</td><td>${stageChip(v.status)}</td><td>${v.status === 'pending' && pay ? `<button class="btn sm" data-act="partner-pay" data-id="${esc(v.deal_id)}">Reconcile payment</button>` : '—'}</td></tr>`)));
};
RE.actions['partner-claim'] = el => {
  const decision = el.dataset.decision;
  if (!['approve','reject'].includes(decision)) return;
  modal({title:decision === 'approve' ? 'Approve protected claim' : 'Reject partner claim',body:`<form data-form="partner-claim"><input type="hidden" name="id" value="${esc(el.dataset.id)}"><input type="hidden" name="decision" value="${decision}"><div class="field"><label for="claim-reason">Reason ${decision === 'reject' ? '(required)' : '(optional)'}</label><textarea class="input" id="claim-reason" name="reason" maxlength="500" ${decision === 'reject' ? 'required' : ''}></textarea></div><p class="muted small">This decision is audited and may affect partner protection.</p><button class="btn primary" type="submit">Confirm ${decision}</button></form>`});
};
RE.actions['form:partner-claim'] = async (payload,form) => {
  const button = form.querySelector('button[type="submit"]'); button.disabled = true;
  try {
    await api('/api/v1/cp/registrations/' + encodeURIComponent(payload.id) + '/decide',{method:'POST',body:{decision:payload.decision,reason:payload.reason}});
    closeModal(); toast('Claim decision saved','ok'); await route({force:true});
  } catch (_) { button.disabled = false; }
};
RE.actions['partner-pay'] = el => modal({title:'Reconcile an existing partner payment',body:`<form data-form="partner-pay"><input type="hidden" name="id" value="${esc(el.dataset.id)}"><p class="muted small">This records a payment already made. It does not initiate a bank transfer.</p><div class="field"><label for="partner-reference">UPI / NEFT / cheque reference</label><input class="input" id="partner-reference" name="reference" required maxlength="200" autocomplete="off"></div><button class="btn primary" type="submit">Record payment</button></form>`});
RE.actions['form:partner-pay'] = async (payload,form) => {
  const button = form.querySelector('button[type="submit"]'); button.disabled = true;
  try {
    await api('/api/v1/cp/payouts/' + encodeURIComponent(payload.id) + '/pay',{method:'POST',body:{reference:payload.reference}});
    closeModal(); toast('Payout reconciled','ok'); await route({force:true});
  } catch (_) { button.disabled = false; }
};

/* ---------- Add a listing, and add a plot or flat ----------
   The new app had no way to add either. The listing form is built from GET /api/v1/taxonomy,
   the same catalogue the server checks against, so the server stays the only place that
   decides which fields are required. */
let LISTING_TAX = null;
let LISTING_CAT = null;
let LISTING_FIELDS = {};

function addButtonHtml(act, label, property = '') {
  return `<div class="actions"><button type="button" class="btn primary" data-act="${esc(act)}"${property ? ` data-property="${esc(property)}"` : ''}>${icon('plus')}${esc(label)}</button></div>`;
}

async function taxonomyCatalogue() {
  if (!LISTING_TAX) LISTING_TAX = await api('/api/v1/taxonomy');
  return LISTING_TAX;
}

function listingFieldHtml(f) {
  const id = 'lf_' + f.name;
  const name = 'attr_' + f.name;
  const label = `${esc(f.label)}${f.unit ? ` (${esc(f.unit)})` : ''}${f.required ? ' *' : ''}`;
  if (f.type === 'bool') {
    return `<div class="field"><label class="row"><input type="checkbox" name="${name}" value="yes"> <span>${label}</span></label></div>`;
  }
  let input;
  if (f.type === 'enum') {
    input = `<select class="input" id="${id}" name="${name}"><option value="">Choose</option>${(f.options || []).map((o) => `<option value="${esc(o)}">${esc(o)}</option>`).join('')}</select>`;
  } else if (f.type === 'int' || f.type === 'float') {
    input = `<input class="input" type="number" min="0" step="${f.type === 'int' ? '1' : 'any'}" id="${id}" name="${name}">`;
  } else {
    input = `<input class="input" type="text" maxlength="200" id="${id}" name="${name}"${f.type === 'multi' ? ' placeholder="comma separated"' : ''}>`;
  }
  return `<div class="field"><label for="${id}">${label}</label>${input}</div>`;
}

RE.actions['new-listing'] = async () => {
  let tax;
  try { tax = await taxonomyCatalogue(); }
  catch (_) { return toast('Could not load the property types. Check the connection and try again.', 'err'); }
  const cats = tax.categories;
  modal({ title: 'Add a listing', wide: true, body: `<form data-form="new-listing" id="new-listing-form" novalidate>
    <div class="grid g-2">
      <div class="field"><label for="ln-title">Project or property name *</label><input class="input" id="ln-title" name="title" maxlength="160" required placeholder="Harbour View plots"></div>
      <div class="field"><label for="ln-city">City *</label><input class="input" id="ln-city" name="city" maxlength="60" required></div>
      <div class="field"><label for="ln-locality">Area or locality</label><input class="input" id="ln-locality" name="locality" maxlength="80"></div>
      <div class="field"><label for="ln-cat">Kind of property *</label><select class="input" id="ln-cat">${cats.map((c) => `<option value="${esc(c.slug)}">${esc(c.label)}</option>`).join('')}</select></div>
      <div class="field"><label for="ln-type">Type *</label><select class="input" id="ln-type" name="type"></select></div>
      <div class="field"><label for="ln-deal">Sale or lease *</label><select class="input" id="ln-deal" name="deal_kind"></select></div>
      <div class="field"><label for="ln-price">Price (₹) *</label><input class="input" type="number" min="0" id="ln-price" name="price" required></div>
      <div class="field"><label for="ln-area">Size</label><div class="row"><input class="input" type="number" min="0" step="any" id="ln-area" name="area_value" style="flex:1"><select class="input" id="ln-unit" name="area_unit">${tax.area_units.map((u) => `<option value="${esc(u.unit)}">${esc(u.unit)}</option>`).join('')}</select></div></div>
    </div>
    <div id="ln-extra" class="grid g-2"></div>
    <button class="btn primary block" type="submit" style="margin-top:12px">Save listing</button>
  </form>` });
  const catSel = document.getElementById('ln-cat');
  const typeSel = document.getElementById('ln-type');
  const dealSel = document.getElementById('ln-deal');
  const unitSel = document.getElementById('ln-unit');
  const extra = document.getElementById('ln-extra');
  const paint = () => {
    const cat = cats.find((c) => c.slug === catSel.value) || cats[0];
    LISTING_CAT = cat;
    typeSel.innerHTML = cat.types.map((t) => `<option value="${esc(t.slug)}">${esc(t.label)}</option>`).join('');
    dealSel.innerHTML = cat.deal_kinds.map((d) => `<option value="${esc(d)}">${esc(d)}</option>`).join('');
    unitSel.value = cat.slug === 'land' ? 'acre' : 'sqft';
    LISTING_FIELDS = Object.fromEntries(cat.fields.map((f) => [f.name, f]));
    // Only what the server requires is shown first. Everything else waits under "More details".
    const required = cat.fields.filter((f) => f.required);
    const optional = cat.fields.filter((f) => !f.required);
    extra.innerHTML = required.map(listingFieldHtml).join('') + (optional.length
      ? `<details class="more-details" style="grid-column:1 / -1"><summary>More details (optional, ${optional.length})</summary><div class="grid g-2" style="margin-top:10px">${optional.map(listingFieldHtml).join('')}</div></details>`
      : '');
  };
  catSel.addEventListener('change', paint);
  paint();
};

RE.actions['form:new-listing'] = async (payload, form) => {
  const cat = LISTING_CAT;
  if (!cat) return toast('Open the form again.', 'err');
  const attributes = {};
  for (const [key, raw] of Object.entries(payload)) {
    if (!key.startsWith('attr_')) continue;
    const f = LISTING_FIELDS[key.slice(5)];
    if (!f || raw === '' || raw == null) continue;
    if (f.type === 'bool') attributes[f.name] = raw === 'yes';
    else if (f.type === 'int' || f.type === 'float') attributes[f.name] = Number(raw);
    else if (f.type === 'multi') attributes[f.name] = String(raw).split(',').map((v) => v.trim()).filter(Boolean);
    else attributes[f.name] = String(raw).trim();
  }
  for (const f of cat.fields) if (f.type === 'bool' && !(f.name in attributes)) attributes[f.name] = false;
  const body = {
    title: (payload.title || '').trim(),
    city: (payload.city || '').trim(),
    locality: (payload.locality || '').trim(),
    category: cat.slug,
    type: payload.type,
    deal_kind: payload.deal_kind,
    pricing: { basis: (cat.default_price_basis || {})[payload.deal_kind] || 'total', amount: Number(payload.price || 0) },
    attributes,
  };
  if (payload.area_value) body.area = { value: Number(payload.area_value), unit: payload.area_unit };
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await api('/api/v1/properties', { method: 'POST', body });
    closeModal(); toast('Listing saved', 'ok'); await refreshView();
  } catch (e) {
    button.disabled = false;
    toast(e.message || 'Could not save the listing', 'err');
  }
};

RE.actions['new-unit'] = async (el) => {
  const b = await api('/api/v1/properties');
  const props = b.properties || b.items || [];
  if (!props.length) return toast('Add a listing first.', 'err');
  const pre = (el && el.dataset && el.dataset.property) || props[0].id;
  modal({ title: 'Add a plot or flat', body: `<form data-form="new-unit" novalidate>
    <div class="field"><label for="un-prop">Listing *</label><select class="input" id="un-prop" name="property_id">${props.map((p) => `<option value="${esc(p.id)}" ${p.id === pre ? 'selected' : ''}>${esc(p.title)}</option>`).join('')}</select></div>
    <div class="grid g-2">
      <div class="field"><label for="un-no">Plot or flat number *</label><input class="input" id="un-no" name="unit_no" maxlength="16" required placeholder="A-12"></div>
      <div class="field"><label for="un-floor">Floor (flats only)</label><input class="input" type="number" min="0" max="60" id="un-floor" name="floor"></div>
      <div class="field"><label for="un-area">Size (sq ft)</label><input class="input" type="number" min="0" id="un-area" name="area_sqft"></div>
      <div class="field"><label for="un-price">Price (₹)</label><input class="input" type="number" min="0" id="un-price" name="price"></div>
      <div class="field"><label for="un-facing">Facing</label><input class="input" id="un-facing" name="facing" maxlength="12" placeholder="East"></div>
    </div>
    <button class="btn primary block" type="submit">Save plot or flat</button>
  </form>` });
};

RE.actions['form:new-unit'] = async (payload, form) => {
  const pid = payload.property_id;
  if (!pid) return toast('Choose a listing.', 'err');
  const body = { unit_no: (payload.unit_no || '').trim() };
  for (const k of ['floor', 'area_sqft', 'price']) {
    if (payload[k] !== '' && payload[k] != null) body[k] = Number(payload[k]);
  }
  if (payload.facing) body.facing = payload.facing.trim();
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await api('/api/v1/properties/' + encodeURIComponent(pid) + '/units', { method: 'POST', body });
    closeModal(); toast('Plot or flat saved', 'ok'); await refreshView();
  } catch (e) {
    button.disabled = false;
    toast(e.message || 'Could not save the plot or flat', 'err');
  }
};

/* ---------- 1.45.2: one page per menu, with switches for the older pages ----------
   "Automations & AI" holds AI helpers, Automations and the AI test lab.
   "Social posts" holds Posts and Ideas (the old Research page). Each older page keeps
   its own route, so bookmarks and buttons that go to them still work. */
const AI_SECTIONS = [['automation', 'Automations'], ['agents', 'AI helpers'], ['ailab', 'AI test lab']];
const SOCIAL_SECTIONS = [['social', 'Posts'], ['research', 'Ideas']];
function sectionSwitchHtml(group, sections, active) {
  return `<div class="seg" role="tablist" aria-label="Sections in this menu" style="margin:0 0 14px">${sections.map(([id, label]) =>
    `<button type="button" role="tab" class="seg-btn${id === active ? ' on' : ''}" aria-selected="${id === active ? 'true' : 'false'}" data-act="switch-section" data-group="${group}" data-section="${id}">${label}</button>`).join('')}</div>`;
}
RE.actions['switch-section'] = (el) => {
  RE.state.sections = { ...(RE.state.sections || {}), [el.dataset.group]: el.dataset.section };
  route({ force: true });
};
const originalAutomationView = RE.views.automation;
RE.views.automation = async () => {
  const sec = (RE.state.sections && RE.state.sections.ai) || 'automation';
  const page = sec === 'agents' ? await RE.views.agents()
    : sec === 'ailab' ? await RE.views.ailab()
      : await originalAutomationView();
  return { ...page, html: sectionSwitchHtml('ai', AI_SECTIONS, sec) + page.html };
};
const originalSocialView = RE.views.social;
RE.views.social = async () => {
  const sec = (RE.state.sections && RE.state.sections.social) || 'social';
  const page = sec === 'research' ? await RE.views.research() : await originalSocialView();
  return { ...page, html: sectionSwitchHtml('social', SOCIAL_SECTIONS, sec) + page.html };
};

