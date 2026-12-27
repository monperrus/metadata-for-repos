"""Tests of the inventory and of the comparison with GitHub."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from conftest import CODEMETA, LINKS, ROOT

from repo_metadata import _github
from repo_metadata._cli import main
from repo_metadata._github import Repo, compare


def metadata(url: str) -> str:
    return f'schema = "{ROOT}"\n[links]\nschema = "{LINKS}"\npublic_url = "{url}"\n'


def repo(
    homepage: str, text: str | None = None, archived: bool = False, fork: bool = False
) -> Repo:
    return Repo("o/r", homepage, archived, fork, text)


def test_agreement() -> None:
    assert compare(repo("https://a.org/", metadata("https://a.org")), None) is None


@pytest.mark.parametrize(
    ("homepage", "text"),
    [
        ("https://b.org", metadata("https://a.org")),
        ("", metadata("https://a.org")),
        ("https://b.org", f'schema = "{ROOT}"'),
        ("https://b.org", None),
        ("https://b.org", "not toml"),
    ],
)
def test_disagreement(homepage: str, text: str | None) -> None:
    problem = compare(repo(homepage, text), None)
    assert problem is not None and problem.failure


def test_private_url_may_be_the_homepage_but_needs_none() -> None:
    text = metadata("https://in.org").replace("public_url", "private_url")
    assert compare(repo("https://in.org", text), None) is None
    assert compare(repo("", text), None) is None
    assert compare(repo("https://b.org", text), None) is not None


@pytest.mark.parametrize("homepage", ["https://a.org", "https://b.org/p.pdf"])
def test_any_public_url_may_be_the_homepage(homepage: str) -> None:
    text = metadata("X").replace('"X"', '["https://a.org/", "https://b.org/p.pdf"]')
    assert compare(repo(homepage, text), None) is None
    assert compare(repo("https://c.org", text), None) is not None
    assert compare(repo("", text), None) is not None


def test_nothing_declared_anywhere() -> None:
    assert compare(repo(""), None) is None


def test_local_file_wins_over_default_branch() -> None:
    remote = repo("https://a.org", metadata("https://old.org"))
    assert compare(remote, metadata("https://a.org")) is None


def test_archived_is_listed_but_no_failure() -> None:
    problem = compare(repo("https://b.org", archived=True), None)
    assert problem is not None and not problem.failure


PAPER = "https://arxiv.org/pdf/1"


def paper(value: str, url: str = "") -> str:
    links = f'[links]\nschema = "{LINKS}"\npublic_url = "{url}"\n' if url else ""
    return (
        f'schema = "{ROOT}"\n{links}[codemeta]\nschema = "{CODEMETA}"\n'
        f"referencePublication = {value}\n"
    )


@pytest.mark.parametrize("value", [f'"{PAPER}"', f'["https://x.org/2", "{PAPER}"]'])
def test_publication_is_accepted_as_homepage(value: str) -> None:
    assert compare(repo(PAPER, paper(value)), None) is None


def test_publication_does_not_hide_another_url() -> None:
    assert compare(repo(PAPER, paper(f'"{PAPER}"', "https://a.org")), None) is not None


def test_publication_needs_no_homepage() -> None:
    assert compare(repo("", paper(f'"{PAPER}"')), None) is None


def test_another_publication_is_a_disagreement() -> None:
    assert compare(repo(PAPER, paper('"https://x.org/2"')), None) is not None


def checkout(root: Path, name: str, remote: str, text: str | None) -> None:
    folder = root / name
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "remote", "add", "origin", remote], check=True)
    if text is not None:
        (folder / "repo-metadata.toml").write_text(text)


def test_check_github(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    checkout(tmp_path, "one", "git@github.com:O/R.git", metadata("https://a.org"))
    checkout(tmp_path, "two", "https://github.com/o/r", None)
    repos = [repo("https://a.org"), Repo("o/fork", "https://up.org", False, True, None)]
    monkeypatch.setattr(_github, "fetch_repos", lambda owner: repos)
    args = ["check-github", "--root", str(tmp_path), "--owner", "o"]
    assert main(args) == 0
    assert main([*args, "--skip-forks"]) == 0
    assert capsys.readouterr().out == ""
    assert main([*args, "--include-forks"]) == 1
    out = capsys.readouterr().out
    assert "o/fork" in out and "o/r" not in out


def test_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list", "--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "repo-metadata.toml").write_text(metadata("https://a.org"))
    assert main(["list", "--root", str(tmp_path), "--json"]) == 0
    entry = json.loads(capsys.readouterr().out)[0]
    assert entry["folder"] == "p" and entry["metadata"]["links"]["public_url"] == "https://a.org"
    assert main(["list", "--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out.split() == ["p", "https://a.org"]


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("git@github.com:o/r.git", "o/r"),
        ("https://github.com/o/r", "o/r"),
        ("https://token@github.com/o/r.git", "o/r"),
        ("ssh://git@github.com/o/r", "o/r"),
        ("https://gitlab.com/o/r", None),
        ("https://notgithub.com/o/r", None),
    ],
)
def test_repo_name(url: str, name: str | None) -> None:
    assert _github.repo_name(url) == name
