"""Read and write collector settings. Today they are kept, in clear text, in the .env file.

Everything that needs a setting goes through this class, so moving to an encrypted store later
means replacing it and nothing else.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values, set_key, unset_key


class EnvStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read_all(self) -> dict[str, str]:
        """Every setting with a value in the file. A missing file has none."""
        if not self.path.is_file():
            return {}
        values = dotenv_values(self.path, encoding="utf-8")
        return {name: value for name, value in values.items() if value is not None}

    def read(self, name: str) -> str | None:
        return self.read_all().get(name)

    def write(self, name: str, value: str) -> None:
        """Add or replace one setting, leaving the rest of the file as it is."""
        if "\n" in value or "\r" in value:
            raise ValueError(f"{name} must be on one line")
        # python-dotenv expands ${...} when reading, and has no way to escape it
        if "${" in value:
            raise ValueError(f"{name} can't contain '${{', which .env files expand")
        self.path.touch(mode=0o600, exist_ok=True)
        # set_key escapes quotes but not backslashes
        set_key(self.path, name, value.replace("\\", "\\\\"), encoding="utf-8")

    def delete(self, name: str) -> None:
        if self.read(name) is not None:
            unset_key(self.path, name, encoding="utf-8")
