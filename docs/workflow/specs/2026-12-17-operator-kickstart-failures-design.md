# Operator Kickstart Failure Watcher Design

ADR: [0044](../../adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md). Issue #184.

## Problem

With `failure_poweroff`, an operator `%pre --erroronfail` or `%post --erroronfail` failure and a
Kickstart command error leave the partition up with no marker: Anaconda dies in a tmux pane that
stays on screen, or waits for ENTER. The measurements behind the ADR fix what can be observed.

## Success

1. With the opt-in, composed operator Kickstart (Fedora, Rocky, RHEL) carries one fixed watcher at
   the end of the tool-owned guard `%pre`, after its disk checks. Operator text is unchanged.
2. Without the opt-in, composed Kickstart is byte-identical to today's. Derived Rocky and RHEL
   Kickstart is byte-identical with and without it.
3. On Rocky 9.8 under QEMU, the three classes each end in the
   `ISO_CHAIN: failed stage=installer` marker and a power-off.
4. On the same build, an opted-in operator install that succeeds, with a `%pre` and a `%post` that
   fail without `--erroronfail`, reboots into the installed disk with no marker and passes
   `verify-rocky-install-evidence`. A Fedora 44 opted-in operator install passes
   `verify-fedora-install-evidence` the same way.
5. The guide's coverage table, AGENTS.md, the guides and the changelog state the observed result.

## Design

- **Owner.** `scripts/iso_chain.py`: one constant, `FAILURE_KICKSTART_WATCH`, beside the ADR 0039
  constants, reusing its marker and power-off text. `_operator_kickstart` puts it before the
  guard's `%end`. No new field, kernel argument, refusal or verifier rule; a clean extension with no
  caller to migrate.
- **Start.** Last in the guard, so a failed disk check ends in the existing trap and starts no
  watcher. It is a background subshell with standard streams on `/dev/null`, `errexit` and
  `nounset` off, and `SIGHUP` ignored: Anaconda is the session leader of its pane, so its death
  sends one. `setsid` is not in Fedora 44's installer image. The command-error arm proves survival,
  because the dead pane is its only signal. systemd's `SIGTERM` still ends it at shutdown.
- **Script failure.** `sed` takes the line number from
  `Error code <n> running the kickstart script at line <n>` at the end of a log line; the header at
  that line must carry `--erroronfail` as a whole word before any `#`. It is tested first, so a
  pane status of 0 after such a failure does not end the watch by itself.
- **Dead pane.** `tmux list-panes -t anaconda:main` with `#{pane_dead} #{pane_dead_status}`: `1 0`
  ends the watcher, any other `1 ...` is a failure (a signal leaves the status empty).
- **Shutdown.** Before acting, `systemctl is-system-running` must not say `stopping`.

### Failure model

1. Actors and deployments: an operator or orchestrator building opted-in media; the ppc64le
   installer of the supported Fedora, Rocky and RHEL releases under QEMU or PowerVM.
2. Invariants: no marker or power-off on an install Anaconda finishes; operator text and media
   without the opt-in unchanged; a watcher that cannot read its inputs leaves today's behavior.
3. Accepted: a file Anaconda cannot split into sections or tokenize (no `%pre` runs; the deadline
   applies); an abbreviated or quoted `--erroronfail`, or a quoted `#` before it, in a `%post`
   header (same); a person who presses ENTER at the dialog within the polling delay of two seconds
   (Anaconda reboots); an operator script that kills the watcher or forges the log (the operator
   owns the installer environment); a second marker line after ADR 0039's own.
4. Covered elsewhere: hangs and post-boot failures (orchestrator deadline); Ubuntu (ADR 0040);
   `%traceback` (ADR 0041); RHEL unattended proof (#97); native PowerVM (#6, closed).

## Validation

- Contract: composition and unchanged bytes. Mode: focused-test. `OperatorKickstartTests`,
  `RockyKickstartTests`, `RhelKickstartTests`.
- Contract: watcher decisions. Mode: focused-test. `OperatorKickstartTests` runs the emitted text in
  `/bin/sh` with temporary paths and fake `tmux`, `systemctl` and `sleep`: fires for a fatal script
  and for a dead pane; stays silent for a script without the flag, a flag in a comment or in
  another option's value, status 0, a live pane and a stopping system.
- Contract: Anaconda behavior. Mode: task-test-not-applicable: emulator runs recorded in
  `docs/experiments/2026-12-17-operator-kickstart-failures.md` with build commit and limits.
