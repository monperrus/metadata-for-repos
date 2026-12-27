"""What GitHub says about the repositories, and how it differs from the metadata files."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any, NamedTuple

from repo_metadata._validate import FILE_NAME, declared_publications, declared_url

_REMOTE = re.compile(
    r"(?:git@github\.com:|(?:https|ssh)://(?:[^@/]+@)?github\.com/)([\w-]+/[\w.-]+?)(?:\.git)?/?"
)

_QUERY = """
query($owner: String!, $file: String!, $endCursor: String) {
  repositoryOwner(login: $owner) {
    repositories(first: 100, after: $endCursor, ownerAffiliations: OWNER) {
      pageInfo { hasNextPage endCursor }
      nodes {
        nameWithOwner homepageUrl isArchived isFork
        object(expression: $file) { ... on Blob { text } }
      }
    }
  }
}
"""


class GitHubError(Exception):
    """GitHub could not be asked."""


class Repo(NamedTuple):
    """A repository on GitHub, with the metadata file of its default branch."""

    name: str
    homepage: str
    archived: bool
    fork: bool
    text: str | None


class Problem(NamedTuple):
    """A disagreement between GitHub and a metadata file."""

    repo: str
    message: str
    failure: bool


def _gh(*args: str) -> str:
    try:
        result = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitHubError(f"gh: {error}") from error
    if result.returncode:
        raise GitHubError(f"gh: {result.stderr.strip()}")
    return result.stdout


def fetch_repos(owner: str) -> list[Repo]:
    """Return every repository of a user or organization."""
    query = ("api", "graphql", "--paginate", "--slurp", "-f", f"query={_QUERY}")
    pages = json.loads(_gh(*query, "-f", f"owner={owner}", "-f", f"file=HEAD:{FILE_NAME}"))
    repos = []
    for page in pages:
        found = page["data"]["repositoryOwner"]
        if found is None:
            raise GitHubError(f"no such owner: {owner}")
        repos += [_repo(node) for node in found["repositories"]["nodes"]]
    return repos


def _repo(node: dict[str, Any]) -> Repo:
    return Repo(
        node["nameWithOwner"],
        node["homepageUrl"] or "",
        node["isArchived"],
        node["isFork"],
        (node["object"] or {}).get("text"),
    )


def repo_name(remote: str) -> str | None:
    """Return OWNER/REPO of a GitHub remote URL, None for another host."""
    match = _REMOTE.fullmatch(remote)
    return match[1] if match else None


def _origin(folder: Path) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(folder), "config", "--get", "remote.origin.url"],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or None


def visibility(folder: Path) -> str | None:
    """Return the visibility of the repository of a folder, None when it cannot be known.

    A folder without a remote is published nowhere: PRIVATE.
    """
    remote = _origin(folder)
    if remote is None:
        return "PRIVATE"
    name = repo_name(remote)
    if name is None:
        return None
    try:
        return _gh("api", f"repos/{name}", "--jq", ".visibility").strip().upper()
    except GitHubError:
        return None


def local_files(root: Path) -> dict[str, str]:
    """Map the lowercase OWNER/REPO of each checkout under `root` to its metadata file."""
    files: dict[str, str] = {}
    for file in sorted(root.glob(f"*/{FILE_NAME}")):
        name = repo_name(_origin(file.parent) or "")
        if name:
            files.setdefault(name.lower(), file.read_text())
    return files


def compare(repo: Repo, local: str | None) -> Problem | None:
    """Compare the homepage on GitHub with the metadata file; the local file wins.

    The homepage must be the declared URL or, when none is declared, one of the publications.
    """
    text = local if local is not None else repo.text
    homepage = repo.homepage.rstrip("/")
    declared: list[str] = []
    try:
        if text is not None:
            url = declared_url(text)
            declared = [url] if url else declared_publications(text) if homepage else []
    except tomllib.TOMLDecodeError as error:
        return Problem(repo.name, f"invalid TOML: {error}", not repo.archived)
    if homepage in [link.rstrip("/") for link in declared or [""]]:
        return None
    if text is None:
        message = f"homepage {repo.homepage} but no {FILE_NAME}"
    else:
        says = ", ".join(declared) or "nothing"
        message = f"homepage {repo.homepage or 'unset'}, {FILE_NAME} says {says}"
    return Problem(repo.name, message, not repo.archived)
