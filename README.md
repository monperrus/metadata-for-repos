# repo-metadata

A metadata file per repository, `repo-metadata.toml`, and the tool that validates and lists them. The
file is a list of blocks. Each block pins its own schema by a GitHub URL at a full commit SHA, so its
meaning never changes; the root schema knows no domain field.

```toml
schema = "https://github.com/monperrus/repo-metadata-schemas/blob/8d047d98109d594bcd48482c851bbfef6574d73e/root.schema.json"

[codemeta]
schema = "https://github.com/codemeta/codemeta/blob/3657b0fa6c75cbf8e541ac1ab9af9acfb080f2c0/codemeta.jsonld"
url = "https://example.org"
developmentStatus = "active"
referencePublication = "https://doi.org/10.1000/example"

[deployment]
schema = "https://github.com/monperrus/repo-metadata-schemas/blob/8d047d98109d594bcd48482c851bbfef6574d73e/deployment.schema.json"
host = "server1"
platform = "dokku"
app = "example"
```

- `[codemeta]` is [CodeMeta](https://codemeta.github.io) 4.0 itself: `url` is the public URL,
  `developmentStatus` the lifecycle (by convention a [repostatus.org](https://www.repostatus.org)
  word), `referencePublication` the papers.
- `[deployment]` is refused in a public repository, or one whose visibility is unknown.
- Any other block is welcome, with a schema hosted in any public GitHub repository.
- A folder with nothing to declare has no file.

## Usage

```console
uv tool install .
repo-metadata validate                    # ./repo-metadata.toml; silent when valid
repo-metadata validate ../*/repo-metadata.toml
repo-metadata list                        # folders of ~/workspace/prototypes with a file, and their link
repo-metadata check-github                # fails when a homepage on GitHub and a file disagree
repo-metadata check-github --include-forks
```

Every command has `--json` and `--help`. Exit codes: 0 in order, 1 problems found, 2 usage error or
GitHub unreachable.

- Schemas are downloaded once into `~/.cache/repo-metadata`; validation is offline afterwards, except
  the visibility check of private-only blocks.
- `check-github` reads the local checkout first, then the default branch on GitHub. A homepage without
  a file is a failure. The homepage must be `url` or, when there is no `url`, one of the
  `referencePublication` links. Forks are ignored, since they inherit the homepage of their upstream;
  `--include-forks` checks them too. Archived repositories are read-only, so they are shown but do not fail. It
  never writes to GitHub.

The schemas live in [repo-metadata-schemas](https://github.com/monperrus/repo-metadata-schemas).

## Development

```console
uv venv && uv pip install -e '.[dev]'
ruff check . && mypy repo_metadata && pytest
```
