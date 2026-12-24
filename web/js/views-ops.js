/* ==========================================================================
   Views — daily operations: command centre, leads/CRM, pipeline, inbox
   ========================================================================== */
'use strict';

/* History lines are stored in system words ("outbound call · no_answer").
   Show them in everyday words; unknown lines are shown unchanged. */
const CHANNEL_NAMES = { whatsapp: 'WhatsApp', sms: 'SMS', voice: 'Call', email: 'Email', web: 'Website', webchat: 'Website chat', instagram: 'Instagram', facebook: 'Facebook' };
const channelName = (c) => CHANNEL_NAMES[String(c || '').toLowerCase()] || String(c || '');
const CALL_RESULT = { answered: 'you talked', missed: 'missed', no_answer: 'no answer', voicemail: 'left a voicemail', busy: 'line busy' };
function plainHistory(text) {
  const t = String(text || '');
  const m = /^(outbound|inbound|out|in)\s+call\s*·\s*([a-z_]+)(.*)$/i.exec(t);
  if (m) {
    const who = /^out/i.test(m[1]) ? 'You called' : 'They called';
    return `${who} · ${CALL_RESULT[m[2].toLowerCase()] || m[2].replace(/_/g, ' ')}${m[3] || ''}`;
  }
  return t.replace(/\bno_answer\b/g, 'no answer');
}

/* ------------------------------- dashboard ------------------------------- */
RE.views.dashboard = async () => {
  const b = await api('/api/v1/bootstrap');
  applyBootstrapState(b);
  const ov = b.overview;
  const learn = { proposals: b.proposals || [] };
  const agents = { agents: b.agents || [] };
  const tasks = { tasks: b.tasks || [] };
  const k = ov.kpi;
  const s = ov.series;
  const prevLeads = s.leads[s.leads.length - 2] || 0;
  // No change arrow when last month had no leads to compare with.
  const leadDelta = prevLeads > 0 ? ((s.leads[s.leads.length - 1] - prevLeads) / prevLeads) * 100 : null;
  const pending = learn.proposals.filter((p) => p.status === 'pending');
  const hottest = pending[0];

  return {
    title: 'Command centre',
    crumb: `Today · ${new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })} · Asia/Kolkata`,
    html: `
    <div class="page-head">
      <div>
        <h1>Good ${new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 17 ? 'afternoon' : 'evening'}, ${esc(RE.state.me.user.name.split(' ')[0])}</h1>
        <div class="sub">Every department, one roof. ${fmtNum(k.open_deals)} open deals worth ${fmtMoney(k.pipeline_value)} · ${k.consent_gap} contacts awaiting consent.</div>
      </div>
      <div class="actions">
        <button class="btn primary" data-act="new-lead">${icon('plus')}New lead</button>
      </div>
    </div>

    <div class="grid g-4" style="margin-bottom:14px">
      ${kpiCard('Leads · 30 days', fmtNum(k.leads_30d), leadDelta, s.leads.slice(-8), 'Lead volume', '#4f46e5')}
      ${kpiCard('Site visits', fmtNum(k.site_visits_30d), null, s.site_visits.slice(-8), `${pct(k.site_visits_30d / Math.max(1, k.leads_30d))} of leads`, '#0e7490')}
      ${kpiCard('Bookings', fmtNum(k.bookings_30d), null, s.bookings.slice(-8), `${fmtMoney(k.won_value)} booked`, '#059669')}
      ${kpiCard('Revenue · 30 days', fmtMoney(k.revenue_30d), null, s.revenue.slice(-8), 'earned', '#7c3aed')}
    </div>

    <div class="grid g-2-1" style="margin-bottom:14px">
      <div class="card">
        <div class="card-head"><h2>Leads, visits and bookings</h2><span class="chip grey">12 months</span>
          <div class="right"><a class="btn sm ghost" href="#/analytics">See forecast ${icon('arrowRight')}</a></div></div>
        <div class="card-body">${areaChart([
          { name: 'Leads', values: s.leads, color: '#4f46e5', fill: true },
          { name: 'Site visits', values: s.site_visits, color: '#059669' },
          { name: 'Bookings', values: s.bookings, color: '#f59e0b' },
        ], s.months, { height: 226, legend: true })}</div>
      </div>

      <div class="card">
        <div class="card-head"><h2>Today</h2><span class="chip green">Live</span></div>
        <div class="card-body">
          ${[
            ['Site visits booked', ov.today.site_visits_booked, 'today'],
            ['AI calls made', ov.today.ai_calls_placed, ''],
            ['WhatsApp messages sent', ov.today.whatsapp_sent, 'approved texts'],
            ['Price holds expiring', ov.today.holds_expiring, 'act now'],
            ['Tasks due', ov.today.tasks_due, 'today'],
          ].map(([l, v, m]) => `<div class="row" style="padding:8px 0;border-bottom:1px solid var(--border)">
            <span class="muted small">${esc(l)}</span><span class="spacer"></span>
            <span class="b num">${esc(v)}</span><span class="xs muted" style="width:70px;text-align:right">${esc(m)}</span></div>`).join('')}
          <div class="divider"></div>
          <div class="row small"><span class="muted">Usual first reply</span><span class="spacer"></span><span class="b">${k.median_first_response_s == null ? '—' : k.median_first_response_s + 's'}</span></div>
          <div class="row small" style="margin-top:6px"><span class="muted">Chats answered by AI</span><span class="spacer"></span><span class="b">${k.ai_handled_pct == null ? '—' : pct(k.ai_handled_pct)}</span></div>
        </div>
      </div>
    </div>

    <div class="grid g-3" style="margin-bottom:14px">
      <div class="card">
        <div class="card-head"><h2>From lead to booking</h2></div>
        <div class="card-body">
          ${ov.series.funnel.map((f, i, arr) => barRow(STAGE_LABEL[f.stage] || f.stage, f.count, arr[0].count, ['#4f46e5','#6366f1','#818cf8','#22d3ee','#10b981','#059669'][i])).join('')}
          <div class="divider"></div>
          <div class="row small"><span class="muted">Lead → visit</span><span class="spacer"></span><b>${pct(ov.series.funnel[3].count / ov.series.funnel[0].count)}</b></div>
          <div class="row small" style="margin-top:6px"><span class="muted">Visit → booking</span><span class="spacer"></span><b>${pct(ov.series.funnel[5].count / ov.series.funnel[3].count)}</b></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2>AI helpers</h2><span class="chip brand">${agents.agents.length}</span>
          <div class="right"><a class="btn sm ghost" href="#/agents">Open</a></div></div>
        <div class="card-body">
          ${agents.agents.slice(0, 5).map((a) => `<div class="row" style="padding:7px 0;border-bottom:1px solid var(--border)">
            <span class="agent-avatar" style="width:26px;height:26px;font-size:10px;background:${colorFor(a.name)}">${esc(initials(a.name))}</span>
            <div style="min-width:0"><div class="small b" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(a.name.split('—')[0])}</div>
              <div class="xs muted">${esc(a.department)} · ${fmtNum(a.runs)} jobs done</div></div>
            <span class="spacer"></span>
            <span class="xs num b" style="color:var(--emerald)">${pct(a.success_rate)}</span>
          </div>`).join('')}
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2>Waiting for your OK</h2><span class="chip amber">${pending.length}</span>
          <div class="right"><a class="btn sm ghost" href="#/learning">Open Approvals</a></div></div>
        <div class="card-body">
          ${pending.length ? pending.slice(0, 3).map((p) => `<div style="padding:8px 0;border-bottom:1px solid var(--border)">
            <div class="small b">${esc(p.title)}</div>
            <div class="xs muted" style="margin:3px 0 6px">${esc(p.agent_name || 'helper')} · risk: ${esc(p.risk)}</div>
            <div class="row">
              <button class="btn sm" data-act="decide" data-id="${esc(p.id)}" data-decision="approve">${icon('check')}Approve</button>
              <button class="btn sm ghost" data-act="decide" data-id="${esc(p.id)}" data-decision="reject">Reject</button>
            </div></div>`).join('') : '<div class="empty">Nothing waiting.</div>'}
        </div>
      </div>
    </div>

    <div class="grid g-2-1">
      <div class="card">
        <div class="card-head"><h2>Where leads come from</h2><span class="sub">last 12 months</span></div>
        <div class="table-wrap"><table class="data resp-cards">
          <thead><tr><th>Source</th><th>Leads</th><th><abbr title="Cost per lead">Cost / lead</abbr></th><th>Became buyers</th><th><abbr title="Cost to get one buyer">Cost / buyer</abbr></th><th>Advice</th></tr></thead>
          <tbody>${ov.series.sources.map((s2) => {
            const cac = s2.cpl && s2.conversion ? Math.round(s2.cpl / s2.conversion) : 0;
            return `<tr><td class="cell-strong">${esc(s2.name)}</td><td class="num">${fmtNum(s2.leads)}</td>
              <td class="num">${s2.cpl ? '₹' + fmtNum(s2.cpl) : '—'}</td>
              <td class="num">${pct(s2.conversion)}</td>
              <td class="num ${cac && cac < 12000 ? 'delta-up' : cac ? 'delta-down' : ''}">${cac ? '₹' + fmtNum(cac) : '—'}</td>
              <td><span class="chip ${s2.conversion > 0.18 ? 'green' : s2.conversion > 0.1 ? 'blue' : 'amber'}">${s2.conversion > 0.18 ? 'Spend more' : s2.conversion > 0.1 ? 'Keep' : 'Fix'}</span></td></tr>`;
          }).join('')}</tbody>
        </table></div>
      </div>

      <div class="card">
        <div class="card-head"><h2>To-do</h2><span class="chip grey">${tasks.tasks.filter((t) => !t.done).length} open</span></div>
        <div class="card-body">
          ${tasks.tasks.filter((t) => !t.done).slice(0, 5).map((t) => `<div class="row" style="padding:8px 0;border-bottom:1px solid var(--border)">
            <button class="icon-btn" data-act="complete-task" data-id="${esc(t.id)}" title="Mark done" style="width:24px;height:24px">${icon('check')}</button>
            <div><div class="small">${esc(t.title)}</div><div class="xs muted">due ${timeAgo(t.due_at)} · ${esc(t.priority)}</div></div>
          </div>`).join('') || '<div class="empty">No open tasks.</div>'}
          <button class="btn sm" data-act="new-task" style="margin-top:10px">${icon('plus')}Add task</button>
        </div>
      </div>
    </div>`,
  };
};

