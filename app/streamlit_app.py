"""BizPulse dashboard: `streamlit run app/streamlit_app.py`."""

from __future__ import annotations

import base64
import html
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bizpulse.anomaly import METRICS, detect  # noqa: E402
from bizpulse.cli import ensure_demo_warehouse  # noqa: E402
from bizpulse.config import load_settings  # noqa: E402
from bizpulse.delivery import build_email  # noqa: E402
from bizpulse.evaluate import evaluate  # noqa: E402
from bizpulse.metrics import build_report_data  # noqa: E402
from bizpulse.narrative import enrich, fmt_inr  # noqa: E402
from bizpulse.report import render  # noqa: E402
from bizpulse.warehouse import get_engine, read_sql, read_table  # noqa: E402

SHOPIFY, AMAZON, SPEND, GOOD, BAD, MUTED = "#3b5bdb", "#f59f00", "#c92a2a", "#2b8a3e", "#c92a2a", "#868e96"

st.set_page_config(page_title="BizPulse | Business dashboard", page_icon="📈", layout="wide")
st.markdown(
    """<style>
    div[data-testid="stMetric"] {background:#f8f9fa;border:1px solid #e9ecef;border-radius:10px;padding:10px 14px;}
    div[data-testid="stMetricLabel"] p {font-size:0.85rem;color:#495057;}
    .block-container {padding-top:1.4rem;}
    </style>""",
    unsafe_allow_html=True,
)

settings = load_settings()


@st.cache_resource(show_spinner="Building the demo warehouse (first start only, about 20 seconds)...")
def engine_ready():
    if settings.demo_mode:
        ensure_demo_warehouse(settings)
    return get_engine(settings)


engine = engine_ready()


@st.cache_data(ttl=600)
def load(name: str) -> pd.DataFrame:
    return read_table(engine, name)


daily = load("mart_daily_business").sort_values("date")
channel = load("mart_daily_channel")
products = load("mart_product_daily")
campaigns = load("mart_campaign_daily")

latest = daily["date"].max().date()
first = daily["date"].min().date()

