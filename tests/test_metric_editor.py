"""The metric editor: what it overwrites, and what its queries can't reach."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from definitions import parse_definition
from env_store import EnvStore
from runner import QueryError
from web import create_app
from web.admin.metric_run import preview
from web.admin.worker import METRICS
from web.config import Config

METRIC = """---
metric_id: m
title: Accounts
domain: Identity
type: control
description: |
  First line
  second line.
slo: [0.90, 1.0]
weight: 0.8
tags: [okta]
---
SELECT login AS resource_id, ok AS compliance, login AS detail FROM src_okta_users
"""


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "source"
    folder.mkdir()
    pd.DataFrame({"login": ["a", "b", "c", "d"], "ok": [1, 1, 1, 0]}).to_parquet(
        folder / "okta_users.parquet"
    )
    return folder


def test_a_preview_scores_every_row(data: Path) -> None:
    result = preview(parse_definition(METRIC, "m.sql").query, data, ())
    assert (result.passed, result.total) == (3, 4)
    assert result.rows[3] == ["d", "0", "d"]


@pytest.mark.parametrize(
    "query",
    [
        "SELECT content AS resource_id, 1 AS compliance, 1 AS detail FROM read_text('{secret}')",
        "SELECT *, 1 AS compliance FROM '{secret}'",
        "SELECT getenv('PATH') AS resource_id, 1 AS compliance, 1 AS detail",
        "COPY (SELECT 1) TO '{secret}'",
        "SET enable_external_access = true; SELECT 1",
        "ATTACH '{secret}' AS other",
    ],
)
def test_a_query_can_only_read_the_collected_tables(
    data: Path, tmp_path: Path, query: str
) -> None:
    secret = tmp_path / "secrets.csv"
    secret.write_text("TOKEN\nhunter2\n", encoding="utf-8")
    with pytest.raises(QueryError) as raised:
        preview(query.format(secret=secret.as_posix()), data, ())
    assert "hunter2" not in str(raised.value)
    assert secret.read_text(encoding="utf-8") == "TOKEN\nhunter2\n"


def test_saving_overwrites_only_what_changed(data: Path, tmp_path: Path) -> None:
    folder = tmp_path / "metrics"
    folder.mkdir()
    path = folder / "m.sql"
    path.write_text(METRIC, encoding="utf-8", newline="\n")
    env_file = tmp_path / ".env"
    EnvStore(env_file).write("POSTURE_OUTPUT", data.as_posix())
    app = create_app(
        Config(
            RESULTS_PATH=tmp_path,
            PAGE_SIZE=50,
            SECRET_KEY="test",
            HOST="127.0.0.1",
            PORT=5000,
            DEBUG=False,
            ENV_FILE=env_file,
            RUN_PATH=tmp_path / "run",
            METRICS_PATH=folder,
        ).with_admin()
    )
    app.config["WTF_CSRF_ENABLED"] = False
    client = app.test_client()
    assert "Accounts" in client.get("/admin/metrics/").text
    assert "Run metrics" in client.get("/admin/metrics/").text
    assert 'data-state="In error"' not in client.get("/admin/metrics/").text
    (tmp_path / "errors.json").write_text('{"m.sql": "boom"}', encoding="utf-8")
    assert 'data-state="In error"' in client.get("/admin/metrics/").text
    assert client.post("/admin/run/metrics").status_code == 302
    assert app.extensions["worker"].queued == [METRICS]
    assert "src_okta_users" in client.get("/admin/metrics/m?tab=sql").text

    form = {
        "title": "Accounts",
        "domain": "Identity",
        "type": "control",
        "description": "First line\r\nsecond line.",
        "slo_min": "90.0",
        "slo": "100.0",
        "weight": "0.8",
        "tags": "okta",
        "query": parse_definition(METRIC, "m.sql").query,
        "active": "1",
    }
    client.post("/admin/metrics/m", data=form)
    assert path.read_text(encoding="utf-8") == METRIC

    client.post("/admin/metrics/m", data=form | {"slo_min": "80", "active": ""})
    saved = parse_definition(path.read_text(encoding="utf-8"), "m.sql")
    assert (saved.slo_min, saved.active) == (0.8, False)
    assert "description: |\n  First line\n" in path.read_text(encoding="utf-8")

    # a file that wouldn't load is not written
    before = path.read_text(encoding="utf-8")
    client.post("/admin/metrics/m", data=form | {"weight": "heavy"})
    assert path.read_text(encoding="utf-8") == before

    sent = {"query": saved.query, "params": ""}
    assert client.post("/admin/metrics/m/run", json=sent).json["total"] == 4
    assert client.post("/admin/metrics/nope/run", json=sent).status_code == 404
