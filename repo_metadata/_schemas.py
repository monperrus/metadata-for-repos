"""Schemas pinned by commit: parse their GitHub URL, download them once, keep them forever."""

from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

_PIN = re.compile(
    r"https://github\.com/(?P<owner>[\w-]+)/(?P<repo>[\w.-]+)/blob/(?P<sha>[0-9a-f]{40})/"
    r"(?P<path>[\w-][\w.-]*(?:/[\w-][\w.-]*)*)"
)


class SchemaError(Exception):
    """A schema is not pinned, not reachable or not a JSON object."""


def _cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "repo-metadata"


def load_schema(url: object) -> dict[str, Any]:
    """Return the schema behind a pinned GitHub blob URL, from the cache when it is there."""
    pin = _PIN.fullmatch(url) if isinstance(url, str) else None
    if pin is None or pin["repo"] in (".", ".."):
        raise SchemaError(
            f"schema not pinned: {url!r}, expected "
            "https://github.com/OWNER/REPO/blob/<40-character commit>/PATH"
        )
    parts = (pin["owner"], pin["repo"], pin["sha"], pin["path"])
    file = _cache_root().joinpath(*parts)
    try:
        if file.is_file():
            content = file.read_bytes()
        else:
            raw = "https://raw.githubusercontent.com/" + "/".join(parts)
            with urllib.request.urlopen(raw, timeout=20) as response:
                content = response.read()
        schema = json.loads(content)
    except (OSError, ValueError) as error:
        raise SchemaError(f"cannot fetch schema {url}: {error}") from error
    if not isinstance(schema, dict):
        raise SchemaError(f"schema {url} is not a JSON object")
    if not file.is_file():
        _store(file, content)
    return schema


def _store(file: Path, content: bytes) -> None:
    """Write atomically, so that a concurrent reader never sees half a schema."""
    file.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=file.parent)
    with os.fdopen(handle, "wb") as stream:
        stream.write(content)
    os.replace(temporary, file)
