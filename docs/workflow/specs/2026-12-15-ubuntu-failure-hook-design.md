# Ubuntu Failure Hook Design

ADR: [0040](../../adr/0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md). Issue #175 of
epic #169; builds on [ADR 0038](../../adr/0038-end-failed-launcher-gates-in-poweroff-on-request.md)
and [ADR 0039](../../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md).

## Problem

After `kexec`, a failed Ubuntu autoinstall stops in subiquity with no marker and no power-off.
Derived user data and operator user data carry no `error-commands`, so an orchestrator watching
partition state cannot tell the failure from a slow install.

## Success

1. With `failure_poweroff: true`, derived Ubuntu user data and composed operator user data carry one
   fixed `error-commands` list that prints `ISO_CHAIN: failed stage=installer` to the console and
   powers the guest off.
2. With the opt-in, build and `validate-config` refuse operator user data whose parsed autoinstall
   object has an `error-commands` key, before any external command runs, naming the field and rule
   and never the file's text.
3. Without the opt-in, rendered and composed user data is byte-identical to today's.
4. The Ubuntu install verifier refuses an install or boot console carrying the marker.
5. QEMU pSeries/POWER9 runs on final-commit media show the failure classes that reach the hook
   (early-command and guard failure, late-command failure, a missing package, a schema-invalid
   value; derived and operator media) and record the rest as uncovered. One armed derived install
   that succeeds keeps a marker-free console and passes the Ubuntu verifier; an armed operator
   success arm is recorded as unrun unless it runs.

## Scope

Owner: `scripts/iso_chain.py` renders and composes as for ADR 0039; no new field. The fixed
asset `assets/autoinstall/ubuntu-26.04.1.json`, the Kickstart code and the launcher are unchanged;
no ownership move is needed, and no caller or path becomes obsolete.

- **Hook.** `FAILURE_UBUNTU_ERROR_COMMANDS`, one constant of one `["sh", "-c", script]` command that
  writes the marker to `/dev/console` (a failed write is tolerated) and then runs
  `systemctl poweroff --force`. Subiquity runs it
  in the installer environment, not a chroot, and its output otherwise goes to a log. One stage,
  `installer`: the hook cannot name the failing step.
- **Rendering.** `_ubuntu_user_data` sets `error-commands` when `manifest.failure_poweroff`;
  `_operator_user_data(text, field, *, failure_poweroff)` does the same after its composition.
- **Refusal.** `_operator_autoinstall(text, field)` is the parse `_operator_user_data` already
  performs, extracted; `_refuse_operator_failure_hook` calls it for each operator Ubuntu profile and
  refuses the key `error-commands`, so `load_manifest_bytes` refuses before any external command.
  The parse admits one top-level `autoinstall` object, so no other spelling reaches subiquity;
  subiquity's `ErrorController` has no key alias. A value of `null` or `[]` is refused too.
- **Verifier.** `_install_evidence` already refuses the marker in either console; no code change.
- **Docs.** ADR 0040, the Ubuntu section of `docs/guides/verification.md`, the Ubuntu guide,
  AGENTS.md's operator-mode bullet and the QEMU experiment record.

### Failure model

1. Actors and deployments: an operator or orchestrator building media on macOS arm64 or x86_64
   Linux; subiquity 26.04.1 in the ppc64le installer under QEMU or PowerVM.
2. Invariants and assets: default media and digests unchanged; the marker never printed on a
   successful install; a hook that cannot power off leaves today's behavior.
3. Accepted: failure classes that never reach `error-commands`, listed in the guide (observed in
   QEMU); an operator `interactive-sections` that makes subiquity ask instead of fail, which is the
   operator choosing an interactive install; hangs without an error; failures before subiquity
   starts or after the installed system boots.
4. Covered elsewhere: Kickstart (#174, ADR 0039); native PowerVM (#210); openSUSE (no owner).

## Validation

- Contract: rendering. Mode: focused-test. `UbuntuUserDataTests` pins default bytes and armed bytes
  as default plus `error-commands`, derived and operator.
- Contract: refusal. Mode: focused-test. `ManifestV4Tests` declared forms (`null`, `[]`, a list),
  near misses (`early-commands`, a nested key), no echo of the file, and no external command through
  `main`.
- Contract: verifier. Mode: focused-test. `UbuntuInstallEvidenceTests` refuses the marker in each
  console.
- Contract: subiquity behavior and QEMU proof. Mode: task-test-not-applicable: emulator runs are
  not unit-testable; the [experiment record](../../experiments/2026-12-15-ubuntu-failure-hook.md)
  states commands, provenance and limits, and `just check-markdown` covers its links.