function kpiCard(label, value, delta, spark, meta, color) {
  // delta is null when there is no earlier period to compare with: show no change arrow.
  const hasDelta = delta !== null && delta !== undefined && Number.isFinite(Number(delta));
  const up = hasDelta && Number(delta) >= 0;
  const change = hasDelta
    ? `<span class="${up ? 'delta-up' : 'delta-down'}">${up ? '▲' : '▼'} ${Math.abs(Number(delta)).toFixed(1)}%</span>`
    : '';
  return `<div class="card kpi">
    <div class="kpi-label">${esc(label)}</div>
    <div class="kpi-value num">${esc(value)}</div>
    <div class="kpi-meta">${change}<span>${esc(meta)}</span></div>
    ${sparkline(spark, color)}
  </div>`;
}

/* --------------------------------- leads --------------------------------- */
RE.views.archive = async () => {
  const d = await api('/api/v1/leads/deleted', { fresh: true });
  const rows = (d.leads || []).map((c) => `
    <li class="archive-row">
      <div class="archive-main">
        <b>${esc(c.name)}</b>
        <div class="muted">Deleted ${timeAgo(c.deleted_at)}${c.deleted_by ? ' by ' + esc(c.deleted_by) : ''}${c.delete_reason ? ' · Reason: ' + esc(c.delete_reason) : ''}</div>
        <div class="muted">Restore until ${esc(fmtDate(c.restore_until, { day: 'numeric', month: 'short', year: 'numeric' }))}</div>
      </div>
      <button type="button" class="btn sm primary" data-act="restore-lead" data-id="${esc(c.id)}">${icon('refresh')}<span>Restore</span></button>
    </li>`).join('');
  return {
    title: 'Deleted leads',
    crumb: '',
    html: `<div class="card card-pad">
      ${rows ? `<ul class="archive-list">${rows}</ul>`
        : '<p class="muted">Nothing in the bin. A lead you delete stays here for 15 days, then it is removed for good.</p>'}
    </div>`,
  };
};

RE.views.leads = async () => {
  const [res, tenant] = await Promise.all([api('/api/v1/contacts?limit=200'), api('/api/v1/tenant')]);
  RE.state.contacts = res.contacts;
  RE.state.tenant = tenant;
  const stages = ['', 'new', 'contacted', 'qualified', 'site_visit', 'negotiation', 'won'];
  const visibleContacts = filterLeadContacts(res.contacts, RE.state.leadStage, RE.state.leadQuery);
  const consented = res.contacts.filter((c) => c.consent && c.consent.status === 'granted').length;
  return {
    title: 'All contacts',
    crumb: `${res.count} contacts`,
    html: `
    <div class="page-head">
      <div><h1>All contacts</h1></div>
      <div class="actions">
        <button class="btn" data-act="import-csv">${icon('upload')}Import</button>
        <button class="btn" data-act="scrape-modal">${icon('search')}Find leads</button>
        <button class="btn primary" data-act="new-lead">${icon('plus')}New lead</button>
      </div>
    </div>

    <div class="card list-card">
      <div class="list-tools">
        <input class="input search" id="lead-search" type="search" aria-label="Search contacts" placeholder="Search by name, city or need" value="${esc(RE.state.leadQuery || '')}">
        <div class="seg" id="stage-filter" role="group" aria-label="Show contacts at this step">
          ${stages.map((s) => `<button type="button" class="seg-btn ${(RE.state.leadStage || '') === s ? 'on' : ''}" aria-pressed="${(RE.state.leadStage || '') === s ? 'true' : 'false'}" data-act="filter-stage" data-stage="${s}">${s ? esc(STAGE_LABEL[s]) : 'All'}</button>`).join('')}
        </div>
        <span class="right muted" id="lead-count">${visibleContacts.length} shown</span>
      </div>
      <div class="table-wrap"><table class="data resp-cards" id="lead-table">
        <thead><tr><th scope="col">Name</th><th scope="col">How warm</th><th scope="col">Step</th><th scope="col">Budget</th><th scope="col">OK to contact</th><th scope="col">Last contact</th></tr></thead>
        <tbody>${leadRows(visibleContacts)}</tbody>
      </table></div>
    </div>

    <details class="more-info">
      <summary>How contact details are kept safe</summary>
      <div class="more-body grid g-3">
        <div><h3>Consent first</h3><p class="muted">${consented} of ${res.contacts.length} contacts said yes to being contacted. The app will not message or call anyone else.</p></div>
        <div><h3>How warm is worked out</h3><p class="muted">Each lead gets a score from where they came from, how recent they are, their budget and what they asked for.</p>
          <button class="btn sm" data-act="show-scoring">${icon('eye')}See the scores</button></div>
        <div><h3>No double entries</h3><p class="muted">Phone numbers are checked without being shown, so the same buyer is not added twice.</p></div>
      </div>
    </details>`,
  };
};

/* Hot, warm or cool from the lead score (75+ hot, 55+ warm). Words and colour together. */
function leadBand(score) {
  const s = Number(score) || 0;
  if (s >= 75) return { tone: 'green', label: 'Hot' };
  if (s >= 55) return { tone: 'amber', label: 'Warm' };
  return { tone: 'grey', label: 'Cool' };
}

function leadRows(contacts) {
  return contacts.map((c) => {
    const band = leadBand(c.score);
    const ok = c.consent && c.consent.status === 'granted';
    const sub = [c.city, c.requirement, c.source ? `from ${c.source}` : ''].filter(Boolean).join(' · ');
    return `<tr data-act="open-lead" data-id="${esc(c.id)}">
    <td class="primary-cell"><div class="cell-strong">${esc(c.name)}</div><div class="cell-sub">${esc(sub || '—')}</div></td>
    <td><span class="band"><span class="tdot ${band.tone}" aria-hidden="true"></span>${band.label} <span class="muted">${esc(c.score)}</span></span></td>
    <td>${stageChip(c.stage)}</td>
    <td class="num">${c.budget_max ? fmtMoney(c.budget_max) : '—'}</td>
    <td>${ok ? '<span class="chip green">Yes</span>' : '<span class="chip amber">Not yet</span>'}</td>
    <td class="muted">${timeAgo(c.last_activity_at)}</td>
  </tr>`;
  }).join('') || '<tr><td colspan="6" class="empty">No contacts match. Try another word or step.</td></tr>';
}

function filterLeadContacts(contacts, stage, query) {
  const q = (query || '').toLowerCase();
  return (contacts || []).filter((c) => {
    const stageOk = !stage || c.stage === stage;
    return stageOk && (!q || `${c.name || ''} ${c.city || ''} ${c.requirement || ''} ${c.source || ''}`.toLowerCase().includes(q));
  });
}

document.addEventListener('input', (e) => {
  if (e.target.id !== 'lead-search') return;
  RE.state.leadQuery = e.target.value;
  const rows = filterLeadContacts(RE.state.contacts, RE.state.leadStage, RE.state.leadQuery);
  const tb = document.querySelector('#lead-table tbody');
  if (tb) tb.innerHTML = leadRows(rows);
  const cnt = document.getElementById('lead-count');
  if (cnt) cnt.textContent = rows.length + ' shown';
});

/* per-contact call simulation — delegates to the agent-level simulator */
RE.actions['quick-call'] = (el) => {
  const c = (RE.state.contacts || []).find((x) => x.id === (el && el.dataset.id));
  if (c) toast(`Simulating a call to ${c.name}…`);
  const run = RE.actions['voice-test-quick'];
  if (run) return run(el);
  toast('Voice simulator is still loading — try again in a second.', 'err');
};

