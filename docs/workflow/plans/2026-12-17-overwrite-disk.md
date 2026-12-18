# Install Over a Non-Blank Disk Plan

Goal: an opt-in `overwrite_disk: true` lets the ISO install over a disk that is not blank.
Architecture: one digest-bound root field; one launcher kernel argument; build-time removal of the
zero check from the four tool-owned installer guards; no installed-disk menu with the opt-in.
Tech stack: Python standard library, POSIX shell, unittest, Bash launcher harness, `just`.
Spec: [design](../specs/2026-12-17-overwrite-disk-design.md).
ADR: [0045](../../adr/0045-install-over-a-disk-that-is-not-blank-on-request.md).

Expected implementation size: 220–300 changed lines (M) — one field and helper in
`scripts/iso_chain.py`, eight launcher lines, tests in two files, rule text in eleven documents and
one experiment record

## Global Constraints

- Standard library only in `scripts/`; Python 3.12 syntax floor; 100 columns; functions annotated.
- Without the opt-in every rendered byte and digest is unchanged; existing tests stay unedited.
- Errors never echo the rejected value. Validate before any external command.
- Gate: `just check` (includes tests and `bash tests/test_iso_chain_launch.sh`). Refresh only
  shifted line numbers in `.secrets.baseline`.

## Task 1: Field, kernel argument, guards and menu

Files: modify `scripts/iso_chain.py`; test `tests/test_iso_chain.py`.

Interfaces: `Manifest.overwrite_disk: bool = False`; `_true_flag(root: dict[str, object], field:
str) -> bool` replaces `_failure_poweroff(root)`; `_without_zero_check(script: str) -> str`;
`_operator_kickstart(text: str, *, failure_poweroff: bool, overwrite_disk: bool = False) -> bytes`;
`_operator_user_data(text: str, field: str, *, failure_poweroff: bool = False, overwrite_disk: bool
= False) -> bytes`.

Verification:

- Contract: field parsing, canonical form and digest. Mode: focused-test.
  `ManifestV4Tests.test_overwrite_disk_is_optional_digest_bound_and_exact` (mirror of the
  `failure_poweroff` test); `TargetRequestTests.test_composes_overwrite_disk_for_v1_and_v2`. Red:
  unknown field. Green: `.venv/bin/python -m unittest tests.test_iso_chain.ManifestV4Tests
  tests.test_iso_chain.TargetRequestTests`.
- Contract: kernel argument after the failure token, within 2,048 bytes. Mode: focused-test.
  `ManifestV4Tests.test_overwrite_disk_argument_is_added_only_when_set_and_bounded`, mirroring the
  `failure_poweroff` test's fit and one-byte-over sources. Same green command.
- Contract: guards. Mode: focused-test. In `RockyKickstartTests`, `RhelKickstartTests`,
  `OperatorKickstartTests` and `UbuntuUserDataTests`, one test each: the opted-in text equals the
  plain text minus the zero check; it runs in `/bin/sh` against a fake `/sys/block` and nonzero
  device and passes, the plain one fails with `failed blank`. Red: texts equal. Green:
  `.venv/bin/python -m unittest tests.test_iso_chain.RockyKickstartTests
  tests.test_iso_chain.RhelKickstartTests tests.test_iso_chain.OperatorKickstartTests
  tests.test_iso_chain.UbuntuUserDataTests`.
- Contract: menu. Mode: focused-test. `BuildTests.test_overwrite_disk_menu_has_no_installed_disk`
  for plain and keyed manifests. Red: `installed_disk` present. Green:
  `.venv/bin/python -m unittest tests.test_iso_chain.BuildTests`.

Steps: add `"overwrite_disk"` to `OPTIONAL_ROOT_FIELDS`, `_manifest_error` safe fields, the v2
`composed.update` tuple, `_manifest_data`; rename `_failure_poweroff` to `_true_flag`; add the
argument in `_kernel_arguments`; apply `_without_zero_check` in `_kickstart`, `_operator_kickstart`,
`_ubuntu_user_data`, `_operator_user_data` and pass the flag from `_profile_kickstart` and
`_profile_user_data` and from `validate-config`'s operator composition; empty menu in
`_grub_config`. Write tests first, watch red, implement, green, commit.

## Task 2: Launcher

Files: modify `assets/dracut/iso-chain-launch.sh`; test `tests/test_iso_chain_launch.sh`.

Verification:

- Contract: with the token, a nonzero disk passes; a repeat is a `configuration` failure; `=0` or
  `=true` is a `configuration` failure; count and controller refusals still apply. Mode:
  focused-test. New cases beside the `failure_poweroff` cases. Red: `disk-blank: failed`. Green:
  `bash tests/test_iso_chain_launch.sh` prints `launcher shell tests: passed`.

## Task 3: Harness refusal

Files: modify `scripts/iso_chain.py` (`_install_unattended`); test `InstallTests`.

Verification: Contract: refusal before `qemu-img`. Mode: focused-test.
`InstallTests.test_unattended_install_refuses_overwrite_disk_media`. Red: no error. Green:
`.venv/bin/python -m unittest tests.test_iso_chain.InstallTests`.

## Task 4: Documentation and proof

Files: ADR 0018/0021/0025 Status pointers; `docs/guides/verification.md`,
`docs/guides/target-bound-media.md`, the "boots only a marked disk" sentences of
`docs/guides/rocky.md`, `rhel.md`, `ubuntu.md` and `fedora.md`, `AGENTS.md`, `.agents/skills/iso-chain/SKILL.md`,
`CHANGELOG.md`; new `docs/experiments/2026-12-17-overwrite-disk.md`.

Verification: Contract: rule text. Mode: task-test-not-applicable: prose with no executable
consumer beyond `just check-markdown`, which resolves links. Contract: installer behavior. Mode:
task-test-not-applicable: QEMU arms in a private directory, recorded with build commit and limits.
