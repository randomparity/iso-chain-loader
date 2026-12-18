# ADR 0040: End Failed Ubuntu Autoinstalls in Power-Off on Request

## Status

Accepted. Extends [ADR 0038](0038-end-failed-launcher-gates-in-poweroff-on-request.md) past the
`kexec` handoff for Ubuntu media, as [ADR 0039](0039-end-failed-kickstart-installs-in-poweroff-on-request.md)
does for Kickstart. For media that set the ADR 0038 opt-in it amends the composition sentence of
[ADR 0034](0034-carry-operator-installer-configuration-in-the-manifest.md) (guard, operator text,
marker) for operator user data: that text stays as written and describes media without the opt-in.

## Context

After `kexec` a failed Ubuntu autoinstall stops in subiquity with no marker and no power-off
(epic #169). Subiquity 26.04.1 (snap revision 7406) runs the autoinstall `error-commands` list
only from its top-level exception handler, in the installer environment, with output going to the
journal unless a command writes to the console itself. QEMU pSeries/POWER9 runs of 26.04.1 with a fixed
hook present found where that handler does and does not run (see
[the experiment](../experiments/2026-12-15-ubuntu-failure-hook.md)):

- A failing `early-commands` entry, including the blank-disk guard, a failing `late-commands`
  entry, a package the offline install cannot find and a schema-invalid value reach the hook, and
  `systemctl poweroff --force` powers the guest off.
- An unrecognised top-level key only warns, and an unknown layout name installs anyway: neither
  fails.

## Decision

- **One opt-in.** The ADR 0038 `failure_poweroff` field; no new field. Without it, derived and
  composed user data is byte-identical to today's.
- **One list.** With the opt-in, derived user data and composed operator user data carry
  `error-commands` holding one `["sh", "-c", script]` command: print
  `ISO_CHAIN: failed stage=installer` to `/dev/console`, then `systemctl poweroff --force`. The
  stage is always `installer`: the hook cannot name the failing step. No sysrq fallback: the
  command runs outside a chroot, and every measured run powered off.
- **Refusal.** With the opt-in, `load_manifest_bytes` (so `validate-config`, `build`,
  `container-build` and request composition, before any external command) refuses operator user
  data whose parsed autoinstall object has an `error-commands` key, whatever its value. The parse is
  the one operator composition already applies: one top-level `autoinstall` object, duplicate keys
  refused, so no other spelling reaches subiquity, whose error controller has no key alias. The
  error names the field and rule and never the file's text. There is no merge or override.
- **Verifier.** The shared `_install_evidence` already refuses the marker in either console; an
  Ubuntu test pins it.
- **Uncovered.** An operator `interactive-sections` that makes subiquity ask instead of fail, hangs
  without an error, failures before subiquity starts, and failures after the installed system boots.

## Consequences

- An operator who needs their own `error-commands` leaves the opt-in unset; the build says so.
- The power-off is unproven on native PowerVM (#210), as for ADR 0038 and ADR 0039.
- A forced power-off drops the installer's RAM-resident logs and leaves a partly written disk; the
  next install's blank-disk guard then refuses it until the disk is cleared.
- Subiquity echoes a running command's text to the console, so a failing install prints text that
  matches the marker pattern two to four more times than the one marker line; the verifier matches
  the marker anywhere in a line.

## Considered & rejected

- **Merge an operator's `error-commands` with the fixed list.** judgment: fit; the operator's
  commands may keep the guest alive or print other text, and the contract promises one marker and a
  power-off.
- **Override an operator's `error-commands`.** judgment: fit; silently dropping an operator's
  commands breaks the byte-for-byte contract of ADR 0034.
- **A sysrq fallback after `systemctl`.** verified: six QEMU arms of 26.04.1 on commit d13ac52
  (derived and operator guard, early, late, package and schema failures) each ended in
  `reboot: Power down` from `systemctl poweroff --force` alone.
- **Only `shutdown: poweroff`.** verified: in subiquity snap 7406 (`server/server.py`,
  `server/controllers/shutdown.py`) `ShutdownController` acts after the install completes, while the
  error handler runs `error-commands` and then sets the error state; no shutdown follows.
- **Do nothing.** judgment: fit; orchestrators keep waiting out deadlines with no cause.