/* -------------------------------- pipeline ------------------------------- */
RE.views.pipeline = async () => {
  const p = await api('/api/v1/pipeline');
  RE.state.pipeline = p;
  const total = Object.values(p.columns).flat();
  return {
    title: 'Deal board',
    crumb: `${total.length} deals`,
    html: `
    <div class="page-head">
      <div><h1>Deal board</h1></div>
      <div class="actions">
        <button class="btn" data-act="new-task">${icon('plus')}To-do</button>
        <button class="btn" data-act="govt-cost-sheet-modal">${icon('receipt')}Cost sheet</button>
        <button class="btn" data-act="govt-revenue-vault-modal">${icon('fileCheck')}Land papers</button>
        <a class="btn" href="/crm.html">${icon('externalLink')}Classic desk</a>
        <button class="btn primary" data-act="new-lead">${icon('plus')}New lead</button>
      </div>
    </div>
    <p class="board-sum">${fmtNum(total.length)} deals · ${fmtMoney(p.total_value)} in total</p>
    <div class="kanban" id="deal-board">
      ${p.stages.map((s) => {
        const cards = p.columns[s] || [];
        return `<section class="kcol" data-stage="${esc(s)}" aria-label="${esc(STAGE_LABEL[s] || s)}: ${cards.length} deals">
          <div class="kcol-head"><span class="kcol-name">${esc(STAGE_LABEL[s] || s)}</span><span class="count">${cards.length}</span>
            <span class="right muted num">${fmtMoney(cards.reduce((a, c) => a + (c.value || 0), 0))}</span></div>
          ${cards.map((d) => `<article class="kcard" draggable="true" data-act="open-deal" data-id="${esc(d.id)}" data-stage="${esc(s)}">
            <div class="kcard-top">
              <button type="button" class="kcard-title" data-act="open-deal" data-id="${esc(d.id)}">${esc(d.title)}</button>
              ${Number(d.score) >= 75 ? '<span class="chip green xs">Hot</span>' : ''}
            </div>
            <div class="m">${[d.contact_name && !String(d.title || '').includes(d.contact_name) ? esc(d.contact_name) : '', d.score ? `score ${esc(d.score)}` : ''].filter(Boolean).join(' · ')}</div>
            <div class="v num">${fmtMoney(d.value)} <span class="muted">· ${esc(d.probability)}% likely</span></div>
            <label class="sr-only" for="mv-${esc(d.id)}">Move ${esc(d.title)} to another step</label>
            <select class="input kmove" id="mv-${esc(d.id)}" data-act="move-deal" data-id="${esc(d.id)}">
              ${p.stages.map((s2) => `<option value="${s2}" ${s2 === s ? 'selected' : ''}>${esc(STAGE_LABEL[s2] || s2)}</option>`).join('')}
            </select>
          </article>`).join('') || '<div class="kcol-empty">No deals here.</div>'}
        </section>`;
      }).join('')}
    </div>`,
  };
};

/* Moving a deal: drag a card to another column, or pick a step in its menu.
   The server decides (stage gates, permissions). Nothing moves on screen until
   it agrees; if it refuses, the board is redrawn from the server's answer. */
async function moveDeal(id, to, from) {
  if (!id || !to || to === from) return;
  const card = document.querySelector(`.kcard[data-id="${CSS.escape(id)}"]`);
  if (card) card.classList.add('moving');
  try {
    await api('/api/v1/deals/' + encodeURIComponent(id), { method: 'PATCH', body: { stage: to } });
    toast(`Moved to ${STAGE_LABEL[to] || to}`, 'ok');
  } catch (_) {
    /* api() already showed the server's reason */
  }
  RE.state.pipeline = null;
  await refreshView();
}

let dragDeal = null;
document.addEventListener('dragstart', (e) => {
  const card = e.target.closest && e.target.closest('.kcard[draggable="true"]');
  if (!card) return;
  dragDeal = { id: card.dataset.id, from: card.dataset.stage };
  card.classList.add('dragging');
  try {
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', card.dataset.id);
  } catch (_) {}
});
document.addEventListener('dragover', (e) => {
  const col = dragDeal && e.target.closest && e.target.closest('.kcol[data-stage]');
  if (!col) return;
  e.preventDefault();
  document.querySelectorAll('.kcol.drop-ok').forEach((c) => { if (c !== col) c.classList.remove('drop-ok'); });
  col.classList.toggle('drop-ok', col.dataset.stage !== dragDeal.from);
});
document.addEventListener('drop', (e) => {
  const col = dragDeal && e.target.closest && e.target.closest('.kcol[data-stage]');
  if (!col) return;
  e.preventDefault();
  const { id, from } = dragDeal;
  dragDeal = null;
  moveDeal(id, col.dataset.stage, from);
});
document.addEventListener('dragend', () => {
  dragDeal = null;
  document.querySelectorAll('.kcard.dragging').forEach((c) => c.classList.remove('dragging'));
  document.querySelectorAll('.kcol.drop-ok').forEach((c) => c.classList.remove('drop-ok'));
});

document.addEventListener('change', (e) => {
  const sel = e.target.closest('[data-act="move-deal"]');
  if (sel) RE.actions['move-deal'](sel);
});

/* deal detail — the pipeline card is the entry point */
RE.actions['open-deal'] = async (el, e) => {
  if (e && e.target.closest('select,option,label')) return; // the step menu does its own job
  const id = el && el.dataset ? el.dataset.id : '';
  let p = RE.state.pipeline;
  if (!p) { p = await api('/api/v1/pipeline'); RE.state.pipeline = p; }
  const all = Object.entries(p.columns || {}).flatMap(([stage, arr]) => (arr || []).map((d) => ({ ...d, stage })));
  const d = all.find((x) => x.id === id);
  if (!d) return toast('Deal not found — refresh the pipeline.', 'err');
  const weighted = Math.round((d.value || 0) * (d.probability || 0) / 100);
  openDrawer({
    title: d.title,
    body: `${renderSequenceStepper(d.stage, d.id)}
      <div class="grid g-2">
        <div class="card card-pad">
          <div class="label">Step</div><div style="margin:6px 0 12px">${stageChip(d.stage)}</div>
          <div class="label">Price</div><div class="num" style="font-size:22px;font-weight:700">${fmtMoney(d.value, false)}</div>
          <div class="muted" style="margin-top:4px">${esc(d.probability)}% likely to close</div>
        </div>
        <div class="card card-pad">
          <div class="label">Buyer</div><div style="font-weight:600;margin:6px 0 10px">${esc(d.contact_name || '—')}</div>
          <div class="label">Score</div><div style="margin:6px 0 12px"><span class="score-pill ${d.score >= 75 ? 'a' : ''}">${esc(d.score || '—')}</span></div>
          <div class="label">Expected to close</div><div>${fmtDate(d.expected_close)}</div>
        </div>
      </div>
      <div id="deal-portal-box" style="margin-top:10px"></div>
      <div class="row wrap" style="margin-top:10px;gap:6px">
        <button class="btn sm" data-act="govt-cost-sheet-modal" data-value="${esc(d.value || 4500000)}">${icon('receipt')}Cost sheet</button>
        <button class="btn sm" data-act="deal-govt-desk" data-id="${esc(d.id)}" data-value="${esc(d.value || 4500000)}">${icon('fileCheck')}Registration and loan</button>
        ${d.contact_id ? `<button class="btn sm" data-act="open-lead" data-id="${esc(d.contact_id)}">${icon('user')}Open buyer</button>` : ''}
      </div>
      <p class="muted" style="margin-top:12px">Tap a step above to move this deal. The app checks each move before saving it.</p>`,
    foot: `<button class="btn" data-act="close-drawer">Close</button>
           <button class="btn" data-act="revoke-buyer-portal" data-id="${esc(d.id)}">Stop buyer page</button>
           <button class="btn primary" data-act="deal-buyer-portal" data-id="${esc(d.id)}">Share buyer page</button>`,
  });
};

RE.actions['govt-revenue-vault-modal'] = async () => {
  const pres = await api('/api/v1/properties');
  const props = pres.properties || [];
  const first = props[0] || {};
  modal({
    title: 'Land & Revenue Vault (7/12, 8A, NA, Boja & Bank APF)',
    wide: true,
    body: `<p class="small muted">Keep each plot’s land papers in one place: 7/12, 8A, property card, NA order and more.</p>${moreInfo(`Track Maharashtra revenue extracts (<code>7/12 Satbara</code> 30-day freshness, <code>8A</code>, Property Card, Collector NA Order, Mojni, 30-yr Title Search, Class-II permission, active Boja) and approved Bank APF codes.`)}
      <form data-form="govt-revenue-vault" class="grid g-2" style="margin-top:10px">
        <div class="field"><label>Property</label><select class="input" name="property_id">
          ${props.map((p) => `<option value="${esc(p.id)}">${esc(p.title)} (${esc(p.city || 'Nanded')})</option>`).join('')}
        </select></div>
        <div class="field"><label>Occupant Class</label><select class="input" name="occupant_class">
          <option value="class_1">Occupant Class I (Bhogvatadar 1 — Free Transfer)</option>
          <option value="class_2">Occupant Class II (Collector Permission Required)</option>
          <option value="govt_lessee">Government Lessee</option>
        </select></div>
        <div class="field"><label>7/12 Gat / Survey No.</label><input class="input" name="satbara_gat_or_survey_no" value="${esc((first.revenue_vault && first.revenue_vault.satbara_gat_or_survey_no) || 'Gat 142/2B')}" maxlength="80"></div>
        <div class="field"><label>7/12 Extract Date (YYYY-MM-DD)</label><input class="input" name="satbara_extract_date" value="${new Date().toISOString().slice(0, 10)}" maxlength="20"></div>
        <div class="field"><label>8A Khata No.</label><input class="input" name="khata_8a_no" value="8A-4419" maxlength="60"></div>
        <div class="field"><label>Collector NA Order Ref</label><input class="input" name="na_order_ref" value="COL/NND/NA-44/2026" maxlength="80"></div>
        <div class="field"><label>30-Yr Title Search Advocate</label><input class="input" name="title_search_advocate" value="Adv. Deshmukh & Associates" maxlength="100"></div>
        <div class="field"><label>Bank APF Lender &amp; Code (optional)</label><input class="input" name="apf_lender_code" placeholder="SBI · SBI/NND/APF-208" maxlength="100"></div>
      </form>
      <div id="govt-vault-result" style="margin-top:10px"></div>`,
    foot: `<button class="btn" data-act="close-modal">Close</button>
           <button class="btn primary" data-act="submit-form" data-form="govt-revenue-vault">Save &amp; Verify Clearance</button>`,
  });
};

