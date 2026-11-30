"""Scheduled background jobs (APScheduler). Run as its own container: `celsium scheduler`.

Jobs (timezone = TIMEZONE, default Europe/Vilnius):
- metrics collection     every 6 hours
- daily workflow         every day 06:40
- weekly report          Mondays 07:20
- integration check      every day 06:10
Every job is wrapped so an exception is logged and the scheduler keeps running.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from celsium_agent.db.session import session_factory
from celsium_agent.settings import get_settings

log = logging.getLogger(__name__)


def _job(name: str, fn: Callable) -> Callable[[], None]:
    def wrapped() -> None:
        log.info("job %s starting", name)
        session = session_factory()()
        try:
            fn(session)
            session.commit()
            log.info("job %s finished", name)
        except Exception:
            session.rollback()
            log.exception("job %s failed", name)
        finally:
            session.close()
    return wrapped


def _collect(session) -> None:
    from celsium_agent.workflows.common import build_integrations, collect_all
    collect_all(session, build_integrations(get_settings()))


def _daily(session) -> None:
    from celsium_agent.workflows.daily import run_daily
    run_daily(session, get_settings())


def _weekly(session) -> None:
    from celsium_agent.workflows.weekly import run_weekly
    run_weekly(session, get_settings())


def _check(session) -> None:
    from celsium_agent.workflows.common import build_integrations, check_and_store
    check_and_store(session, build_integrations(get_settings()))


def build_scheduler() -> BlockingScheduler:
    tz = get_settings().timezone
    sched = BlockingScheduler(timezone=tz, job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600})
    sched.add_job(_job("integration_check", _check), CronTrigger(hour=6, minute=10, timezone=tz), id="integration_check")
    sched.add_job(_job("collect", _collect), CronTrigger(hour="*/6", minute=5, timezone=tz), id="collect")
    sched.add_job(_job("daily", _daily), CronTrigger(hour=6, minute=40, timezone=tz), id="daily")
    sched.add_job(_job("weekly", _weekly), CronTrigger(day_of_week="mon", hour=7, minute=20, timezone=tz), id="weekly")
    return sched


def run() -> None:
    sched = build_scheduler()
    for job in sched.get_jobs():
        log.info("scheduled %s: %s", job.id, job.trigger)
    sched.start()
