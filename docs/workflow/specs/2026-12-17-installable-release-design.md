# Installable Release Design

ADR: [0043](../../adr/0043-package-the-cli-as-an-installable-wheel.md). Issue #171.

## Problem

A consumer cannot name the version it was tested with or install the CLI. It must run
`scripts/iso_chain.py` from a checkout under Python 3.14, because the script finds its templates in
the checkout and uses syntax that only 3.14 parses.

## Success

1. `just build-wheel DIR` writes `iso_chain_loader-0.1.0-py3-none-any.whl` from committed content,
   without network, and leaves no file in the checkout.
2. After a pip install of that wheel into an empty environment, `iso-chain` runs with no checkout
   present. `validate-config` renders the Rocky, RHEL and Ubuntu templates from the wheel.
3. Each file in `assets/` is in the installed copy with the same bytes and the same owner-execute
   bit.
4. From an installed copy `container-build` and `container-prepare-initramfs` exit 2 with an error
   that names the command and says it needs a repository checkout, before the engine lookup and
   before reading the manifest. Their help says the same.
5. From a checkout `scripts/iso_chain.py` behaves as before. Help examples show `iso-chain` in an
   installed copy and `python scripts/iso_chain.py` in a checkout.
6. The suite passes on CPython 3.12 and 3.14; CI runs both on Linux and macOS.
7. The first `CHANGELOG.md` section is the version in `pyproject.toml`, and its table names the
   manifest version, each `iso-chain-*-vN` format that the script defines, and the version 1
   evidence record and run result.
8. `[build-system]` and `requirements-dev.in` pin the same setuptools version, hash-locked in
   `requirements-dev.lock`. `project.dependencies` is absent.
9. Documentation states the 3.12 floor, how to build and install the wheel, the version rule and
   that no release exists yet.

## Scope

The CLI stays in `scripts/iso_chain.py` and the templates in `assets/`; the build maps both into
one package. This is a clean extension: no caller moves and no path becomes obsolete. The asset
constants keep their names and gain one shared root. Direct `prepare-initramfs` needs only the
launcher assets, so it works from an installed copy. Excluded: the first tag and release, PyPI,
release automation, container commands without a checkout, moving the script, and runtime
dependencies.

## Failure model

1. Actors and deployments: a consumer's build host with Python 3.12 or later and pip or uv; the
   maintainer building a wheel after `just setup`; contributors and CI on Linux and macOS.
2. Invariants: an installed copy uses the same asset bytes and owner-execute bits as a checkout of
   the same version; runtime stays standard library only.
3. Accepted: wheels from different untagged commits share a version, because nothing is published
   yet; a wheel is not byte-reproducible, because consumers pin the published file; Python versions
   other than 3.12 and 3.14 are not tested in CI; zip-imported copies are unsupported, because
   installers unpack wheels.
4. Covered elsewhere: the target and manifest rules (existing validators); publishing (the
   maintainer, after this change).

### Threat model

- Boundary added: the build backend runs code from PyPI on the build host. Control: `just setup`
  installs it with `--require-hashes`, and `just build-wheel` uses that copy with build isolation
  off and network off. A consumer who builds from source gets the exact version, not the hash;
  the published wheel needs no backend.
- Boundary widened: CI gains two matrix entries, with the same pinned actions and read-only token.
- Actors: a compromised package index, and a pull request from an untrusted author, which CI
  already runs with `contents: read`.
- Out of scope: wheel signing and index accounts, because nothing is published.

## Validation

`InstalledCommandTests` covers 2 to 5 by building and installing a wheel from the working tree, with
the backend from the locked environment and `pip install --no-index`. `ReleaseMetadataTests` covers
7 and 8. The full suite on both versions covers 6, and Ruff refuses syntax newer than the floor. 1
is checked by running the recipe, because it reads committed content. 9 is prose, checked by the
existing README, help and Markdown tests.
