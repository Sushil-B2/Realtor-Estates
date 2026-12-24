"""Regression tests for the offline outbox (web/js/core.js).

Guards three rules:
  1. A queued change is only ever synced by the account that made it.
  2. Sign-out tries to sync first and asks before discarding unsent changes.
  3. Leftover changes from another account are purged at sign-in.

The real `RE.offlineOutbox` block is extracted from core.js and run in Node with
mock browser storage, so the tests exercise the shipped code, not a copy.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE_JS = ROOT / "web" / "js" / "core.js"

HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const start = src.indexOf('RE.offlineOutbox = {');
const endMarker = "window.addEventListener('online', () => { RE.offlineOutbox.flush(); });";
const end = src.indexOf(endMarker) + endMarker.length;
const block = src.slice(start, end);

const store = {};
const localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
const sent = [];
const api = async (path, opts) => { if (cmd.apiFails) throw new Error('offline'); sent.push(opts.body.mutations); return { applied: opts.body.mutations.length }; };
const toasts = [];
const toast = (m) => toasts.push(m);
const windowObj = { addEventListener() {}, confirm: () => true };
const navigatorObj = { onLine: true };
const RE = { state: { me: null } };

const cmd = JSON.parse(process.argv[3]);
const factory = new Function('RE', 'api', 'toast', 'navigator', 'localStorage', 'window', block + '; return RE;');
factory(RE, api, toast, navigatorObj, localStorage, windowObj);
const as = (uid) => { RE.state.me = uid ? { user: { id: uid }, tenant: { id: 'tnt_' + uid } } : null; };
const confirmAnswer = cmd.confirmAnswer !== undefined ? cmd.confirmAnswer : true;
windowObj.confirm = () => confirmAnswer;

const out = {};
for (const step of cmd.steps) {
  if (step.op === 'as') as(step.uid);
  if (step.op === 'enqueue') out.enqueue = RE.offlineOutbox.enqueue({ type: 'note', note: step.note }) !== null;
  if (step.op === 'readMine') out.mine = RE.offlineOutbox.readMine().map((m) => m.note);
  if (step.op === 'flush') { await RE.offlineOutbox.flush(); }
  if (step.op === 'purge') out.purged = RE.offlineOutbox.purgeForeign();
  if (step.op === 'signOut') out.signOutOk = await RE.offlineOutbox.clearOnSignOut();
  if (step.op === 'raw') out.raw = RE.offlineOutbox.read().map((m) => m.note);
}
out.sent = sent.map((batch) => batch.map((m) => m.note));
out.stored = (store['re_offline_outbox'] || null) === null ? null : JSON.parse(store['re_offline_outbox']).length;
console.log(JSON.stringify(out));
"""


def run_case(tmp_path: Path, steps, confirm_answer=True, api_fails=False):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "harness.js"
    harness.write_text("(async () => {\n" + HARNESS + "\n})();", encoding="utf-8")
    cmd = json.dumps({"steps": steps, "confirmAnswer": confirm_answer, "apiFails": api_fails})
    proc = subprocess.run(
        ["node", str(harness), str(CORE_JS), cmd],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_nothing_is_queued_without_a_signed_in_account(tmp_path):
    out = run_case(tmp_path, [{"op": "enqueue", "note": "anon"}, {"op": "raw"}])
    assert out["enqueue"] is False
    assert out["raw"] == []


def test_another_account_never_syncs_my_changes(tmp_path):
    out = run_case(tmp_path, [
        {"op": "as", "uid": "a"}, {"op": "enqueue", "note": "from-a"},
        {"op": "as", "uid": "b"}, {"op": "readMine"}, {"op": "flush"},
    ])
    assert out["mine"] == []
    assert out["sent"] == []  # nothing was sent to the server under account b


def test_flush_sends_only_my_changes_and_keeps_others(tmp_path):
    out = run_case(tmp_path, [
        {"op": "as", "uid": "a"}, {"op": "enqueue", "note": "a1"},
        {"op": "as", "uid": "b"}, {"op": "enqueue", "note": "b1"},
        {"op": "flush"},
    ])
    assert out["sent"] == [["b1"]]
    assert out["stored"] == 1  # a1 is still queued for account a


def test_sign_in_purges_leftovers_from_another_account(tmp_path):
    out = run_case(tmp_path, [
        {"op": "as", "uid": "a"}, {"op": "enqueue", "note": "a1"},
        {"op": "as", "uid": "b"}, {"op": "enqueue", "note": "b1"},
        {"op": "purge"}, {"op": "raw"},
    ])
    assert out["purged"] == 1
    assert out["raw"] == ["b1"]


def test_sign_out_asks_before_discarding_unsent_changes(tmp_path):
    out = run_case(tmp_path, [
        {"op": "as", "uid": "a"}, {"op": "enqueue", "note": "a1"},
        {"op": "signOut"}, {"op": "raw"},
    ], confirm_answer=False, api_fails=True)  # server unreachable: change stays queued
    assert out["signOutOk"] is False
    assert out["raw"] == ["a1"]  # cancelled: nothing was deleted


def test_sign_out_clears_the_queue_when_confirmed(tmp_path):
    out = run_case(tmp_path, [
        {"op": "as", "uid": "a"}, {"op": "enqueue", "note": "a1"},
        {"op": "signOut"}, {"op": "raw"},
    ], confirm_answer=True)
    assert out["signOutOk"] is True
    assert out["raw"] == []
    assert out["stored"] is None  # storage key removed entirely
