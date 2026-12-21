"""Runs the pipeline against a real PostgreSQL when TEST_DATABASE_URL is set (CI does this)."""

import os
from datetime import date

import pytest
from sqlalchemy import text

from bizpulse.pipeline import backfill
from bizpulse.warehouse import MARTS, get_engine, read_sql
from tests.conftest import make_settings

URL = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_pipeline_on_postgres(tmp_path):
    s = make_settings(tmp_path, URL)
    engine = get_engine(s)
    with engine.begin() as conn:
        for t in [*reversed(MARTS), "stg_order_lines", "stg_orders", "stg_ad_campaigns", "dq_results", "etl_runs", "etl_watermarks", "dim_product"]:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    runs = backfill(s, date(2026, 7, 1), date(2026, 7, 31), engine=engine)
    assert all(r.status == "success" for r in runs)
    again = backfill(s, date(2026, 7, 25), date(2026, 7, 31), engine=engine)
    assert again[-1].status == "success"
    r = read_sql(engine, "SELECT COUNT(*) AS days, SUM(net_revenue) AS rev FROM mart_daily_business").iloc[0]
    stg = read_sql(engine, "SELECT SUM(net_revenue) AS rev FROM stg_orders").iloc[0]
    assert r.days == 31 and float(r.rev) == pytest.approx(float(stg.rev))