with st.sidebar:
    st.markdown(f"### 📈 {settings.brand_name}")
    st.caption("Shopify + Amazon.in + Google Ads, refreshed every morning")
    if settings.demo_mode:
        st.info("Demo mode: a simulated Indian D2C food brand. Same pipeline and code as live mode.", icon="🧪")
    preset = st.radio("Period", ["Last 7 days", "Last 30 days", "Last 90 days", "All", "Custom"], index=1)
    if preset == "Custom":
        rng = st.date_input("Dates", (latest - timedelta(days=29), latest), min_value=first, max_value=latest)
        start, end = (rng if isinstance(rng, tuple) and len(rng) == 2 else (latest - timedelta(days=29), latest))
    else:
        days = {"Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90, "All": (latest - first).days + 1}[preset]
        start, end = max(first, latest - timedelta(days=days - 1)), latest
    st.caption(f"Data through **{latest:%d %b %Y}**")


def between(df: pd.DataFrame, lo, hi, col="date") -> pd.DataFrame:
    return df[(df[col].dt.date >= lo) & (df[col].dt.date <= hi)]


cur = between(daily, start, end)
span = (end - start).days + 1
prev = between(daily, start - timedelta(days=span), start - timedelta(days=1))


def delta(curv, prevv, pct=True):
    if prevv in (0, None) or pd.isna(prevv):
        return None
    return f"{curv / prevv - 1:+.1%}" if pct else f"{curv - prevv:+.2f}"


def totals(df: pd.DataFrame) -> dict:
    rev, spend = df["net_revenue"].sum(), df["ad_spend"].sum()
    orders = df["orders"].sum()
    newc = df["new_customers"].sum()
    return {
        "rev": rev, "orders": orders, "aov": df["gmv"].sum() / orders if orders else 0, "spend": spend,
        "mer": rev / spend if spend else 0, "cm": df["contribution_margin"].sum(), "newc": newc,
        "cac": spend / newc if newc else 0,
        "rto": df["shopify_rto_orders"].sum() / df["shopify_cod_orders"].sum() if df["shopify_cod_orders"].sum() else 0,
    }


t, p = totals(cur), totals(prev)

st.title("Business pulse")
st.caption(f"{start:%d %b %Y} to {end:%d %b %Y} · compared with the previous {span} days")

tabs = st.tabs(["Overview", "Channels & products", "Marketing", "Alerts", "Daily report", "Pipeline health"])

# ---------------------------------------------------------------- Overview
with tabs[0]:
    c = st.columns(4)
    c[0].metric("Net revenue (ex-GST)", fmt_inr(t["rev"]), delta(t["rev"], p["rev"]))
    c[1].metric("Orders", f"{t['orders']:,.0f}", delta(t["orders"], p["orders"]))
    c[2].metric("Avg order value", fmt_inr(t["aov"], compact=False), delta(t["aov"], p["aov"]))
    c[3].metric("Contribution margin", fmt_inr(t["cm"]), delta(t["cm"], p["cm"]))
    c = st.columns(4)
    c[0].metric("Google Ads spend", fmt_inr(t["spend"]), delta(t["spend"], p["spend"]), delta_color="inverse")
    c[1].metric("MER (revenue ÷ ad spend)", f"{t['mer']:.2f}x", delta(t["mer"], p["mer"], pct=False))
    c[2].metric("Blended CAC", fmt_inr(t["cac"], compact=False), delta(t["cac"], p["cac"]), delta_color="inverse")
    c[3].metric("COD RTO rate", f"{t['rto']:.1%}", delta(t["rto"], p["rto"], pct=False), delta_color="inverse")

    fig = go.Figure()
    fig.add_bar(x=cur["date"], y=cur["shopify_revenue"], name="Shopify", marker_color=SHOPIFY)
    fig.add_bar(x=cur["date"], y=cur["amazon_revenue"], name="Amazon", marker_color=AMAZON)
    fig.add_scatter(x=cur["date"], y=cur["ad_spend"], name="Ad spend", yaxis="y2", line=dict(color=SPEND, width=2))
    fig.update_layout(
        barmode="stack", height=360, margin=dict(l=10, r=10, t=40, b=10), title="Daily net revenue by channel vs ad spend",
        yaxis=dict(title="Net revenue (₹)"), yaxis2=dict(title="Ad spend (₹)", overlaying="y", side="right", rangemode="tozero", showgrid=False),
        legend=dict(orientation="h", y=1.12, x=1, xanchor="right"), plot_bgcolor="white",
    )
    st.plotly_chart(fig, use_container_width=True)

    left, right = st.columns(2)
    m = daily.assign(month=daily["date"].dt.strftime("%Y-%m")).groupby("month", as_index=False)[["net_revenue", "contribution_margin", "ad_spend"]].sum()
    m["target"] = m["month"].map(settings.monthly_revenue_target)
    fig = go.Figure()
    fig.add_bar(x=m["month"], y=m["net_revenue"], name="Net revenue", marker_color=SHOPIFY)
    fig.add_scatter(x=m["month"], y=m["target"], name="Target", mode="markers+lines", line=dict(color="#212529", dash="dot"))
    fig.add_bar(x=m["month"], y=m["contribution_margin"], name="Contribution margin", marker_color="#74c0fc")
    fig.update_layout(height=340, margin=dict(l=10, r=10, t=40, b=10), title="Monthly revenue vs target (current month is month to date)", barmode="group",
                      legend=dict(orientation="h", y=-0.15), plot_bgcolor="white")
    left.plotly_chart(fig, use_container_width=True)

    w = cur.assign(cm_pct=cur["contribution_margin"] / cur["net_revenue"])
    fig = go.Figure()
    fig.add_scatter(x=w["date"], y=w["mer"], name="MER", line=dict(color=SHOPIFY))
    fig.add_scatter(x=w["date"], y=w["ads_roas"], name="Google Ads ROAS", line=dict(color=AMAZON))
    fig.update_layout(height=340, margin=dict(l=10, r=10, t=40, b=10), title="Marketing efficiency", yaxis_title="x",
                      legend=dict(orientation="h", y=-0.15), plot_bgcolor="white")
    right.plotly_chart(fig, use_container_width=True)

# ---------------------------------------------------------------- Channels & products
with tabs[1]:
    ch = between(channel, start, end).groupby("channel", as_index=False)[["orders", "units", "gmv", "net_revenue", "cogs", "cancelled_orders", "rto_orders", "cod_orders"]].sum()
    ch["gross_margin"] = 1 - ch["cogs"] / ch["net_revenue"]
    ch["aov"] = ch["gmv"] / ch["orders"]
    ch["share"] = ch["net_revenue"] / ch["net_revenue"].sum()
    cols = st.columns(len(ch))
    for col, r in zip(cols, ch.itertuples()):
        col.metric(f"{r.channel.title()} revenue ({r.share:.0%} of total)", fmt_inr(r.net_revenue))
        col.caption(f"{r.orders:,.0f} orders · AOV {fmt_inr(r.aov, False)} · gross margin {r.gross_margin:.0%} · cancelled {r.cancelled_orders:,.0f}")

    left, right = st.columns([3, 2])
    pr = between(products, start, end).groupby(["product_name", "category"], as_index=False)[["units", "net_revenue", "cogs"]].sum()
    pr["gross_margin"] = 1 - pr["cogs"] / pr["net_revenue"]
    pr = pr.sort_values("net_revenue", ascending=False)
    left.markdown("**Products**")
    left.dataframe(
        pr.rename(columns={"product_name": "Product", "category": "Category", "units": "Units", "net_revenue": "Net revenue", "gross_margin": "Gross margin"})
        [["Product", "Category", "Units", "Net revenue", "Gross margin"]],
        hide_index=True, use_container_width=True, height=420,
        column_config={"Net revenue": st.column_config.NumberColumn(format="₹%.0f"), "Gross margin": st.column_config.NumberColumn(format="percent")},
    )
    cat = between(products, start, end).groupby("category", as_index=False)["net_revenue"].sum().sort_values("net_revenue")
    fig = go.Figure(go.Bar(x=cat["net_revenue"], y=cat["category"], orientation="h", marker_color=SHOPIFY))
    fig.update_layout(height=260, margin=dict(l=10, r=10, t=40, b=10), title="Revenue by category", plot_bgcolor="white")
    right.plotly_chart(fig, use_container_width=True)

    states = read_sql(
        engine,
        """SELECT state, COUNT(*) AS orders, SUM(net_revenue) AS revenue,
                  SUM(CASE WHEN payment_method='COD' AND channel='shopify' THEN 1 ELSE 0 END) AS cod, SUM(is_rto) AS rto
           FROM stg_orders WHERE order_date BETWEEN :s AND :e AND is_cancelled = 0 GROUP BY state ORDER BY revenue DESC""",
        s=start, e=end,
    )
    states["Shopify COD RTO"] = states["rto"] / states["cod"].where(states["cod"] > 0)
    right.markdown("**Top states**")
    right.dataframe(states.head(8).rename(columns={"state": "State", "orders": "Orders", "revenue": "Net revenue"})[["State", "Orders", "Net revenue", "Shopify COD RTO"]],
                    hide_index=True, use_container_width=True,
                    column_config={"Net revenue": st.column_config.NumberColumn(format="₹%.0f"), "Shopify COD RTO": st.column_config.NumberColumn(format="percent")})

    fig = go.Figure()
    fig.add_scatter(x=cur["date"], y=cur["rto_rate"], name="COD RTO rate", line=dict(color=BAD))
    fig.add_scatter(x=cur["date"], y=cur["discount_rate"], name="Discount rate", line=dict(color=MUTED))
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=40, b=10), title="Shopify RTO and discount rates", yaxis_tickformat=".0%",
                      legend=dict(orientation="h", y=1.18, x=1, xanchor="right"), plot_bgcolor="white")
    st.plotly_chart(fig, use_container_width=True)

