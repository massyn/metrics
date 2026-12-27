"""A collector's health, judged by the age of the parquet file of each of its tables.

Age can't say why a table is old: posturecollect leaves the old file in place when a table
fails, and also when it returns no records.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from env_store import EnvStore
from web.config import REPO_ROOT

FRESH, STALE, NEVER, EXCLUDED, NOT_INCLUDED, ALL_EXCLUDED = (
    "Fresh",
    "Stale",
    "Never collected",
    "Excluded",
    "Not included",
    "All excluded",
)


@dataclass(frozen=True)
class Table:
    name: str  # posture's resource name
    status: str
    age: str  # empty when there is no file

    @property
    def excluded(self) -> bool:
        return self.status == EXCLUDED


def split_list(value: str) -> list[str]:
    """A POSTURE_EXCLUDE style list: commas, spaces or both, as posture reads it."""
    return [item for item in re.split(r"[,\s]+", value) if item]


def names(entries: list[str], source: str, table: str) -> bool:
    """Whether a list names the table, either on its own or by its whole source."""
    return source in entries or f"{source}.{table}" in entries


def describe_age(seconds: float) -> str:
    for length, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        count = int(seconds // length)
        if count:
            return f"{count} {unit}{'s' if count != 1 else ''}"
    return "under a minute"


def output_folder(saved: dict[str, str]) -> Path:
    # where posturecollect writes, from the same file it reads
    return REPO_ROOT / (saved.get("POSTURE_OUTPUT") or "data/source")


def collected_at(output: Path) -> float:
    """When the data was last collected, judged by the files: 0 if there are none.

    The median, so that one collector run on its own doesn't make everything look new,
    and a table that is excluded or no longer collected doesn't make it look old.
    """
    times = [path.stat().st_mtime for path in output.glob("*.parquet")]
    return median(times) if times else 0


def table_path(output: Path, source: str, resource: str) -> Path:
    return output / f"{source}_{resource}.parquet"


def table_states(
    source: str,
    resources: tuple[str, ...],
    saved: Mapping[str, str],
    output: Path,
    stale_hours: float,
) -> list[Table]:
    """Each of a source's tables, with the age of its file in the output folder."""
    excluded = split_list(saved.get("POSTURE_EXCLUDE", ""))
    include = split_list(saved.get("POSTURE_INCLUDE", ""))
    also = split_list(saved.get("POSTURE_ALSO", ""))
    now = time.time()
    tables = []
    for resource in resources:
        path = table_path(output, source, resource)
        seconds = max(now - path.stat().st_mtime, 0) if path.is_file() else None
        if names(excluded, source, resource):
            status = EXCLUDED
        elif include and not names(include + also, source, resource):
            status = NOT_INCLUDED
        elif seconds is None:
            status = NEVER
        else:
            status = STALE if seconds > stale_hours * 3600 else FRESH
        age = "" if seconds is None else describe_age(seconds)
        tables.append(Table(resource, status, age))
    return tables


def rollup(tables: list[Table]) -> str:
    """The worst status among the tables that are collected."""
    found = {t.status for t in tables}
    for status in (NEVER, STALE, FRESH):
        if status in found:
            return status
    return ALL_EXCLUDED if found == {EXCLUDED} else NOT_INCLUDED


def save_exclusions(
    store: EnvStore, source: str, resources: tuple[str, ...], excluded: set[str]
) -> None:
    """Set which of one source's tables are in POSTURE_EXCLUDE, leaving every other entry.

    Only names in posture's catalogue are added: posturecollect stops on one it doesn't know.
    """
    ours = {source} | {f"{source}.{resource}" for resource in resources}
    entries = [
        entry
        for entry in split_list(store.read("POSTURE_EXCLUDE") or "")
        if entry not in ours
    ]
    entries += [f"{source}.{r}" for r in resources if r in excluded]
    if entries:
        store.write("POSTURE_EXCLUDE", ",".join(entries))
    else:
        store.delete("POSTURE_EXCLUDE")
