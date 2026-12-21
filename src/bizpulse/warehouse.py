"""Warehouse access: schema, idempotent loads and mart builds.

Works on PostgreSQL (production, what Power BI / Looker Studio connect to) and
SQLite (zero-setup demo). Loads are idempotent: a run deletes the date window
it re-pulled for a source and inserts the fresh rows in one transaction, so
re-running a day never double counts.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    inspect,
    text,
)
from sqlalchemy.engine import Engine

from bizpulse.catalog import load_products
from bizpulse.config import PACKAGE_DIR, Settings

SQL_DIR = PACKAGE_DIR / "sql"
metadata = MetaData()

stg_orders = Table(
    "stg_orders",
    metadata,
    Column("channel", String(20), nullable=False),
    Column("order_id", String(80), primary_key=True),
    Column("order_date", Date, nullable=False, index=True),
    Column("created_at", String(32)),
    Column("customer_id", String(80)),
    Column("state", String(40)),
    Column("payment_method", String(10)),
    Column("fulfilled_by", String(20)),
    Column("status", String(30)),
    Column("is_cancelled", Integer),
    Column("is_rto", Integer),
    Column("units", Integer),
    Column("gross_sales", Float),
    Column("discounts", Float),
    Column("shipping", Float),
    Column("tax", Float),
    Column("refunds", Float),
    Column("gmv", Float),
    Column("net_revenue", Float),
)

stg_order_lines = Table(
    "stg_order_lines",
    metadata,
    Column("channel", String(20), nullable=False),
    Column("order_id", String(80), nullable=False, index=True),
    Column("order_date", Date, nullable=False, index=True),
    Column("sku", String(40)),
    Column("quantity", Integer),
    Column("gross_sales", Float),
    Column("discounts", Float),
    Column("net_revenue", Float),
)

stg_ad_campaigns = Table(
    "stg_ad_campaigns",
    metadata,
    Column("date", Date, nullable=False, index=True),
    Column("campaign_id", String(40), nullable=False),
    Column("campaign_name", String(200)),
    Column("channel_type", String(40)),
    Column("impressions", Integer),
    Column("clicks", Integer),
    Column("spend", Float),
    Column("conversions", Float),
    Column("conversion_value", Float),
)

dim_product = Table(
    "dim_product",
    metadata,
    Column("sku", String(40), primary_key=True),
    Column("name", String(200)),
    Column("category", String(80)),
    Column("price", Float),
    Column("unit_cost", Float),
    Column("gst_rate", Float),
    Column("asin", String(20)),
)

etl_runs = Table(
    "etl_runs",
    metadata,
    Column("run_id", String(40), primary_key=True),
    Column("started_at", DateTime),
    Column("finished_at", DateTime),
    Column("mode", String(10)),
    Column("window_start", Date),
    Column("window_end", Date),
    Column("status", String(12)),
    Column("rows_loaded", Integer),
    Column("api_calls", Integer),
    Column("duration_s", Float),
    Column("detail", Text),
)

dq_results = Table(
    "dq_results",
    metadata,
    Column("run_id", String(40), index=True),
    Column("check_name", String(80)),
    Column("severity", String(10)),
    Column("passed", Integer),
    Column("detail", Text),
)

etl_watermarks = Table(
    "etl_watermarks",
    metadata,
    Column("source", String(20), primary_key=True),
    Column("loaded_through", Date),
    Column("updated_at", DateTime),
)

MARTS = [
    "mart_daily_channel",
    "mart_customer_first_order",
    "mart_campaign_daily",
    "mart_product_daily",
    "mart_daily_business",
]


def get_engine(settings: Settings) -> Engine:
    url = settings.db_url
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, future=True)


def init_schema(engine: Engine) -> None:
    metadata.create_all(engine)
    products = load_products()[["sku", "name", "category", "price", "unit_cost", "gst_rate", "asin"]]
    with engine.begin() as conn:
        conn.execute(delete(dim_product))
        conn.execute(dim_product.insert(), products.to_dict("records"))


def _as_dates(df: pd.DataFrame, col: str) -> pd.DataFrame:
    df = df.copy()
    df[col] = pd.to_datetime(df[col]).dt.date
    return df


def load_orders(engine: Engine, channel: str, start: date, end: date, orders: pd.DataFrame, lines: pd.DataFrame) -> int:
    orders = _as_dates(orders, "order_date")
    lines = _as_dates(lines, "order_date")
    with engine.begin() as conn:
        for tbl in (stg_order_lines, stg_orders):
            conn.execute(
                delete(tbl).where(tbl.c.channel == channel, tbl.c.order_date >= start, tbl.c.order_date <= end)
            )
        if not orders.empty:
            conn.execute(stg_orders.insert(), orders.to_dict("records"))
        if not lines.empty:
            conn.execute(stg_order_lines.insert(), lines.to_dict("records"))
    return len(orders) + len(lines)


def load_ads(engine: Engine, start: date, end: date, ads: pd.DataFrame) -> int:
    ads = _as_dates(ads, "date")
    with engine.begin() as conn:
        conn.execute(delete(stg_ad_campaigns).where(stg_ad_campaigns.c.date >= start, stg_ad_campaigns.c.date <= end))
        if not ads.empty:
            conn.execute(stg_ad_campaigns.insert(), ads.to_dict("records"))
    return len(ads)


def build_marts(engine: Engine, settings: Settings) -> None:
    params = {
        "amazon_fee_rate": settings.amazon_fee_rate,
        "shipping_cost_per_order": settings.shipping_cost_per_order,
        "payment_fee_rate": settings.payment_fee_rate,
        "rto_cost_per_order": settings.rto_cost_per_order,
    }
    files = sorted(SQL_DIR.glob("*.sql"))
    with engine.begin() as conn:
        for name in reversed(MARTS):
            conn.execute(text(f"DROP TABLE IF EXISTS {name}"))
        for f in files:
            sql = f.read_text()
            # DDL can't take bind parameters on every driver, so numeric config
            # values are rendered in (float() guarantees they are plain numbers).
            for key, value in params.items():
                sql = sql.replace("{{" + key + "}}", repr(float(value)))
            conn.execute(text(sql))


def set_watermark(engine: Engine, source: str, through: date) -> None:
    with engine.begin() as conn:
        conn.execute(delete(etl_watermarks).where(etl_watermarks.c.source == source))
        conn.execute(etl_watermarks.insert(), [{"source": source, "loaded_through": through, "updated_at": datetime.now(UTC).replace(tzinfo=None)}])


def get_watermark(engine: Engine, source: str) -> date | None:
    with engine.connect() as conn:
        row = conn.execute(
            etl_watermarks.select().where(etl_watermarks.c.source == source)
        ).first()
    if not row:
        return None
    val = row.loaded_through
    return val if isinstance(val, date) else date.fromisoformat(str(val))


def read_table(engine: Engine, name: str, date_cols: tuple[str, ...] = ("date",)) -> pd.DataFrame:
    if not inspect(engine).has_table(name):
        return pd.DataFrame()
    df = pd.read_sql_table(name, engine)
    for c in date_cols:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c])
    return df


def read_sql(engine: Engine, sql: str, **params) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)
