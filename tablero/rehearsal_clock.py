"""Scene-local Tk scheduler that stops advancing during a rehearsal pause."""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import count
import time


@dataclass
class _Job:
    deadline: float
    callback: Callable
    args: tuple
    handle: str | None = None


class RehearsalClock:
    def __init__(self, scheduler, monotonic=time.monotonic):
        self._scheduler = scheduler
        self._monotonic = monotonic
        self._paused_at = None
        self._pause_duration = 0.0
        self._jobs = {}
        self._ids = count()
        self._closed = False

    @property
    def paused(self):
        return self._paused_at is not None

    def now(self):
        raw = self._paused_at if self.paused else self._monotonic()
        return raw - self._pause_duration

    def after(self, milliseconds, callback, *args):
        if self._closed:
            return
        key = next(self._ids)
        job = _Job(self.now() + max(0, milliseconds) / 1000, callback, args)
        self._jobs[key] = job
        if not self.paused:
            self._arm(key, job)

    def _arm(self, key, job):
        remaining = max(0, round((job.deadline - self.now()) * 1000))
        job.handle = self._scheduler.after(remaining, self._run, key)

    def _run(self, key):
        job = self._jobs.pop(key, None)
        if job is not None:
            job.callback(*job.args)

    def _disarm(self):
        for job in self._jobs.values():
            if job.handle is not None:
                self._scheduler.after_cancel(job.handle)
                job.handle = None

    def pause(self):
        if self._closed or self.paused:
            return
        self._paused_at = self._monotonic()
        self._disarm()

    def resume(self):
        if self._closed or not self.paused:
            return
        self._pause_duration += self._monotonic() - self._paused_at
        self._paused_at = None
        for key, job in sorted(self._jobs.items(), key=lambda pair: pair[1].deadline):
            self._arm(key, job)

    def close(self):
        self._closed = True
        self._disarm()
        self._jobs.clear()
