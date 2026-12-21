"""Uses the full demo history (built once per session)."""

from datetime import date
from email import message_from_bytes

import pytest

from bizpulse.delivery import build_email, deliver, whatsapp_payloads
from bizpulse.evaluate import TEST, evaluate
from bizpulse.metrics import build_report_data
from bizpulse.narrative import enrich, fmt_inr
from bizpulse.report import render
from bizpulse.warehouse import read_table


def test_detector_quality_gate(demo_warehouse):
    _, engine = demo_warehouse
    ev = evaluate(read_table(engine, "mart_daily_business"))
    test = ev["test"]["detector"]
    # held-out window: every incident caught, at most one false-alarm day
    assert test["recall"] == 1.0
    assert test["false_alarm_days"] <= 1
    # and far fewer false alarms than the naive rule
    assert ev["test"]["naive"]["false_alarm_days"] >= 5 * max(test["false_alarm_days"], 1)
    assert TEST[1] == date(2026, 12, 20)


def test_report_for_demo_day(demo_warehouse):
    s, engine = demo_warehouse
    d = enrich(build_report_data(engine, s, date(2026, 12, 20)), use_llm=False)
    assert any(a["metric"] == "ad_spend" and not a["explained_by"] for a in d.alerts)
    assert d.mtd["target"] == s.monthly_revenue_target["2026-12"]
    assert d.mtd["days_elapsed"] == 20 and d.mtd["days_in_month"] == 31
    r = render(d)
    assert "1 alert" in r.subject
    assert "Google Ads spend" in r.html and "cid:trend_chart" in r.html
    assert r.chart_png[:8] == b"\x89PNG\r\n\x1a\n"
    assert "Shopping | All Products" in r.text
    assert all("\n" not in p and len(p) < 1024 for p in r.whatsapp_params)


def test_quiet_day_has_no_alert_lines(demo_warehouse):
    s, engine = demo_warehouse
    d = enrich(build_report_data(engine, s, date(2026, 12, 15)), use_llm=False)
    assert not [a for a in d.alerts if not a["explained_by"]]
    assert "alert" not in render(d).subject


def test_delivery_dry_run_writes_outbox(demo_warehouse, tmp_path):
    s, engine = demo_warehouse
    s.data_dir = tmp_path
    r = render(enrich(build_report_data(engine, s, date(2026, 12, 11)), use_llm=False))
    results = deliver(r, s, dry_run=True, stamp="t")
    assert {x.status for x in results} == {"written"}
    msg = message_from_bytes((tmp_path / "outbox" / "t.eml").read_bytes())
    types = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in types and "text/html" in types and "image/png" in types
    assert "Discount rate" in (tmp_path / "outbox" / "t_whatsapp.txt").read_text()


def test_whatsapp_template_mode(demo_warehouse):
    s, engine = demo_warehouse
    r = render(enrich(build_report_data(engine, s, date(2026, 12, 20)), use_llm=False))
    s.whatsapp.template_name = "daily_pulse"
    s.whatsapp.recipients = ["919800000000", "919811111111"]
    payloads = whatsapp_payloads(r, s.whatsapp)
    assert len(payloads) == 2
    body = payloads[0]["template"]["components"][0]["parameters"]
    assert payloads[0]["type"] == "template" and len(body) == 5
    s.whatsapp.template_name = ""
    assert whatsapp_payloads(r, s.whatsapp)[0]["type"] == "text"


@pytest.mark.parametrize(
    "value,expected",
    [(1234567.0, "₹12.35 L"), (25000000.0, "₹2.50 Cr"), (98765.0, "₹98,765"), (-1500.0, "-₹1,500")],
)
def test_indian_number_format(value, expected):
    assert fmt_inr(value) == expected


def test_indian_grouping_uncompact():
    assert fmt_inr(1234567.0, compact=False) == "₹12,34,567"


def test_email_headers(demo_warehouse):
    s, engine = demo_warehouse
    r = render(enrich(build_report_data(engine, s, date(2026, 12, 20)), use_llm=False))
    s.email.sender, s.email.recipients = "pulse@brand.in", ["a@brand.in", "b@brand.in"]
    msg = build_email(r, s.email)
    assert msg["To"] == "a@brand.in, b@brand.in" and msg["Subject"].startswith("Desi Pantry Co.")
