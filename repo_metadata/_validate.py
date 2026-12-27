"""Validation of a metadata file: the root schema, then each table against its own schema."""

from __future__ import annotations

import datetime
import tomllib
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlsplit

import jsonschema
import referencing
import referencing.exceptions

from repo_metadata._schemas import SchemaError, load_schema

FILE_NAME = "repo-metadata.toml"
PRIVATE_ONLY = "x-private-only"


def validate_text(text: str, visibility: Callable[[], str | None]) -> list[str]:
    """Return the errors of a metadata file, none when it is valid.

    `visibility` is called only when a schema is private-only; it returns PUBLIC, PRIVATE,
    INTERNAL, or None when unknown.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return [f"invalid TOML: {error}"]
    if "schema" not in data:
        return ["schema: missing at the top of the file"]
    errors = _validate_block("", data, visibility)
    for name, table in data.items():
        if isinstance(table, dict) and "schema" in table:
            errors += _validate_block(name, table, visibility)
    return errors


def _validate_block(
    name: str, block: dict[str, Any], visibility: Callable[[], str | None]
) -> list[str]:
    prefix = f"{name}: " if name else ""
    try:
        schema = load_schema(block["schema"])
    except SchemaError as error:
        return [f"{prefix}{error}"]
    context = schema.get("@context")
    if isinstance(context, dict):
        fields = {key: value for key, value in block.items() if key != "schema"}
        errors = list(_context_errors(fields, context, ""))
    else:
        errors = list(_json_schema_errors(block, schema))
    private = _private_only(block, schema)
    if private and visibility() not in ("PRIVATE", "INTERNAL"):
        errors += [
            f"{what} allowed only in a private repository; this one is public or unknown"
            for what in private
        ]
    return [prefix + error for error in errors]


def _private_only(block: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    """Return what the schema reserves to private repositories: the block, or some of its keys."""
    if schema.get(PRIVATE_ONLY) is True:
        return ["block"]
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return []
    return [
        f"{key}:"
        for key in block
        if isinstance(rule := properties.get(key), dict) and rule.get(PRIVATE_ONLY) is True
    ]


def _json_schema_errors(block: dict[str, Any], schema: dict[str, Any]) -> Iterator[str]:
    # An empty registry: a "$ref" to another URL would escape the pin, so it does not resolve.
    registry: referencing.Registry[Any] = referencing.Registry()
    try:
        cls = jsonschema.validators.validator_for(schema, default=jsonschema.Draft202012Validator)
        cls.check_schema(schema)
        for error in cls(schema, registry=registry).iter_errors(_plain(block)):
            path = ".".join(str(part) for part in error.absolute_path)
            yield f"{path}: {error.message}" if path else error.message
    except jsonschema.SchemaError as error:
        yield f"the schema itself is invalid: {error.message}"
    except referencing.exceptions.Unresolvable as error:
        yield f"the schema refers outside itself: {error}"


def _plain(value: Any) -> Any:
    """Turn TOML dates into the strings JSON Schema knows."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, datetime.date | datetime.time):
        return value.isoformat()
    return value


def _context_errors(value: Any, context: dict[str, Any], path: str) -> Iterator[str]:
    """Check fields against a JSON-LD context: known terms, URLs and dates where declared."""
    if isinstance(value, list):
        for item in value:
            yield from _context_errors(item, context, path)
        return
    if not isinstance(value, dict):
        return
    for key, item in value.items():
        where = f"{path}.{key}" if path else key
        term = context.get(key)
        if term is None or key.startswith("@"):
            yield f"{where}: not a term of the schema"
            continue
        for scalar in item if isinstance(item, list) else [item]:
            problem = _term_problem(term, scalar)
            if problem:
                yield f"{where}: {problem}"
        yield from _context_errors(item, context, where)


def _term_problem(term: Any, value: Any) -> str | None:
    if not isinstance(term, dict) or isinstance(value, dict):
        return None
    kind = term.get("@type")
    if (kind == "@id" or term.get("@id") == "schema:url") and not is_url(value):
        return f"{value!r} is not an http(s) URL"
    if isinstance(kind, str) and kind.endswith(":Date") and not _is_date(value):
        return f"{value!r} is not a date"
    return None


def is_url(value: object) -> bool:
    """Tell whether a value is an absolute http or https URL."""
    if not isinstance(value, str) or any(character.isspace() for character in value):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _is_date(value: object) -> bool:
    if isinstance(value, datetime.date):
        return True
    try:
        datetime.date.fromisoformat(value if isinstance(value, str) else "")
    except ValueError:
        return False
    return True


def declared_links(text: str) -> tuple[str | None, list[str]]:
    """Return the public URL of a metadata file, and its other links: private URL, publications."""
    data = tomllib.loads(text)
    links, codemeta = (
        table if isinstance(table := data.get(name), dict) else {} for name in ("links", "codemeta")
    )
    papers = codemeta.get("referencePublication")
    others = [links.get("private_url"), *(papers if isinstance(papers, list) else [papers])]
    public = links.get("public_url")
    return (
        public if isinstance(public, str) else None,
        [link for link in others if isinstance(link, str) and is_url(link)],
    )
