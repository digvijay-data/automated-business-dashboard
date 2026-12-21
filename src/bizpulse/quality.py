"""Data quality checks that run after every load.

A failed `error` check marks the run as failed and the daily report carries a
warning instead of numbers that might be wrong. `warn` checks are shown in the
report's data health footer and on the Pipeline Health page.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.engine import Engine

from bizpulse.connectors.demo import CAMPAIGNS
from bizpulse.warehouse import read_sql


@dataclass
class CheckResult:
    name: str
    severity: str  # error | warn
    passed: bool
    detail: str


def _scalar(engine: Engine, sql: str, **params) -> float:
    df = read_sql(engine, sql, **params)
    val = df.iloc[0, 0] if not df.empty else None
    return float(val) if val is not None else 0.0


def run_checks(engine: Engine, start: date, end: date, *, expected_campaigns: int | None = None) -> list[CheckResult]:
    results: list[CheckResult] = []
    p = {"start": start, "end": end}

    for channel in ("shopify", "amazon"):
        n = _scalar(engine, "SELECT COUNT(*) FROM stg_orders WHERE channel = :c AND order_date = :d", c=channel, d=end)
        results.append(CheckResult(f"freshness_{channel}", "error", n > 0, f"{int(n)} {channel} orders on {end}"))

    ads_rows = _scalar(engine, "SELECT COUNT(*) FROM stg_ad_campaigns WHERE date = :d", d=end)
    want = expected_campaigns if expected_campaigns is not None else len(CAMPAIGNS)
    results.append(
        CheckResult("freshness_google_ads", "error", ads_rows > 0, f"{int(ads_rows)} campaign rows on {end} (expected ~{want})")
    )

    nulls = _scalar(
        engine,
        "SELECT COUNT(*) FROM stg_orders WHERE order_date BETWEEN :start AND :end AND (order_id IS NULL OR net_revenue IS NULL)",
        **p,
    )
    results.append(CheckResult("not_null_order_keys", "error", nulls == 0, f"{int(nulls)} orders with null id/revenue"))

    unknown = _scalar(
        engine,
        """SELECT COUNT(*) FROM stg_order_lines l LEFT JOIN dim_product p ON p.sku = l.sku
           WHERE l.order_date BETWEEN :start AND :end AND p.sku IS NULL""",
        **p,
    )
    results.append(
        CheckResult("known_skus", "warn", unknown == 0, f"{int(unknown)} order lines with a SKU missing from the catalogue (no COGS)")
    )

    negative = _scalar(
        engine,
        "SELECT COUNT(*) FROM stg_orders WHERE order_date BETWEEN :start AND :end AND (net_revenue < 0 OR gmv < net_revenue - 0.01)",
        **p,
    )
    results.append(CheckResult("revenue_sanity", "error", negative == 0, f"{int(negative)} orders with negative or inconsistent revenue"))

    recon = read_sql(
        engine,
        """SELECT o.total AS orders_total, l.total AS lines_total FROM
             (SELECT SUM(gross_sales) AS total FROM stg_orders
              WHERE channel = 'shopify' AND order_date BETWEEN :start AND :end) o,
             (SELECT SUM(gross_sales) AS total FROM stg_order_lines
              WHERE channel = 'shopify' AND order_date BETWEEN :start AND :end) l""",
        **p,
    )
    o_tot = float(recon.iloc[0]["orders_total"] or 0)
    l_tot = float(recon.iloc[0]["lines_total"] or 0)
    gap = abs(o_tot - l_tot) / o_tot if o_tot else 0.0
    results.append(
        CheckResult("orders_vs_lines_reconcile", "error", gap < 0.01, f"Shopify order vs line gross differ by {gap:.3%}")
    )

    bad_ads = _scalar(
        engine,
        "SELECT COUNT(*) FROM stg_ad_campaigns WHERE date BETWEEN :start AND :end AND (spend < 0 OR clicks > impressions)",
        **p,
    )
    results.append(CheckResult("ads_sanity", "error", bad_ads == 0, f"{int(bad_ads)} campaign rows with negative spend or clicks > impressions"))

    hist = read_sql(
        engine,
        """SELECT order_date, COUNT(*) AS n FROM stg_orders
           WHERE order_date BETWEEN :lo AND :hi GROUP BY order_date""",
        lo=end - timedelta(days=28),
        hi=end - timedelta(days=1),
    )
    today = _scalar(engine, "SELECT COUNT(*) FROM stg_orders WHERE order_date = :d", d=end)
    if len(hist) >= 7:
        med = float(hist["n"].median())
        ok = 0.3 * med <= today <= 3.0 * med
        results.append(
            CheckResult("volume_in_range", "warn", ok, f"{int(today)} orders vs 28-day median {med:.0f} (allowed 0.3x-3x)")
        )
    return results
