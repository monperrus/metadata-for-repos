"""Shared fixtures: a schema cache filled on disk, so no test touches the network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

SHA = "a" * 40
BASE = f"https://github.com/o/schemas/blob/{SHA}"
ROOT = f"{BASE}/root.schema.json"
CODEMETA = f"{BASE}/codemeta.jsonld"
LINKS = f"{BASE}/links.schema.json"
DEPLOYMENT = f"{BASE}/deployment.schema.json"

SCHEMAS = {
    "root.schema.json": {
        "type": "object",
        "required": ["schema"],
        "properties": {"schema": {"type": "string"}},
        "additionalProperties": {"type": "object", "required": ["schema"]},
    },
    "deployment.schema.json": {
        "x-private-only": True,
        "type": "object",
        "properties": {"schema": True, "host": {"type": "string"}},
        "additionalProperties": False,
    },
    "links.schema.json": {
        "type": "object",
        "properties": {
            "schema": True,
            "public_url": {"type": ["string", "array"]},
            "private_url": {"type": "string", "x-private-only": True},
        },
        "additionalProperties": False,
    },
    "remote-ref.schema.json": {"$ref": "https://example.org/moving.json"},
    "codemeta.jsonld": {
        "@context": {
            "type": "@type",
            "schema": "https://schema.org/",
            "url": {"@id": "schema:url"},
            "name": {"@id": "schema:name"},
            "author": {"@id": "schema:author", "@container": "@list"},
            "dateCreated": {"@id": "schema:dateCreated", "@type": "schema:Date"},
            "referencePublication": {"@id": "codemeta:referencePublication", "@type": "@id"},
        }
    },
}


@pytest.fixture(autouse=True)
def cache(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fill the cache with the test schemas and forbid downloads."""
    home = tmp_path_factory.mktemp("cache")
    folder = home / "repo-metadata" / "o" / "schemas" / SHA
    folder.mkdir(parents=True)
    for name, schema in SCHEMAS.items():
        (folder / name).write_text(json.dumps(schema))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home))

    def refuse(url: str, timeout: float = 0) -> None:
        raise OSError(f"network used in a test: {url}")

    monkeypatch.setattr("urllib.request.urlopen", refuse)
    return home
