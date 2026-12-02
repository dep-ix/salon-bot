"""Background jobs (APScheduler): reminders and review requests run on one scheduler."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

Job = Callable[[], Awaitable[object]]


class BackgroundJobs:
    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz
        self._jobs: list[tuple[str, Job, int]] = []
        self._scheduler: Any = None  # APScheduler has no type hints

    def add(self, job_id: str, job: Job, every_seconds: int) -> None:
        self._jobs.append((job_id, job, every_seconds))

    def start(self) -> None:
        scheduler = AsyncIOScheduler(timezone=self._tz)
        for job_id, job, every_seconds in self._jobs:
            scheduler.add_job(
                job,
                "interval",
                seconds=every_seconds,
                id=job_id,
                next_run_time=datetime.now(self._tz),  # right after a start: catches up missed ones
                max_instances=1,
                coalesce=True,
            )
        scheduler.start()
        self._scheduler = scheduler

    def stop(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
