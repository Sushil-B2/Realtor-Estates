"""Reports show only real numbers: counted from the workspace, never generated.

Regression for the Reports screen showing invented leads, revenue and deltas.
"""
from conftest import Session


def test_overview_series_are_twelve_real_months(owner):
    status, body, _ = owner.call("GET", "/api/v1/analytics/overview")
    assert status == 200
    s = body["series"]
    for key in ("leads", "site_visits", "bookings", "revenue"):
        assert len(s[key]) == 12
        assert all(isinstance(x, int) and x >= 0 for x in s[key])
    assert len(s["months"]) == 12


def test_overview_is_stable_between_calls(owner):
    _, first, _ = owner.call("GET", "/api/v1/analytics/overview")
    _, second, _ = owner.call("GET", "/api/v1/analytics/overview")
    assert first["series"] == second["series"]
    assert first["kpi"]["pipeline_value"] == second["kpi"]["pipeline_value"]


def test_unmeasured_figures_are_null_not_made_up(owner):
    _, body, _ = owner.call("GET", "/api/v1/analytics/overview")
    assert body["kpi"]["ai_handled_pct"] is None
    assert body["kpi"]["median_first_response_s"] is None
    assert body["today"]["ai_calls_placed"] == 0
    assert body["today"]["whatsapp_sent"] == 0


def test_leads_last_30_days_never_exceed_contacts(owner):
    _, body, _ = owner.call("GET", "/api/v1/analytics/overview")
    assert 0 <= body["kpi"]["leads_30d"] <= body["kpi"]["contacts"]


def test_insights_contain_no_canned_advice(owner):
    status, body, _ = owner.call("GET", "/api/v1/analytics/insights")
    assert status == 200
    text = " ".join(i["title"] + " " + i["detail"] for i in body["insights"])
    assert "Meta budget" not in text
    assert "Doc-pack" not in text
    assert "Seasonality" not in text



def test_funnel_has_the_six_stages_the_page_reads(owner):
    _, body, _ = owner.call("GET", "/api/v1/analytics/overview")
    funnel = body["series"]["funnel"]
    assert len(funnel) == 6
    assert funnel[0]["count"] >= funnel[3]["count"] >= 0
    assert all(f["count"] >= 0 for f in funnel)
