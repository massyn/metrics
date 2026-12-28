"""Where each collector is up to in the run that is going, read from its log."""

from __future__ import annotations

import re
from pathlib import Path

QUEUED, RUNNING, DONE = "Queued", "Running", ""

# posture names the sources it is about to collect, then works on a few at a time
PLAN = re.compile(r" INFO Collecting \d+ source\(s\).*: (.+)$")
# one source's tables are collected one after another
TABLE = re.compile(
    r" (?:INFO|ERROR) (\w+)(?:\.\w+)?: "
    r"(collecting$|\d+ record\(s\) written|failed after|skipped|unhandled error)"
)


def run_state(log: Path, key: str) -> str:
    """QUEUED until the collector starts, RUNNING while a table of it is being
    collected, then DONE. A collector the run leaves out is DONE too."""
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return QUEUED
    state = QUEUED
    for line in lines:
        if planned := PLAN.search(line):
            if key not in planned[1].split(", "):
                return DONE
        elif (table := TABLE.search(line)) and table[1] == key:
            state = RUNNING if table[2] == "collecting" else DONE
    return state