RE.actions['form:govt-revenue-vault'] = async (payload) => {
  const pid = payload.property_id;
  if (!pid) return toast('Select a property first.', 'err');
  const res = await api('/api/v1/properties/' + encodeURIComponent(pid) + '/revenue-vault', {
    method: 'PUT',
    body: {
      satbara_7_12: {
        occupant_class: payload.occupant_class,
        gat_or_survey_no: payload.satbara_gat_or_survey_no,
        issued_at: payload.satbara_extract_date,
        itar_hakk_boja: [],
        bank_noc_obtained: true,
      },
      khata_8a: { khata_no: payload.khata_8a_no, verified: Boolean(payload.khata_8a_no) },
      na_order: { order_no: payload.na_order_ref, verified: Boolean(payload.na_order_ref) },
      title_search: {
        years_searched: 30,
        advocate_name: payload.title_search_advocate,
        clear_marketable_title: Boolean(payload.title_search_advocate),
      },
    },
  });
  if (payload.apf_lender_code && payload.apf_lender_code.includes('·')) {
    const [lender, code] = payload.apf_lender_code.split('·').map((s) => s.trim());
    if (lender && code) {
      await api('/api/v1/properties/' + encodeURIComponent(pid) + '/bank-apf', {
        method: 'POST',
        body: { bank_name: lender, apf_code: code, max_ltv_pct: 80 },
      });
    }
  }
  const box = document.getElementById('govt-vault-result');
  const clr = res.clearance || {};
  if (box) {
    box.innerHTML = `<div class="evidence">REVENUE CLEARANCE: ${clr.can_execute_agreement ? 'CLEAR FOR SALE' : 'BLOCKED'}
7/12 Age: ${esc(clr.satbara_age_days)}d · Blockers: ${esc((clr.blockers || []).map((b) => b.code).join(', ') || 'None')}</div>`;
  }
  toast('Revenue vault & clearance updated', 'ok');
};

RE.actions['govt-cost-sheet-modal'] = async (el) => {
  const defVal = (el && el.dataset && el.dataset.value) || '5500000';
  modal({
    title: 'Maharashtra Statutory Buyer Cost-Sheet Generator',
    wide: true,
    body: `<p class="small muted">Works out the full price: stamp duty, registration fee, GST and TDS.</p>${moreInfo(`Computes Ready Reckoner (ASR) floor, Maharashtra Stamp Duty zone, 1% Women Homebuyer Concession, ₹30,000-capped Registration Fee, GST, and Section 194-IA 1% TDS (≥ ₹50L).`)}
      <form data-form="govt-cost-sheet" class="grid g-2" style="margin-top:10px">
        <div class="field"><label>Agreement Value (₹)</label><input class="input" name="agreement_value_inr" type="number" value="${esc(defVal)}"></div>
        <div class="field"><label>Ready Reckoner / ASR Value (₹)</label><input class="input" name="asr_ready_reckoner_inr" type="number" value="${esc(defVal)}"></div>
        <div class="field"><label>Stamp Duty Zone</label><select class="input" name="local_body_zone">
          <option value="municipal_corp_tier2">Tier-2 Municipal Corp (Nanded NWCMC / Chh. Sambhajinagar — 6%)</option>
          <option value="municipal_corp_metro">Metro Municipal Corp (Mumbai / Pune / Nagpur — 7%)</option>
          <option value="municipal_council">Municipal Council / Nagar Parishad (5%)</option>
          <option value="gram_panchayat_rural">Gram Panchayat / Rural (5%)</option>
        </select></div>
        <div class="field"><label>Stamp duty concession (ownership)</label><select class="input" name="buyer_gender_scheme">
          <option value="standard">General / Standard</option>
          <option value="sole_or_joint_female">Sole / All-Female Residential (-1% Stamp Duty)</option>
        </select></div>
        <div class="field"><label>GST Category</label><select class="input" name="property_gst_category">
          <option value="na_plot_or_oc_ready">Ready OC / Sanctioned NA Plot (0% GST)</option>
          <option value="standard_under_construction">Under-Construction Residential (5% GST)</option>
          <option value="affordable_under_construction">Affordable Housing ≤ ₹45L (1% GST)</option>
          <option value="commercial_under_construction">Under-Construction Commercial (12% GST)</option>
        </select></div>
        <div class="field"><label>Legal / E-Reg Handling (₹)</label><input class="input" name="other_charges_inr" type="number" value="15000"></div>
      </form>
      <div id="govt-cost-sheet-result" style="margin-top:10px"></div>`,
    foot: `<button class="btn" data-act="close-modal">Close</button>
           <button class="btn primary" data-act="submit-form" data-form="govt-cost-sheet">Compute Statutory Sheet</button>`,
  });
};

RE.actions['form:govt-cost-sheet'] = async (payload) => {
  const res = await api('/api/v1/govt/cost-sheet', {
    method: 'POST',
    body: {
      agreement_value_inr: Number(payload.agreement_value_inr || 0),
      asr_ready_reckoner_inr: Number(payload.asr_ready_reckoner_inr || 0),
      local_body_zone: payload.local_body_zone,
      buyer_gender_scheme: payload.buyer_gender_scheme,
      property_gst_category: payload.property_gst_category,
      other_charges_inr: Number(payload.other_charges_inr || 0),
    },
  });
  const cs = res.cost_sheet;
  const tds = cs.tds_194ia || {};
  const box = document.getElementById('govt-cost-sheet-result');
  if (box) {
    box.innerHTML = `<div class="evidence">ASSESSABLE VALUE: ${fmtMoney(cs.assessable_market_value_inr, false)} ${cs.asr_higher_than_agreement ? '(ASR UPLIFT APPLIED)' : ''}
Stamp Duty (${cs.effective_stamp_duty_pct}%): ${fmtMoney(cs.stamp_duty_inr, false)} · Registration: ${fmtMoney(cs.registration_fee_inr, false)} · GST (${cs.gst_pct}%): ${fmtMoney(cs.gst_inr, false)}
Net Payable to Seller: ${fmtMoney(tds.net_payable_to_seller_inr, false)} · Sec 194-IA Buyer TDS (${tds.rate_pct}%): ${fmtMoney(tds.tds_amount_inr, false)}
TOTAL ALL-IN BUYER OUTFLOW: ${fmtMoney(cs.all_in_buyer_outflow_inr, false)}</div>`;
  }
  toast('Statutory cost sheet generated', 'ok');
};

RE.actions['deal-govt-desk'] = async (el) => {
  const did = el.dataset.id;
  const dealVal = Number(el.dataset.value || 5500000);
  const state = await api('/api/v1/deals/' + encodeURIComponent(did) + '/registration');
  const reg = state.govt_registration || {};
  const loan = state.home_loan || {};
  const hnd = state.post_reg_handover || {};
  modal({
    title: 'IGR e-Registration, Index-II, Loan/CLP & E-Ferfar Desk',
    wide: true,
    body: `<div class="grid g-2" style="gap:12px">
      <form data-form="deal-govt-reg" class="card card-pad">
        <input type="hidden" name="deal_id" value="${esc(did)}">
        <div class="b small">1. IGR e-Registration / iSarita SRO &amp; Index-II</div>
        <div class="field" style="margin-top:8px"><label>Execution Mode</label><select class="input" name="mode">
          <option value="e_registration_builder_office" ${reg.mode === 'e_registration_builder_office' ? 'selected' : ''}>IGR e-Registration (Builder Office)</option>
          <option value="isarita_sro_physical" ${reg.mode === 'isarita_sro_physical' ? 'selected' : ''}>iSarita SRO Physical Appointment</option>
        </select></div>
        <div class="field"><label>GRAS e-SBTR Challan No.</label><input class="input" name="gras_challan_no" value="${esc(reg.gras_challan_no || 'MHGRAS2026991244')}"></div>
        <div class="field"><label>Stamp Duty Paid on GRAS (₹)</label><input class="input" name="stamp_duty_paid_inr" type="number" value="${esc(reg.stamp_duty_paid_inr || Math.round(dealVal * 0.06))}"></div>
        <div class="field"><label>Form 26QB Ack (if ≥ ₹50L)</label><input class="input" name="form_26qb_ack_no" value="${esc(reg.form_26qb_ack_no || (dealVal >= 5000000 ? '26QB99881122' : ''))}"></div>
        <div class="field"><label>Registered Doc No. (finalize Index-II)</label><input class="input" name="registered_doc_no" value="${esc(reg.registered_doc_no || '')}" placeholder="NND-1-4821-2026"></div>
        <button class="btn sm primary" type="button" data-act="submit-form" data-form="deal-govt-reg" style="margin-top:8px">Save Reg / Complete Index-II</button>
      </form>
      <form data-form="deal-govt-handover" class="card card-pad">
        <input type="hidden" name="deal_id" value="${esc(did)}">
        <div class="b small">2. Bank Loan, RERA CLP &amp; E-Ferfar Mutation</div>
        <div class="field" style="margin-top:8px"><label>Home Loan Bank</label><input class="input" name="bank_name" value="${esc(loan.bank_name || 'SBI')}"></div>
        <div class="field"><label>Loan Stage</label><select class="input" name="loan_stage">
          ${['login', 'sanctioned', 'legal_technical_clear', 'tripartite_noc_signed', 'disbursed'].map((s) => `<option value="${s}" ${loan.stage === s ? 'selected' : ''}>${s}</option>`).join('')}
        </select></div>
        <div class="field"><label>E-Ferfar Talathi Entry No.</label><input class="input" name="ferfar_entry_no" value="${esc(hnd.ferfar_entry_no || 'FF-NND-2026-771')}"></div>
        <div class="field"><label>Circle Officer &amp; Handover Status</label><select class="input" name="handover_complete">
          <option value="0">15-Day Talathi Notice Running</option>
          <option value="1" ${hnd.possession_letter_issued ? 'selected' : ''}>Circle Officer Certified + Possession Issued</option>
        </select></div>
        <button class="btn sm primary" type="button" data-act="submit-form" data-form="deal-govt-handover" style="margin-top:8px">Save Loan, CLP &amp; E-Ferfar</button>
      </form>
    </div>
    <div id="deal-govt-desk-out" style="margin-top:10px"></div>`,
    foot: `<button class="btn" data-act="close-modal">Close</button>`,
  });
};

