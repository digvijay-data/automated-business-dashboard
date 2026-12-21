"""Turns report numbers into plain-language insights.

Rule-based insights always run (deterministic, testable, free). If an
Anthropic API key is configured, Claude writes a short owner-facing summary
from the same facts; any failure falls back to the rule-based text.
"""

from __future__ import annotations

import json
import logging
import os

from bizpulse.metrics import ReportData

log = logging.getLogger(__name__)

ACTIONS = {
    ("ad_spend", "up"): "Check budget and bid-strategy changes in Google Ads",
    ("ad_spend", "down"): "Check whether campaigns were paused or limited by billing",
    ("ads_roas", "down"): "Check conversion tracking (tag / GA4 import) before cutting budgets",
    ("ads_roas", "up"): "Confirm the extra conversions are real orders, not a tracking duplicate",
    ("shopify_orders", "down"): "Check the checkout, payment gateway and site uptime",
    ("shopify_orders", "up"): "Check stock on top sellers and that a traffic source is not a one-off",
    ("amazon_revenue", "down"): "Check listing status, Buy Box and stock in Seller Central",
    ("amazon_revenue", "up"): "Check FBA stock cover for the top ASINs",
    ("net_revenue", "down"): "Look at which channel drove the drop",
    ("net_revenue", "up"): "Note what drove the jump so it can be repeated",
    ("rto_rate", "up"): "Check the courier partner and pause COD for high-RTO pincodes",
    ("discount_rate", "up"): "Check for a leaked or stacked discount code",
    ("aov", "down"): "Check whether a discount or a low-price SKU is pulling AOV down",
    ("aov", "up"): "Check whether gift boxes or bundles are driving AOV",
}


def fmt_inr(x: float | None, compact: bool = True) -> str:
    if x is None:
        return "n/a"
    sign = "-" if x < 0 else ""
    x = abs(x)
    if compact and x >= 1e7:
        return f"{sign}₹{x / 1e7:.2f} Cr"
    if compact and x >= 1e5:
        return f"{sign}₹{x / 1e5:.2f} L"
    s = f"{x:.0f}"
    if len(s) > 3:  # Indian digit grouping: 12,34,567
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"{sign}₹{s}"


def fmt_value(x: float | None, unit: str) -> str:
    if x is None:
        return "n/a"
    if unit == "inr":
        return fmt_inr(x)
    if unit == "pct":
        return f"{x:.1%}"
    if unit == "ratio":
        return f"{x:.2f}x"
    return f"{x:,.0f}"


def fmt_change(c: float | None) -> str:
    if c is None:
        return "n/a"
    return f"{c:+.0%}"


def rule_insights(d: ReportData) -> list[str]:
    out: list[str] = []
    rev = d.kpi("net_revenue")
    weekday = d.day.strftime("%A")
    if rev.vs_last_week is not None:
        word = "up" if rev.vs_last_week >= 0 else "down"
        out.append(
            f"Net revenue was {fmt_inr(rev.value)}, {word} {abs(rev.vs_last_week):.0%} on last {weekday}, "
            f"from {int(d.kpi('orders').value or 0)} orders (AOV {fmt_inr(d.kpi('aov').value, compact=False)})."
        )
    for a in d.alerts:
        if a.get("explained_by"):
            continue
        action = ACTIONS.get((a["metric"], a["direction"]), "Investigate")
        detail = ""
        if a["metric"] == "ad_spend" and d.campaigns:
            moved = max(d.campaigns, key=lambda c: c["spend_vs_7d"] or 0)
            if (moved["spend_vs_7d"] or 0) > 0.3:
                detail = f" '{moved['name']}' spent {fmt_inr(moved['spend'], compact=False)} ({fmt_change(moved['spend_vs_7d'])} vs its 7-day average)."
        out.append(
            f"ALERT: {a['label']} {fmt_value(a['actual'], a['unit'])} vs about {fmt_value(a['expected'], a['unit'])} "
            f"expected ({fmt_change(a['change'])}).{detail} {action}."
        )
    m = d.mtd
    if m.get("target"):
        tone = "ahead of" if m["forecast_vs_target"] >= 0 else "behind"
        line = (
            f"Month to date: {fmt_inr(m['revenue'])}, {m['pct_of_target']:.0%} of the {fmt_inr(m['target'])} target "
            f"after {m['days_elapsed']} of {m['days_in_month']} days. At this pace the month ends at {fmt_inr(m['forecast'])}, "
            f"{abs(m['forecast_vs_target']):.0%} {tone} target"
        )
        if m["forecast_vs_target"] < 0 and m.get("required_per_day"):
            line += f"; it needs {fmt_inr(m['required_per_day'])} a day from here"
        out.append(line + ".")
    if d.top_products:
        p = d.top_products[0]
        out.append(
            f"Top seller: {p['name']} with {fmt_inr(p['revenue'], compact=False)} from {p['units']} units"
            + (f" ({fmt_change(p['vs_7d_avg'])} vs its 7-day average)." if p["vs_7d_avg"] is not None else ".")
        )
    paid = [c for c in d.campaigns if c["spend"] >= 1000 and c["roas"] is not None]
    if paid:
        worst = min(paid, key=lambda c: c["roas"])
        if worst["roas"] < 1.5:
            out.append(
                f"Weakest campaign: {worst['name']} at {worst['roas']:.2f}x ROAS on {fmt_inr(worst['spend'], compact=False)} spend."
            )
    rto = d.kpi("rto_rate")
    if rto.value is not None and rto.value >= 0.25:
        out.append(f"COD RTO rate is {rto.value:.0%}: every returned COD parcel costs shipping both ways. Consider prepaid nudges.")
    return out


SYSTEM_PROMPT = (
    "You write the opening paragraph of a daily business report for the owner of an Indian D2C food brand. "
    "Use only the numbers in the facts you are given; never invent or recompute figures. Write 3 to 4 short "
    "sentences in plain English: what happened yesterday, the one thing that needs attention today and why, "
    "and how the month is tracking. Use Indian number formats as given (L = lakh, Cr = crore). No greeting, "
    "no bullet points, no markdown."
)


def llm_summary(d: ReportData, insights: list[str], model: str) -> str | None:
    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return None
    try:
        import anthropic
    except ImportError:
        log.info("anthropic package not installed; using rule-based summary")
        return None
    facts = {
        "date": d.day.isoformat(),
        "kpis": {k.label: {"value": fmt_value(k.value, k.unit), "vs_same_day_last_week": fmt_change(k.vs_last_week)} for k in d.kpis},
        "insights": insights,
    }
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model=model,
            max_tokens=2000,
            system=SYSTEM_PROMPT,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": json.dumps(facts, ensure_ascii=False)}],
        )
    except anthropic.APIError as exc:
        log.warning("LLM summary failed (%s); using rule-based summary", exc)
        return None
    if resp.stop_reason == "refusal":
        return None
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    return text or None


def enrich(d: ReportData, model: str = "claude-opus-5-5", use_llm: bool = True) -> ReportData:
    d.insights = rule_insights(d)
    summary = llm_summary(d, d.insights, model) if use_llm else None
    if summary:
        d.narrative, d.narrative_source = summary, "claude"
    else:
        d.narrative = " ".join(i for i in d.insights[:3] if not i.startswith("ALERT")) or (d.insights[0] if d.insights else "")
        d.narrative_source = "rules"
    return d