# ---------------------------------------------------------------- Marketing
with tabs[2]:
    cp = between(campaigns, start, end)
    agg = cp.groupby(["campaign_name", "channel_type"], as_index=False)[["impressions", "clicks", "spend", "conversions", "conversion_value"]].sum()
    agg["ROAS"] = agg["conversion_value"] / agg["spend"]
    agg["CPA"] = agg["spend"] / agg["conversions"]
    agg["CTR"] = agg["clicks"] / agg["impressions"]
    agg = agg.sort_values("spend", ascending=False)
    c = st.columns(4)
    c[0].metric("Spend", fmt_inr(agg["spend"].sum()))
    c[1].metric("Conversions", f"{agg['conversions'].sum():,.0f}")
    c[2].metric("Conversion value", fmt_inr(agg["conversion_value"].sum()))
    c[3].metric("ROAS", f"{agg['conversion_value'].sum() / agg['spend'].sum():.2f}x")
    st.dataframe(
        agg.rename(columns={"campaign_name": "Campaign", "channel_type": "Type", "spend": "Spend", "conversions": "Conv.", "conversion_value": "Conv. value"})
        [["Campaign", "Type", "Spend", "Conv.", "Conv. value", "ROAS", "CPA", "CTR"]],
        hide_index=True, use_container_width=True,
        column_config={"Spend": st.column_config.NumberColumn(format="₹%.0f"), "Conv. value": st.column_config.NumberColumn(format="₹%.0f"),
                       "CPA": st.column_config.NumberColumn(format="₹%.0f"), "ROAS": st.column_config.NumberColumn(format="%.2fx"),
                       "CTR": st.column_config.NumberColumn(format="%.3f"), "Conv.": st.column_config.NumberColumn(format="%.0f")},
    )
    fig = go.Figure()
    palette = ["#3b5bdb", "#f59f00", "#2b8a3e", "#ae3ec9", "#0ca678", "#e8590c"]
    for color, (name, g) in zip(palette, cp.groupby("campaign_name")):
        fig.add_scatter(x=g["date"], y=g["spend"], name=name, line=dict(color=color, width=1.8))
    fig.update_layout(height=340, margin=dict(l=10, r=10, t=40, b=10), title="Daily spend by campaign", yaxis_title="₹",
                      legend=dict(orientation="h", y=-0.2), plot_bgcolor="white")
    st.plotly_chart(fig, use_container_width=True)