RE.actions['form:deal-govt-reg'] = async (payload) => {
  const did = payload.deal_id;
  const regRes = await api('/api/v1/deals/' + encodeURIComponent(did) + '/registration', {
    method: 'PUT',
    body: {
      mode: payload.mode,
      sro_office_name: 'SRO Nanded-1',
      gras_challan_no: payload.gras_challan_no,
      stamp_duty_paid_inr: Number(payload.stamp_duty_paid_inr || 0),
      reg_fee_paid_inr: 30000,
      form_26qb_ack_no: payload.form_26qb_ack_no,
      witness_1_name: 'Ramesh Deshmukh',
      witness_2_name: 'Suresh Kulkarni',
      aadhaar_biometric_ready: true,
    },
  });
  let msg = `Reg Desk Ready: ${regRes.govt_registration.ready_for_execution ? 'YES' : 'NO'}`;
  if (payload.registered_doc_no) {
    const idx = await api('/api/v1/deals/' + encodeURIComponent(did) + '/registration/index-ii', {
      method: 'POST',
      body: { registered_doc_no: payload.registered_doc_no, index_ii_ref: 'IDX2-' + payload.registered_doc_no },
    });
    msg += ` · Index-II Completed (${idx.govt_registration.index_ii_ref})`;
  }
  const out = document.getElementById('deal-govt-desk-out');
  if (out) out.innerHTML = `<div class="evidence">${esc(msg)}</div>`;
  toast('Registration desk updated', 'ok');
};

RE.actions['form:deal-govt-handover'] = async (payload) => {
  const did = payload.deal_id;
  await api('/api/v1/deals/' + encodeURIComponent(did) + '/home-loan', {
    method: 'PUT',
    body: { funding_mode: 'bank_loan', bank_name: payload.bank_name, stage: payload.loan_stage, sanctioned_amount_inr: 3500000 },
  });
  await api('/api/v1/deals/' + encodeURIComponent(did) + '/clp/init', {
    method: 'POST',
    body: { schedule_kind: 'rera_building_7stage' },
  });
  const done = payload.handover_complete === '1';
  const hnd = await api('/api/v1/deals/' + encodeURIComponent(did) + '/handover', {
    method: 'PUT',
    body: {
      ferfar_entry_no: payload.ferfar_entry_no,
      circle_officer_certified: done,
      updated_7_12_or_property_card_issued: done,
      namuna8_municipal_tax_transferred: done,
      mseb_meter_transferred: done,
      snag_list_cleared: done,
      possession_letter_issued: done,
    },
  });
  const out = document.getElementById('deal-govt-desk-out');
  if (out) {
    out.innerHTML = `<div class="evidence">Loan (${esc(payload.loan_stage)}) + RERA CLP + E-Ferfar (${esc(hnd.post_reg_handover.ferfar_entry_no)}) saved · Handover Completion: ${esc(hnd.post_reg_handover.completion_pct)}%</div>`;
  }
  toast('Loan, CLP & E-Ferfar handover updated', 'ok');
};

RE.actions['deal-buyer-portal'] = async (el) => {
  const did = el.dataset.id;
  const box = document.getElementById('deal-portal-box');
  try {
    const res = await api('/api/v1/deals/' + encodeURIComponent(did) + '/buyer-portal', {
      method: 'POST',
      body: { buyer_residency: 'nri', ttl_days: 30 },
    });
    const url = location.origin + '/#/buyer-portal/' + res.token;
    if (box) {
      box.innerHTML = `<div class="evidence">SELF-SERVE BUYER PORTAL READY (FEMA: ${esc(res.fema.status)})
URL: ${esc(url)}</div>
      <div style="margin-top:6px"><a class="btn sm" href="#/buyer-portal/${esc(res.token)}" target="_blank" rel="noopener noreferrer">Open Buyer Self-Serve Portal</a></div>`;
    }
    toast('Buyer / NRI portal link minted', 'ok');
  } catch (_) {}
};

RE.actions['revoke-buyer-portal'] = async (el) => {
  const did = el.dataset.id;
  try {
    await api('/api/v1/deals/' + encodeURIComponent(did) + '/buyer-portal', { method: 'DELETE' });
    const box = document.getElementById('deal-portal-box');
    if (box) box.innerHTML = '<div class="xs muted">Buyer portal pass revoked immediately.</div>';
    toast('Buyer portal pass revoked', 'ok');
  } catch (_) {}
};

/* --------------------------------- inbox --------------------------------- */
const INBOX_CHANNELS = [
  { id: 'all', label: 'All' },
  { id: 'whatsapp', label: 'WhatsApp', help: 'Connect WhatsApp in Connections. Buyers who message your WhatsApp number appear here.' },
  { id: 'sms', label: 'SMS', help: 'Connect your SMS sender in Connections. Replies to your texts appear here.' },
  { id: 'email', label: 'Email', help: 'Connect a mailbox in Connections. Replies from buyers appear here.' },
  { id: 'webchat', label: 'Website chat', help: 'Chats and leads sent from your website appear here.' },
  { id: 'messenger', label: 'Messenger', headline: 'Messenger is not connected yet', unavailable: true, help: 'Facebook Messenger needs a Meta business app that Meta has approved. Once it is approved and connected in Connections, conversations appear here.' },
  { id: 'instagram', label: 'Instagram DMs', headline: 'Instagram DMs are not connected yet', unavailable: true, help: 'Instagram direct messages need a Meta business app that Meta has approved. Once it is approved and connected in Connections, conversations appear here.' },
];

RE.views.inbox = async () => {
  const res = await api('/api/v1/inbox');
  RE.state.threads = res.threads;
  RE.state.inboxBadge = res.threads.filter((t) => t.unread).length;
  const chId = RE.state.inboxChannel || 'all';
  const chDef = INBOX_CHANNELS.find((c) => c.id === chId) || INBOX_CHANNELS[0];
  const chOf = (t) => String(t.channel || '').toLowerCase();
  const countOf = (id) => (id === 'all' ? res.threads.length : res.threads.filter((t) => chOf(t) === id).length);
  const tabs = `<div class="subtabs" role="tablist" aria-label="Message channels">${INBOX_CHANNELS.map((c) => {
    const on = c.id === chId;
    const tail = c.unavailable ? '<span class="chip grey xs">Not connected</span>' : `<span class="xs muted">${countOf(c.id)}</span>`;
    return `<button type="button" role="tab" class="subtab ${on ? 'active' : ''}" aria-selected="${on ? 'true' : 'false'}" data-act="inbox-channel" data-ch="${esc(c.id)}">${esc(c.label)} ${tail}</button>`;
  }).join('')}</div>`;

  let body;
  if (chDef.unavailable) {
    body = `<div style="padding:20px"><h2 style="margin:0 0 8px">${esc(chDef.headline)}</h2>
      <p class="muted" style="margin:0 0 14px">${esc(chDef.help)}</p>
      <a class="btn sm" href="#/integrations">Open Connections</a></div>`;
  } else {
    const shown = chId === 'all' ? res.threads : res.threads.filter((t) => chOf(t) === chId);
    const first = shown.some((t) => t.contact_id === RE.state.activeThread) ? RE.state.activeThread : (shown[0] && shown[0].contact_id);
    let detail = null;
    if (first) detail = await api('/api/v1/inbox/' + first);
    RE.state.activeThread = first;
    if (!shown.length) {
      body = `<div style="padding:20px"><div class="empty">${chId === 'all'
        ? 'No messages yet. Add a lead, or connect WhatsApp in Connections so buyers can reach you here.'
        : esc(chDef.help)}</div>
        <p style="margin-top:12px"><a class="btn sm" href="#/integrations">Open Connections</a></p></div>`;
    } else {
      body = `<div class="inbox">
        <div class="threads">${shown.map((t) => `<div class="thread ${t.contact_id === first ? 'active' : ''}" data-act="open-thread" data-id="${esc(t.contact_id)}">
          <div class="top"><span class="name">${esc(t.contact_name)}</span>
            ${t.unread ? '<span class="chip brand xs">New</span>' : ''}
            <span class="when">${timeAgo(t.last_at)}</span></div>
          <div class="prev">${esc(t.last_text)}</div>
          <div class="row" style="margin-top:6px">${stageChip(t.stage || 'new')}
            ${t.ai_handled ? '<span class="chip violet xs">AI</span>' : ''}
            <span class="xs muted right">${esc(channelName(t.channel))}</span></div>
        </div>`).join('')}</div>
        <div class="chat">${renderChat(detail)}</div>
        <aside class="inbox-context" aria-label="Buyer context">
          ${detail?.contact ? `<h2>About this buyer</h2><dl class="kv" style="margin-top:16px"><dt>Buyer</dt><dd>${esc(detail.contact.name)}</dd><dt>Stage</dt><dd>${stageChip(detail.contact.stage)}</dd><dt>Budget</dt><dd>${fmtMoney(detail.contact.budget_max, false)}</dd><dt>City</dt><dd>${esc(detail.contact.city || '—')}</dd><dt>OK to contact</dt><dd>${esc(({ granted: 'Yes', withdrawn: 'No — they said stop', denied: 'No' })[detail.contact.consent?.status] || 'Not yet')}</dd></dl><p class="muted small" style="margin:16px 0">Numbers stay hidden. A message is sent only if the buyer said yes and it is not quiet hours.</p>` : '<div class="empty">Pick a chat to see the buyer here.</div>'}
        </aside>
      </div>`;
    }
  }

  return {
    title: 'Messages',
    crumb: '',
    html: `
    <div class="page-head">
      <div><h1>Messages</h1></div>
      <div class="actions"><button class="btn primary" data-act="new-lead">${icon('plus')}New lead</button></div>
    </div>
    ${tabs}
    <div class="card" style="overflow:hidden">${body}</div>`,
  };
};

