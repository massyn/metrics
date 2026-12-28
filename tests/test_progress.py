"""Where each collector is up to, from the run log."""

from __future__ import annotations

from pathlib import Path

from web.admin.progress import DONE, QUEUED, RUNNING, run_state


def test_a_collector_is_running_only_while_a_table_of_it_is(tmp_path: Path) -> None:
    log = tmp_path / "run.log"
    assert run_state(log, "okta") == QUEUED
    lines = ["12:00:00 INFO Collecting 3 source(s) with --thread 2: github, okta, wiz"]

    def state(key: str, line: str) -> str:
        lines.append(f"12:00:01 {line}")
        log.write_text("\n".join(lines), encoding="utf-8")
        return run_state(log, key)

    assert state("okta", "INFO github.members: collecting") == QUEUED
    assert state("okta", "INFO okta.users: collecting") == RUNNING
    assert state("okta", "INFO okta.users: 882 record(s) written to x in 3.0s") == DONE
    assert state("okta", "INFO okta.devices: collecting") == RUNNING
    assert state("okta", "ERROR okta.devices: failed after 1.0s: denied") == DONE
    assert state("wiz", "ERROR wiz: skipped: no credentials") == DONE
    # not part of this run
    assert run_state(log, "duo") == DONE
