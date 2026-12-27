"""Tests of the validation rules."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import BASE, CODEMETA, DEPLOYMENT, LINKS, ROOT

from repo_metadata._cli import main
from repo_metadata._validate import validate_text


def check(body: str, visibility: str | None = "PRIVATE") -> list[str]:
    return validate_text(f'schema = "{ROOT}"\n{body}', lambda: visibility)


def codemeta(body: str) -> str:
    return f'[codemeta]\nschema = "{CODEMETA}"\n{body}'


def test_valid_file() -> None:
    body = (
        'url = "https://example.org"\ndateCreated = 2026-01-02\n'
        'referencePublication = ["https://doi.org/10.1/x"]\n'
        'author = [{type = "Person", name = "A"}]'
    )
    assert check(codemeta(body)) == []


def test_root_only_is_valid() -> None:
    assert check("") == []


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/o/schemas/blob/main/root.schema.json",
        "https://github.com/o/schemas/blob/v1.0/root.schema.json",
        f"https://github.com/o/schemas/blob/{'a' * 39}/root.schema.json",
        f"https://example.org/o/schemas/blob/{'a' * 40}/root.schema.json",
        f"{BASE}/../root.schema.json",
    ],
)
def test_unpinned_schema(url: str) -> None:
    assert "not pinned" in validate_text(f'schema = "{url}"', lambda: None)[0]
    assert "not pinned" in check(f'[x]\nschema = "{url}"')[0]


def test_missing_root_schema() -> None:
    assert "schema" in validate_text("", lambda: None)[0]


def test_table_without_schema() -> None:
    assert "x" in check("[x]\na = 1")[0]


def test_flat_key_is_refused() -> None:
    assert check('url = "https://example.org"')


@pytest.mark.parametrize(
    "body",
    [
        "url = 3",
        'url = "example.org"',
        'referencePublication = "a paper"',
        'dateCreated = "yesterday"',
        "landingURL = 1",
        "author = [{nme = 1}]",
        '"@id" = "x"',
    ],
)
def test_bad_codemeta_field(body: str) -> None:
    assert len(check(codemeta(body))) == 1


def test_json_schema_field_type() -> None:
    table = f'[deployment]\nschema = "{DEPLOYMENT}"\n'
    assert check(table + 'host = "h"') == []
    assert "host" in check(table + "host = 3")[0]


@pytest.mark.parametrize(
    ("visibility", "refused"), [("PUBLIC", True), (None, True), ("PRIVATE", False)]
)
def test_private_only(visibility: str | None, refused: bool) -> None:
    errors = check(f'[deployment]\nschema = "{DEPLOYMENT}"\nhost = "h"', visibility)
    assert bool(errors) is refused


@pytest.mark.parametrize(
    ("key", "visibility", "refused"),
    [
        ("public_url", "PUBLIC", False),
        ("private_url", "PUBLIC", True),
        ("private_url", None, True),
        ("private_url", "PRIVATE", False),
        ("url", "PRIVATE", True),
    ],
)
def test_links(key: str, visibility: str | None, refused: bool) -> None:
    errors = check(f'[links]\nschema = "{LINKS}"\n{key} = "https://a.org"', visibility)
    assert bool(errors) is refused
    assert all(key in error for error in errors)


def test_remote_ref_is_refused() -> None:
    assert check(f'[x]\nschema = "{BASE}/remote-ref.schema.json"')


def test_schema_that_cannot_be_fetched() -> None:
    assert "cannot fetch" in check(f'[x]\nschema = "{BASE}/absent.json"')[0]


def test_bad_toml() -> None:
    assert "TOML" in validate_text("a = ", lambda: None)[0]


def test_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / "repo-metadata.toml"
    file.write_text(f'schema = "{ROOT}"')
    assert main(["validate", str(file)]) == 0
    assert capsys.readouterr().out == ""
    file.write_text("a = 1")
    assert main(["validate", str(file)]) == 1
    assert str(file) in capsys.readouterr().out
    assert main(["validate", str(tmp_path / "absent.toml")]) == 1
