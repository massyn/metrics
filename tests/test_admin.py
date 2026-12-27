"""The admin pages: saved secrets are never shown, and .env is edited without damage."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd
import pytest
from dotenv import dotenv_values
from flask import Flask, flash, render_template
from flask.testing import FlaskClient

from env_store import EnvStore
from web import create_app
from web.admin.health import rollup, table_states
from web.admin.sources import get_source
from web.config import Config


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text("# keep me\nOTHER=1\n", encoding="utf-8")
    return path


def config(env_file: Path) -> Config:
    """The dashboard's settings, as from a shell that asked for the debugger on every address."""
    return Config(
        RESULTS_PATH=env_file.parent,
        PAGE_SIZE=50,
        SECRET_KEY="test",
        HOST="0.0.0.0",
        PORT=5000,
        DEBUG=True,
        ENV_FILE=env_file,
        RUN_PATH=env_file.parent / "run",
    )


def admin_app(env_file: Path) -> Flask:
    return create_app(config(env_file).with_admin())


@pytest.fixture
def client(env_file: Path) -> FlaskClient:
    app = admin_app(env_file)
    app.config["WTF_CSRF_ENABLED"] = False
    return app.test_client()


@pytest.mark.parametrize(
    "value",
    [
        "plain",
        "it's",
        'say "hi"',
        r"a\b\\c",
        "trailing\\",
        "a # b",
        "$HOME =x",
        " pad ",
    ],
)
def test_a_written_value_reads_back_unchanged(env_file: Path, value: str) -> None:
    store = EnvStore(env_file)
    store.write("TOKEN", value)
    store.write("TOKEN", value)
    assert store.read("TOKEN") == value
    # posture loads the file with python-dotenv, so that is what has to agree
    assert dotenv_values(env_file)["TOKEN"] == value
    assert env_file.read_text(encoding="utf-8").startswith("# keep me\nOTHER=1\n")


@pytest.mark.parametrize("value", ["a\nINJECTED=1", "pa${HOME}ss"])
def test_values_that_would_not_read_back_are_refused(
    env_file: Path, value: str
) -> None:
    before = env_file.read_bytes()
    with pytest.raises(ValueError):
        EnvStore(env_file).write("TOKEN", value)
    assert env_file.read_bytes() == before


def test_secrets_are_saved_but_never_shown(client: FlaskClient, env_file: Path) -> None:
    form = {
        "AIKIDO_CLIENT_ID": "visible-id",
        "AIKIDO_SECRET_KEY": "hunter2-secret",
        "UNRELATED": "not this source's",
    }
    page = client.post("/admin/source/aikido", data=form, follow_redirects=True)

    assert page.status_code == 200
    assert "visible-id" in page.text
    assert "hunter2-secret" not in page.text
    saved = dotenv_values(env_file)
    assert saved["AIKIDO_SECRET_KEY"] == "hunter2-secret"
    assert "UNRELATED" not in saved
    source = get_source(EnvStore(env_file), "aikido")
    assert source is not None and source.status == "Configured"


def test_a_blank_box_keeps_the_secret_and_remove_deletes_it(
    client: FlaskClient, env_file: Path
) -> None:
    EnvStore(env_file).write("AIKIDO_SECRET_KEY", "old")
    client.post("/admin/source/aikido", data={"AIKIDO_SECRET_KEY": ""})
    assert dotenv_values(env_file)["AIKIDO_SECRET_KEY"] == "old"

    client.post("/admin/source/aikido/remove/AIKIDO_SECRET_KEY")
    assert "AIKIDO_SECRET_KEY" not in dotenv_values(env_file)


def test_removing_a_collector_deletes_only_its_settings(
    client: FlaskClient, env_file: Path
) -> None:
    store = EnvStore(env_file)
    store.write("AIKIDO_CLIENT_ID", "id")
    store.write("AIKIDO_SECRET_KEY", "secret")
    assert "Aikido Security" in client.get("/admin/").text

    client.post("/admin/source/aikido/remove")
    assert dotenv_values(env_file) == {"OTHER": "1"}
    assert "No collectors configured yet" in client.get("/admin/").text


def test_only_a_sources_own_settings_can_be_removed(
    client: FlaskClient, env_file: Path
) -> None:
    assert client.post("/admin/source/aikido/remove/OTHER").status_code == 404
    assert dotenv_values(env_file)["OTHER"] == "1"


