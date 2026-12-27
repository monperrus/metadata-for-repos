"""Command line: validate metadata files, list them, compare them with GitHub."""

from __future__ import annotations

import argparse
import datetime
import json
import sys
import tomllib
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from repo_metadata import _github
from repo_metadata._validate import FILE_NAME, declared_publications, declared_url, validate_text

_ROOT = Path.home() / "workspace" / "prototypes"
_OWNERS = ["monperrus", "ASSERT-KTH"]


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, default=_date))


def _date(value: object) -> str:
    if isinstance(value, datetime.date | datetime.time):
        return value.isoformat()
    raise TypeError(type(value))


def _validate(args: argparse.Namespace) -> int:
    def errors_of(file: Path) -> list[str]:
        try:
            text = file.read_text()
        except (OSError, UnicodeDecodeError) as error:
            return [f"cannot read: {error}"]
        return validate_text(text, lambda: _github.visibility(file.resolve().parent))

    with ThreadPoolExecutor(8) as pool:
        results = list(zip(args.files, pool.map(errors_of, args.files), strict=True))
    invalid = {str(file): errors for file, errors in results if errors}
    if args.json:
        _print_json(invalid)
    else:
        for file, errors in invalid.items():
            for error in errors:
                print(f"{file}: {error}")
    return 1 if invalid else 0


def _list(args: argparse.Namespace) -> int:
    entries = []
    status = 0
    for file in sorted(args.root.glob(f"*/{FILE_NAME}")):
        try:
            text = file.read_text()
            data = tomllib.loads(text)
        except (OSError, ValueError) as error:
            print(f"{file}: {error}", file=sys.stderr)
            status = 1
            continue
        entries.append({"folder": file.parent.name, "metadata": data})
        if not args.json:
            links = [declared_url(text), *declared_publications(text), ""]
            print(
                f"{file.parent.name}  {next(link for link in links if link is not None)}".rstrip()
            )
    if args.json:
        _print_json(entries)
    return status


def _check_github(args: argparse.Namespace) -> int:
    owners = args.owner or _OWNERS
    with ThreadPoolExecutor(4) as pool:
        repos = [repo for found in pool.map(_github.fetch_repos, owners) for repo in found]
    local = _github.local_files(args.root)
    problems = [
        problem
        for repo in repos
        if (args.include_forks or not repo.fork)
        and (problem := _github.compare(repo, local.get(repo.name.lower())))
    ]
    if args.json:
        _print_json([problem._asdict() for problem in problems])
    else:
        for problem in problems:
            print(f"{'FAIL' if problem.failure else 'archived'} {problem.repo}: {problem.message}")
    return 1 if any(problem.failure for problem in problems) else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repo-metadata",
        description=f"Work with {FILE_NAME}, whose blocks each pin their own schema by commit.",
        epilog="Exit codes: 0 in order (silent), 1 problems found, 2 usage error or GitHub "
        "unreachable.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="check files against their pinned schemas")
    validate.add_argument("files", nargs="*", type=Path, default=[Path(FILE_NAME)])
    validate.set_defaults(run=_validate)

    listing = commands.add_parser("list", help="list the folders that have a metadata file")
    listing.set_defaults(run=_list)

    check = commands.add_parser(
        "check-github", help="compare declared URLs with GitHub homepages; never writes"
    )
    check.add_argument(
        "--owner", action="append", help=f"repeatable (default: {', '.join(_OWNERS)})"
    )
    forks = check.add_mutually_exclusive_group()
    forks.add_argument(
        "--include-forks", action="store_true", help="also check forks (ignored by default)"
    )
    forks.add_argument("--skip-forks", action="store_true", help="the default; kept for scripts")
    check.set_defaults(run=_check_github)

    for command in (listing, check):
        command.add_argument("--root", type=Path, default=_ROOT, help="default: %(default)s")
    for command in (validate, listing, check):
        command.add_argument("--json", action="store_true", help="print JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    args = _parser().parse_args(argv)
    try:
        code: int = args.run(args)
    except _github.GitHubError as error:
        print(f"repo-metadata: {error}", file=sys.stderr)
        return 2
    return code
