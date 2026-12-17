# Installable Release Plan

Goal: build a versioned wheel that runs the same CLI as a checkout, on Python 3.12 or later.
Architecture: setuptools maps `scripts/` and `assets/` into one package; the CLI picks the `assets`
directory beside itself when there is one; two container commands refuse an installed copy.
Tech stack: Python standard library, setuptools 84.2.1 (build only), uv, `just`, unittest.
Spec: [design](../specs/2026-12-17-installable-release-design.md). ADR: 0043.

Expected implementation size: 250–400 changed lines (M) — about 45 in `scripts/iso_chain.py`, 150
in tests, 50 in packaging and CI files, 45 in the changelog and 80 in documentation.

## Global Constraints

Runtime is standard library only; `requires-python = ">=3.12"`; distribution `iso-chain-loader`,
command `iso-chain`, version `0.1.0`; `scripts/iso_chain.py` does not move. 100 columns; annotate
functions in `scripts/`. Tests use no network. State no released version. Gate: `just check`. The
hook omits tests. `.secrets.baseline` holds `Justfile` line numbers; shift them, add none. Commit
each task; revert its commit to roll back.

## Task 1: Python 3.12 floor

Files: `scripts/iso_chain.py`, `pyproject.toml`, `.python-version`, `Justfile`,
`.github/workflows/checks.yml`, `requirements-dev.lock` (header comment), `.secrets.baseline`.
Produces: a `.venv` on the version in `.python-version`, or in `UV_PYTHON` when set.

Verification:

- Contract: the source parses on 3.12 and Ruff refuses newer syntax. Mode: focused-test. Red: with
  Ruff's target at `py312`, `.venv/bin/ruff check --no-cache scripts` reports three
  `invalid-syntax` errors; green: the same command exits 0.
- Contract: the suite passes on 3.12 and 3.14. Mode: focused-test. Red: `python3.12
  scripts/iso_chain.py describe` fails with `SyntaxError`; green: `just check-tests` in a 3.12 and a
  3.14 environment.
- Contract: CI runs both versions. Mode: task-test-not-applicable. The matrix is read only by GitHub
  Actions; the pull request's four jobs are the observation.

Steps:

1. Set `target-version = "py312"`; run Ruff; expect the three errors. Task 2 replaces this key with
   `requires-python`.
2. Parenthesize the three clauses, for example `except (OSError, ValueError):`; run Ruff; expect
   exit 0.
3. Write `3.12` to `.python-version`. In `Justfile` change the venv line to
   `uv venv --allow-existing .venv`, which reads `UV_PYTHON`, then `.python-version`.
4. In `checks.yml` add `python: ["3.12", "3.14"]` to the matrix and pass
   `python-version: ${{ matrix.python }}`; `setup-uv` exports it as `UV_PYTHON`.
5. Run `just setup` and `just check`; then the suite from a 3.14 environment outside the checkout.
   Commit.

## Task 2: Wheel, asset lookup and checkout-only commands

Files: `pyproject.toml`, `requirements-dev.in`, `requirements-dev.lock`, `.gitignore`, `Justfile`,
`scripts/iso_chain.py`, `tests/test_iso_chain.py`, `.secrets.baseline`.
Consumes (existing): `_path(path, label, kind) -> Path`, `container_build(args) -> None`,
`container_prepare_initramfs(args) -> None`, `parser(*, json_errors=False)`; in tests
`manifest_data()`, `AgentSkillTests`, `CLIHelpTests`, `REPOSITORY`.
Produces: `INSTALLED: bool`, `ASSETS: Path`, `_require_checkout(command: str) -> None`, recipe
`build-wheel output`.

Verification, each `Mode: focused-test`, green command
`.venv/bin/python -m unittest -v tests.test_iso_chain.InstalledCommandTests
tests.test_iso_chain.ReleaseMetadataTests` unless stated:

- Contract: the installed command validates keyed Rocky, RHEL and Ubuntu manifests with no checkout.
  Red: no `[project]` table, so the build fails.
- Contract: installed assets equal the checkout's in path, bytes and owner-execute bit. Red: as
  above; controlled fault: drop the execute bit in the copied tree.
- Contract: the container commands refuse an installed copy before engine lookup and manifest read.
  Red: `container engine is unavailable`.
- Contract: help examples name the command that runs. Red: the installed example shows
  `scripts/iso_chain.py`.
- Contract: backend pins agree and runtime dependencies are absent. Red: no `[build-system]`.
- Contract: `just build-wheel DIR` builds committed content offline and leaves no residue. Green:
  run it, list the wheel, and expect empty `git status --short --ignored` additions.

Steps:

