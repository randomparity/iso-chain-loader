# Install Over a Non-Blank Disk Design

ADR: [0045](../../adr/0045-install-over-a-disk-that-is-not-blank-on-request.md). Issue #196.

## Problem

A recycled virtual disk can hold a deleted disk's contents. The ISO then boots the stale system or
refuses the install, and the operator must zero the disk by hand.

## Success

1. `overwrite_disk` is an optional root field of manifest v4 and target requests v1 and v2. Only
   `true` loads; `false`, `0`, `1`, `null`, `"true"` and lists are refused without echoing the
   value. It is digest bound and the shared block cannot carry it.
2. Without it, canonical bytes, digests, kernel arguments, GRUB configuration, derived and composed
   Kickstart and user data are byte-identical to today's (the existing tests stay green unchanged).
3. With it, the kernel arguments carry `iso_chain.overwrite_disk=1` after the failure token; the
   launcher accepts that token once and then skips only its zero first/last MiB reads. The
   controller and disk-count checks still refuse, and `disk: passed` still prints.
4. With it, these four rendered guards lose only their zero check, keeping the disk count and their
   output: derived Rocky and RHEL Kickstart, the operator Kickstart guard (watcher kept under
   `failure_poweroff`), and the first `early-commands` entry of derived and operator Ubuntu user
   data.
5. With it, the GRUB configuration has no installed-disk search or entry; its default is the
   selected profile and every entry still fits 1,024 bytes.
6. `install-fedora` with operator configuration, `install-rocky` and `install-ubuntu` refuse the
   opt-in before any external command.
7. Docs state that the option destroys the disk's contents, is not secure erasure, and that the ISO
   must be detached or the boot order changed after an install. CHANGELOG, AGENTS.md and the skill
   carry the rule.
8. QEMU proof on Rocky derived media (below).

## Design

- **Owner.** `scripts/iso_chain.py` keeps owning parsing and rendering; the launcher owns its own
  check. `_failure_poweroff` becomes `_true_flag(root, field)` for both fields (two callers).
- **Guards.** One helper, `_without_zero_check(script)`, deletes the `zero=` line and the block from
  `sectors=$(cat` through the loop's `done` in a tool-owned guard script, raising `AssertionError`
  if either is absent (templates are tool-owned). `_kickstart`, `_operator_kickstart`,
  `_ubuntu_user_data` and `_operator_user_data` apply it when `manifest.overwrite_disk` is set.
  `_operator_kickstart` and `_operator_user_data` gain a keyword `overwrite_disk: bool = False`;
  every caller, including `validate-config`'s composition, passes the manifest's value.
- **Menu.** `_grub_config` uses an empty menu string when the opt-in is set.
- **Launcher.** `parse_arguments` sets `overwrite_disk=1` on the exact token, refusing a repeat;
  `check_disk` returns after the count when it is set. Other values fall to the existing
  `iso_chain.*) return 1` refusal.
- **Harness.** `_install_unattended` refuses the opt-in first, naming ADR 0045. Fixed-fixture
  `install-fedora` keeps working: `install_qemu_commands`' boot phase attaches no ISO.

### Failure model

1. Actors and deployments: an operator or orchestrator building media from a manifest or target
   request; the launcher and installers on ppc64le under QEMU or PowerVM.
2. Invariants: no opt-in, no change; with it the exactly-one-disk and controller checks hold and
   the launcher writes no disk; the digest binds the opt-in; the completion marker's meaning.
3. Accepted: a reinstall on every ISO boot with the opt-in (operator decision); an operator file
   whose partitioning does not clear the disk (the operator owns that file); data the installer
   does not overwrite remains readable (not secure erasure, documented).
4. Covered elsewhere: erasing a disk (#80); RHEL unattended proof (#97); native PowerVM (no
   owner; not claimed).

### Threat model

- Boundaries: the manifest and target request (existing, widened by one field) and the kernel
  command line the launcher parses (existing, widened by one token).
- Actor: the operator who builds media; the guest console user is trusted as today.
- Controls: strict `true`-only validation with privacy-safe errors; digest binding into the
  media's volume label and kernel argument; the launcher's exact-token match and repeat refusal.
- Out of scope: a person who edits the GRUB command line at the console (can already bypass any
  launcher check).

## Validation

- Contract: field parsing and digest. Mode: focused-test. `ManifestV4Tests`,
  `TargetRequestTests`.
- Contract: kernel argument and bound. Mode: focused-test. `ManifestV4Tests`.
- Contract: guard rendering. Mode: focused-test. `RockyKickstartTests`, `RhelKickstartTests`,
  `OperatorKickstartTests`, `UbuntuUserDataTests`; the rendered guard runs in `/bin/sh` against a
  fake nonzero disk and passes, and the plain one still refuses.
- Contract: menu. Mode: focused-test. `BuildTests`.
- Contract: launcher. Mode: focused-test. `tests/test_iso_chain_launch.sh`.
- Contract: harness refusal. Mode: focused-test. `InstallTests`.
- Contract: installer behavior. Mode: task-test-not-applicable: emulator runs recorded in
  `docs/experiments/2026-12-17-overwrite-disk.md`. Arms on Rocky derived media: plain media boot a
  finished stale disk and refuse a disk with nonzero edges; opted-in media install over each, the
  new system boots with the ISO detached, and a boot with the ISO attached starts the installer.
  RHEL, Ubuntu and operator guards are proven by unit test only. The arms run in a private
  harness built on `qemu_command`, since `install-rocky` refuses the opt-in and creates a fresh
  disk; they are console observations, not canonical `verify-*` evidence.
