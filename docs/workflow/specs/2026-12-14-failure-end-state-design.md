# Opt-in Failure End State Design

ADR: [0038](../../adr/0038-end-failed-launcher-gates-in-poweroff-on-request.md). Issue #173 of
epic #169.

## Problem

A failed launcher gate ends in the initramfs emergency shell and waits forever. An orchestrator
cannot tell it from a slow install, and later installer hooks (#174, #175) have no setting to key
on.

## Success

1. Target requests v1 and v2 and manifest v4 accept optional `failure_poweroff`; only `true` is
   valid. It is digest bound and absent from canonical bytes when unset; unknown, duplicate and
   wrong-typed values are refused under existing parsing, without echoing the value.
2. Without it, canonical bytes, kernel arguments and launcher output are byte-identical to
   today's; with it, one extra argument `iso_chain.failure_poweroff=1` and both bounds hold.
3. With the opt-in, each launcher `fail` (stages `configuration`, `adapter-match`, `network`,
   `memory`, `disk`, `kexec-load`, `launcher`) prints `ISO_CHAIN: failed stage=<stage>` then runs
   `systemctl poweroff --force`. The opt-in is on when a token equals `iso_chain.failure_poweroff=1`
exactly; `parse_arguments` accepts it once. With no exact `=1` token, today's path holds.
4. A console with a line `ISO_CHAIN: failed stage=...` is refused by the install verifiers.
5. QEMU pSeries/POWER9: opt-in media with a non-blank target disk ends in the `disk` marker and
   guest power-off without operator input; the experiment record states commands, build commit
   and limits.

## Scope

Owners: `scripts/iso_chain.py` parses, composes, renders and verifies as for `hostname` and
`login_admin`; `assets/dracut/iso-chain-launch.sh` owns the end state. A clean extension; the unit
files stay unchanged. Surface also: tests, ADR 0038, `docs/guides/verification.md` launcher
section, README/AGENTS/skill mentions, `docs/experiments/`. Excluded: `%onerror`,
`error-commands` (#174, #175), operator composition (#174), PowerVM proof (#210), retry, hang
detection, reports beyond the line.

### Failure model

1. Actors and deployments: an operator or orchestrator building media on macOS or Linux; the
   launcher in the ppc64le initramfs under QEMU or PowerVM.
2. Invariants: default media, digests and launcher behavior unchanged; the marker is never
   printed on success; a power-off failure leaves today's emergency behavior.
3. Accepted: uncovered classes listed in ADR 0038 stay as today; a kernel command line truncated
   before the token is outside the model (the 2,048-byte bound is checked at build); a marker
   line lost to console buffering is accepted, because the power-off itself is the signal.
4. Covered elsewhere: installer failures (#174, #175); native PowerVM (#210).

## Validation

- Contract: field and composition. Mode: focused-test. `ManifestV4Tests` and
  `TargetRequestTests` accept/refuse/digest/default-bytes cases; red `unknown field`; green
  `python -m unittest tests.test_iso_chain.ManifestV4Tests tests.test_iso_chain.TargetRequestTests`.
- Contract: kernel argument and bounds. Mode: focused-test. Opt-in and default argument lists,
  and a bound case at the 2,048-byte edge; green with the same module run.
- Contract: launcher end state. Mode: focused-test. Harness cases per stage with a fake
  `systemctl`, default-run no-call and no-marker, and malformed-token cases; red missing marker;
  green `bash tests/test_iso_chain_launch.sh`.
- Contract: verifier. Mode: focused-test. A console with the marker before and inside the
  launcher window is refused; green with the module run.
- Contract: docs and QEMU proof. Mode: task-test-not-applicable: prose and emulator runs are not
  unit-testable; `just check-markdown` covers links and the record states its evidence.
