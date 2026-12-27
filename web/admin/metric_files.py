"""Read and overwrite the metric .sql files."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from definitions import FRONT_MATTER, MetricDefinition, parse_definition

TOP_KEY = re.compile(r"^([A-Za-z_]\w*):")
# written on one line, as the library has them
FLOW_KEYS = ("slo", "controls", "tags")


class _Dumper(yaml.SafeDumper):
    pass


def _text(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _text)


def metric_paths(folder: Path) -> dict[str, Path]:
    """{name: path}. Only these names ever become a path."""
    return {path.stem: path for path in sorted(folder.glob("*.sql"))}


def read_metric(path: Path) -> MetricDefinition:
    return parse_definition(path.read_text(encoding="utf-8"), path.name)


def _emit(key: str, value: Any) -> str:
    return yaml.dump(
        {key: value},
        Dumper=_Dumper,
        default_flow_style=None if key in FLOW_KEYS else False,
        allow_unicode=True,
        width=1000,
    )


def _blocks(front: str) -> dict[str, str]:
    """The front matter's text, split by top level key."""
    blocks: dict[str, str] = {}
    key = ""
    for line in front.splitlines(keepends=True):
        match = TOP_KEY.match(line)
        key = match.group(1) if match else key
        blocks[key] = blocks.get(key, "") + line
    return blocks


def _tidy(value: Any) -> Any:
    """A multi-line string as YAML's | reads it back."""
    if not isinstance(value, str):
        return value
    text = "\n".join(line.rstrip() for line in value.strip().splitlines())
    return text + "\n" if "\n" in text else text


def rewrite(text: str, changes: dict[str, Any], query: str) -> str:
    """The file with these front matter values and this query. A value of None, "" or []
    removes the key. Keys that don't change keep their text, so diffs stay small."""
    match = FRONT_MATTER.match(text)
    if not match:
        raise ValueError("The file has no front matter")
    current = yaml.safe_load(match.group(1)) or {}
    blocks = _blocks(match.group(1))
    for key, value in changes.items():
        value = _tidy(value)
        if value in (None, "", [], {}):
            blocks.pop(key, None)
        elif _tidy(current.get(key)) != value:
            blocks[key] = _emit(key, value)
    body = match.group(2)
    query = query.replace("\r\n", "\n").strip()
    if query != body.strip():
        body = f"{query}\n"
    return f"---\n{''.join(blocks.values())}---\n{body}"


def save_metric(path: Path, changes: dict[str, Any], query: str) -> None:
    """Overwrite the file, unless the result would not load as a metric."""
    text = rewrite(path.read_text(encoding="utf-8"), changes, query)
    parse_definition(text, path.name)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)
