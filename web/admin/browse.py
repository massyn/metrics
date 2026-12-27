"""One page of rows from a collected table's parquet file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq


@dataclass(frozen=True)
class Rows:
    columns: list[str]
    rows: list[list[str]]
    total: int
    page: int
    pages: int


def as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return str(value)


def read_page(path: Path, page: int, size: int) -> Rows:
    """The page asked for, or the nearest one there is, without loading the whole file."""
    with pq.ParquetFile(path) as parquet:
        columns = parquet.schema_arrow.names
        total = parquet.metadata.num_rows
        pages = max((total + size - 1) // size, 1)
        page = min(max(page, 1), pages)
        skip = (page - 1) * size
        rows: list[list[str]] = []
        for batch in parquet.iter_batches(batch_size=size):
            if skip >= batch.num_rows:
                skip -= batch.num_rows
                continue
            chunk = batch.slice(skip, size - len(rows))
            skip = 0
            values = [column.to_pylist() for column in chunk.columns]
            rows += [[as_text(value) for value in row] for row in zip(*values)]
            if len(rows) >= size:
                break
    return Rows(columns, rows, total, page, pages)
