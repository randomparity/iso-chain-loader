# ADR 0045: Install Over a Disk That Is Not Blank on Request

## Status

Accepted. Amends [ADR 0018](0018-boot-installed-disk-and-require-blank-target.md),
[ADR 0021](0021-require-a-completion-marker-on-keyed-media.md) and
[ADR 0025](0025-keep-the-grubenv-only-rule-on-unkeyed-media.md) for media that opt in.

> **Boot-selector policy superseded by [ADR 0054](0054-boot-installed-systems-directly-from-disk.md)**
> (2026-12-19): new optical media has no installed-disk searches or menu. Select the disk in
> firmware or detach the ISO. Installer completion production, disk guards and explicit overwrite
> semantics remain. Operator QEMU proof now records disk firmware load, not optical handoff;
> historical evidence uses its building commit.

## Context

ADR 0018 makes an installed disk the launcher menu's default and refuses an install target whose
first or last MiB is not zero, in the launcher and again in each installer guard. A new virtual
disk can still hold a deleted disk's data (issue #196; VIOS `mklv`, #110), so the ISO either boots
that stale system or refuses, and the operator must zero the disk by hand. The ISO cannot tell a
disk it has just installed from a recycled disk it installed earlier: both hold the same
`grubenv` and completion marker. #80 owns an orchestrated reset and keeps the guards on.

## Decision

- **One optional root field.** `overwrite_disk` is a boolean accepted in target request v1 and v2
  and in manifest v4. Only `true` is valid; it is omitted rather than `false`. It is digest bound,
  valid with any profile, with login values and with operator configuration; the shared block does
  not carry it. Without it canonical bytes, kernel arguments, GRUB configuration, rendered
  Kickstart and user data, and launcher behavior are unchanged.
- **Launcher.** It renders as `iso_chain.overwrite_disk=1`, after `iso_chain.failure_poweroff=1`.
  `parse_arguments` accepts that exact token once; a repeat or another value is a `configuration`
  failure. With it the launcher skips only the zero first and last MiB reads. The controller check
  (ADR 0022) and the exactly-one-disk count stay, and the launcher still writes no disk.
- **Installer guards.** `build` renders each tool-owned guard without its zero check: derived
  Rocky and RHEL Kickstart, the guard composed into operator Kickstart (ADR 0034, with ADR 0044's
  watcher kept), and the first `early-commands` entry of derived and operator Ubuntu user data.
  The disk count and the guard's output stay, and each installer partitions the counted disk as
  it does today; QEMU proves this for Rocky only, RHEL and Ubuntu by unit test.
- **Menu.** With the opt-in the GRUB configuration has no installed-disk search or entry, so its
  default is the manifest's selected profile whatever the disk holds. Every boot from the ISO
  starts the installer, including over a finished install made by the same ISO. Unattended
  installs end in a reboot, so a still-attached ISO reinstalls with nobody present: the operator
  or orchestrator must detach the ISO or change the boot order once the install finishes.
- **Completion marker.** Installers still write `iso_chain_installed=1` last; it keeps meaning a
  finished install. Media with the opt-in no longer read it.
- **Interactive media and operator files.** Both accept the opt-in. On interactive media the
  launcher's check is the only one skipped, and the person at the installer chooses to reuse or
  erase the disk. An operator file does its own partitioning, so it must clear the disk itself
  (for example `zerombr` and `clearpart --all --initlabel`); `build` does not inspect that.
- **Install harnesses.** `install-fedora` with operator configuration, `install-rocky` and
  `install-ubuntu` refuse the opt-in before any external command: their second phase boots with
  the ISO attached and would reinstall.

## Consequences

- The opt-in destroys the disk's contents when the installer repartitions it. It is not secure
  erasure: the installer overwrites only what its partitioning and file systems write.
- A reinstall on every ISO boot is accepted (operator decision on #196). The verifier's installed-
  disk handoff cannot be observed on such media; its proof boots the installed disk with the ISO
  detached.
- The argument adds 27 bytes with its separator to the launcher's 2,048-byte command line; the
  existing bound check still runs. The installer command lines are unchanged.
- An initramfs prepared from an older launcher rejects the argument as a `configuration` failure;
  build the initramfs from the same commit.
- Fedora's fixed Kickstart fixtures and openSUSE carry no installer guard; only the launcher's
  check is skipped for them.

## Considered & rejected

- **Zero the disk edges in the launcher.** judgment: fit; the launcher would write a disk before
  its installer starts, and erasing is #80's orchestrated reset.
- **Keep the installed-disk entry but not as the default.** verified: each search that finds
  nothing took 26 to 43 seconds under QEMU TCG (`docs/guides/verification.md` at b6ee6fb);
  judgment: that cost buys an entry nobody selects on unattended media.
- **Reinstall only when the disk lacks this ISO's own completion marker.** verified: the marker is
  the fixed line `iso_chain_installed=1` in every install (`assets/kickstart/rocky-9.8-unattended.ks`
  at b6ee6fb), so a recycled disk from an earlier install of the same media carries it too.
- **Tell the installers through a new installer kernel argument.** judgment: cost; the rendered
  Kickstart and user data are already digest-bound per manifest, so rendering them differently
  needs no installer command-line change (ADR 0042).
- **Accept `overwrite_disk: false`.** judgment: cost; two canonical forms for one behavior.
- **Do nothing.** judgment: fit; operators keep zeroing recycled disks by hand.
