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

function tqSection({ id, tone, title, count, rows, empty, more }) {
  return `<section class="tq-sec" id="${id}" tabindex="-1" aria-labelledby="${id}-h">
    <div class="tq-head"><span class="tdot ${tone}" aria-hidden="true"></span><h2 id="${id}-h">${esc(title)}</h2>
      <span class="tq-count">${fmtNum(count)}</span>
      ${more ? `<a class="tq-more" href="#/${more}" data-nav>See all</a>` : ''}</div>
    ${rows.length ? `<div class="tq-list">${rows.join('')}</div>` : `<p class="tq-empty">${esc(empty)}</p>`}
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
  const rows = SETUP_STEPS.map((st, i) => {
    const btn = i !== next ? '' : st.act
      ? `<button type="button" class="btn sm primary" data-act="${esc(st.act)}">${esc(st.btn)}</button>`
      : `<button type="button" class="btn sm primary" data-act="goto" data-route="${esc(st.route)}">${esc(st.btn)}</button>`;
    return `<li class="${done[i] ? 'done' : ''}">
        <span class="setup-mark" aria-hidden="true">${done[i] ? '&#10003;' : i + 1}</span>
        <span class="setup-text"><b>${esc(st.label)}</b><span class="muted small">${esc(st.why)}</span></span>
        ${done[i] ? '<span class="chip green xs">Done</span>' : btn}
      </li>`;
  }).join('');
  return `<section class="card card-pad setup-guide" aria-labelledby="setup-h">
    <div class="card-head"><h2 id="setup-h">Getting started</h2><span class="chip grey">${doneCount} of ${SETUP_STEPS.length} done</span>
      <div class="spacer"></div><button type="button" class="btn sm ghost" data-act="setup-hide">Hide</button></div>
    <ol class="setup-steps">${rows}</ol>
  </section>`;
}

RE.actions['setup-hide'] = () => {
  try { localStorage.setItem('re_setup_hidden', '1'); } catch (_) {}
  route({ force: true });
};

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

  const sections = [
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
    `<div class="grid g-3">${(b.properties || b.items || []).map(p => `<article class="card card-pad">${icon('building')}<h2 style="margin-top:12px">${esc(p.title)}</h2><p class="muted small">${esc(p.city)} · ${esc(p.type || p.category || '')}</p><div class="num b" style="margin:12px 0">${fmtMoney(p.price, false)}</div><a class="btn sm" href="#/units/${encodeURIComponent(p.id)}" data-nav>View units ${icon('arrowRight')}</a></article>`).join('') || '<div class="empty">No listings yet.</div>'}</div>`);
};
RE.views.units = async params => {
  const b = await api('/api/v1/properties');
  const properties = b.properties || b.items || [];
  const pid = params?.id || properties[0]?.id;
  const data = pid ? await api('/api/v1/properties/' + encodeURIComponent(pid) + '/units') : { units: [] };
  RE.state.unitRows = data.units || [];
  return workspacePage('Plots & flats', '',
    `<div class="row wrap" style="margin-bottom:16px">${properties.map(p => `<a class="btn sm ${p.id === pid ? 'primary' : ''}" href="#/units/${encodeURIComponent(p.id)}" data-nav>${esc(p.title)}</a>`).join('')}</div>
    <div class="unit-matrix">${(data.units || []).map(u => `<article class="unit-tile ${esc(u.status)}"><h2>${esc(u.unit_no || u.id)}</h2>${stageChip(u.status)}<div class="num b" style="margin:10px 0">${fmtMoney(u.price, false)}</div><div class="muted xs">${esc(u.area_sqft || '—')} sq ft · ${esc(u.facing || '')}</div><div class="row wrap" style="margin-top:12px">${['available','blocked'].includes(u.status) ? `<button class="btn sm" data-act="unit-transaction" data-id="${esc(u.id)}" data-op="block">48h hold</button><button class="btn sm" data-act="unit-transaction" data-id="${esc(u.id)}" data-op="book">Book</button>` : ''}${['blocked','booked'].includes(u.status) ? `<button class="btn sm" data-act="unit-transaction" data-id="${esc(u.id)}" data-op="release">Release</button>` : ''}</div></article>`).join('') || '<div class="empty">This listing has no units.</div>'}</div>`);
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
