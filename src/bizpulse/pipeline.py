"""ETL orchestration: extract -> land raw -> transform -> load -> marts -> checks."""

from __future__ import annotations

import gzip
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Engine

from bizpulse.config import Settings
from bizpulse.connectors.amazon import AmazonSPConnector
from bizpulse.connectors.base import Connector
from bizpulse.connectors.demo import DemoAmazonConnector, DemoGoogleAdsConnector, DemoShopifyConnector
from bizpulse.connectors.google_ads import GoogleAdsConnector
from bizpulse.connectors.shopify import ShopifyConnector
from bizpulse.quality import CheckResult, run_checks
from bizpulse.transform import transform_amazon, transform_google_ads, transform_shopify
from bizpulse.warehouse import (
    build_marts,
    dq_results,
    etl_runs,
    get_engine,
    init_schema,
    load_ads,
    load_orders,
    set_watermark,
)

log = logging.getLogger(__name__)


@dataclass
class RunSummary:
    run_id: str
    start: date
    end: date
    status: str = "running"
    rows_loaded: int = 0
    api_calls: int = 0
    records: dict[str, int] = field(default_factory=dict)
    checks: list[CheckResult] = field(default_factory=list)
    duration_s: float = 0.0
    error: str = ""

    @property
    def failed_checks(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.passed]


def build_connectors(settings: Settings, as_of: date | None = None) -> list[Connector]:
    if settings.demo_mode:
        return [DemoShopifyConnector(), DemoAmazonConnector(as_of=as_of), DemoGoogleAdsConnector()]
    connectors: list[Connector] = []
    if settings.shopify.enabled:
        connectors.append(ShopifyConnector(settings.shopify, settings.timezone))
    if settings.amazon.enabled:
        connectors.append(AmazonSPConnector(settings.amazon, settings.timezone))
    if settings.google_ads.enabled:
        connectors.append(GoogleAdsConnector(settings.google_ads))
    if not connectors:
        raise RuntimeError("No live sources configured and demo mode is off. Fill .env or set BIZPULSE_DEMO=1.")
    return connectors


def business_today(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.timezone)).date()


def _land(settings: Settings, source: str, start: date, end: date, pages: list) -> None:
    folder = settings.raw_dir / source
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{start.isoformat()}_{end.isoformat()}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(pages, fh)


def run_window(
    settings: Settings,
    start: date,
    end: date,
    *,
    engine: Engine | None = None,
    connectors: list[Connector] | None = None,
    land_raw: bool = True,
    build: bool = True,
    as_of: date | None = None,
) -> RunSummary:
    engine = engine or get_engine(settings)
    init_schema(engine)
    summary = RunSummary(run_id=uuid.uuid4().hex[:12], start=start, end=end)
    t0 = time.perf_counter()
    started = datetime.now(UTC).replace(tzinfo=None)
    try:
        for conn in connectors or build_connectors(settings, as_of=as_of or end):
            res = conn.extract(start, end)
            summary.api_calls += res.api_calls
            summary.records[conn.source] = res.record_count
            if land_raw:
                _land(settings, conn.source, start, end, res.pages)
            if conn.source == "shopify":
                orders, lines = transform_shopify(res.pages, settings.timezone)
                summary.rows_loaded += load_orders(engine, "shopify", start, end, orders, lines)
            elif conn.source == "amazon":
                orders, lines = transform_amazon(res.pages, settings.timezone)
                summary.rows_loaded += load_orders(engine, "amazon", start, end, orders, lines)
            elif conn.source == "google_ads":
                summary.rows_loaded += load_ads(engine, start, end, transform_google_ads(res.pages))
            set_watermark(engine, conn.source, end)
            log.info("%s: %d records for %s..%s", conn.source, res.record_count, start, end)
        if build:
            build_marts(engine, settings)
        summary.checks = run_checks(engine, start, end)
        errors = [c for c in summary.checks if not c.passed and c.severity == "error"]
        summary.status = "failed" if errors else ("warning" if summary.failed_checks else "success")
    except Exception as exc:  # recorded in etl_runs and re-raised
        summary.status = "failed"
        summary.error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        summary.duration_s = round(time.perf_counter() - t0, 2)
        _record_run(engine, summary, started, "demo" if settings.demo_mode else "live")
    return summary


def _record_run(engine: Engine, s: RunSummary, started: datetime, mode: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            etl_runs.insert(),
            [
                {
                    "run_id": s.run_id,
                    "started_at": started,
                    "finished_at": datetime.now(UTC).replace(tzinfo=None),
                    "mode": mode,
                    "window_start": s.start,
                    "window_end": s.end,
                    "status": s.status,
                    "rows_loaded": s.rows_loaded,
                    "api_calls": s.api_calls,
                    "duration_s": s.duration_s,
                    "detail": s.error or json.dumps(s.records),
                }
            ],
        )
        if s.checks:
            conn.execute(
                dq_results.insert(),
                [
                    {"run_id": s.run_id, "check_name": c.name, "severity": c.severity, "passed": int(c.passed), "detail": c.detail}
                    for c in s.checks
                ],
            )


def daily_window(settings: Settings, today: date | None = None) -> tuple[date, date]:
    today = today or business_today(settings)
    end = today - timedelta(days=1)
    start = end - timedelta(days=settings.lookback_days - 1)
    return start, end


def run_daily(settings: Settings, today: date | None = None, **kw) -> RunSummary:
    start, end = daily_window(settings, today)
    return run_window(settings, start, end, **kw)


def backfill(settings: Settings, start: date, end: date, *, chunk_days: int = 31, engine: Engine | None = None) -> list[RunSummary]:
    engine = engine or get_engine(settings)
    out = []
    cur = start
    while cur <= end:
        stop = min(cur + timedelta(days=chunk_days - 1), end)
        last = stop == end
        out.append(run_window(settings, cur, stop, engine=engine, build=last, land_raw=False, as_of=end))
        cur = stop + timedelta(days=1)
    return out
