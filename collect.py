"""Collect with posturecollect, then run the metrics. One run at a time.

python collect.py                   every configured source
python collect.py --include okta    one source, or source.table (may be repeated)
python collect.py --metrics-only    run the metrics on what is already collected

The dashboard's admin pages, run.sh and a task scheduler all run this.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from env_store import EnvStore

logger = logging.getLogger("collect")

REPO_ROOT = Path(__file__).resolve().parent
RUN_PATH = REPO_ROOT / "data" / "collect"
LOG_NAME, STATE_NAME, LOCK_NAME = "run.log", "state.json", "run.lock"


def source_name(text: str) -> str:
    """A source or source.table, so nothing else reaches posture's command line."""
    if not re.fullmatch(r"\w+(\.\w+)?", text):
        raise argparse.ArgumentTypeError(f"not a source or source.table: {text!r}")
    return text


def commands(
    env_file: Path, include: list[str], metrics_only: bool = False
) -> list[list[str]]:
    metrics = [sys.executable, str(REPO_ROOT / "metrics.py")]
    if metrics_only:
        return [metrics]
    collect = [sys.executable, "-m", "posture.cli"]
    if env_file.is_file():
        collect += ["--env", str(env_file)]
    if include:
        collect += ["--include", *include]
    return [collect, metrics]


def child_env(
    env_file: Path, include: list[str], shell: Mapping[str, str]
) -> dict[str, str]:
    """The settings as they are in the file now, under anything set in the shell."""
    env = {**EnvStore(env_file).read_all(), **shell, "PYTHONIOENCODING": "utf-8"}
    if include:
        # otherwise posture adds these to the sources that were asked for
        env["POSTURE_ALSO"] = ""
    return env


def _try_lock(handle: IO[str]) -> bool:
    """An operating system lock, so it is released even if the run is killed."""
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


@contextmanager
def run_lock(folder: Path, poll: float = 5) -> Iterator[None]:
    """Wait for any other run to finish."""
    with (folder / LOCK_NAME).open("a+", encoding="utf-8") as handle:
        if not _try_lock(handle):
            logger.info("Another run is going: waiting for it to finish")
            while not _try_lock(handle):
                time.sleep(poll)
        yield


def read_state(folder: Path) -> dict:
    """When the last run finished and how it went. Empty before the first run."""
    try:
        return json.loads((folder / STATE_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.exception("Could not read %s", folder / STATE_NAME)
        return {}


def run(
    env_file: Path,
    include: list[str],
    shell: Mapping[str, str],
    folder: Path = RUN_PATH,
    metrics_only: bool = False,
) -> int:
    """Collect, then run the metrics even if a source failed. 1 if either step did."""
    folder.mkdir(parents=True, exist_ok=True)
    with run_lock(folder):
        env = child_env(env_file, include, shell)
        status = 0
        with (folder / LOG_NAME).open("w", encoding="utf-8") as log:
            for command in commands(env_file, include, metrics_only):
                with subprocess.Popen(
                    command,
                    cwd=REPO_ROOT,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                ) as process:
                    for line in process.stdout or []:
                        log.write(line)
                        log.flush()
                        sys.stdout.write(line)
                status = 1 if process.returncode else status
        state = read_state(folder)
        state |= {"finished": time.time(), "status": status, "include": include}
        if not include and not metrics_only:
            state["last_full_run"] = state["finished"]
        (folder / STATE_NAME).write_text(json.dumps(state), encoding="utf-8")
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect, then run the metrics.")
    parser.add_argument(
        "--include",
        action="append",
        type=source_name,
        default=[],
        help="only collect this source or source.table (may be repeated)",
    )
    parser.add_argument(
        "--metrics-only", action="store_true", help="run the metrics without collecting"
    )
    parser.add_argument("--env-file", type=Path, default=REPO_ROOT / ".env")
    parser.add_argument("--run-dir", type=Path, default=RUN_PATH)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # a Windows console can't print every character a scanner returns
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    return run(
        args.env_file.resolve(),
        args.include,
        os.environ,
        args.run_dir,
        args.metrics_only,
    )


if __name__ == "__main__":
    sys.exit(main())
