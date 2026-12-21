from datetime import date

import pytest
from sqlalchemy import text

from bizpulse.pipeline import daily_window, run_window
from bizpulse.warehouse import read_sql


def _totals(engine):
    return read_sql(
        engine,
        """SELECT (SELECT COUNT(*) FROM stg_orders) AS orders,
                  (SELECT COUNT(*) FROM stg_order_lines) AS lines,
                  (SELECT COUNT(*) FROM stg_ad_campaigns) AS ads,
                  (SELECT SUM(net_revenue) FROM mart_daily_business) AS rev""",
    ).iloc[0]


def test_backfill_loads_all_sources_and_passes_checks(small_warehouse):
    s, engine = small_warehouse
    days = read_sql(engine, "SELECT COUNT(*) AS n FROM mart_daily_business").iloc[0]["n"]
    assert days == 41
    runs = read_sql(engine, "SELECT status FROM etl_runs")
    assert set(runs.status) == {"success"}
    failed = read_sql(engine, "SELECT check_name FROM dq_results WHERE passed = 0")
    assert failed.empty


def test_rerunning_a_window_is_idempotent(small_warehouse):
    s, engine = small_warehouse
    before = _totals(engine)
    run_window(s, date(2026, 8, 5), date(2026, 8, 10), engine=engine, land_raw=False)
    run_window(s, date(2026, 8, 5), date(2026, 8, 10), engine=engine, land_raw=False)
    after = _totals(engine)
    assert list(before) == pytest.approx(list(after))


def test_marts_reconcile_with_staging(small_warehouse):
    _, engine = small_warehouse
    r = read_sql(
        engine,
        """SELECT (SELECT SUM(net_revenue) FROM stg_orders) AS stg,
                  (SELECT SUM(net_revenue) FROM mart_daily_channel) AS ch,
                  (SELECT SUM(net_revenue) FROM mart_daily_business) AS biz,
                  (SELECT SUM(spend) FROM stg_ad_campaigns) AS spend_stg,
                  (SELECT SUM(ad_spend) FROM mart_daily_business) AS spend_biz""",
    ).iloc[0]
    assert r.stg == pytest.approx(r.ch) == pytest.approx(r.biz)
    assert r.spend_stg == pytest.approx(r.spend_biz)


def test_contribution_margin_formula(small_warehouse):
    s, engine = small_warehouse
    row = read_sql(engine, "SELECT * FROM mart_daily_business WHERE date = :d", d=date(2026, 8, 1)).iloc[0]
    expected = (
        row.net_revenue - row.cogs - row.marketplace_fees - row.shipping_costs - row.payment_fees - row.rto_costs - row.ad_spend
    )
    assert row.contribution_margin == pytest.approx(expected)
    assert row.marketplace_fees == pytest.approx(row.amazon_revenue * s.amazon_fee_rate)


def test_bad_data_fails_the_run(small_warehouse):
    s, engine = small_warehouse
    from bizpulse.quality import run_checks

    with engine.begin() as conn:
        conn.execute(text("UPDATE stg_orders SET net_revenue = -5 WHERE order_id IN (SELECT order_id FROM stg_orders WHERE order_date = '2026-08-10' LIMIT 1)"))
    checks = {c.name: c for c in run_checks(engine, date(2026, 8, 10), date(2026, 8, 10))}
    assert not checks["revenue_sanity"].passed and checks["revenue_sanity"].severity == "error"


def test_missing_source_day_fails_freshness(tmp_path):
    from bizpulse.connectors.demo import DemoAmazonConnector, DemoGoogleAdsConnector
    from tests.conftest import make_settings

    s = make_settings(tmp_path)
    summary = run_window(s, date(2026, 7, 1), date(2026, 7, 3), connectors=[DemoAmazonConnector(), DemoGoogleAdsConnector()])
    assert summary.status == "failed"
    assert "freshness_shopify" in {c.name for c in summary.failed_checks}


def test_raw_pages_are_landed(tmp_path):
    from tests.conftest import make_settings

    s = make_settings(tmp_path)
    run_window(s, date(2026, 7, 1), date(2026, 7, 1))
    assert (tmp_path / "raw" / "shopify" / "2026-07-01_2026-07-01.json.gz").exists()


def test_daily_window_uses_lookback(tmp_path):
    from tests.conftest import make_settings

    s = make_settings(tmp_path)
    s.lookback_days = 3
    assert daily_window(s, date(2026, 12, 21)) == (date(2026, 12, 18), date(2026, 12, 20))
