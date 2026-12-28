"""Admin pages, under /admin: the list of collectors and one collector's settings."""

from __future__ import annotations

import logging
from datetime import datetime

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.wrappers import Response

from collect import LOG_NAME, read_state
from env_store import EnvStore
from web.admin.browse import read_page
from web.admin.health import (
    FRESH,
    Table,
    output_folder,
    rollup,
    save_exclusions,
    table_path,
    table_states,
)
from web.admin.progress import DONE, QUEUED, run_state
from web.admin.sources import (
    CONFIGURED,
    INCOMPLETE_STATUSES,
    Source,
    get_source,
    is_collected,
    list_sources,
    save_source,
)
from web.admin.worker import ALL, METRICS, Worker

logger = logging.getLogger(__name__)

bp = Blueprint("admin", __name__, url_prefix="/admin")
LOG_LIMIT = 200_000  # bytes of the end of the log that are shown


@bp.after_request
def no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


def env_store() -> EnvStore:
    return current_app.extensions["env_store"]


def worker() -> Worker:
    return current_app.extensions["worker"]


def activity(key: str) -> str:
    """What the worker is doing about a source: "Running", "Queued" or nothing."""
    if worker().running in (key, ALL):
        state = run_state(current_app.config["RUN_PATH"] / LOG_NAME, key)
        if state != DONE:
            return state
    queued = worker().queued
    return QUEUED if key in queued or ALL in queued else ""


def find_source(key: str) -> Source:
    source = get_source(env_store(), key)
    if source is None:
        abort(404)
    return source


def tables_of(source: Source, saved: dict[str, str]) -> list[Table]:
    output = output_folder(saved)
    hours = current_app.config["STALE_HOURS"]
    return table_states(source.key, source.resources, saved, output, hours)


@bp.get("/")
def sources() -> str:
    """The collectors in use, with the health of each one's data."""
    saved = env_store().read_all()
    rows = []
    for source in list_sources(env_store()):
        if not is_collected(source, saved):
            continue
        tables = tables_of(source, saved)
        status = source.status
        if status not in INCOMPLETE_STATUSES:
            status = rollup(tables)
        collected = [t for t in tables if t.status not in ("Excluded", "Not included")]
        fresh = sum(t.status == FRESH for t in collected)
        rows.append((source, status, fresh, len(collected), activity(source.key)))
    return render_template("admin/sources.html", rows=rows, busy=busy())


def busy() -> bool:
    return worker().running is not None or bool(worker().queued)


@bp.get("/run")
def last_run() -> str:
    """The log of the run that is going, or of the last one."""
    folder = current_app.config["RUN_PATH"]
    log = folder / LOG_NAME
    output = ""
    if log.is_file():
        with log.open("rb") as handle:
            handle.seek(max(log.stat().st_size - LOG_LIMIT, 0))
            output = handle.read().decode("utf-8", errors="replace")
    state = read_state(folder)
    finished = state.get("finished")
    return render_template(
        "admin/run.html",
        output=output,
        finished=datetime.fromtimestamp(finished) if finished else None,
        failed=bool(state.get("status")),
        busy=busy(),
    )


@bp.post("/run")
def run_all() -> Response:
    worker().queue(ALL)
    flash("Queued a run of every collector.", "success")
    return redirect(url_for(".last_run"))


@bp.post("/run/metrics")
def run_metrics() -> Response:
    worker().queue(METRICS)
    flash("Queued a run of the metrics.", "success")
    return redirect(url_for(".last_run"))


@bp.post("/source/<key>/run")
def run_one(key: str) -> Response:
    found = find_source(key)
    worker().queue(found.key)
    flash(f"Queued {found.title}.", "success")
    return redirect(url_for(".source", key=key, tab="tables"))


@bp.get("/add")
def add() -> str:
    """Every source posture has, to pick one to set up."""
    found = sorted(list_sources(env_store()), key=lambda s: s.title.lower())
    return render_template("admin/add.html", sources=found)


