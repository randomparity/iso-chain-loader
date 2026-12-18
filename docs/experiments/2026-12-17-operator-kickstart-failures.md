# Operator Kickstart Failures Under QEMU

Date: 2026-12-17

Issue #184, after #174. Decision:
[ADR 0044](../adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md).
Verification: [Kickstart installers](../guides/verification.md#kickstart-installers).

## Result

Operator Kickstart media built with `failure_poweroff: true` printed
`ISO_CHAIN: failed stage=installer` once and powered the guest off after a failed operator
`%pre --erroronfail`, a failed operator `%post --erroronfail` and an unknown Kickstart command.
Operator files with scripts that fail without the flag installed, reached the installed-disk handoff
and passed their verifiers on Rocky 9.8 and Fedora 44.

| Arm | Operator file | Marker | End | Run time |
| --- | --- | --- | --- | --- |
| `prefail` | Rocky; `%pre --erroronfail` exits 1 | 1 | Power-off | 7 min 14 s |
| `syntax` | Rocky; unknown command | 1 | Power-off | 7 min 30 s |
| `post` | Rocky; `%post --erroronfail` exits 1 | 1 | Power-off | 32 min 48 s |
| `ok` | Rocky; `%pre` and `%post # not --erroronfail` each exit 3 | 0 | Installed-disk handoff | 33 min 47 s |
| `fprefail` | Fedora; `%pre --erroronfail` exits 1 | 1 | Power-off | 8 min 24 s |
| `fpost` | Fedora; `%post --erroronfail` exits 1 | 1 | Power-off | 43 min 48 s |
| `fok` | Fedora; the two scripts of `ok` | 0 | Installed-disk handoff | 45 min 55 s |

In the failing arms QEMU exited 0 by itself. `ok` passed `verify-rocky-install-evidence` and `fok`
passed `verify-fedora-install-evidence`, including `installed-disk-handoff`, with no DHCP or IPv6
frames. That harness stops at the handoff, so the installed system's boot is not shown. The Anaconda
log on the installed Rocky disk records both tolerated failures as `Error code 3`, so the watcher
read them and did not act. On Fedora 44 that log holds the `%pre` failure only: `%post` runs in an
Anaconda module that logs to the journal.

In `fpost` Anaconda printed `Running in cmdline mode, no interactive debugging allowed.` and the
marker followed, with no `Press ENTER to exit`. The run does not tell whether ADR 0039's hook or the
watcher's dead-pane test printed it.

## What Anaconda does without the watcher

Before any code was written, five Rocky 9.8 arms ran on media built from commit
`5e8e00289d435f8504ba151e76558cdd7c95a94f` with the setting, which already selects `cmdline`. A
probe started by an extra operator `%pre` logged the process list, the tmux panes and the unit
state in the first three arms. No arm printed the marker; the harness stopped each.

| Arm | Console | Anaconda | tmux pane | `anaconda.service` |
| --- | --- | --- | --- | --- |
| `%pre --erroronfail` | Traceback, `Pane is dead` | Gone | Dead, status 1 | `active (running)` |
| Unknown command | `Pane is dead` | Gone | Dead, status 1 | `active (running)` |
| `%post --erroronfail` | `Press ENTER to exit` | Waiting on the terminal | Alive | `active (running)` |
| Unbalanced quote | `Pane is dead` | Gone | Dead, status 1 | Not observed |
| Missing `%end` | `Pane is dead` | Gone | Dead, status 1 | Not observed |

- The log line `Error code 1 running the kickstart script at line N` names the failed script's
  section header in `/run/install/ks.cfg` for both script arms.
- In the last two arms Anaconda ran no `%pre`, so neither the guard nor the watcher can start. They
  stay uncovered.
- The probe, a background child of a `%pre` script, outlived Anaconda.

## Inputs and execution

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode, two
  CPUs and a fresh 20 GiB disk per arm, with 8,192 MiB for Rocky and 32,768 MiB for Fedora. The
  guest used QEMU's user-mode network with its documented default addresses. `ok` and `fok` ran
  through `install-rocky` and `install-fedora`; the failing arms ran through a harness built on
  `qemu_command`.
- **Source.** Prepared signed Rocky 9.8 and Fedora 44 trees were read without modification and
  served by a loopback `serve-source`. No mirror was substituted.
- **Media.** The initramfs and launcher ISOs of the result arms were built in the pinned containers
  from a clean detached checkout of commit `700f90feaf6b5d4cfaeefa4be2c7c2ab99313016`.
- **Operator files.** The shipped Rocky and Fedora operator examples with a throwaway key and the one
  change each arm names.
- **Evidence.** Console SHA-256 prefixes: `prefail` `5f86e54d`, `syntax` `c7f548bf`, `post`
  `e546a9be`, `ok` install `baad37cc` and boot `95c3c05c`, `fprefail` `1ea4ed3d`, `fpost`
  `7e9656fb`, `fok` install `2c31695f` and boot `2b770a7b`. Without the watcher: `%pre`
  `d1bb8f52`, unknown command `3275eceb`, `%post` `7c2ba297`, quote `ca485730`, missing `%end`
  `7f9d2677`. Raw logs, captures and disks stay private.

## Limits

This is QEMU evidence, one run per arm; native PowerVM was not run (#210). A Kickstart
command error was not run on Fedora. RHEL operator media carry the same text and were not run
(#97). An unknown section was not run. Files whose structure Anaconda cannot read, hangs without an
error, and failures after the installed system boots stay uncovered and need an orchestrator
deadline.