# ---------------------------------------------------------------- Alerts
with tabs[3]:
    alerts = detect(daily)
    alerts["date"] = pd.to_datetime(alerts["date"])
    a = between(alerts, start, end)
    unexplained = a[a["explained_by"].isna()]
    st.markdown(
        f"**{len(unexplained)} alert(s)** in this period, plus {len(a) - len(unexplained)} moves explained by planned events "
        "(sales, festivals). The detector compares each day with a weekday-adjusted 7-day baseline and its usual noise."
    )
    show = a.assign(
        Date=a["date"].dt.strftime("%d %b"),
        Change=a["change"].map(lambda v: f"{v:+.0%}"),
        Actual=[fmt_inr(v) if u == "inr" else (f"{v:.1%}" if u == "pct" else (f"{v:.2f}x" if u == "ratio" else f"{v:,.0f}")) for v, u in zip(a["actual"], a["unit"])],
        Expected=[fmt_inr(v) if u == "inr" else (f"{v:.1%}" if u == "pct" else (f"{v:.2f}x" if u == "ratio" else f"{v:,.0f}")) for v, u in zip(a["expected"], a["unit"])],
        Status=a["explained_by"].fillna("ALERT"),
    )
    st.dataframe(show[["Date", "label", "Actual", "Expected", "Change", "z", "severity", "Status"]].rename(columns={"label": "Metric", "z": "Score", "severity": "Severity"}),
                 hide_index=True, use_container_width=True, column_config={"Score": st.column_config.NumberColumn(format="%.1f")})

    metric = st.selectbox("Inspect a metric", list(METRICS), format_func=lambda k: METRICS[k][0])
    s = cur.set_index("date")[metric]
    fig = go.Figure()
    fig.add_scatter(x=s.index, y=s.values, name=METRICS[metric][0], line=dict(color=SHOPIFY))
    base = s.rolling(7, min_periods=3).median().shift(1)
    fig.add_scatter(x=base.index, y=base.values, name="7-day baseline", line=dict(color=MUTED, dash="dot"))
    hits = a[a["metric"] == metric]
    fig.add_scatter(x=hits["date"], y=hits["actual"], mode="markers", name="Flagged",
                    marker=dict(size=12, color=[BAD if pd.isna(e) else "#adb5bd" for e in hits["explained_by"]], symbol="diamond"))
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="white", legend=dict(orientation="h", y=1.15))
    st.plotly_chart(fig, use_container_width=True)

    if settings.demo_mode:
        with st.expander("How good is the detector? (measured on the demo's injected incidents)"):
            ev = evaluate(daily)
            rows = []
            for split in ("dev", "test"):
                for who in ("detector", "naive"):
                    r = ev[split][who]
                    rows.append({"Window": f"{split} ({ev[split]['window']})", "Method": "Seasonality-aware" if who == "detector" else "Naive ±30% day-over-day",
                                 "Incidents caught": f"{r['caught']}/{r['incidents']}", "False-alarm days": r["false_alarm_days"],
                                 "Precision": r["precision"], "Recall": r["recall"]})
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            st.caption(f"z threshold {ev['chosen_z_threshold']} chosen on the dev window only; the test window was not used for tuning.")

