# Kickstart Failure Hook Under QEMU

Date: 2026-12-14

Issue #174, after #173. Decision: [ADR 0039](../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md).
Verification: [Kickstart installers](../guides/verification.md#kickstart-installers).

## Result

Rocky 9.8 launcher media built with `failure_poweroff: true` printed
`ISO_CHAIN: failed stage=installer` on the console once and powered the guest off in five arms.
The classes the hook cannot reach stayed unreached, as designed. A sixth arm,
a successful install on the same armed media, installed and passed
`verify-rocky-install-evidence`.

| Arm | Injected failure | Marker | Power-off | Run time |
| --- | --- | --- | --- | --- |
| `derived` | Derived Kickstart; disk written after the launcher passed, so the `%pre` guard fails | 1 | Yes, `EXIT` trap | 9 min 46 s |
| `guard` | Operator Kickstart; the same disk write, so the composed `%pre` guard fails | 1 | Yes, `EXIT` trap | 9 min 46 s |
| `package` | Operator Kickstart names a package the source lacks | 1 | Yes, `%onerror` | 11 min 20 s |
| `storage` | Operator Kickstart leaves an incomplete layout | 1 | Yes, `%onerror` | 11 min 26 s |
| `markerpost` | Operator Kickstart removes `grub2-editenv`, so the tool-owned marker `%post` fails | 1 | Yes, `EXIT` trap, then sysrq | 36 min 20 s |
| `ok` | None; derived media install | 0 | Rebooted into the installed disk | 35 min 47 s |
| `post` | Operator `%post --erroronfail` fails | 0 | No: `Press ENTER to exit` | stopped by hand |
| `syntax` | Kickstart syntax error | 0 | No: traceback, `Pane is dead` | stopped by hand |
| `prefail` | Operator `%pre --erroronfail` fails | 0 | No: traceback, `Pane is dead` | stopped by hand |

The `derived` and `ok` arms used derived Rocky media; the other arms used the shipped operator
example with one injected change each. The operator examples keep `text`, so the appended
`cmdline` override was exercised. Run times are the harness wall time from QEMU start. The three
unreached arms were stopped by hand after the console stopped changing, so their times prove
nothing beyond the stall.

The `ok` arm verified with `verify-rocky-install-evidence`: manifest, kickstart, network-config,
http-evidence, installation, reboot, disk-mutation, installed-disk-boot and same-run passed, and
the forbidden-traffic filters found nothing. The verifier now also refuses a console that carries
the failure marker.

## What Anaconda does

An earlier round on the first commit (text mode, no `cmdline`, no trap) fixed the design:

- A missing package or an incomplete layout asks a question or opens the interactive hub in text
  mode, so `%onerror` never ran without input. The `cmdline` command makes it fail instead, and an
  appended `cmdline` overrides an operator `text`.
- A failing `%pre --erroronfail` raises before the exception handler exists. The console shows a
  traceback and `Pane is dead`; `%onerror` never runs. The `EXIT` trap in the tool-owned guard
  covers the guard only.
- A failing `%post --erroronfail` prints `Press ENTER to exit` in both text and `cmdline` mode, so
  `%onerror` waits behind a keypress. Operator `%post` stays uncovered.
- A syntax error ends in a traceback and `Pane is dead`.
- `systemctl poweroff --force` inside the `%post` chroot prints `Running in chroot, ignoring
  command 'poweroff'`. The trap and the hook follow it with `echo o >/proc/sysrq-trigger`, which
  the `markerpost` arm needs.

## Inputs and execution

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs, 8,192 MiB and a fresh 20 GiB disk per arm. The guest used QEMU's user-mode network
  with its documented default addresses. The arms ran through a smoke-style harness built on
  `qemu_command`, not the canonical install commands, except `ok`, which ran through
  `install-rocky`.
- **Source.** A prepared Rocky 9.8 signed source tree was read without modification and served by
  a loopback HTTP server. No mirror was substituted.
- **Media.** Launcher ISOs and the initramfs were built in the pinned builder and initramfs
  containers from a clean detached checkout of commit
  `f5596d59d7fd297f5cd78a3c4565e143f280b70d`, whose launcher is byte for byte the embedded
  launcher. Each ISO is 109,862,912 bytes. The guard arm's disk write is a host-side mutation of
  4 KiB after `kexec-exec: started`, with no `-snapshot`, so the launcher passes and Anaconda's
  `%pre` guard fails.
- **Evidence.** Console SHA-256 prefixes: `derived` `627dd019`, `guard` `81193e7c`, `package`
  `4144c1ce`, `storage` `bd2167f7`, `markerpost` `5a480324`, `post` `aebc23ca`, `syntax`
  `8466dd4b`, `prefail` `e5eeb45d`. The raw logs, captures and disks stay private and are not
  committed.

After the final review changed the power-off to `systemctl poweroff --force || :; echo o
>/proc/sysrq-trigger`, the `guard` and `markerpost` arms ran again on media built from commit
`0f8eed9c3edf4bb6aea8980a799d90c6970d03d1`, which carries that change. Each printed the marker
once and powered off (7 min 30 s, console `27bdf998`; 31 min 56 s, console `320dc047`). The other
arms above ran on `f5596d5`, whose code differs only by that token, an argument made
keyword-only and tests.

Earlier rounds on commits `8505580`, `d1ed8d2` and `1b5c4c2` reached the same classes while the
design settled; only the final-commit arms above count as results.

## Limits

This is QEMU evidence for Rocky 9.8 only, one run per arm. Native PowerVM was not run (#210). The
Fedora 44 fixed fixtures carry no hook and were not run. Fedora and RHEL operator media share the
rendering code and have unit tests, but no QEMU arm ran, so their Anaconda behavior is unproven.
RHEL unattended install proof waits for #97. Failure classes behind a keypress or a traceback
(operator `%pre`, operator `%post --erroronfail`, syntax errors), hangs, and failures after the
installed system boots are not covered and need an orchestrator deadline. Only the `ok` arm ran a
canonical verifier; the failure arms are console observations. No armed operator-media success
arm ran, so a working operator file completing under the appended `cmdline` is unproven.