def test_other_host_names_and_missing_csrf_tokens_are_refused(env_file: Path) -> None:
    client = admin_app(env_file).test_client()
    assert client.get("/admin/", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/admin/source/aikido", data={}).status_code == 400


def test_the_shared_layout_escapes_what_it_shows(env_file: Path) -> None:
    app = admin_app(env_file)
    with app.test_request_context():
        flash("<script>alert(1)</script>")
        page = render_template("base.html.j2")
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_without_the_flag_there_are_no_admin_pages(env_file: Path) -> None:
    client = create_app(config(env_file)).test_client()
    assert client.get("/admin/").status_code == 404
    assert client.get("/admin/source/aikido").status_code == 404
    assert "/admin/" not in client.get("/").text


def test_admin_mode_serves_only_this_machine_without_the_debugger(
    env_file: Path,
) -> None:
    locked = config(env_file).with_admin()
    assert (locked.HOST, locked.DEBUG, locked.ADMIN) == ("127.0.0.1", False, True)
    assert not admin_app(env_file).debug


def write_table(folder: Path, name: str, hours_old: float) -> None:
    path = folder / f"{name}.parquet"
    path.write_bytes(b"")
    modified = time.time() - hours_old * 3600
    os.utime(path, (modified, modified))


def test_the_worst_collected_table_sets_the_health(tmp_path: Path) -> None:
    write_table(tmp_path, "okta_users", 1)
    write_table(tmp_path, "okta_devices", 50)
    resources = ("users", "devices", "user_roles")

    def health(exclude: str) -> tuple[list[str], str]:
        saved = {"POSTURE_EXCLUDE": exclude}
        tables = table_states("okta", resources, saved, tmp_path, 26)
        return [t.status for t in tables], rollup(tables)

    assert health("") == (["Fresh", "Stale", "Never collected"], "Never collected")
    assert health("okta.user_roles,kandji.vulnerabilities") == (
        ["Fresh", "Stale", "Excluded"],
        "Stale",
    )
    assert health("okta.user_roles okta.devices\n")[1] == "Fresh"
    assert health("okta")[1] == "All excluded"


def test_excluding_tables_keeps_other_sources_entries(
    client: FlaskClient, env_file: Path
) -> None:
    EnvStore(env_file).write("POSTURE_EXCLUDE", "okta.user_roles,teams.team_members")
    page = " ".join(client.get("/admin/source/okta?tab=tables").text.split())
    assert 'value="users" id="collect-users" checked' in page
    assert 'value="user_roles" id="collect-user_roles" >' in page

    okta = get_source(EnvStore(env_file), "okta")
    assert okta is not None
    ticked = [r for r in okta.resources if r != "users"]
    # a name posture doesn't know would stop posturecollect, so it isn't written
    client.post("/admin/source/okta/tables", data={"collect": [*ticked, "nonsense"]})
    assert dotenv_values(env_file)["POSTURE_EXCLUDE"] == (
        "teams.team_members,okta.users"
    )

    client.post("/admin/source/okta/tables", data={"collect": list(okta.resources)})
    assert dotenv_values(env_file)["POSTURE_EXCLUDE"] == "teams.team_members"


def test_a_table_can_be_paged_through(
    client: FlaskClient, env_file: Path, tmp_path: Path
) -> None:
    pd.DataFrame(
        {
            "login": [f"user{n:03d}" for n in range(120)],
            "seen": pd.Timestamp("2026-01-02T03:04:05Z"),
            "note": ["<b>x</b>"] * 120,
        }
    ).to_parquet(tmp_path / "okta_users.parquet", row_group_size=40)
    EnvStore(env_file).write("POSTURE_OUTPUT", tmp_path.as_posix())

    page = client.get("/admin/source/okta/table/users?page=2").text
    assert "user050" in page and "user099" in page
    assert "user049" not in page and "user100" not in page
    assert "Page 2 of 3" in page and "2026-01-02 03:04:05+00:00" in page
    assert "<b>x</b>" not in page
    # past the end shows the last page
    assert "user119" in client.get("/admin/source/okta/table/users?page=99").text

    assert client.get("/admin/source/okta/table/devices").status_code == 404
    assert client.get("/admin/source/okta/table/..%2F.env").status_code == 404


def test_completing_a_collectors_credentials_queues_it(env_file: Path) -> None:
    app = admin_app(env_file)
    app.config["WTF_CSRF_ENABLED"] = False
    client, worker = app.test_client(), app.extensions["worker"]

    client.post("/admin/source/aikido", data={"AIKIDO_CLIENT_ID": "id"})
    assert worker.queued == []
    client.post("/admin/source/aikido", data={"AIKIDO_SECRET_KEY": "secret"})
    assert worker.queued == ["aikido"]
    assert "Queued" in client.get("/admin/").text

    client.post("/admin/run")
    assert worker.queued == [""]
    assert client.get("/admin/run").status_code == 200