function renderChat(detail) {
  if (!detail) return '<div class="empty">Pick a chat on the left.</div>';
  const c = detail.contact;
  const msgs = (detail.conversation && detail.conversation.messages) || [];
  const consentOk = c.consent && c.consent.status === 'granted';
  return `
  <div class="chat-head">
    <span class="agent-avatar" style="background:${colorFor(c.name)}">${esc(initials(c.name))}</span>
    <div><div class="b">${esc(c.name)}</div><div class="xs muted">${esc(c.phone)} · ${esc(c.city || '')} · ${esc(c.requirement || '')}</div></div>
    <div class="right row">
      <span class="chip ${consentOk ? 'green' : 'amber'}">${consentOk ? 'OK to contact' : 'Not OK to contact yet'}</span>
      <span class="score-pill ${c.score >= 75 ? 'a' : ''}">${esc(c.score)}</span>
      <button class="btn sm" data-act="open-lead" data-id="${esc(c.id)}">${icon('user')}Open contact</button>
    </div>
  </div>
  <div class="chat-body" id="chat-body">
    ${msgs.map((m) => `<div class="msg ${m.dir === 'out' ? 'out' : 'in'}">
      <div class="bub">${esc(m.text)}</div>
      <div class="meta">${m.ai ? '<span class="chip violet xs">AI</span>' : ''}${esc(channelName(m.channel))} · ${timeAgo(m.at)} · ${esc(m.status)}</div>
    </div>`).join('') || '<div class="empty">No messages yet. Say hello.</div>'}
  </div>
  <form class="composer" data-form="send-msg" data-contact="${esc(c.id)}">
    <textarea name="text" aria-label="Message reply" placeholder="${consentOk ? 'Type your reply…' : 'You can message once they say yes to contact'}" ${consentOk ? '' : 'disabled'} required maxlength="2000"></textarea>
    <select class="input" name="channel" aria-label="Reply channel" style="width:120px">
      <option value="whatsapp">WhatsApp</option><option value="sms">SMS</option><option value="voice">Voice note</option><option value="email">Email</option>
    </select>
    <button class="btn" type="button" data-act="ai-draft" data-id="${esc(c.id)}" ${consentOk ? '' : 'disabled'}>${icon('sparkles')}Write with AI</button>
    <button class="btn primary" type="submit" ${consentOk ? '' : 'disabled'}>${icon('arrowRight')}Send</button>
  </form>`;
}