# ---------------------------------------------------------------- Daily report
with tabs[4]:
    day = st.date_input("Report for", latest, min_value=first + timedelta(days=28), max_value=latest)
    data = enrich(build_report_data(engine, settings, day), settings.anthropic_model, use_llm=False)
    rendered = render(data)
    st.markdown(f"**Subject:** {rendered.subject}")
    left, right = st.columns([3, 2])
    with left:
        b64 = base64.b64encode(rendered.chart_png).decode()
        components.html(rendered.html.replace("cid:trend_chart", f"data:image/png;base64,{b64}"), height=1500, scrolling=True)
    with right:
        st.markdown("**WhatsApp message**")
        st.markdown(
            "<div style='background:#e7ffdb;border-radius:10px;padding:12px 14px;font-size:0.9rem;line-height:1.45;"
            "font-family:-apple-system,Segoe UI,Roboto,sans-serif;border:1px solid #c3e6b0'>"
            + html.escape(rendered.whatsapp).replace("*", "").replace("\n", "<br>") + "</div>",
            unsafe_allow_html=True,
        )
        st.download_button("Download email (.eml)", bytes(build_email(rendered, settings.email)), file_name=f"pulse_{day}.eml")
        st.download_button("Download HTML", rendered.html.replace("cid:trend_chart", f"data:image/png;base64,{b64}"), file_name=f"pulse_{day}.html")
        st.caption("Sent every morning by `bizpulse daily` (cron, GitHub Actions or the built-in scheduler).")

# ---------------------------------------------------------------- Pipeline health
with tabs[5]:
    runs = read_table(engine, "etl_runs", date_cols=()).sort_values("finished_at", ascending=False)
    dq = read_table(engine, "dq_results", date_cols=())
    wm = read_table(engine, "etl_watermarks", date_cols=())
    c = st.columns(4)
    last = runs.iloc[0]
    c[0].metric("Last run", str(last["status"]).upper())
    c[1].metric("Rows loaded (last run)", f"{int(last['rows_loaded']):,}")
    c[2].metric("Runs recorded", len(runs))
    c[3].metric("Checks passed (last run)", f"{int(dq[dq['run_id'] == last['run_id']]['passed'].sum())}/{int((dq['run_id'] == last['run_id']).sum())}")
    st.markdown("**Data quality checks (last run)**")
    st.dataframe(dq[dq["run_id"] == last["run_id"]][["check_name", "severity", "passed", "detail"]], hide_index=True, use_container_width=True)
    st.markdown("**Run history**")
    st.dataframe(runs[["run_id", "finished_at", "mode", "window_start", "window_end", "status", "rows_loaded", "api_calls", "duration_s"]].head(20),
                 hide_index=True, use_container_width=True)
    st.markdown("**Source watermarks**")
    st.dataframe(wm, hide_index=True, use_container_width=True)
