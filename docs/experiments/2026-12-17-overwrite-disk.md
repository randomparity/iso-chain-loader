# Install Over a Disk That Is Not Blank Under QEMU

Date: 2026-12-17

Issue #196. Decision:
[ADR 0045](../adr/0045-install-over-a-disk-that-is-not-blank-on-request.md). Operator guide:
[Install over a disk that is not blank](../guides/verification.md#install-over-a-disk-that-is-not-blank).

## Result

Two derived Rocky 9.8 ISOs differed only in `lpar` and `overwrite_disk: true`. Media without the
field booted a finished stale install and refused a disk with nonzero edges. Media with the field
installed over both, each new system booted with the ISO detached, and a boot with the ISO still
attached started the installer again.

| Arm | Media | Disk | Observed end | Run time |
| --- | --- | --- | --- | --- |
| `plain-stale` | Without | Finished stale install | `ISO_CHAIN: GRUB installed-disk handoff`, then the stale system's login prompt | 1 min 44 s |
| `plain-data` | Without | Nonzero first and last MiB, no file system | `disk-blank: failed`, `disk: failed` | 3 min 28 s |
| `over-stale` | With | Finished stale install | `disk: passed`, install, `reboot: Restarting system` | 30 min 28 s |
| `boot-stale` | None attached | The `over-stale` result | The new system's login prompt | 1 min 44 s |
| `again` | With | The `over-stale` result | `ISO_CHAIN: GRUB optical handoff`, `disk: passed`, `Starting installer` | 4 min 4 s |
| `over-data` | With | Nonzero first and last MiB, no file system | `disk: passed`, install, `reboot: Restarting system` | 30 min 6 s |
| `boot-data` | None attached | The `over-data` result | The new system's login prompt | 1 min 44 s |

- **Stale install.** The stale disk was a copy of a finished keyed Rocky install from an earlier
  run, whose `grubenv` held `iso_chain_installed=1` and whose host name differed from both ISOs'.
  Without the field the menu's default booted it. With the field the opted-in ISO's
  `grub.cfg`, read back from the ISO, held no `installed_disk`, `search` or `grubenv` text, and the
  boot took the optical entry.
- **New system.** `boot-stale` and `boot-data` printed the opted-in manifest's host name at the
  login prompt, so the disk held the new install rather than the stale one.
- **Reinstall.** `again` booted the installed disk of `over-stale` with the opted-in ISO attached,
  as an unattended install's reboot would, and reached Anaconda's `Starting installer`; the
  harness stopped it there on a QEMU snapshot.
- **Guards exercised.** The launcher's check and the derived Rocky `%pre` guard ran under QEMU. The
  `ks.cfg` read back from the opted-in ISO differed from the other ISO's only by its host name and
  the removed `zero=` line and zero-check loop. The RHEL, Ubuntu and operator Kickstart guards are
  proven by unit test only.

## Inputs and execution

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs and 8,192 MiB, with QEMU's user-mode network and its documented default addresses.
- **Source.** A prepared signed Rocky 9.8 tree was read without modification and served by
  `serve-source` on loopback. No mirror was substituted.
- **Media.** The initramfs was built in the pinned initramfs container, and each ISO in the pinned
  builder container, from a clean clone of commit `85396dd8b4159c934ca7bd168bd0b52471e0355a`; the
  initramfs's embedded launcher compared byte for byte with the asset. `scripts/` and `assets/` are
  identical at that commit and at the commit that adds this record.
- **Harness.** A private script on `qemu_command` ran each arm, persisting the disk for the two
  install arms and adding `-no-reboot`, so the installer's reboot ended QEMU. The detached boots
  used the install harness's boot command: the disk alone, no NIC. `install-rocky` was not used,
  since it refuses the field and creates a fresh disk.
- **Disks.** The stale disk was copied, leaving its source unchanged (SHA-256 compared after the
  run). The data disk was a fresh 20 GiB qcow2 with `qemu-io` patterns `0xa5` in its first MiB and
  `0x5a` in its last MiB.
- **Evidence.** Console SHA-256 prefixes: `plain-stale` `506225fe`, `plain-data` `f4307f46`,
  `over-stale` `a3fc6d50`, `boot-stale` `0fd44df3`, `again` `6b60003c`, `over-data` `5844c35e`,
  `boot-data` `510713b1`. Raw logs, captures and disks stay private.

## Limits

This is QEMU evidence, one run per arm, from console observations; no canonical `verify-*` record
applies, because those verifiers expect the ISO-attached installed-disk handoff these media never
print. Native PowerVM was not run. RHEL (#97), Ubuntu, operator files and interactive media were
not installed. Only nonzero disk edges and one stale Rocky install, whose layout and `rocky`
volume group match the new install's, were tried; other leftover layouts were not.
