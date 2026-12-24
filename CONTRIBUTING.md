# Contributing

1. Fork the repo and create a branch: `git checkout -b feat/my-change`
2. Install the dev dependencies: `pip install -e ".[dev]"`
3. Make your change and add tests under `tests/`
4. Run `pytest`, `ruff check .` and `mypy`. CI runs the tests on Python 3.9 to 3.13, lints with ruff
   and type-checks `src/` with mypy in strict mode.
5. Open a pull request that says what changed and why

Rules:
- The core stays **dependency-free**; optional extras are fine behind `pip install caption-forge[extra]`
- New input formats need a fixture in `tests/fixtures/`
- New presets need a line in the README table