/* ------------------------------- actions --------------------------------- */
Object.assign(RE.actions, {
  async 'new-lead'() {
    modal({
      title: 'New lead',
      body: `<form data-form="create-lead" id="create-lead" class="nl-form">
        <div class="grid g-2">
          <div class="field"><label for="nl-name">Name</label><input class="input" id="nl-name" name="name" required maxlength="80" autocomplete="off"></div>
          <div class="field"><label for="nl-phone">Phone (WhatsApp)</label><input class="input" id="nl-phone" name="phone" type="tel" required placeholder="+91 98123 45678" maxlength="20"></div>
          <div class="field"><label for="nl-email">Email (optional)</label><input class="input" id="nl-email" name="email" type="email" maxlength="254"></div>
          <div class="field"><label for="nl-city">City</label><input class="input" id="nl-city" name="city" maxlength="60"></div>
          <div class="field"><label for="nl-need">Looking for</label><input class="input" id="nl-need" name="requirement" maxlength="200" placeholder="2 BHK flat, east facing"></div>
          <div class="field"><label for="nl-budget">Budget up to (₹)</label><input class="input" id="nl-budget" name="budget_max" type="number" min="0" step="100000" value="3000000"></div>
        </div>
        <div class="field"><label for="nl-source">Came from</label>
          <select class="input" id="nl-source" name="source">
            <option>Website</option><option>99acres</option><option>MagicBricks</option><option>Meta Lead Ads</option>
            <option>Google Ads</option><option>WhatsApp CTWA</option><option>Referral</option><option>Walk-in</option><option>Manual</option>
          </select></div>
        <div class="check"><input type="checkbox" name="consent_granted" id="cg"><label for="cg">They said yes to being contacted. Without this, you can save the lead but not message or call from the app.</label></div>
      </form>`,
      foot: `<button class="btn" data-act="close-modal">Cancel</button><button class="btn primary" data-act="submit-form" data-form="create-lead">Save lead</button>`,
    });
  },

  /* Footer "Save" buttons sit outside their form. Find the form by id, or by
     its data-form name inside the open pop-up (most forms have no id). */
  async 'submit-form'(el) {
    const name = el.dataset.form || '';
    if (!name) return;
    const scope = el.closest('.modal, .sheet') || document;
    const sel = `form[data-form="${CSS.escape(name)}"]`;
    const form = document.getElementById(name) || scope.querySelector(sel) || document.querySelector(sel);
    if (form) form.requestSubmit();
  },

  'form:create-lead': async (payload) => {
    try {
      const body = {
        name: payload.name,
        phone: payload.phone,
        email: payload.email,
        city: payload.city,
        requirement: payload.requirement,
        budget_max: Number(payload.budget_max || 0),
        source: payload.source,
        consent: { status: payload.consent_granted ? 'granted' : 'pending', purpose: 'site visit follow-up', channel: payload.source },
      };
      const res = await api('/api/v1/contacts', { method: 'POST', body });
      closeModal();
      toast(`Lead saved · score ${res.scoring.score}`, 'ok');
      refreshView();
    } catch (_) {}
  },

  async 'import-csv'() {
    modal({
      title: 'Import leads (CSV)',
      body: `<p class="small muted">Paste one lead per line: name, phone, email, city, what they want. Repeats are skipped. New leads can’t be contacted until they say yes.</p>${moreInfo(`Paste CSV rows as <code>name,phone,email,city,requirement</code>. Duplicates are skipped using the encrypted blind index. Imported leads start as <b>consent pending</b> — they are not contactable until consent is recorded (DPDP §6).`)}
        <div class="field"><label>CSV</label><textarea class="input" id="csv" placeholder="Aarav Patil,+919812345678,aarav@example.com,Nanded,2400 sqft plot" style="min-height:140px"></textarea></div>`,
      foot: `<button class="btn" data-act="close-modal">Cancel</button><button class="btn primary" data-act="do-import">Import</button>`,
    });
  },

  async 'do-import'() {
    const raw = (document.getElementById('csv') || {}).value || '';
    const rows = raw
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
      .map((l) => {
        const [name, phone, email, city, requirement] = l.split(',').map((x) => (x || '').trim());
        return { name, phone, email, city, requirement };
      });
    try {
      const res = await api('/api/v1/leads/import', { method: 'POST', body: { rows } });
      closeModal();
      toast(`Imported ${res.accepted} · rejected ${res.rejected.length}`, 'ok');
      route();
    } catch (_) {}
  },

  async 'scrape-modal'() {
    const jobs = await api('/api/v1/leads/jobs');
    modal({
      title: 'Lead extraction — compliance-gated',
      wide: true,
      body: `<p class="small muted">Only lawful sources: property portals, ad forms and public business lists.</p>${moreInfo(`Extraction only runs through lawful channels: partner APIs (99acres, MagicBricks), Meta/Google lead webhooks, and a robots-respecting crawler of <i>public business listings</i>. LinkedIn and direct portal scraping are hard-blocked and every attempt is written to the audit log.`)}
        <form data-form="scrape" class="grid g-2" style="margin-top:10px">
          <div class="field"><label>Source</label><select class="input" name="source">
            <option value="99acres">99acres — partner API</option>
            <option value="magicbricks">MagicBricks — partner API</option>
            <option value="meta_lead_ads">Meta Lead Ads — webhook</option>
            <option value="google_ads">Google Ads — lead form API</option>
            <option value="public_web">Public web — business listings crawler</option>
            <option value="linkedin">LinkedIn (blocked by policy)</option>
            <option value="magicbricks_scrape">MagicBricks direct scrape (blocked)</option>
          </select></div>
          <div class="field"><label>Keyword / intent</label><input class="input" name="keyword" value="plots" maxlength="120"></div>
          <div class="field"><label>City</label><input class="input" name="city" value="Nanded" maxlength="60"></div>
          <div class="field"><label>Limit</label><input class="input" name="limit" type="number" min="1" max="10" value="5"></div>
        </form>
        <div class="divider"></div>
        <h3>Recent extraction jobs</h3>
        <div class="small muted" style="margin-top:8px">${(jobs.jobs || []).slice(0, 4).map((j) => `<div class="row" style="padding:6px 0;border-bottom:1px solid var(--border)">
          <span class="chip blue">${esc(j.source)}</span><span class="small">${esc(j.keyword)} · ${esc(j.city)}</span>
          <span class="right xs muted">${esc(j.count)} candidates · ${timeAgo(j.created_at)}</span></div>`).join('') || '<div class="empty">No jobs yet.</div>'}</div>`,
      foot: `<button class="btn" data-act="close-modal">Close</button><button class="btn primary" data-act="submit-form" data-form="scrape">Run extraction</button>`,
    });
  },

  'form:scrape': async (payload) => {
    try {
      const res = await api('/api/v1/leads/scrape', { method: 'POST', body: { ...payload, limit: Number(payload.limit || 5) } });
      closeModal();
      modal({
        title: 'Extraction complete — consent required',
        body: `<p class="small muted">${esc(res.note)}</p>
          <table class="data resp-cards"><thead><tr><th>Name</th><th>Phone</th><th>Interest</th><th>Lawful basis</th><th>Next step</th></tr></thead>
          <tbody>${res.candidates.map((c) => `<tr><td class="cell-strong">${esc(c.name)}</td><td class="mono">${esc(c.phone_masked)}</td>
            <td>${esc(c.interest)}</td><td class="small muted">${esc(c.lawful_basis)}</td><td><span class="chip amber">capture consent</span></td></tr>`).join('')}</tbody></table>`,
        foot: `<button class="btn primary" data-act="close-modal">Done</button>`,
      });
      toast(`${res.candidates.length} candidates extracted through ${res.job.mode}`, 'ok');
    } catch (_) {}
  },

  async 'open-lead'(el) {
    const id = el.dataset.id;
    if (!id) return;
    try {
      const d = await api('/api/v1/contacts/' + encodeURIComponent(id));
      const c = d.contact;
      RE.state.currentLead = c;
      const band = leadBand(c.score);
      const consentOk = Boolean(c.consent && c.consent.status === 'granted');
      const budget = c.budget_max ? `${c.budget_min ? fmtMoney(c.budget_min) + ' – ' : 'Up to '}${fmtMoney(c.budget_max)}` : '—';
      openDrawer({
        title: c.name,
        sub: `<span class="band"><span class="tdot ${band.tone}" aria-hidden="true"></span>${band.label} · score ${esc(c.score)}</span> · ${esc(STAGE_LABEL[c.stage] || c.stage || '')}${c.city ? ' · ' + esc(c.city) : ''}`,
        body: `
          <div class="qa-grid">
            <button type="button" class="qa" data-act="log-call" data-id="${esc(c.id)}">${icon('phone')}<span>I called</span></button>
            <button type="button" class="qa" data-act="open-thread" data-id="${esc(c.id)}">${icon('chat')}<span>Message</span></button>
            <button type="button" class="qa" data-act="schedule-visit" data-contact="${esc(c.id)}">${icon('calendar')}<span>Book visit</span></button>
            <button type="button" class="qa" data-act="stage-select" data-kind="contact" data-id="${esc(c.id)}">${icon('layers')}<span>Move step</span></button>
          </div>
          ${d.scoring && d.scoring.next_best_action ? `<div class="next-step"><b>Next step:</b> ${esc(d.scoring.next_best_action)}</div>` : ''}
          <div class="consent-strip ${consentOk ? 'ok' : 'warn'}">
            <span>${consentOk ? 'Said yes to being contacted.' : 'Has not said yes to being contacted yet.'}</span>
            ${consentOk
              ? `<button type="button" class="btn sm ghost" data-act="capture-consent" data-id="${esc(c.id)}" data-status="withdrawn">They said stop</button>`
              : `<button type="button" class="btn sm" data-act="capture-consent" data-id="${esc(c.id)}" data-status="granted">${icon('check')}They said yes</button>`}
          </div>
          <dl class="kv">
            <dt>Phone</dt><dd class="mono" id="pii-phone-${esc(c.id)}"><span class="pii-val" data-masked="${esc(c.phone || '—')}">${esc(c.phone || '—')}</span>${((((RE.state.me || {}).user || {}).permissions) || (RE.state.me || {}).permissions || {})['pii:read'] ? ` <button type="button" class="pii-eye" data-act="reveal-pii" data-id="${esc(c.id)}" aria-label="Show phone and email" title="Show phone and email" style="background:none;border:0;cursor:pointer;color:inherit;padding:4px;min-width:28px;min-height:28px;display:inline-flex;align-items:center;justify-content:center;vertical-align:middle">${icon('eye')}</button>` : ''}<span class="pii-copy"></span></dd>
            <dt>Email</dt><dd class="mono" id="pii-email-${esc(c.id)}"><span class="pii-val" data-masked="${esc(c.email || '—')}">${esc(c.email || '—')}</span><span class="pii-copy"></span></dd>
            <dt>City</dt><dd>${esc(c.city || '—')}</dd>
            <dt>Looking for</dt><dd>${esc(c.requirement || '—')}</dd>
            <dt>Budget</dt><dd>${budget}</dd>
            <dt>Came from</dt><dd>${esc(c.source || '—')}</dd>
            ${(c.tags || []).length ? `<dt>Tags</dt><dd>${(c.tags || []).map((t) => `<span class="tag">${esc(t)}</span>`).join(' ')}</dd>` : ''}
          </dl>
          <form data-form="add-note" data-contact="${esc(c.id)}" class="note-form">
            <label class="sr-only" for="note-${esc(c.id)}">Add a note</label>
            <input class="input" id="note-${esc(c.id)}" name="text" placeholder="Add a note…" maxlength="1000" required>
            <button class="btn" type="submit">Save</button>
          </form>
          <h3 class="panel-h">History</h3>
          <ul class="timeline">
            ${(d.timeline || []).slice(0, 10).map((t) => `<li><div class="when">${timeAgo(t.at)}${t.actor ? ' · ' + esc(t.actor) : ''}</div>
              <div class="what">${esc(plainHistory(t.text))}</div></li>`).join('') || '<li><div class="what muted">Nothing yet.</div></li>'}
          </ul>
          ${d.scoring && (d.scoring.drivers || []).length ? `<details class="more-info"><summary>Why this score?</summary><div class="more-body">
            ${d.scoring.drivers.map((x) => `<div class="row" style="padding:3px 0"><span class="muted">${esc(x.factor)}</span><span class="spacer"></span>
              <span class="b ${x.impact >= 0 ? 'delta-up' : 'delta-down'}">${x.impact > 0 ? '+' : ''}${esc(x.impact)}</span></div>`).join('')}
          </div></details>` : ''}
          <details class="more-info"><summary>Practice tools</summary><div class="more-body">
            <p class="muted">A pretend AI call to hear how it would sound. No real call is made.</p>
            <button type="button" class="btn sm" data-act="quick-call" data-id="${esc(c.id)}">${icon('phone')}Try a practice AI call</button>
          </div></details>
          ${roleAllows('manager') ? `<details class="more-info"><summary>Delete this lead</summary><div class="more-body">
            <p class="muted">This moves the lead out of your pipeline. It goes to the bin (Deleted leads), where you can restore it for 15 days. A lead that still has an open deal cannot be deleted.</p>
            <button type="button" class="btn sm danger" data-act="delete-lead" data-id="${esc(c.id)}">${icon('trash')}<span>Delete lead…</span></button>
          </div></details>` : ''}`,
        foot: `<button type="button" class="btn" data-act="close-drawer">Close</button>`,
      });
    } catch (_) {}
  },

  async 'capture-consent'(el) {
    const id = el.dataset.id;
    if (el.dataset.status === 'withdrawn' && !confirm('Mark that this buyer asked you to stop contacting them?')) return;
    try {
      await api(`/api/v1/contacts/${encodeURIComponent(id)}/consent`, { method: 'POST', body: { status: el.dataset.status, purpose: 'site visit follow-up', channel: 'manual' } });
      toast(el.dataset.status === 'granted' ? 'Saved: they said yes' : 'Saved: they said stop', 'ok');
      await RE.actions['open-lead']({ dataset: { id } });
      refreshView();
    } catch (_) {}
  },

  /* Owner or manager shows or hides the full phone and email. Showing asks the
     server, which logs the reveal. Hiding only changes what is on screen. */
  'reveal-pii'(el) {
    const id = el.dataset.id;
    const rows = [document.getElementById(`pii-phone-${id}`), document.getElementById(`pii-email-${id}`)].filter(Boolean);
    const btnStyle = 'background:none;border:0;cursor:pointer;color:inherit;padding:4px;min-width:28px;min-height:28px;display:inline-flex;align-items:center;justify-content:center;vertical-align:middle';
    const copyBtn = (v, label) => (v ? `<button type="button" class="pii-eye" data-act="copy-text" data-text="${esc(v)}" aria-label="Copy ${label}" title="Copy ${label}" style="${btnStyle}">${icon('copy')}</button>` : '');
    if (el.dataset.shown === '1') {
      rows.forEach((row) => {
        const val = row.querySelector('.pii-val');
        const cp = row.querySelector('.pii-copy');
        if (val) val.textContent = val.dataset.masked || '—';
        if (cp) cp.innerHTML = '';
      });
      el.dataset.shown = '0';
      el.innerHTML = icon('eye');
      el.setAttribute('aria-label', 'Show phone and email');
      el.title = 'Show phone and email';
      return;
    }
    el.disabled = true;
    api(`/api/v1/contacts/${encodeURIComponent(id)}/reveal`, { fresh: true })
      .then((r) => {
        const fill = (row, value, label) => {
          if (!row) return;
          const val = row.querySelector('.pii-val');
          const cp = row.querySelector('.pii-copy');
          if (val) val.textContent = value || '—';
          if (cp) cp.innerHTML = copyBtn(value, label);
        };
        fill(rows[0], r.phone, 'phone');
        fill(rows[1], r.email, 'email');
        el.dataset.shown = '1';
        el.innerHTML = icon('eyeOff');
        el.setAttribute('aria-label', 'Hide phone and email');
        el.title = 'Hide phone and email';
      })
      .catch(() => {})
      .finally(() => { el.disabled = false; });
  },

  /* Staff call from their own phone; the app keeps the record. It never dials
     and never shows the full number unless the owner or manager reveals it. */
  'log-call'(el) {
    const id = el.dataset.id;
    modal({
      title: 'How did the call go?',
      body: `<div class="step-pick">
        <button type="button" class="btn" data-act="save-call" data-id="${esc(id)}" data-outcome="answered">${icon('check')}We talked</button>
        <button type="button" class="btn" data-act="save-call" data-id="${esc(id)}" data-outcome="no_answer">No answer</button>
        <button type="button" class="btn" data-act="save-call" data-id="${esc(id)}" data-outcome="busy">Line busy</button>
        <button type="button" class="btn" data-act="save-call" data-id="${esc(id)}" data-outcome="voicemail">Left a voicemail</button>
      </div>
      <p class="muted" style="margin-top:12px">This saves the call in their history. The app does not dial for you.</p>`,
    });
  },

  async 'save-call'(el) {
    const id = el.dataset.id;
    try {
      await api(`/api/v1/contacts/${encodeURIComponent(id)}/calls`, { method: 'POST', body: { direction: 'out', outcome: el.dataset.outcome } });
      closeModal();
      toast('Call saved', 'ok');
      await RE.actions['open-lead']({ dataset: { id } });
      refreshView();
    } catch (_) {}
  },

  async 'stage-select'(el) {
    const id = el.dataset.id;
    const kind = el.dataset.kind === 'contact' ? 'contact' : 'deal';
    const stages = ['new', 'contacted', 'qualified', 'site_visit', 'negotiation', 'won', 'lost'];
    modal({
      title: 'Move to which step?',
      body: `<div class="step-pick">${stages.map((s) => `<button type="button" class="btn" data-act="set-stage" data-kind="${kind}" data-id="${esc(id)}" data-stage="${s}">${esc(STAGE_LABEL[s] || s)}</button>`).join('')}</div>`,
    });
  },

  'move-deal': async (el) => {
    const card = el.closest('.kcard');
    await moveDeal(el.dataset.id, el.value, card ? card.dataset.stage : '');
  },

  async 'open-thread'(el) {
    RE.state.activeThread = el.dataset.id;
    closeModal();
    location.hash = '#/inbox';
    RE.state.route = 'inbox';
    const view = await RE.views.inbox();
    renderShell(view.html, { title: view.title, crumb: view.crumb });
  },

  async 'open-thread-inline'() {},

  async 'inbox-channel'(el) {
    RE.state.inboxChannel = el.dataset.ch || 'all';
    RE.state.activeThread = null;
    const view = await RE.views.inbox();
    renderShell(view.html, { title: view.title, crumb: view.crumb });
  },

  'form:send-msg': async (payload, form) => {
    const cid = form.dataset.contact;
    try {
      const res = await api(`/api/v1/inbox/${cid}/send`, { method: 'POST', body: { text: payload.text, channel: payload.channel } });
      toast(`Sent via ${payload.channel} · guardrail: ${res.guardrail.action}`, 'ok');
      RE.state.activeThread = cid;
      route();
    } catch (_) {}
  },

  async 'ai-draft'(el) {
    try {
      const res = await api(`/api/v1/inbox/${el.dataset.id}/ai-draft`, { method: 'POST', body: {} });
      const ta = document.querySelector('.composer textarea');
      if (ta) { ta.value = res.draft; ta.focus(); }
      toast(`Draft from ${res.agent} (${res.guardrail.action}, risk ${res.guardrail.score})`, 'ok');
    } catch (_) {}
  },

  async 'complete-task'(el) {
    try {
      await api('/api/v1/tasks/' + encodeURIComponent(el.dataset.id), { method: 'PATCH', body: { done: true } });
      toast('Done', 'ok');
      refreshView();
    } catch (_) {}
  },

  async 'new-task'() {
    modal({
      title: 'New to-do',
      body: `<form data-form="create-task" id="create-task"><div class="field"><label for="task-title">What needs doing?</label><input class="input" id="task-title" name="title" required maxlength="140" placeholder="Call back Aarav about Plot 14"></div>
        <div class="field"><label for="task-priority">How important?</label><select class="input" id="task-priority" name="priority"><option value="high">High</option><option value="medium" selected>Normal</option><option value="low">Low</option></select></div></form>`,
      foot: `<button class="btn" data-act="close-modal">Cancel</button><button class="btn primary" data-act="submit-form" data-form="create-task">Save to-do</button>`,
    });
  },

  'form:create-task': async (payload) => {
    try {
      await api('/api/v1/tasks', { method: 'POST', body: { title: payload.title, priority: payload.priority } });
      closeModal();
      toast('To-do saved', 'ok');
      refreshView();
    } catch (_) {}
  },

  'form:add-note': async (payload, form) => {
    try {
      await api(`/api/v1/contacts/${encodeURIComponent(form.dataset.contact)}/note`, { method: 'POST', body: { text: payload.text } });
      toast('Note saved', 'ok');
      await RE.actions['open-lead']({ dataset: { id: form.dataset.contact } });
    } catch (_) {}
  },

  async 'delete-lead'(el) {
    const id = el.dataset.id;
    if (!id) return;
    const name = (RE.state.currentLead && RE.state.currentLead.name) || 'this lead';
    modal({
      title: 'Delete this lead?',
      body: `<form data-form="delete-lead" data-contact="${esc(id)}" class="stack-form">
        <p>You are about to move <b>${esc(name)}</b> to Deleted leads.</p>
        <ul class="plain-list">
          <li>It leaves your pipeline and reminders straight away.</li>
          <li>It goes to the bin (Deleted leads). You can restore it for 15 days.</li>
          <li>After 15 days it is removed for good.</li>
        </ul>
        <div class="field"><label for="del-reason">Why? (optional)</label>
          <input class="input" id="del-reason" name="reason" maxlength="240"></div>
        <div class="field"><label for="del-confirm">Type <b>DELETE</b> to confirm</label>
          <input class="input" id="del-confirm" name="confirm" autocomplete="off" required></div>
        <div class="modal-actions">
          <button type="button" class="btn" data-act="close-modal">Keep lead</button>
          <button type="submit" class="btn danger">${icon('trash')}<span>Delete lead</span></button>
        </div>
      </form>`,
    });
  },

  'form:delete-lead': async (payload, form) => {
    const id = form.dataset.contact;
    if (String(payload.confirm || '').trim() !== 'DELETE') {
      toast('Type DELETE in capital letters to confirm.', 'err');
      return;
    }
    try {
      await api('/api/v1/contacts/' + encodeURIComponent(id), {
        method: 'DELETE', body: { confirm: 'DELETE', reason: payload.reason || '' },
      });
      closeModal();
      closeDrawer();
      toast('Lead moved to Deleted leads. It is in the bin for 15 days.', 'ok');
      location.hash = '#/archive';
    } catch (_) {}
  },

  async 'restore-lead'(el) {
    try {
      await api('/api/v1/leads/deleted/' + encodeURIComponent(el.dataset.id) + '/restore', { method: 'POST' });
      toast('Lead restored to your contacts.', 'ok');
      refreshView();
    } catch (_) {}
  },

  'filter-stage'(el) {
    RE.state.leadStage = el.dataset.stage || '';
    refreshView();
  },

  async 'show-scoring'() {
    const res = await api('/api/v1/leads/scoring');
    modal({
      title: 'Lead scoring — explainable',
      wide: true,
      body: `<p class="small muted">Each score shows what raised or lowered it.</p>${moreInfo(`Model <b>${esc(res.model)}</b>. Every score decomposes into weighted drivers so a sales head can argue with it.`)}
        <table class="data resp-cards"><thead><tr><th>Lead</th><th>Score</th><th>Band</th><th>Next best action</th><th>Top drivers</th></tr></thead>
        <tbody>${res.scored.slice(0, 12).map((s) => `<tr><td class="cell-strong">${esc(s.name)}</td><td><span class="score-pill ${s.score >= 75 ? 'a' : ''}">${esc(s.score)}</span></td>
          <td>${esc(s.band)}</td><td class="small">${esc(s.next_best_action)}</td>
          <td class="small muted">${s.drivers.slice(0, 3).map((d) => `${esc(d.factor)} ${d.impact > 0 ? '+' : ''}${d.impact}`).join(' · ')}</td></tr>`).join('')}</tbody></table>`,
      foot: `<button class="btn primary" data-act="close-modal">Close</button>`,
    });
  },
});
