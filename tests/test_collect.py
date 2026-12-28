"""Runs: what settings they get, what they record, and when they are queued."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pytest

import collect
from web.admin.health import collected_at
from web.admin.worker import ALL, METRICS, Worker


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text("TOKEN=from-file\nPOSTURE_ALSO=cve_db\n", encoding="utf-8")
    return path


def steps(*codes: str):
    return lambda *_: [[sys.executable, "-c", code] for code in codes]


def test_the_metrics_run_after_a_failed_collection_with_current_settings(
    env_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    show = "import os; print(os.environ['TOKEN'], repr(os.environ['POSTURE_ALSO']))"
    monkeypatch.setattr(collect, "commands", steps("raise SystemExit(1)", show))
    folder = tmp_path / "run"

    assert collect.run(env_file, [], {}, folder) == 1
    log = (folder / collect.LOG_NAME).read_text(encoding="utf-8")
    assert log.strip() == "from-file 'cve_db'"
    full = collect.read_state(folder)["last_full_run"]

    # the shell wins over the file, and one source's run doesn't bring the others
    monkeypatch.setattr(collect, "commands", steps(show))
    assert collect.run(env_file, ["okta"], {"TOKEN": "shell"}, folder) == 0
    log = (folder / collect.LOG_NAME).read_text(encoding="utf-8")
    assert log.strip() == "shell ''"
    assert collect.read_state(folder)["last_full_run"] == full


def test_a_metrics_run_collects_nothing_and_is_not_a_full_run(
    env_file: Path, tmp_path: Path
) -> None:
    only = collect.commands(env_file, metrics_only=True)
    assert [Path(c[-1]).name for c in only] == ["metrics.py"]
    worker = Worker(env_file, tmp_path, lambda: True)
    worker.queue(METRICS)
    worker.queue("okta")
    worker.queue(METRICS)
    assert worker.queued == [METRICS, "okta"]


def test_what_is_asked_for_goes_to_posture_in_its_environment(env_file: Path) -> None:
    env = collect.child_env(env_file, ["okta", "teams.teams"], {})
    assert env["POSTURE_INCLUDE"] == "okta,teams.teams"
    assert "--include" not in collect.commands(env_file)[0]


def test_only_a_source_or_table_can_be_asked_for() -> None:
    assert collect.source_name("okta.user_roles") == "okta.user_roles"
    for text in ("--env", "okta users", "a.b.c"):
        with pytest.raises(argparse.ArgumentTypeError):
            collect.source_name(text)


def test_a_second_run_cannot_take_the_lock(tmp_path: Path) -> None:
    path = tmp_path / collect.LOCK_NAME
    with collect.run_lock(tmp_path), path.open("a+", encoding="utf-8") as other:
        assert not collect._try_lock(other)


def test_the_queue_has_no_duplicates_and_a_full_run_covers_the_rest(
    tmp_path: Path,
) -> None:
    worker = Worker(tmp_path / ".env", tmp_path, lambda: True)
    for source in ("okta", "aikido", "okta"):
        worker.queue(source)
    assert worker.queued == ["okta", "aikido"]
    worker.queue(ALL)
    worker.queue("duo")
    assert worker.queued == [ALL]


def test_the_daily_run_is_due_after_midnight_utc(tmp_path: Path) -> None:
    worker = Worker(tmp_path / ".env", tmp_path, lambda: True)
    midnight = 20_000 * 86400
    assert worker.is_due(midnight)
    state = tmp_path / collect.STATE_NAME
    # late yesterday, so only minutes old
    state.write_text(f'{{"last_full_run": {midnight - 600}}}', encoding="utf-8")
    assert worker.is_due(midnight + 1)
    state.write_text(f'{{"last_full_run": {midnight + 600}}}', encoding="utf-8")
    assert not worker.is_due(midnight + 86399)
    assert worker.is_due(midnight + 86400)
    worker.has_collectors = lambda: False
    assert not worker.is_due(midnight + 86400)


def test_a_failed_attempt_is_retried_hourly_but_not_past_midnight(
    tmp_path: Path,
) -> None:
    worker = Worker(tmp_path / ".env", tmp_path, lambda: True)
    midnight = 20_000 * 86400
    worker._last_daily = midnight - 60
    assert not worker.is_due(midnight - 1)
    assert worker.is_due(midnight)
    worker._last_daily = midnight
    assert not worker.is_due(midnight + 3599)
    assert worker.is_due(midnight + 3600)


def test_files_from_today_mean_nothing_is_due(tmp_path: Path) -> None:
    midnight = 20_000 * 86400
    for name, at in (("a_x", 600), ("b_x", 900), ("c_x", -9 * 86400)):
        path = tmp_path / f"{name}.parquet"
        path.touch()
        os.utime(path, (midnight + at, midnight + at))
    # no run has been recorded, but the data is from today
    worker = Worker(
        tmp_path / ".env", tmp_path, lambda: True, lambda: collected_at(tmp_path)
    )
    assert not worker.is_due(midnight + 3600)
    assert worker.is_due(midnight + 86400)
