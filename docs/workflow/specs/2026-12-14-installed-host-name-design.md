# Installed Host Name Design

ADR: [0036](../../adr/0036-accept-an-installed-host-name-separate-from-the-partition-name.md).
Issue #170.

## Problem

The installed system's host name is always `lpar`, a partition identifier capped at 32 characters
with no dots. A consumer cannot give the installed system a DNS name, fully qualified or not.

## Success

1. Target requests v1 and v2 and manifest v4 accept optional `hostname`, a lower-case DNS name of
   1 to 64 characters in total with 1 to 63 character labels; anything else fails with an error
   that omits the value. It is covered by the digest; without it, canonical bytes and digests are
   unchanged.
2. The host name is `hostname` or else `lpar`, and is passed to the installer for Fedora and
   openSUSE, at each of: Rocky/RHEL Kickstart, Ubuntu user data,
   the launcher's `ip=` host name for Fedora, Rocky, RHEL and Ubuntu, and openSUSE `hostname=`.
3. Build and launcher validate the same format; a bad, empty or repeated `iso_chain.hostname` fails
   the launcher before any download.
4. `lpar` rules and `iso_chain.lpar` are unchanged; the `-` ending rule applies to the rendered
   value, and a manifest with operator configuration refuses `hostname`.
5. Installed-disk boot evidence requires `<first label of the host name> login:`.
6. A name that overflows the 2,048-byte kernel argument bound fails the build; GRUB menu entries are
   byte-identical with and without the field, since arguments live in top-level variables.
7. QEMU pSeries/POWER9 installs of Rocky 9.8 (Kickstart) and Ubuntu 26.04.1 (user data), each with a
   fully qualified name whose first label differs from `lpar`, pass their verifiers; the experiment
   is recorded without private identifiers. Fedora and openSUSE use the harness and unit tests.

## Scope

Surface: `scripts/iso_chain.py`, `assets/dracut/iso-chain-launch.sh`, their tests, guides, README,
AGENTS.md, the agent skill, `docs/experiments/`. Owner: `scripts/iso_chain.py` validates, composes
and renders; the launcher mirrors the validator. No ownership change; a clean extension.
Excluded: upper-case, IDN or underscore names; DNS resolution or registration; host names inside
operator files; `lpar` rules; native PowerVM proof; RHEL unattended proof (#97).

## Failure model

1. Actors and deployments: a local operator or a consumer composing requests on macOS or Linux
   hosts; the launcher on ppc64le POWER9 under QEMU or PowerVM.
2. Invariants: digest-bound manifest as the single source; build and launcher validation aligned;
   unchanged digests without the field; no private data in errors.
3. Accepted: names of 65 to 253 characters, valid DNS but over Linux's 64-byte host name limit, are
   refused by the operator's decision to cap at 64; the installer line is not bounded at build;
   DNS uniqueness is the consumer's; the prompt shows only the first label.
4. Covered elsewhere: operator-file host names (ADR 0034); RHEL unattended proof (#97).

## Validation

- Contract: validation and composition. Mode: focused-test. `TargetRequestTests` and `ManifestV4Tests`
  cases for v1, v2 and v4 accept/reject and digest stability; red `unknown field hostname`; green
  `python -m unittest tests.test_iso_chain.ManifestV4Tests tests.test_iso_chain.TargetRequestTests`.
- Contract: renders and kernel argument. Mode: focused-test. `RockyKickstartTests`,
  `RhelKickstartTests`, `UbuntuUserDataTests`, `BuildTests` cases; green is the same module run.
- Contract: handoff, launcher validator and bounds. Mode: focused-test. Launcher harness cases and
  `_ubuntu_handoff`/`_opensuse_handoff` evidence cases; green `bash tests/test_iso_chain_launch.sh`
  prints `launcher shell tests: passed`.
- Contract: evidence prompt. Mode: focused-test. Install evidence cases with a host name prompt.
- Contract: documentation. Mode: task-test-not-applicable: prose; `just check-markdown` covers links.
- Contract: QEMU proof. Mode: task-test-not-applicable: emulator runs are not unit-testable; the
  experiment record states commands, commit, results and limits.
