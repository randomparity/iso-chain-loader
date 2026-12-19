# ADR 0054: Boot Installed Systems Directly From Disk

## Status

Accepted by the operator for issue #236 on 2026-12-19.
Supersedes ADR 0018's installed-disk detection/menu selection and the selector portions of
ADRs 0021, 0024, 0025 and 0034, plus the boot selection and two-phase harness portions of
ADRs 0019 and 0020. Their installer guards and completion production remain.

## Context

The [measurement](../experiments/2026-12-19-grub-probe-costs.md) observed roughly 34 minutes
for the old four-search workload. Synchronous firmware operations do not provide an
interruptible timeout or reliable device identity. The operator directed all newly built
media to skip discovery, refuse quickly and boot installed systems from disk.

## Decision

Optical GRUB offers launcher profiles only, retaining the selected profile default and CAS
argument/entry limits. Linux retains controller, disk count and head/tail checks before
installer activity. Explicit overwrite retains its existing bypass. The launcher never
zeros disks. Select the installed disk in firmware or detach the ISO after installation.
Completion markers remain installer outputs, but no longer select a boot target.

Generic two-phase QEMU proofs cover derived Rocky/Ubuntu and operator Fedora/Rocky/Ubuntu
media. They retain first-phase `install.pcap`, detach the ISO for phase two, retain the
captured NIC with `boot.pcap`, and require the sole indexed disk's SLOF load witness.
Derived answers additionally require the manifest host's login prompt. Operator answers
claim no OS readiness and use `boot_stop: disk-firmware-load` and
`disk-firmware-load: passed` in current evidence.

The fixed Fedora fixture keeps its separate proof: phase two has no ISO or NIC and writes
no boot capture. Its first-phase `install.pcap` remains. Evidence requires the preexisting
canonical `installed-boot: passed boot_id=...` marker and successful phase exit statuses,
without requiring a login prompt or SLOF witness. Historical evidence uses its building commit.

## Considered and rejected

- [Operator decision] Keep discovery, even only by default: conflicts with the explicit
  direction that the roughly 40-minute path is unacceptable in all cases.
- [Evidence] Bound synchronous search with an elapsed timer: #235 measures completed calls;
  it establishes neither a cancellation mechanism nor an enforceable per-media deadline.
- [Judgment] Add a fresh-install toggle: unnecessary because the selected policy is universal.

## Consequences

An attached ISO starts Linux again and ordinary nonblank disks are refused. Firmware boot
selection belongs to the operator/orchestration project. No native latency or CAS replay
claim follows from QEMU. A successful SLOF load does not prove successful execution or login.

Within generic evidence, operator reports omit `installation: passed` and retain
`reboot: passed`, disk mutation and `disk-firmware-load: passed`; derived Rocky/Ubuntu reports
retain installation proof through installed login. Fixed Fedora retains its separate
`installation: passed` and `disk-only-boot: passed` proof through the canonical boot-ID marker.

Native startup timing and CAS replay are tracked by issue #108; the operator directed #236
to finish after review and CI, with no further native run for this issue.
