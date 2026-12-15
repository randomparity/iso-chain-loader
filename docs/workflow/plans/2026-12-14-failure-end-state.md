# Failure End State Plan

Goal: an opt-in `failure_poweroff` that ends failed launcher gates in a marker line and power-off.
Architecture: one optional digest-bound root field carried like `login_admin` through
`OPTIONAL_ROOT_FIELDS`, `Manifest`, `_manifest_data`, v2 composition and `_kernel_arguments`; the
launcher reads the token before `parse_arguments` and `fail` powers off.
Tech stack: Python 3.14 standard library, POSIX sh, unittest, Bash harness, `just`.
Spec: [design](../specs/2026-12-14-failure-end-state-design.md). ADR: 0038.
Expected implementation size: 120–190 changed lines (M) — field plumbing, launcher, verifier, tests.

## Global Constraints

Standard library only; annotate functions; 100 columns; errors via `_manifest_error(field, rule)`
omit values; `failure_poweroff` joins its safe fields. Default behavior is pinned unchanged. Both
dracut scripts stay executable; the harness prints `launcher shell tests: passed`. Gate:
`just check`, `just check-tests`.

## Task 1: Field, composition, kernel argument, verifier

Files: `scripts/iso_chain.py`, `tests/test_iso_chain.py`.
Interfaces: `Manifest.failure_poweroff: bool = False`; `_kernel_arguments` emits
`iso_chain.failure_poweroff=1` after the hostname argument when set.

Verification:

- Contract: field, composition, digest and default bytes. Mode: focused-test. `ManifestV4Tests`
  `test_failure_poweroff_is_optional_digest_bound_and_exact`, `TargetRequestTests`
  `test_composes_failure_poweroff_for_v1_and_v2`; red `unknown field failure_poweroff`; green
  `python -m unittest tests.test_iso_chain.ManifestV4Tests tests.test_iso_chain.TargetRequestTests`.
- Contract: kernel argument and bound. Mode: focused-test.
  `test_failure_poweroff_argument_and_bound`;
  red missing argument; green the same module run.
- Contract: verifier. Mode: focused-test. `test_verifier_refuses_the_failure_marker` for a marker
  before and inside the launcher window; red: a marker line alone before `ISO_CHAIN: configuration
passed` passes; green the same module run
  (a marker after it is already refused by the launcher-window `failed` rule and pins that).

Steps:

1. Write the tests: `true` loads with the field in canonical bytes and changes the digest; absent
   leaves bytes unchanged; `false`, `1`, `"true"` fail naming `failure_poweroff` without the value;
   operator configuration accepts it; a block carrying it fails; default arguments equal today's;
   opt-in arguments add exactly one token; a manifest at the byte edge raises the bound error.
2. Confirm red.
3. Add the field to `OPTIONAL_ROOT_FIELDS`, `_manifest_error`'s safe fields, `Manifest`,
   `load_manifest_bytes` (`_failure_poweroff(root)`: `is True` or error), `_manifest_data`, the v2
   `composed.update` tuple and `_kernel_arguments`. In the console verifier add
   `line.startswith("ISO_CHAIN: failed stage=")` to the failure-evidence test.
4. Confirm green; commit.

## Task 2: Launcher end state

Files: `assets/dracut/iso-chain-launch.sh`, `tests/test_iso_chain_launch.sh`.
Consumes the `iso_chain.failure_poweroff=1` argument; `parse_arguments` accepts it as a known token.

Verification:

- Contract: end state per stage. Mode: focused-test. Harness cases for the seven stages with a
  fake `systemctl` recording its arguments; red no marker; green `bash
tests/test_iso_chain_launch.sh`.
- Contract: default and malformed token. Mode: focused-test. Default failures call no `systemctl`
  and print no marker; tokens `=0`, `=`, `=true` do the same and `=1` repeated still marks and fails
configuration.

Steps:

1. Add a fake `systemctl` to `write_fake_commands`; add cases for `configuration` (the opt-in plus
   an invalid argument), `adapter-match`, `network` (fault `ip`), `memory` (fault `memory`), `disk`
   (fault `disk-middle`), `kexec-load` (fault `load`) and `launcher` (fault `curl`).
2. Confirm red.
3. In the launcher set `failure_poweroff=` by scanning `$cmdline` once before `main`, accept
   `iso_chain.failure_poweroff=1` once in `parse_arguments` (a repeat returns 1), and change `fail`
to print, then when enabled print the marker, call
   `cleanup`, run `systemctl poweroff --force || :`, and `exit 1`.
4. Confirm green; commit.

## Task 3: Docs, proof

Files: `docs/guides/verification.md`, README, AGENTS.md, `.agents/skills/iso-chain/SKILL.md`,
`docs/guides/target-bound-media.md`, `docs/experiments/2026-12-14-failure-end-state.md`,
`.secrets.baseline` (refresh shifted line numbers).
Verification: Mode: task-test-not-applicable: prose and an emulator run; `just check-markdown`
resolves links. Steps: document the field, marker, covered and uncovered classes (the skill text is
pinned by `AgentSkillTests`; the README support matrix and AGENTS.md bullet name the field); run the
QEMU arm
on media built from the recorded commit; record commands, results and limits.
