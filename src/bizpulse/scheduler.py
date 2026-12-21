"""Long-running scheduler: pulls data and sends the report every morning.

For servers without a process manager, `bizpulse schedule` keeps running and
fires at the configured local time. Cron, systemd timers or a GitHub Actions
schedule can call `bizpulse daily` instead (see docs/DEPLOYMENT.md).
"""

from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from bizpulse.config import Settings

log = logging.getLogger(__name__)


def daily_job(settings: Settings) -> None:
    from bizpulse.cli import run_daily_and_report

    try:
        run_daily_and_report(settings, send=True)
    except Exception:  # keep the scheduler alive; the failure is logged and recorded in etl_runs
        log.exception("daily job failed")


def build_scheduler(settings: Settings) -> BlockingScheduler:
    sched = BlockingScheduler(timezone=settings.timezone)
    sched.add_job(
        daily_job,
        CronTrigger(hour=settings.report_hour, minute=settings.report_minute, timezone=settings.timezone),
        args=[settings],
        id="daily_report",
        misfire_grace_time=3600,
        coalesce=True,
        max_instances=1,
    )
    return sched


def run_forever(settings: Settings) -> None:
    sched = build_scheduler(settings)
    log.info("scheduler started: daily at %02d:%02d %s", settings.report_hour, settings.report_minute, settings.timezone)
    sched.start()
