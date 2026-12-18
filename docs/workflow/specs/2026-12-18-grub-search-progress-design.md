# GRUB search progress

## Problem

During a long pause before the menu, an operator needs to know which path GRUB is checking
(#188). [ADR 0047](../../adr/0047-announce-each-grubenv-search.md) defines the console line.

## Global Constraints

Python 3.12 or later, standard library only. Develop on macOS arm64 or Linux x86_64 for
ppc64le POWER9 with powerpc-ieee1275 GRUB. Keep each menu entry under 1,024 bytes.

## Scope and success

Inside the empty-disk-variable guard in `INSTALLED_DISK_MENU`, echo
`ISO_CHAIN: GRUB searching <path>` just before each search. The loop supplies the full
`grubenv` path. The derived completion menu inherits the line without changing callers.

Each fresh pass announces the attempts in order under `/grub2`, `/boot/grub2`, `/grub`,
`/boot/grub`. Stop at the first file found even if the later completion check rejects it.
Overwrite mode omits the loop. Keep btrfs resolution, defaults and both handoff markers.
Explain the timing caveat in the verification guide and record the marker in the changelog.

## Failure model

- **Actors and deployments** — operators watching launcher GRUB on PowerVM or QEMU pSeries.
- **Invariants and assets** — exact progress per attempt, unchanged boot choice and private inputs.
- **Accepted failure classes** — gaps in console capture can hide output beyond GRUB's control.
- **Covered elsewhere** — search performance (#109) and native CAS replay proof (#108).

## Validation

Check both generated loops against early hits and four misses on fresh passes. Retain the
selection, overwrite and entry-size tests. Observe real GRUB progress and handoff in local
QEMU without running an installer. This cannot establish native timing or replay.
