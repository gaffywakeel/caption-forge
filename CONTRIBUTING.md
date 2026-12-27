# Contributing

1. Fork the repo and create a branch: `git checkout -b feat/my-change`
2. Install the dev dependencies: `pip install -e ".[dev]"`
3. Make your change and add tests under `tests/`
4. Run `pytest`, `ruff check .` and `mypy`. CI runs the tests on Python 3.9 to 3.13, lints with ruff,
   type-checks `src/` with mypy in strict mode and checks that the package builds.
5. Open a pull request that says what changed and why

Rules:
- The core stays **dependency-free**; optional extras are fine behind `pip install caption-forge[extra]`
- New input formats need a fixture in `tests/fixtures/`
- New presets need a line in the README table

## Releasing

Pushing a `v*` tag runs `.github/workflows/release.yml`, which tests and builds the package and
publishes it to PyPI with [trusted publishing](https://docs.pypi.org/trusted-publishers/), so no
API token is stored in the repository.

One-time setup by the maintainer, before the first tag:

1. On PyPI, open your account's **Publishing** page and add a pending publisher with these values
   (for a project that already exists, use the project's **Settings > Publishing** instead):
   - PyPI project name: `caption-forge`
   - Owner: `gaffywakeel`
   - Repository name: `caption-forge`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
2. On GitHub, under **Settings > Environments**, create an environment named `pypi`. Adding
   yourself as a required reviewer makes every release wait for your approval.

A pending publisher does not reserve the project name until the first upload.

For each release:

1. Set the new version in both `pyproject.toml` and `src/caption_forge/__init__.py`, and move the
   "Unreleased" entries in `CHANGELOG.md` under that version. Merge this to `main`.
2. Tag that commit and push the tag: `git tag v1.2.3 && git push origin v1.2.3`. The workflow
   fails if the tag does not match the version in `pyproject.toml`.
