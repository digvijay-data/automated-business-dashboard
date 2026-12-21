"""Command line entry point: `bizpulse <command>` or `python -m bizpulse <command>`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

from bizpulse.config import Settings, load_settings

log = logging.getLogger("bizpulse")


def _date(s: str) -> date:
    return date.fromisoformat(s)


def run_daily_and_report(settings: Settings, *, today: date | None = None, send: bool = True, use_llm: bool = True) -> dict:
    from bizpulse.delivery import deliver
    from bizpulse.metrics import build_report_data
    from bizpulse.narrative import enrich
    from bizpulse.pipeline import business_today, get_engine, run_daily
    from bizpulse.report import render

    engine = get_engine(settings)
    today = today or (settings.demo_end + timedelta(days=1) if settings.demo_mode else business_today(settings))
    summary = run_daily(settings, today=today, engine=engine)
    day = today - timedelta(days=1)
    data = enrich(build_report_data(engine, settings, day), settings.anthropic_model, use_llm=use_llm)
    rendered = render(data)
    results = deliver(rendered, settings, dry_run=not send, stamp=day.isoformat())
    return {
        "run": {"status": summary.status, "rows_loaded": summary.rows_loaded, "duration_s": summary.duration_s,
                "failed_checks": [c.name for c in summary.failed_checks]},
        "report": {"day": day.isoformat(), "subject": rendered.subject, "narrative_source": data.narrative_source},
        "delivery": [r.__dict__ for r in results],
    }


def ensure_demo_warehouse(settings: Settings, force: bool = False) -> bool:
    """Builds the demo warehouse once (used by the dashboard on first start)."""
    from bizpulse.pipeline import backfill, get_engine
    from bizpulse.warehouse import inspect

    engine = get_engine(settings)
    if not force and inspect(engine).has_table("mart_daily_business"):
        return False
    backfill(settings, settings.demo_start, settings.demo_end, engine=engine)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bizpulse", description="Automated business dashboard and daily report")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db", help="create warehouse tables and load the product catalogue")

    b = sub.add_parser("backfill", help="load a historical date range")
    b.add_argument("--start", type=_date)
    b.add_argument("--end", type=_date)

    d = sub.add_parser("daily", help="pull the last few days, rebuild marts and send the morning report")
    d.add_argument("--today", type=_date, help="pretend today is this date (default: real today, or demo end + 1)")
    d.add_argument("--dry-run", action="store_true", help="write the report to data/outbox instead of sending")
    d.add_argument("--no-llm", action="store_true")

    r = sub.add_parser("report", help="render the report for one day from data already loaded")
    r.add_argument("--date", type=_date)
    r.add_argument("--send", action="store_true")
    r.add_argument("--no-llm", action="store_true")

    sub.add_parser("schedule", help="run forever and send the report every morning")
    sub.add_parser("evaluate", help="score the anomaly detector against the demo's injected incidents")
    e = sub.add_parser("export", help="export marts as CSV for Power BI / Looker Studio")
    e.add_argument("--out", type=Path, default=Path("data/export"))

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    log.info("mode=%s warehouse=%s", "demo" if settings.demo_mode else "live", settings.db_url.split("@")[-1])

    from bizpulse.pipeline import backfill, get_engine

    if args.cmd == "init-db":
        from bizpulse.warehouse import init_schema

        init_schema(get_engine(settings))
        print("warehouse ready")
    elif args.cmd == "backfill":
        start = args.start or settings.demo_start
        end = args.end or settings.demo_end
        runs = backfill(settings, start, end)
        print(json.dumps([{"window": f"{r.start}..{r.end}", "status": r.status, "rows": r.rows_loaded, "s": r.duration_s} for r in runs], indent=2))
        return 0 if all(r.status != "failed" for r in runs) else 1
    elif args.cmd == "daily":
        out = run_daily_and_report(settings, today=args.today, send=not args.dry_run, use_llm=not args.no_llm)
        print(json.dumps(out, indent=2, default=str))
        return 0 if out["run"]["status"] != "failed" else 1
    elif args.cmd == "report":
        from bizpulse.delivery import deliver
        from bizpulse.metrics import build_report_data
        from bizpulse.narrative import enrich
        from bizpulse.report import render
        from bizpulse.warehouse import read_sql

        engine = get_engine(settings)
        day = args.date or read_sql(engine, "SELECT MAX(date) AS d FROM mart_daily_business").iloc[0]["d"]
        day = day if isinstance(day, date) else date.fromisoformat(str(day)[:10])
        data = enrich(build_report_data(engine, settings, day), settings.anthropic_model, use_llm=not args.no_llm)
        rendered = render(data)
        for res in deliver(rendered, settings, dry_run=not args.send, stamp=day.isoformat()):
            print(f"{res.channel}: {res.status} ({res.detail})")
        print(rendered.subject)
    elif args.cmd == "schedule":
        from bizpulse.scheduler import run_forever

        run_forever(settings)
    elif args.cmd == "evaluate":
        from bizpulse.evaluate import evaluate
        from bizpulse.warehouse import read_table

        print(json.dumps(evaluate(read_table(get_engine(settings), "mart_daily_business")), indent=2, default=str))
    elif args.cmd == "export":
        from bizpulse.export import export_csv

        for p in export_csv(get_engine(settings), args.out):
            print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
