# Ubuntu Failure Hook Plan

Goal: with `failure_poweroff`, a failed Ubuntu autoinstall ends in the
`ISO_CHAIN: failed stage=installer` line and a guest power-off.
Architecture: one fixed `error-commands` constant set by `_ubuntu_user_data` and
`_operator_user_data`, one refusal added to `_refuse_operator_failure_hook` through an extracted
parse, and the existing shared verifier check pinned by an Ubuntu test.
Tech stack: Python 3.14 standard library, unittest, `just`.
Spec: [design](../specs/2026-12-15-ubuntu-failure-hook-design.md). ADR: 0040.
Expected implementation size: 40–90 changed lines (M) — a constant, two render sites, one parse
extraction and refusal; tests, documentation and the experiment record are extra.

## Global Constraints

Standard library only; annotate functions; 100 columns; errors name the field and rule and never
echo the operator's text. Default rendering is pinned byte-identical. The Kickstart code, the
Fedora fixtures, `assets/autoinstall/ubuntu-26.04.1.json` and the dracut launcher are not touched.
Gate: `just check`, `just check-tests`.

## Task 1: Rendering and composition

Files: `scripts/iso_chain.py`, `tests/test_iso_chain.py`.
Interfaces: `FAILURE_UBUNTU_ERROR_COMMANDS: list[list[str]]`;
`_operator_user_data(text: str, field: str, *, failure_poweroff: bool = False) -> bytes`; callers
`_profile_user_data` and `_configuration_manifest` (the `validate-config` composition) pass
`manifest.failure_poweroff`.

Verification:

- Contract: default bytes unchanged; armed derived and operator bytes equal the default plus the
  `error-commands` list. Mode: focused-test. `UbuntuUserDataTests`; red: an armed render equal to
  the default; green `python -m unittest tests.test_iso_chain.UbuntuUserDataTests`.

## Task 2: Refusal

Files: same. Interfaces: `_operator_autoinstall(text: str, field: str) -> dict[str, object]`
(the existing parse and its one error); `_refuse_operator_failure_hook(profiles)` is restructured:
its Kickstart-only `continue` becomes a per-distribution branch that also refuses `error-commands`
in an Ubuntu operator profile.

Verification:

- Contract: declared forms refused, near misses accepted, no echo, no external command. Mode:
  focused-test. `ManifestV4Tests`; red: the call removed; green
  `python -m unittest tests.test_iso_chain.ManifestV4Tests`.
- Contract: the grammar refusals and operator composition keep their one reason. Mode:
  focused-test. `UbuntuUserDataTests` grammar test; green: the same class.

## Task 3: Verifier

Files: `tests/test_iso_chain.py`. No production change: `_install_evidence` already refuses the
marker.

Verification:

- Contract: a marker in the install or boot console of an Ubuntu install fails verification. Mode:
  focused-test. `UbuntuInstallEvidenceTests`; red: removing the marker check in
  `_install_evidence` (controlled fault, then reverted); green
  `python -m unittest tests.test_iso_chain.UbuntuInstallEvidenceTests`.

## Task 4: Documentation and proof

Files: `docs/adr/0040-*`, `docs/guides/verification.md`, `docs/guides/ubuntu.md`,
`docs/guides/target-bound-media.md` (only where it states the Kickstart clause), `AGENTS.md`,
`.agents/skills/iso-chain/SKILL.md` where it states the contract, the Status line of
`docs/adr/0039-*` (the only edit a merged ADR permits: one
line naming ADR 0040), `docs/experiments/2026-12-15-ubuntu-failure-hook.md`.

Verification:

- Contract: links and formatting. Mode: focused-test. `just check-markdown`; the Ubuntu clause in
  AGENTS.md and the guides is checked by `rg -n 'error-commands' AGENTS.md docs/guides`.
- Contract: subiquity behavior. Mode: task-test-not-applicable: QEMU pSeries/POWER9 runs recorded in
  the experiment; each arm names its build commit and limits.
