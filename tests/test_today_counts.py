"""Regression tests for the Today page counts (web/js/views-workspaces.js).

Bug fixed in 1.41.2: the "Reply now" heading added overdue to-do items to the
count of people to reply to, so it showed 16 while the sidebar badge and the
"to reply" chip showed 11. The heading now counts people only, and overdue
to-dos sit in their own "Overdue to-dos" section.

1.41.4 (owner decision B): one number, "people who need a reply now" = overdue people plus
new leads. The "Reply now" heading, the "to reply" chip and the sidebar badge all show it.
New leads are listed inside "Reply now"; there is no separate "New leads" section any more.

The real `RE.views.dashboard` is run in Node with stub helpers and sample data,
so the tests exercise the shipped code, not a copy.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKSPACES_JS = ROOT / "web" / "js" / "views-workspaces.js"

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const file = process.argv[2];
const fx = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = {
  console, Date,
  RE: { views: {}, actions: {}, state: { me: { user: { name: 'Aarav Deshmukh' } } } },
  api: async () => fx,
  applyBootstrapState: () => {},
  esc: (s) => String(s == null ? '' : s),
  fmtNum: (n) => String(n),
  icon: () => '',
  fmtDate: () => 'date', fmtTime: () => 'time', fmtMoney: (v) => String(v),
  timeAgo: () => 'a while ago', STAGE_LABEL: {},
  // core.js defines these in the browser; the Getting started card calls them.
  // Same rank order as core.js: the owner sees every card.
  currentRole: () => 'owner',
  roleAllows: (minRole) => ({ viewer: 1, agent: 2, manager: 3, owner: 4, channel_partner: 0 }[minRole] || 0) <= 4,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
ctx.RE.views.dashboard().then((page) => {
  const html = page.html;
  const count = (id) => {
    const m = html.match(new RegExp('id="' + id + '"[\\s\\S]*?<span class="tq-count">(\\d+)</span>'));
    return m ? Number(m[1]) : null;
  };
  const chip = html.match(/<b>(\d+)<\/b> to reply/);
  console.log(JSON.stringify({
    reply: count('tq-reply'),
    overdue: count('tq-overdue'),
    chipToReply: chip ? Number(chip[1]) : null,
    replyRows: (() => {
      const i = html.indexOf('id="tq-reply"');
      if (i < 0) return null;
      let seg = html.slice(i + 10);
      const j = seg.indexOf('<section');
      if (j >= 0) seg = seg.slice(0, j);
      return (seg.match(/class="tq-row"/g) || []).length;
    })(),
    replySeeAll: (() => {
      const i = html.indexOf('id="tq-reply"');
      return i >= 0 && html.slice(i).includes('See all');
    })(),
  }));
});
"""


def _lead(i, status):
    return {"id": f"c{i}", "name": f"Lead {i}", "source": "web", "city": "Nanded",
            "sla": {"status": status, "overdue_sec": 3600, "remaining_sec": 600}}


def _task(i, due_at):
    return {"id": f"t{i}", "title": f"To-do {i}", "done": False, "contact_id": f"c{i}", "due_at": due_at}


def _fixture(overdue_leads, due_soon_leads, tasks):
    late = [_lead(i, "overdue") for i in range(min(overdue_leads, 8))]
    fresh = [_lead(100 + i, "due_soon") for i in range(min(due_soon_leads, 8))]
    return {
        "today": {"hot_leads": [], "waiting_deals": [], "missed_calls": [],
                  "hot_count": 0, "waiting_count": 0, "missed_count": 0},
        "sla": {"overdue": overdue_leads, "due_soon": due_soon_leads, "met": 0,
                "urgent": late + fresh},
        "tasks": tasks,
        "site_visits": [],
    }


@pytest.fixture
def run_dashboard(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    harness = tmp_path / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")

    def run(fixture):
        fx = tmp_path / "fixture.json"
        fx.write_text(json.dumps(fixture), encoding="utf-8")
        out = subprocess.run([node, str(harness), str(WORKSPACES_JS), str(fx)],
                             capture_output=True, text=True, timeout=60, check=True)
        return json.loads(out.stdout.strip().splitlines()[-1])

    return run


OLD_TASKS = [_task(i, 1000) for i in range(5)]          # due long ago: overdue
FUTURE_TASKS = [_task(20 + i, 9_999_999_999) for i in range(2)]  # not yet due


def test_reply_now_counts_people_not_todos(run_dashboard):
    """11 overdue leads plus 5 overdue to-dos: heading and chip both say 11."""
    got = run_dashboard(_fixture(11, 0, OLD_TASKS + FUTURE_TASKS))
    assert got["reply"] == 11
    assert got["chipToReply"] == 11
    assert got["overdue"] == 5


def test_no_overdue_todo_section_when_none_are_overdue(run_dashboard):
    got = run_dashboard(_fixture(11, 0, FUTURE_TASKS))
    assert got["reply"] == 11
    assert got["overdue"] is None


def test_heading_and_chip_show_the_same_total(run_dashboard):
    """11 overdue people plus 3 new leads: heading and chip both say 14 (decision B)."""
    got = run_dashboard(_fixture(11, 3, OLD_TASKS))
    assert got["reply"] == 14
    assert got["chipToReply"] == 14
    assert got["overdue"] == 5


def test_new_leads_are_listed_under_reply_now(run_dashboard):
    got = run_dashboard(_fixture(2, 3, []))
    assert got["reply"] == 5
    # Today shows the top 3 rows of each queue; the rest sit behind "See all 5".
    assert got["replyRows"] == 3
    assert got["replySeeAll"] is True


def test_source_has_one_total_and_no_separate_new_leads_section():
    text = WORKSPACES_JS.read_text(encoding="utf-8")
    assert "lateTotal + lateTasks.length" not in text
    assert "count: toReply, more: 'sla'" in text
    assert "id: 'tq-new'" not in text


def test_sidebar_badge_and_server_use_the_same_total():
    core = (ROOT / "web" / "js" / "core.js").read_text(encoding="utf-8")
    assert "slaToReply" in core and "b.sla.to_reply" in core
    api = (ROOT / "app" / "api.py").read_text(encoding="utf-8")
    assert '"to_reply": sla_overdue + sla_due_soon' in api
