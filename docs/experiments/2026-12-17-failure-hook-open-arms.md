# Open Failure-Hook Arms Under QEMU

Date: 2026-12-17

Issue #185, after #174, #175 and #184. Decisions:
[ADR 0039](../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md),
[ADR 0040](../adr/0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md) and
[ADR 0044](../adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md).
Verification: [Kickstart installers](../guides/verification.md#kickstart-installers) and
[Ubuntu autoinstall](../guides/verification.md#ubuntu-autoinstall).

## Result

Four arms ran on media built with `failure_poweroff: true`. The three failure arms each printed
`ISO_CHAIN: failed stage=installer` once and powered the guest off without operator input. The
armed Ubuntu operator success arm installed, kept both consoles free of the marker text and passed
`verify-ubuntu-install-evidence`.

| Arm | Media | Injected change | Marker | End | Run time |
| --- | --- | --- | --- | --- | --- |
| `gpkg` | Rocky operator | `text` replaced by `graphical`; a package the source lacks | 1 | Power-off | 8 min 44 s |
| `vpkg` | Rocky operator | `text` replaced by `vnc`; the same package | 1 | Power-off | 9 min 12 s |
| `netpost` | Rocky derived | The derived network `%post` ends in `false` | 1 | Power-off | 32 min 6 s |
| `uok` | Ubuntu operator | None; the shipped operator example | 0 | Installed-disk handoff | 25 min 0 s |

"Marker 1" counts console lines that are exactly the marker. In the three failure arms QEMU exited 0
by itself. Run times are the harness wall time from QEMU start; `uok` is the `install-ubuntu` wall
time.

- **`gpkg`.** Anaconda printed `Not asking for VNC because of an automated install`, then
  `The installation was stopped due to an error which occurred while running in non-interactive
  cmdline mode` naming the missing package, then the marker. The appended `cmdline` overrode the
  operator's `graphical`, and the run ended as the hook record's `package` arm did under `text`.
- **`vpkg`.** Anaconda started its VNC server (`Please manually connect your vnc client`), printed
  no `cmdline` message, and the marker followed with no VNC client connected. The
  appended `cmdline` did not stop `vnc` from starting its VNC server. The console does not show
  whether ADR 0039's `%onerror` hook or ADR 0044's watcher printed the marker, and the run kept no
  installer log.
- **`netpost`.** The marker followed `Running post-installation scripts` and the guest powered off
  through the kernel's sysrq power-off (`sysrq: Power Off`), the chroot path the
  [hook record](2026-12-14-kickstart-failure-hook.md)'s `markerpost` arm showed.
- **`uok`.** Its `/user-data` carried the fixed `error-commands` list. The verifier passed
  manifest, user-data, network-config, http-evidence, installation, reboot, disk-mutation and
  `installed-disk-handoff`, and the forbidden-traffic filters found no DHCP or IPv6 frames. That
  harness stops at the handoff, so the installed system's boot is not shown.

## Arms answered by earlier records

These arms of #185 were not rerun. The [watcher record](2026-12-17-operator-kickstart-failures.md)
built its media from commit `700f90feaf6b5d4cfaeefa4be2c7c2ab99313016`; `scripts/`, `assets/`
and `examples/` are identical there and at this run's media commit, so the same inputs compose the
same Kickstart text.

- **Armed Rocky operator success.** Its `ok` arm installed with tolerated failing scripts, kept a
  marker-free console and passed `verify-rocky-install-evidence`.
- **Fedora operator failures.** Its `fprefail` and `fpost` arms printed the marker and powered off.

## Inputs and execution

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs, 8,192 MiB and a fresh 20 GiB disk per arm. The guest used QEMU's user-mode network with
  its documented default addresses. The failure arms ran one at a time through a harness built on
  `qemu_command`; `uok` ran through `install-ubuntu` against its own loopback server and access log.
- **Source.** Prepared signed Rocky 9.8 and Ubuntu 26.04.1 trees were read without modification
  and served by `serve-source` on loopback. No mirror was substituted.
- **Media.** The initramfs was built in the pinned initramfs container, and each ISO in the pinned
  builder container, from a clean detached clone of commit
  `22983f0ae9a58ee7f0fc675b09d82b1b7b2878df`; the initramfs's embedded launcher compared byte for
  byte with the asset. The `netpost` ISO came from a private, unpushed commit on top of it whose only
  change adds one line, `false`, after the derived network `%post`'s `restorecon` line in
  `_kickstart`. Each composed `ks.cfg` was read back from its ISO: the operator arms carry their
  `graphical` or `vnc` line, then the appended `cmdline` and `%onerror` section.
- **Operator files.** The shipped Rocky and Ubuntu operator examples with a throwaway key and the
  change each arm names; the Ubuntu example's addresses were replaced by QEMU's user-mode values.
- **Evidence.** Console SHA-256 prefixes: `gpkg` `e030bc2e`, `vpkg` `3639656d`, `netpost`
  `e8bb8e02`, `uok` install `7649221c` and boot `ed483f28`. Raw logs, captures and disks stay private.

## Limits

This is QEMU evidence, one run per arm; native PowerVM was not run (#210). RHEL operator media carry
the same text as Rocky and were not run (#97). The display arms were failure arms only: a working
operator file that selects `graphical` or `vnc` was not installed, and `vpkg` leaves open which
mechanism ended it. `vnc` with a password, or with a client connected, was not run. The `netpost`
fault was a line added at build time, not a real network-configuration failure. The failure arms
are console observations; only `uok` ran a canonical verifier.
