"""Run a query typed into the browser, able to read the collected tables and nothing else."""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from runner import REQUIRED_COLUMNS, QueryError, resolve_params, resolve_sources
from web.admin.browse import as_text

TIMEOUT_SECONDS = 60
ROW_LIMIT = 5000  # sent to the browser; the score counts every row


@dataclass(frozen=True)
class Preview:
    columns: list[str]
    rows: list[list[str]]
    total: int
    passed: float
    dropped: int  # rows whose compliance isn't a number, left out as metrics.py does


def table_columns(data_path: Path) -> dict[str, list[str]]:
    """{src_<table>: column names} for every collected table."""
    tables = {}
    for path in sorted(data_path.glob("*.parquet")):
        try:
            tables[f"src_{path.stem}"] = pq.read_schema(path).names
        except (OSError, ValueError):  # half written or damaged: leave it out
            continue
    return tables


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _number(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def preview(
    query: str, data_path: Path, params: tuple[tuple[str, int], ...]
) -> Preview:
    data_path = data_path.resolve()
    sql = resolve_sources(query, data_path)
    values = resolve_params(params)
    files = ", ".join(_quoted(p.as_posix()) for p in data_path.glob("*.parquet"))
    try:
        with duckdb.connect() as con:
            statements = con.extract_statements(sql)
            if (
                len(statements) != 1
                or statements[0].type != duckdb.StatementType.SELECT
            ):
                raise QueryError("The query must be a single SELECT")
            for name, value in values.items():
                con.execute(f"SET VARIABLE {name} = {value:d}")
            # in this order: nothing can be read but these files, and SQL can't undo that
            con.execute(f"SET allowed_paths = [{files}]")
            con.execute("SET enable_external_access = false")
            con.execute("SET lock_configuration = true")
            timer = threading.Timer(TIMEOUT_SECONDS, con.interrupt)
            timer.start()
            try:
                result = con.execute(sql)
                columns = [column[0] for column in result.description]
                rows = result.fetchall()
            finally:
                timer.cancel()
    except duckdb.Error as exc:
        raise QueryError(str(exc)) from exc

    absent = [column for column in REQUIRED_COLUMNS if column not in columns]
    if absent:
        raise QueryError(
            f"Query did not return required column(s): {', '.join(absent)}"
        )
    at = columns.index("compliance")
    scored = [(row, number) for row in rows if (number := _number(row[at])) is not None]
    return Preview(
        columns=columns,
        rows=[[as_text(value) for value in row] for row, _ in scored[:ROW_LIMIT]],
        total=len(scored),
        passed=sum(number for _, number in scored),
        dropped=len(rows) - len(scored),
    )