@bp.get("/source/<key>")
def source(key: str) -> str:
    found = find_source(key)
    # tables first, but a collector with nothing saved yet needs its credentials entered
    saved_any = any(f.is_set for f in found.fields)
    tab = request.args.get("tab") or ("tables" if saved_any else "credentials")
    if not found.fields:
        tab = "tables"
    return render_template(
        "admin/source.html",
        source=found,
        tables=tables_of(found, env_store().read_all()),
        tab=tab,
        collected=is_collected(found, env_store().read_all()),
        activity=activity(found.key),
        busy=False,
    )


@bp.get("/source/<key>/table/<name>")
def table(key: str, name: str) -> str | Response:
    """Page through a table's rows."""
    found = find_source(key)
    # only a name from the catalogue ever becomes part of a path
    if name not in found.resources:
        abort(404)
    path = table_path(output_folder(env_store().read_all()), key, name)
    if not path.is_file():
        abort(404)
    number = request.args.get("page", 1, type=int)
    try:
        rows = read_page(path, number, current_app.config["PAGE_SIZE"])
    except (OSError, ValueError) as exc:  # pyarrow's errors are one or the other
        logger.exception("Could not read %s", path)
        flash(f"Could not read {path.name}: {exc}", "danger")
        return redirect(url_for(".source", key=key, tab="tables"))
    return render_template("admin/table.html", source=found, name=name, data=rows)


@bp.post("/source/<key>/tables")
def save_tables(key: str) -> Response:
    found = find_source(key)
    # the form sends what is ticked, and the rest of the tables are excluded
    excluded = set(found.resources) - set(request.form.getlist("collect"))
    try:
        save_exclusions(env_store(), found.key, found.resources, excluded)
    except (ValueError, OSError) as exc:
        logger.exception("Could not save the tables of %s", found.title)
        flash(f"Not saved: {exc}", "danger")
    else:
        logger.info("Saved the tables of %s", found.title)
        flash("Saved the tables to collect.", "success")
    return redirect(url_for(".source", key=key, tab="tables"))


@bp.post("/source/<key>")
def save(key: str) -> Response:
    found = find_source(key)
    try:
        written = save_source(env_store(), found, request.form)
    except (ValueError, OSError) as exc:
        # the message names the setting, never its value
        logger.exception("Could not save the settings for %s", found.title)
        flash(f"Not saved: {exc}", "danger")
    else:
        if written:
            logger.info("Saved %s", ", ".join(written))
            flash(f"Saved {', '.join(written)}.", "success")
            # new or changed credentials: collect now rather than wait a day
            if find_source(key).status == CONFIGURED:
                worker().queue(found.key)
                flash(f"Queued {found.title} for collection.", "info")
        else:
            flash("Nothing to save.", "info")
    return redirect(url_for(".source", key=key, tab="credentials"))


@bp.post("/source/<key>/remove/<name>")
def remove(key: str, name: str) -> Response:
    field = next((f for f in find_source(key).fields if f.name == name), None)
    if field is None:
        abort(404)
    name = field.name
    try:
        env_store().delete(name)
    except OSError as exc:
        logger.exception("Could not remove %s", name)
        flash(f"Not removed: {exc}", "danger")
    else:
        logger.info("Removed %s", name)
        flash(f"Removed {name}.", "success")
    return redirect(url_for(".source", key=key, tab="credentials"))


@bp.post("/source/<key>/remove")
def remove_all(key: str) -> Response:
    found = find_source(key)
    try:
        for field in found.fields:
            env_store().delete(field.name)
    except OSError as exc:
        logger.exception("Could not remove the settings for %s", found.title)
        flash(f"Not removed: {exc}", "danger")
        return redirect(url_for(".source", key=key, tab="credentials"))
    logger.info("Removed the settings for %s", found.title)
    flash(f"Removed {found.title}.", "success")
    return redirect(url_for(".sources"))
