"""Front-end wiring for Deleted leads (1.41.3). Static checks on the shipped JS.

The server enforces every rule (tests/test_lead_delete.py). These checks make sure the
screens offer the same rules: the tab and the delete button show only for owner and
manager, the confirmation needs the word DELETE, and restore is wired.
"""
import subprocess
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "web" / "js" / "core.js"
OPS = ROOT / "web" / "js" / "views-ops.js"


def _text(p):
    return p.read_text(encoding="utf-8")


def test_both_scripts_parse():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    for f in (CORE, OPS):
        subprocess.run([node, "--check", str(f)], check=True, capture_output=True)


def test_deleted_leads_tab_is_manager_only():
    core = _text(CORE)
    line = next(l for l in core.splitlines() if "id: 'archive'" in l)
    assert "minRole: 'manager'" in line
    assert "Deleted leads" in line


def test_delete_button_shows_only_to_manager_and_up():
    ops = _text(OPS)
    assert "roleAllows('manager')" in ops
    assert 'data-act="delete-lead"' in ops


def test_delete_form_needs_the_typed_word_before_sending():
    ops = _text(OPS)
    assert "Type DELETE in capital letters to confirm." in ops
    assert "body: { confirm: 'DELETE'" in ops


def test_restore_and_list_are_wired_to_the_routes():
    ops = _text(OPS)
    assert "'/api/v1/leads/deleted'" in ops
    assert "'/api/v1/leads/deleted/' + encodeURIComponent(el.dataset.id) + '/restore'" in ops
    assert "RE.views.archive" in ops


def test_step_up_label_is_shown_for_lead_delete():
    assert "lead_delete" in _text(CORE)
