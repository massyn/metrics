"""Queue collect.py runs inside the dashboard: daily, for a new collector, or on demand."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from collect import REPO_ROOT, read_state

logger = logging.getLogger(__name__)

ALL = ""  # a run of every configured source
METRICS = ":metrics"  # the metrics alone; no source can have this name
DAY = 86400  # Unix time has no offset, so time // DAY changes at midnight UTC
# a run that dies before recording itself must not be started again straight away
RETRY_AFTER = 3600
CHECK_EVERY = 60


class Worker:
    """One thread taking runs off a queue, so two never overlap."""

    def __init__(
        self,
        env_file: Path,
        run_path: Path,
        has_collectors: Callable[[], bool],
        collected_at: Callable[[], float] = lambda: 0,
    ) -> None:
        self.env_file = env_file
        self.run_path = run_path
        self.has_collectors = has_collectors
        self.collected_at = collected_at
        self.shell_env: Mapping[str, str] = {}
        self.queued: list[str] = []
        self.running: str | None = None
        self._last_daily = 0.0
        self._changed = threading.Condition()

    def queue(self, source: str = ALL) -> None:
        with self._changed:
            if source in self.queued or ALL in self.queued:
                return
            if source == METRICS and self.queued:
                return  # every collection ends by running the metrics
            if source == ALL:
                self.queued.clear()  # a full run covers them
            self.queued.append(source)
            self._changed.notify()

    def is_due(self, now: float) -> bool:
        """Whether today's run (by the UTC date) should be queued."""
        today = now // DAY
        # yesterday's attempt must not hold back the run at midnight
        tried = self._last_daily // DAY == today
        if self.running == ALL or (tried and now - self._last_daily < RETRY_AFTER):
            return False
        # the files count too: posturecollect may have been run some other way
        recorded = read_state(self.run_path).get("last_full_run", 0)
        last = max(recorded, self.collected_at())
        return last // DAY < today and self.has_collectors()

    def start(self, shell_env: Mapping[str, str]) -> None:
        """shell_env is the environment from before .env was loaded, so that each run
        reads the file as it is then."""
        self.shell_env = shell_env
        threading.Thread(target=self._loop, name="collect", daemon=True).start()

    def _next(self) -> str:
        with self._changed:
            while True:
                now = time.time()
                if self.is_due(now):
                    self._last_daily = now
                    self.queue(ALL)
                if self.queued:
                    self.running = self.queued.pop(0)
                    return self.running
                self._changed.wait(CHECK_EVERY)

    def _loop(self) -> None:
        while True:
            try:
                self.run(self._next())
            except Exception:  # the thread must outlive a bad run
                logger.exception("The collection worker failed")
                time.sleep(CHECK_EVERY)
            finally:
                self.running = None

    def run(self, source: str) -> None:
        command = [
            sys.executable,
            str(REPO_ROOT / "collect.py"),
            "--env-file",
            str(self.env_file),
        ]
        if source == METRICS:
            command.append("--metrics-only")
        elif source:
            command += ["--include", source]
        logger.info("Running %s", source or "everything")
        done = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env=dict(self.shell_env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if done.returncode:
            logger.warning("Run finished with errors: %s", done.stderr.strip()[-2000:])
        else:
            logger.info("Run finished")
