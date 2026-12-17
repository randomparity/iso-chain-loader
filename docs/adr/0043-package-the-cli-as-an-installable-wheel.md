# ADR 0043: Package the CLI as an Installable, Versioned Wheel

## Status

Accepted. Amends [ADR 0009](0009-manage-development-environment-with-uv.md), which rejected a
`[project]` table because nothing was built or published, and replaces the Python 3.14 development
requirement in that record and in
[ADR 0001](0001-share-development-checks-across-local-hooks-and-ci.md). The uv environment and the
hash-locked `requirements-dev.lock` stand.

## Context

Other projects build against the target request, the producer result and the console markers, but
could only run `scripts/iso_chain.py` from a checkout at a commit tracked by hand, under Python
3.14 (issue #171). The CLI finds its templates by walking up from its own file, so a copy of the
script alone does not work.

## Decision

- **Distribution.** `pyproject.toml` declares `iso-chain-loader` with the console command
  `iso-chain` and no runtime dependencies. No file moves: the wheel maps `scripts/` to the package
  `iso_chain_loader` and `assets/` to `iso_chain_loader/assets`.
- **Assets.** The CLI uses the `assets` directory beside its own file when there is one, which is
  the installed layout, and otherwise the checkout's. The launcher script ships executable, because
  dracut copies its mode into the initramfs and systemd executes it there.
- **Checkout-only commands.** `container-build` and `container-prepare-initramfs` mount a checkout
  and run its script in the container. An installed copy refuses them before any other work.
- **Python floor.** Python 3.12. Development uses the floor, so newer syntax or library calls fail
  locally; CI runs the checks on 3.12 and 3.14 on both hosts. Ruff reads the floor from
  `requires-python`.
- **Backend.** setuptools, pinned exactly in `[build-system]` and by hash in
  `requirements-dev.lock`. `just build-wheel DIR` builds committed content with that installed copy.
- **Version.** `project.version` is the only version. A contract is a request, block, manifest,
  producer result, report, description, evidence record or run result format, a command, option or
  exit status, or a console marker.
  Before 1.0.0 a change that breaks a consumer of a contract raises the minor version and any other
  release raises the patch version; from 1.0.0, semantic versioning applies. The first change after
  a tag that needs a changelog entry raises the version.
- **Release.** The maintainer tags the commit `vX.Y.Z` and attaches its wheel to the GitHub
  release. Tags do not move. `CHANGELOG.md` has one section per version with a table of the formats
  it supports, and the first section is the version in `pyproject.toml`.

## Consequences

- An installed copy covers every command except the two container commands. The guides and examples
  stay in the repository at the matching tag.
- Until a tag exists, a version names no fixed content: wheels built from two commits can both say
  0.1.0.
- Python 3.13 and later reject some malformed certificates that 3.12 accepts, so
  `validate-external-source` can accept an HTTPS server on 3.12 that it refuses on 3.14. Trust
  anchors, host names and the pinned artifact digests are checked on both.
- `just setup` replaces an existing 3.14 environment with a 3.12 one. The containers keep 3.14.
- Building directly from a checkout leaves `build/` and `*.egg-info/`, which are ignored by Git;
  `just build-wheel` builds in a temporary directory, so stale files there cannot enter a wheel.

## Considered & rejected

- **Keep Python 3.14 as the floor.** verified: the suite passes on CPython 3.12.0, 3.12.13 and
  3.14 once three `except A, B:` clauses gain parentheses (511 tests each, x86_64 Linux, 17509c3),
  so the higher floor would exclude build hosts for no gain.
- **`importlib.resources` for the templates.** judgment: fit; dracut needs real paths, wheels
  install as files, and the script has no package when it runs from a checkout.
- **Move the script and assets into a package directory.** judgment: cost; the path is named by
  guides, tests, containers and hmcpctl's build entry, and the mapping needs no move.
- **hatchling.** verified: 1.33.0 requires packaging, pathspec, pluggy, tomlkit and
  trove-classifiers (PyPI metadata, 2026-12-17); setuptools 84.2.1 requires nothing.
- **uv's own backend.** judgment: fit; it expects a module directory with the package's name, which
  needs the move above.
- **Allow the container commands from an installed copy.** judgment: cost; the image definitions
  and the mounted script would need a second layout, and the operator excluded it.