1. Add the tests. `InstalledCommandTests.setUpClass` copies `pyproject.toml`, `scripts/iso_chain.py`
   and `assets/` to a temporary directory, builds with
   `[sys.executable, "-c", BUILD_WHEEL, wheels]`, where `BUILD_WHEEL` calls
   `setuptools.build_meta.build_wheel(sys.argv[1])`, runs `[sys.executable, "-m", "venv",
   environment]`, installs with `bin/python -m pip install --no-index --no-deps`, and removes the
   copied tree, so nothing can resolve from it. Commands run with `PATH=""` in an empty directory.
2. Run the green command; expect the stated failures.
3. Packaging in `pyproject.toml`, replacing Ruff's `target-version`:

   ```toml
   [build-system]
   requires = ["setuptools==84.2.1"]
   build-backend = "setuptools.build_meta"

   [project]
   name = "iso-chain-loader"
   version = "0.1.0"
   description = "Build and exercise a ppc64le POWER9 optical bootstrap chain"
   requires-python = ">=3.12"

   [project.scripts]
   iso-chain = "iso_chain_loader.iso_chain:main"

   [tool.setuptools]
   include-package-data = false
   packages = ["iso_chain_loader", "iso_chain_loader.assets"]

   [tool.setuptools.package-dir]
   iso_chain_loader = "scripts"
   "iso_chain_loader.assets" = "assets"

   [tool.setuptools.package-data]
   "iso_chain_loader.assets" = ["**/*"]
   ```

4. Add `setuptools==84.2.1` to `requirements-dev.in` and its two PyPI hashes to the lock in
   alphabetical position. Add `/build/`, `/dist/` and `*.egg-info/` to `.gitignore`. Run
   `just setup`.
5. In the CLI, move `REPOSITORY_ROOT` above the asset constants and derive them:

   ```python
   REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
   # ADR 0043: the wheel carries assets/ beside this file; a checkout keeps it beside scripts/.
   PACKAGED_ASSETS = Path(__file__).resolve().parent / "assets"
   INSTALLED = PACKAGED_ASSETS.is_dir()
   ASSETS = PACKAGED_ASSETS if INSTALLED else REPOSITORY_ROOT / "assets"
   ```

   Call this first in `container_build` and `container_prepare_initramfs`:

   ```python
   def _require_checkout(command: str) -> None:
       if INSTALLED:
           raise ValidationError(
               f"{command} needs a repository checkout, which it mounts in the container; "
               "run scripts/iso_chain.py from one"
           )
   ```

   At the end of `parser()`, when `INSTALLED`, replace `python scripts/iso_chain.py` with
   `iso-chain` in the epilog of the parser and of each subparser. State the checkout need in both
   container descriptions, and drop "the checkout's" from the `validate-config` description.
6. Add the recipe: `git archive` of `HEAD` to a temporary directory removed on exit, then
   `uv build --wheel --no-build-isolation --offline --python .venv/bin/python --out-dir DIR`.
7. Run the green command, the recipe and `just check`; commit.

## Task 3: Changelog and documentation

Files: `CHANGELOG.md`, `tests/test_iso_chain.py`, `scripts/iso_chain.py` (prerequisite rows),
`README.md`, `AGENTS.md`, `.agents/skills/iso-chain/SKILL.md`, `docs/guides/building-media.md`.
Consumes: version and recipe from Task 2. `DESCRIBE_PREREQUISITES` must match the README table.

Verification:

- Contract: the first changelog section is `project.version` and names each supported format. Mode:
  focused-test. `ReleaseMetadataTests`; red: no `CHANGELOG.md`.
- Contract: `describe` rows equal the README rows. Mode: focused-test. `DescribeTests`; red: after
  the README edit alone, `test_rows_match_the_readme_tables` fails.
- Contract: README, AGENTS, guide and skill prose. Mode: task-test-not-applicable. Human-read prose
  with no consumer; the documented commands are run once by hand.

Steps:

1. Add the changelog test: the first second-level heading starts with the version, and the formats
   in that section equal the quoted `iso-chain-*-vN` literals in the script plus the manifest,
   evidence record and run result versions. Expect red.
2. Write `CHANGELOG.md`: the rule for entries, then `## 0.1.0 (unreleased)` with the format table
   and the entries for the package, the floor and the container refusal.
3. README: prerequisites say Python 3.12 or later; a new "Install" section builds a wheel and
   installs it with pip, prints where the bundled Fedora Kickstarts are, lists the checkout-only
   commands and says no release is published;
   Development states the floor, the CI versions and the release steps.
4. Align the `describe` rows, AGENTS.md (floor, Ruff target, changelog rule, source map), the skill
   (both invocations, checkout-only commands) and the guide's version and template statements.
5. Run the README's install commands in a temporary directory, then `just check`; commit.
