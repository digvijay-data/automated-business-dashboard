"""Renders the daily report: HTML email, plain text, WhatsApp text and a chart."""

from __future__ import annotations

import io
from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from jinja2 import Environment, FileSystemLoader, select_autoescape  # noqa: E402

from bizpulse.config import PACKAGE_DIR  # noqa: E402
from bizpulse.metrics import ReportData  # noqa: E402
from bizpulse.narrative import ACTIONS, fmt_change, fmt_inr, fmt_value  # noqa: E402

_env = Environment(loader=FileSystemLoader(PACKAGE_DIR / "templates"), autoescape=select_autoescape(["html", "j2"]))


@dataclass
class RenderedReport:
    subject: str
    html: str
    text: str
    whatsapp: str
    whatsapp_params: list[str]
    chart_png: bytes


def trend_chart(d: ReportData) -> bytes:
    t = d.trend
    fig, ax = plt.subplots(figsize=(7.4, 2.7), dpi=110)
    x = range(len(t))
    shop = t["shopify_revenue"] / 1e5
    amz = t["amazon_revenue"] / 1e5
    ax.bar(x, shop, color="#3b5bdb", label="Shopify", width=0.7)
    ax.bar(x, amz, bottom=shop, color="#f59f00", label="Amazon", width=0.7)
    ax.set_ylabel("Net revenue (₹ lakh)", fontsize=8)
    ax2 = ax.twinx()
    ax2.plot(list(x), t["ad_spend"] / 1e3, color="#c92a2a", marker="o", ms=3, lw=1.6, label="Ad spend")
    ax2.set_ylabel("Ad spend (₹ thousand)", fontsize=8, color="#c92a2a")
    ax2.set_ylim(bottom=0)
    ax.set_xticks(list(x))
    ax.set_xticklabels([d_.strftime("%d %b") for d_ in t["date"]], rotation=0, fontsize=7)
    for a in (ax, ax2):
        a.tick_params(labelsize=7)
        for s in ("top",):
            a.spines[s].set_visible(False)
    ax.grid(axis="y", alpha=0.25)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left", frameon=False, ncol=3)
    ax.set_title("Last 14 days", fontsize=9, loc="left")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def _alerts_for_display(d: ReportData) -> list[dict]:
    out = []
    for a in d.alerts:
        if a.get("explained_by"):
            continue
        out.append({**a, "action": ACTIONS.get((a["metric"], a["direction"]), "Investigate")})
    return out


def whatsapp_text(d: ReportData) -> str:
    k = {x.key: x for x in d.kpis}
    lines = [
        f"*{d.brand} | {d.day.strftime('%a %d %b')}*",
        "",
        f"Revenue: *{fmt_inr(k['net_revenue'].value)}* ({fmt_change(k['net_revenue'].vs_last_week)} vs last {d.day.strftime('%a')})",
        f"Orders: {int(k['orders'].value or 0)} | AOV {fmt_inr(k['aov'].value, False)}",
        f"Ad spend: {fmt_inr(k['ad_spend'].value, False)} | MER {fmt_value(k['mer'].value, 'ratio')}",
        f"Margin after ads: {fmt_inr(k['contribution_margin'].value)}",
    ]
    for c in d.channels:
        lines.append(f"{c['name']}: {fmt_inr(c['revenue'])} ({c['share']:.0%})")
    alerts = _alerts_for_display(d)
    if alerts:
        lines += ["", "*Needs attention*"]
        for a in alerts:
            lines.append(f"⚠️ {a['label']} {fmt_value(a['actual'], a['unit'])} ({fmt_change(a['change'])} vs expected). {a['action']}.")
    m = d.mtd
    if m.get("target"):
        lines += ["", f"MTD {fmt_inr(m['revenue'])} = {m['pct_of_target']:.0%} of target, forecast {fmt_change(m['forecast_vs_target'])}"]
    return "\n".join(lines)


def whatsapp_template_params(d: ReportData) -> list[str]:
    """Values for an approved utility template. Template parameters may not
    contain new lines, so each is a single short phrase."""
    k = {x.key: x for x in d.kpis}
    alerts = _alerts_for_display(d)
    alert_txt = "; ".join(f"{a['label']} {fmt_change(a['change'])}" for a in alerts) or "No alerts"
    mtd = d.mtd
    pace = f"{mtd['pct_of_target']:.0%} of monthly target" if mtd.get("target") else fmt_inr(mtd["revenue"])
    return [
        d.day.strftime("%d %b"),
        f"{fmt_inr(k['net_revenue'].value)} ({fmt_change(k['net_revenue'].vs_last_week)} WoW), {int(k['orders'].value or 0)} orders",
        f"{fmt_inr(k['ad_spend'].value, False)} spend, MER {fmt_value(k['mer'].value, 'ratio')}",
        alert_txt[:200],
        pace,
    ]


def render(d: ReportData) -> RenderedReport:
    kpis = d.kpis[:9]
    kpi_rows = [kpis[i : i + 3] for i in range(0, len(kpis), 3)]
    alerts = _alerts_for_display(d)
    other = [i for i in d.insights if not i.startswith("ALERT") and i not in d.narrative]
    html = _env.get_template("daily_email.html.j2").render(
        d=d, kpi_rows=kpi_rows, alerts=alerts, other_insights=other,
        fmt_inr=fmt_inr, fmt_value=fmt_value, fmt_change=fmt_change,
    )
    flag = f" | {len(alerts)} alert{'s' if len(alerts) != 1 else ''}" if alerts else ""
    rev = d.kpi("net_revenue")
    subject = f"{d.brand} {d.day.strftime('%d %b')}: {fmt_inr(rev.value)} revenue ({fmt_change(rev.vs_last_week)} WoW){flag}"
    text = "\n".join([subject, "", d.narrative, "", *[f"- {i}" for i in d.insights]])
    return RenderedReport(subject, html, text, whatsapp_text(d), whatsapp_template_params(d), trend_chart(d))
