# ADR 0038: End Failed Launcher Gates in Power-Off on Request

## Status

Accepted. Complements [ADR 0021](0021-require-a-completion-marker-on-keyed-media.md): that
marker proves success; this decision gives a launcher failure one observable end.

## Context

A failed launcher gate prints one line and exits 1; `OnFailure=emergency.target` then waits in the
initramfs emergency shell with no timeout. An orchestrator watching only partition state cannot
tell that from a slow install (epic #169). Media built without an opt-in must not change.

## Decision

- **One optional root field.** `failure_poweroff` is a boolean accepted in target request v1 and
  v2 and in manifest v4. Only `true` is valid; it is omitted rather than `false`. It is digest
  bound, valid with any profile and with operator configuration (ADR 0034), and the shared block
  does not carry it. Without it canonical bytes, kernel arguments and launcher behavior are
  unchanged.
- **One kernel argument.** The opt-in renders as `iso_chain.failure_poweroff=1`, directly after
  `iso_chain.lpar`/`iso_chain.hostname`. The verifier's exact argument comparison covers it.
- **Direct power-off in `fail`.** The launcher scans its command line for that exact token before
  `parse_arguments`, so a `configuration` failure is covered when the token is present and well
  formed (value `1`). With it, `fail` prints the existing line, then
  `ISO_CHAIN: failed stage=<stage>` (the text before the colon), runs `cleanup`, and runs
  `systemctl poweroff --force`. If that returns, `fail` exits 1 and today's emergency target
  applies. The unit files are unchanged.
- **Marker form.** `ISO_CHAIN: failed stage=<stage>` is fixed and reusable by installer hooks.
- **Covered:** every `fail` call: `configuration`, `adapter-match`, `network`, `memory`, `disk`,
  `kexec-load`, `launcher` (download, digest, media and kexec failures end as `launcher`).
  **Uncovered, still emergency or hung:** firmware, GRUB and kernel failures before the launcher;
  a `set -eu` abort outside `fail`; a launcher killed by a signal; a malformed or repeated-with-
  other-value opt-in argument; an installer that fails or hangs after `kexec` (#174, #175).
- **Verifier.** A console line `ISO_CHAIN: failed stage=...` anywhere is failure evidence.

## Consequences

- Powered off without the ADR 0021 completion marker is a failed install for covered classes;
  the marker is never written on a failure.
- `systemctl poweroff --force` skips unit shutdown, which is safe: the launcher mounts the media
  read-only and writes only under `/run`.
- The argument adds 28 bytes to the 2,048-byte command line; the bound check still runs.
- Native PowerVM behavior of the power-off is unproven (#6).

## Considered & rejected

- **A unit-level target chosen at run time.** verified: a unit file is baked into the initramfs
  and cannot read the digest-bound manifest (`assets/dracut/iso-chain-launch.service` at 532b96d
  holds fixed text); a run-time choice needs the launcher to act anyway.
- **Change `OnFailure=` to a power-off target for every build.** judgment: fit; it changes
  default media, which the epic forbids.
- **Print the marker only, no power-off.** judgment: cost; the partition would still wait
  indefinitely, the problem the issue states.
- **Accept `failure_poweroff: false`.** judgment: cost; two canonical forms for one behavior.
- **Do nothing.** judgment: fit; orchestrators keep waiting out deadlines with no cause.
