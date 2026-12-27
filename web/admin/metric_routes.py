"""List and edit the metrics. Only registered when the dashboard is started with --admin."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd
import yaml
from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from definitions import DefinitionError, MetricDefinition
from runner import QueryError, SourceMissing, resolve_sources
from web.admin.health import output_folder
from web.admin.metric_files import metric_paths, read_metric, save_metric
from web.admin.metric_run import preview, table_columns

logger = logging.getLogger(__name__)

bp = Blueprint("metric_admin", __name__, url_prefix="/admin/metrics")


@bp.after_request
def no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


def data_folder() -> Path:
    return output_folder(current_app.extensions["env_store"].read_all())


def find(name: str) -> Path:
    # the name from the URL is only compared: the path comes from the folder's own list
    for path in metric_paths(current_app.config["METRICS_PATH"]).values():
        if path.stem == name:
            return path
    abort(404)


def latest_scores() -> dict[str, float]:
    """{file name: score} from the last metrics.py run."""
    path = current_app.config["RESULTS_PATH"] / "summary.parquet"
    if not path.is_file():
        return {}
    summary = pd.read_parquet(
        path, columns=["datestamp", "filename", "totalok", "total"]
    )
    latest = summary[summary["datestamp"] == summary["datestamp"].max()]
    return dict(zip(latest["filename"], latest["totalok"] / latest["total"]))


def failed_files() -> set[str]:
    """The files that failed in the last metrics.py run."""
    path = current_app.config["RESULTS_PATH"] / "errors.json"
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return set()
    except (OSError, ValueError):
        logger.exception("Could not read %s", path)
        return set()


def state_of(metric: MetricDefinition, data: Path) -> str:
    """Why a metric with no score has none."""
    if not metric.active:
        return "Inactive"
    try:
        resolve_sources(metric.query, data)
    except SourceMissing:
        return "No data"
    return "Not run"


@bp.get("/")
def index() -> str:
    scores, data, failed = latest_scores(), data_folder(), failed_files()
    rows, broken = [], []
    for name, path in metric_paths(current_app.config["METRICS_PATH"]).items():
        try:
            metric = read_metric(path)
        except (OSError, yaml.YAMLError, DefinitionError, TypeError, ValueError):
            logger.exception("Could not load %s", path.name)
            broken.append(path.name)
            continue
        score = scores.get(path.name) if metric.active else None
        if metric.active and path.name in failed:
            score, state = None, "In error"
        else:
            state = "With data" if score is not None else state_of(metric, data)
        rows.append((name, metric, score, state))
    rows.sort(key=lambda row: (row[1].domain, row[1].metric_id, row[0]))
    domains = sorted({row[1].domain for row in rows})
    return render_template(
        "admin/metrics.html", rows=rows, broken=broken, domains=domains
    )


@bp.get("/<name>")
def edit(name: str) -> str:
    path = find(name)
    try:
        metric = read_metric(path)
    except (OSError, yaml.YAMLError, DefinitionError, TypeError, ValueError) as exc:
        abort(422, description=f"{path.name} could not be loaded: {exc}")
    return render_template(
        "admin/metric.html",
        name=name,
        metric=metric,
        tables=table_columns(data_folder()),
        tab=request.args.get("tab", "details"),
    )


def params_from(text: str) -> dict[str, Any]:
    """The "name: number" lines of the parameters box."""
    params = yaml.safe_load(text) or {}
    if not isinstance(params, dict):
        raise TypeError("Parameters are lines of name: number")
    return params


def words(text: str) -> list[str]:
    return text.replace(",", " ").split()


def changes_from(form: dict[str, str]) -> dict[str, Any]:
    def percent(name: str) -> float:
        return round(float(form[name]) / 100, 6)

    weight = float(form["weight"])
    return {
        "title": form["title"],
        "domain": form["domain"],
        "type": form["type"],
        "description": form["description"],
        "how": form.get("how", ""),
        "slo": [percent("slo_min"), percent("slo")],
        "weight": int(weight) if weight.is_integer() else weight,
        "controls": words(form.get("controls", "")),
        "tags": words(form.get("tags", "")),
        "params": params_from(form.get("params", "")),
        # only written when off
        "active": None if form.get("active") else False,
    }


@bp.post("/<name>")
def save(name: str) -> Response:
    path = find(name)
    try:
        save_metric(path, changes_from(request.form), request.form.get("query", ""))
    except (
        OSError,
        yaml.YAMLError,
        DefinitionError,
        KeyError,
        TypeError,
        ValueError,
    ) as exc:
        logger.exception("Could not save %s", path.name)
        flash(f"Could not save {path.name}: {exc}", "danger")
    else:
        logger.info("Saved %s", path.name)
        flash(f"Saved {path.name}.", "success")
    return redirect(url_for(".edit", name=name, tab=request.form.get("tab")))


@bp.post("/<name>/run")
def run(name: str) -> dict[str, Any]:
    """Run what is in the editor, saved or not."""
    find(name)
    sent = request.get_json()
    try:
        given = params_from(sent.get("params", ""))
        params = tuple((str(k), int(v)) for k, v in given.items())
        if not all(key.isidentifier() for key, _ in params):
            raise ValueError("A parameter name is letters, digits and _")
        return asdict(preview(sent.get("query", ""), data_folder(), params))
    except (QueryError, yaml.YAMLError, TypeError, ValueError) as exc:
        return {"error": str(exc)}
