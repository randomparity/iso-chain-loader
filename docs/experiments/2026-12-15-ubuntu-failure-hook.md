# Ubuntu Failure Hook Under QEMU

Date: 2026-12-15

Issue #175, after #173 and #174. Decision:
[ADR 0040](../adr/0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md).
Verification: [Ubuntu autoinstall](../guides/verification.md#ubuntu-autoinstall).

## Result

Ubuntu 26.04.1 launcher media built with `failure_poweroff: true` printed
`ISO_CHAIN: failed stage=installer` on the console once and powered the guest off in six arms,
each without operator input. A seventh arm, a successful install on the same armed derived media,
installed, kept a marker-free console and passed `verify-ubuntu-install-evidence`.

| Arm | Media | Injected failure | Marker | Power-off | Run time |
| --- | --- | --- | --- | --- | --- |
| `dguard` | Derived | Disk written after the launcher passed, so the blank-disk guard fails | 1 | Yes | 10 min 6 s |
| `oguard` | Operator | The same disk write against the composed guard | 1 | Yes | 10 min 4 s |
| `oearly` | Operator | An `early-commands` entry exits 1 | 1 | Yes | 9 min 48 s |
| `olate` | Operator | A `late-commands` entry exits 1 | 1 | Yes | 23 min 12 s |
| `opkg` | Operator | `packages` names a package the offline install lacks | 1 | Yes | 23 min 46 s |
| `obadenum` | Operator | `shutdown: bogus`, which fails schema validation | 1 | Yes | 9 min 6 s |
| `dok` | Derived | None | 0 | Rebooted into the installed disk | 28 min 31 s |

"Marker 1" counts console lines that are exactly the marker. Subiquity also echoes the running
command's text, which contains the marker text, so the same console holds two to four further lines
that match the verifier's pattern; the verifier matches anywhere in a line and so refuses all of
them. Run times are the harness wall time from QEMU start; `dok` is the `install-ubuntu` wall time.

The `dok` arm verified with `verify-ubuntu-install-evidence`: manifest, user-data, network-config,
http-evidence, installation, reboot, disk-mutation, installed-disk-boot and same-run passed, the
forbidden-traffic filters found nothing, and neither console held the marker text.

## What subiquity does

Read from the subiquity snap on the live ISO (revision 7406) and observed in the runs:

- `error-commands` runs only from subiquity's top-level error handler, in the installer environment
  (not a chroot), after which a non-interactive install sits in the error state. A failing
  `early-commands` or `late-commands` entry, a package failure during the install and a
  schema-invalid value all reach it.
- `systemctl poweroff --force` from the hook powers the guest off in every arm (`reboot: Power
  down`); no sysrq fallback was needed.
- Design probes on media built from commit `b52c4f38ad8c334ae19d29f28533bb552658d658`, before the
  hook existed in the tool, found two classes that are not failures. An unrecognised top-level key
  only logs a warning. An unknown `storage.layout.name` installed and rebooted into the installed
  disk. These probes are not final-commit results.

## Inputs and execution

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs, 8,192 MiB and a fresh 20 GiB disk per arm. The guest used QEMU's user-mode network with
  its documented default addresses. The six failure arms ran concurrently through a smoke-style
  harness built on `qemu_command`, not the canonical install commands; `dok` ran through
  `install-ubuntu` against its own loopback server and access log.
- **Source.** A prepared Ubuntu 26.04.1 signed source tree (the live-server ISO, netboot kernel and
  initrd, whose `SHA256SUMS` signature and digests the
  [Ubuntu preset experiment](2026-10-26-ubuntu-preset-install.md) records) was read without
  modification and served by `serve-source` on loopback. No mirror was substituted.
- **Media.** The launcher initramfs was built in the pinned initramfs container from commit
  `b52c4f38ad8c334ae19d29f28533bb552658d658`; its embedded launcher compared byte for byte with the
  asset of the media-building commit, which does not touch it. Each ISO was built in the pinned
  builder container from a clean checkout of commit `d13ac520c0b641498e93caf0750010ff96e185b1`; the
  derived ISOs are 109,858,816 bytes and the operator ISOs 109,860,864 bytes. Derived media came
  from a target-v2 request with `failure_poweroff` set; operator media from a manifest whose
  `operator_user_data` is the derived autoinstall without a hook, with the opt-in set. Each
  `/user-data` carried the fixed `error-commands` list. The guard arms' disk write is a host-side
  mutation of 4 KiB after `kexec-exec: started`, with no `-snapshot`, so the launcher passes and
  the early guard fails.
- **Evidence.** Console SHA-256 prefixes: `dguard` `77445286`, `oguard` `674bcc52`, `oearly`
  `946f5739`, `olate` `ce3c0126`, `opkg` `b8c085f5`, `obadenum` `7a6a60d0`, `dok` install
  `c3cef8a3` and boot `6a0033a2`. The raw logs, captures and disks stay private and are not
  committed.

## Limits

This is QEMU evidence for Ubuntu 26.04.1 only, one run per arm. Native PowerVM was not run (#210).
Armed operator media were observed only on failure arms; no armed operator success arm ran on
final-commit media, so an operator file completing with the appended `error-commands` is shown only
by a design probe on earlier media, whose console held no marker text. The failure arms are console
observations: only `dok` ran a canonical verifier. Not covered and not run: an operator
`interactive-sections` that makes subiquity ask, failures before subiquity starts or after the
installed system boots, and hangs without an error; each needs an orchestrator deadline.
