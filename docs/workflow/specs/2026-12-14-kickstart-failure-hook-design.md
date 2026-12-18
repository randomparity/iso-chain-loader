# Kickstart Failure Hook Design

ADR: [0039](../../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md). Issue #174 of
epic #169; builds on [ADR 0038](../../adr/0038-end-failed-launcher-gates-in-poweroff-on-request.md).

## Problem

After `kexec`, a failed Anaconda install waits at an interactive prompt or sits in a crashed
console. Derived Rocky and RHEL Kickstart and operator Kickstart carry no `%onerror`, so an
orchestrator watching partition state cannot tell the failure from a slow install.

## Success

1. With `failure_poweroff: true`, derived Rocky and RHEL Kickstart and composed operator Kickstart
   (Fedora, Rocky, RHEL) carry one fixed block: the `cmdline` command and an `%onerror` section
   that prints `ISO_CHAIN: failed stage=installer` and powers off. The
   tool-owned scripts (the blank-disk `%pre` guard, the derived `%post` and the completion
   marker) end in the same two actions through an `EXIT` trap.
2. With the opt-in, build and `validate-config` refuse an operator Kickstart with a line whose
   first token is `%onerror`, `%include` or `%ksappend`, before any external command runs, naming
   the field and rule and never the file's text.
3. Without the opt-in, rendered and composed Kickstart is byte-identical to today's.
4. Every install verifier refuses an install or boot console carrying the marker.
5. The fixed Fedora 44 fixtures are unchanged and stay uncovered.
6. QEMU pSeries/POWER9 runs show which failure classes reach the hook; the rest are recorded as
   uncovered.

## Findings that fix the design

QEMU runs of Rocky 9.8 (Anaconda 34.25) before any design choice, each with the opt-in and a
`%onerror` section, found:

- In text mode a missing package or an incomplete storage layout asks a question or opens the
  interactive hub, and `%onerror` does not run without operator input.
- A failing `%pre --erroronfail` raises before Anaconda installs its exception handler and the
  console shows a traceback; `%onerror` never runs. A Kickstart syntax error ends the same way.
- A failing `%post --erroronfail` prints "Press ENTER to exit" in text and `cmdline` mode alike;
  `%onerror` is behind that keypress.
- With the `cmdline` command, Anaconda fails instead of asking, runs `%onerror` and the hook
  powers the guest off, for the missing package and the incomplete storage layout.

Hence the block selects `cmdline`, and every tool-owned `%pre` and `%post`, which `%onerror`
cannot reach, carries a trap. An operator `%pre` or `%post` failure is uncovered: the tool does not
edit operator text (ADR 0034).

## Decisions

- **Owner.** `scripts/iso_chain.py` renders and composes as for `login_admin`; no new field.
  `FAILURE_KICKSTART_HOOK` is one constant, appended last to a derived Rocky or RHEL Kickstart and
  after the completion marker in composition. A clean extension of `_kickstart` and
  `_operator_kickstart`; the templates and fixtures stay unchanged, and with the opt-in
  `_arm_scripts` inserts one trap line after each tool-owned `set -eu`: the guard's `%pre`, the
  derived `%post` and the completion marker.
- **Stage.** One stage name, `installer`: `%onerror` cannot name the failing section.
- **Power-off.** `systemctl poweroff --force || :`, then `echo o >/proc/sysrq-trigger`: a run of the
  completion marker's trap showed `systemctl` ignoring a power-off inside the `%post` chroot.
- **Operator display mode.** The block's trailing `cmdline` overrides an operator `text`
  (measured: see the experiment record); `graphical` and `vnc` are unmeasured, and the operator's
  other commands are unchanged.
- **Detection rule.** Each physical line (split on LF; the operator-text grammar already refuses
  CR and the other separators) is stripped and read with `shlex.split(comments=True)`, as
  pykickstart reads a section or inclusion line; it matches when the first word is exactly
  `%onerror`, `%include` or `%ksappend`, or when the stripped line starts with `%ksappend`, which
  pykickstart's preprocessor matches by prefix. Lines are not joined: pykickstart reads
  `reboot \` then `%onerror` as two lines. A match inside a script body or here-document is also
  refused, since refusing is cheaper than parsing the shell. Quoted and escaped spellings
  (`%'onerror'`, `\%onerror`), a trailing comment (`%onerror#c`) and a comment line ending in a
  backslash all match. Near misses are accepted: `# %onerror`, `%onerrors`, `%onerror-x`,
  `%OnError`, `%on error`, `echo %onerror`, `reboot # %onerror`, and an unbalanced quote, which is
  a Kickstart syntax error before any hook runs. The rule was checked against pykickstart from
  Fedora 44: every form it registers as an `%onerror` script is refused, and every form it rejects
  or ignores is accepted.
- **Inclusions.** `%include` and `%ksappend` are refused under the opt-in because their content
  is unknown at build time and could declare `%onerror` or `cmdline`'s opposite; without the
  opt-in they stay accepted.
- **Where.** `_refuse_operator_failure_hook` runs in `load_manifest_bytes` beside the other
  operator-mode checks, so `validate-config`, `build`, `container-build` and the target-request
  composition refuse before any external command, and the error names only the field.
- **Verifier.** `_install_evidence`, shared by the Fedora, Rocky and Ubuntu install verifiers,
  refuses the marker in either console; `verify_launcher_log` already refuses it in the launcher
  window. RHEL has no install verifier yet (#97) and takes this check when it gains one.
- **ADR vehicle.** A new ADR 0039 complements 0038 and amends the composition sentence of ADR 0034
  for opt-in media; ADR 0034's text is not edited. AGENTS.md's operator-mode bullet is updated
  and phrased so an Ubuntu `error-commands` clause (#175) can sit beside it.

### Failure model

1. Actors and deployments: an operator or orchestrator building media; Anaconda in the ppc64le
   installer under QEMU or PowerVM.
2. Invariants: default media and digests unchanged; the marker is never printed on success; a
   hook that cannot power off leaves today's behavior.
3. Accepted: failure classes that never reach the hook, listed in the guide, stay as today
   (Kickstart syntax errors, an operator `%pre` or `%post` `--erroronfail` failure, Fedora's
   fixed fixtures, hangs without an error, failures before Anaconda starts or after it hands off
   the installed system).
4. Covered elsewhere: Ubuntu `error-commands` (#175); native PowerVM (#210); RHEL install proof
   (#97).

## Validation

- Contract: rendering. Mode: focused-test. `RockyKickstartTests` and `RhelKickstartTests` pin the
  default text and the armed text as the default plus the trap plus the hook;
  `OperatorKickstartTests` pins composition and every operator distribution's media bytes.
- Contract: refusal. Mode: focused-test. `ManifestV4Tests` declared and near-miss forms, the
  inclusion forms, no echo of the file, and no external command through `main`.
- Contract: verifier. Mode: focused-test. `RockyInstallEvidenceTests` and
  `FedoraInstallEvidenceTests` refuse the marker in each console.
- Contract: Fedora fixtures. Mode: focused-test. `InstallTests` asserts neither fixture names
  `%onerror`.
- Contract: Anaconda behavior and QEMU proof. Mode: task-test-not-applicable: emulator runs are
  not unit-testable; the [experiment record](../../experiments/2026-12-14-kickstart-failure-hook.md)
  states commands, provenance and limits, and `just check-markdown` covers its links.
