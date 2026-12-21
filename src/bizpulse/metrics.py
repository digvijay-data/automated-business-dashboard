"""Builds the numbers behind the daily report from the marts."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd
from sqlalchemy.engine import Engine

from bizpulse.anomaly import detect
from bizpulse.config import Settings
from bizpulse.warehouse import read_sql, read_table


@dataclass
class Kpi:
    key: str
    label: str
    value: float | None
    unit: str  # inr | count | pct | ratio
    vs_last_week: float | None = None  # relative change vs same weekday last week
    vs_28d: float | None = None  # relative change vs trailing 28-day average
    higher_is_good: bool = True

    def tone(self) -> str:
        c = self.vs_last_week
        if c is None or abs(c) < 0.03:
            return "flat"
        return "good" if (c > 0) == self.higher_is_good else "bad"


@dataclass
class ReportData:
    brand: str
    day: date
    kpis: list[Kpi]
    channels: list[dict]
    mtd: dict
    top_products: list[dict]
    campaigns: list[dict]
    alerts: list[dict]
    health: dict
    trend: pd.DataFrame
    insights: list[str] = field(default_factory=list)
    narrative: str = ""
    narrative_source: str = "rules"

    def kpi(self, key: str) -> Kpi:
        return next(k for k in self.kpis if k.key == key)


KPI_SPEC = [
    # key, label, unit, higher_is_good
    ("net_revenue", "Net revenue", "inr", True),
    ("orders", "Orders", "count", True),
    ("aov", "Avg order value", "inr", True),
    ("contribution_margin", "Contribution margin", "inr", True),
    ("ad_spend", "Ad spend", "inr", False),
    ("mer", "MER (revenue / ad spend)", "ratio", True),
    ("ads_roas", "Google Ads ROAS", "ratio", True),
    ("cac", "Blended CAC", "inr", False),
    ("new_customers", "New customers", "count", True),
    ("rto_rate", "COD RTO rate", "pct", False),
]


def _rel(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or pd.isna(a) or pd.isna(b) or b == 0:
        return None
    return float(a) / float(b) - 1


def build_report_data(engine: Engine, settings: Settings, day: date) -> ReportData:
    daily = read_table(engine, "mart_daily_business")
    if daily.empty:
        raise RuntimeError("No data in mart_daily_business yet: run the pipeline first.")
    daily["d"] = daily["date"].dt.date
    daily = daily.sort_values("d").reset_index(drop=True)
    by_day = daily.set_index("d")
    if day not in by_day.index:
        raise RuntimeError(f"No data for {day}. Latest loaded day is {daily['d'].max()}.")
    row = by_day.loc[day]
    last_week = by_day.loc[day - timedelta(days=7)] if (day - timedelta(days=7)) in by_day.index else None
    hist = daily[(daily["d"] < day) & (daily["d"] >= day - timedelta(days=28))]

    kpis = []
    for key, label, unit, good in KPI_SPEC:
        val = row.get(key)
        val = None if pd.isna(val) else float(val)
        kpis.append(
            Kpi(
                key, label, val, unit,
                vs_last_week=_rel(val, None if last_week is None else last_week.get(key)),
                vs_28d=_rel(val, hist[key].mean() if not hist.empty else None),
                higher_is_good=good,
            )
        )

    channels = []
    for ch, rev_col, ord_col in (("Shopify (D2C)", "shopify_revenue", "shopify_orders"), ("Amazon.in", "amazon_revenue", "amazon_orders")):
        channels.append(
            {
                "name": ch,
                "revenue": float(row[rev_col]),
                "orders": int(row[ord_col]),
                "share": float(row[rev_col]) / float(row["net_revenue"]) if row["net_revenue"] else 0.0,
                "vs_last_week": _rel(row[rev_col], None if last_week is None else last_week[rev_col]),
            }
        )

    month_start = day.replace(day=1)
    mtd_rows = daily[(daily["d"] >= month_start) & (daily["d"] <= day)]
    mtd_rev = float(mtd_rows["net_revenue"].sum())
    days_in_month = calendar.monthrange(day.year, day.month)[1]
    elapsed = day.day
    forecast = mtd_rev / elapsed * days_in_month
    target = settings.target_for(day.strftime("%Y-%m"))
    mtd = {
        "revenue": mtd_rev,
        "orders": int(mtd_rows["orders"].sum()),
        "ad_spend": float(mtd_rows["ad_spend"].sum()),
        "contribution_margin": float(mtd_rows["contribution_margin"].sum()),
        "days_elapsed": elapsed,
        "days_in_month": days_in_month,
        "forecast": forecast,
        "target": target,
        "pct_of_target": mtd_rev / target if target else None,
        "forecast_vs_target": forecast / target - 1 if target else None,
        "required_per_day": (target - mtd_rev) / (days_in_month - elapsed) if target and days_in_month > elapsed else None,
    }

    prod = read_sql(
        engine,
        """SELECT date, product_name, category, SUM(units) AS units, SUM(net_revenue) AS revenue
           FROM mart_product_daily WHERE date BETWEEN :lo AND :hi
           GROUP BY date, product_name, category""",
        lo=day - timedelta(days=7),
        hi=day,
    )
    prod["date"] = pd.to_datetime(prod["date"]).dt.date
    today_p = prod[prod["date"] == day].sort_values("revenue", ascending=False).head(5)
    prev = prod[prod["date"] < day].groupby("product_name")["revenue"].sum() / 7
    top_products = [
        {
            "name": r.product_name,
            "category": r.category,
            "units": int(r.units),
            "revenue": float(r.revenue),
            "vs_7d_avg": _rel(r.revenue, prev.get(r.product_name)),
        }
        for r in today_p.itertuples()
    ]

    camp = read_sql(
        engine,
        """SELECT campaign_name, channel_type, spend, conversions, conversion_value, roas, cpa
           FROM mart_campaign_daily WHERE date = :d ORDER BY spend DESC""",
        d=day,
    )
    camp_prev = read_sql(
        engine,
        """SELECT campaign_name, AVG(spend) AS spend_7d FROM mart_campaign_daily
           WHERE date BETWEEN :lo AND :hi GROUP BY campaign_name""",
        lo=day - timedelta(days=7),
        hi=day - timedelta(days=1),
    ).set_index("campaign_name")["spend_7d"]
    campaigns = [
        {
            "name": r.campaign_name,
            "type": r.channel_type,
            "spend": float(r.spend),
            "conversions": float(r.conversions),
            "roas": None if pd.isna(r.roas) else float(r.roas),
            "spend_vs_7d": _rel(r.spend, camp_prev.get(r.campaign_name)),
        }
        for r in camp.itertuples()
    ]

    window = daily[daily["d"] >= day - timedelta(days=60)]
    alerts_df = detect(window[window["d"] <= day], days=[day])
    alerts = alerts_df.to_dict("records")

    runs = read_table(engine, "etl_runs", date_cols=())
    dq = read_table(engine, "dq_results", date_cols=())
    health = {"last_run": None, "failed_checks": [], "status": "unknown"}
    if not runs.empty:
        last = runs.sort_values("finished_at").iloc[-1]
        health = {
            "last_run": str(last["finished_at"])[:16],
            "status": last["status"],
            "rows_loaded": int(last["rows_loaded"]),
            "failed_checks": dq[(dq["run_id"] == last["run_id"]) & (dq["passed"] == 0)][["check_name", "severity", "detail"]].to_dict("records")
            if not dq.empty
            else [],
            "checks_run": int((dq["run_id"] == last["run_id"]).sum()) if not dq.empty else 0,
        }

    trend = daily[(daily["d"] > day - timedelta(days=14)) & (daily["d"] <= day)][
        ["d", "shopify_revenue", "amazon_revenue", "ad_spend", "net_revenue"]
    ].rename(columns={"d": "date"})

    return ReportData(settings.brand_name, day, kpis, channels, mtd, top_products, campaigns, alerts, health, trend)
