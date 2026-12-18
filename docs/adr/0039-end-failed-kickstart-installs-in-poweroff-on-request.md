# ADR 0039: End Failed Kickstart Installs in Power-Off on Request

## Status

Accepted. Extends [ADR 0038](0038-end-failed-launcher-gates-in-poweroff-on-request.md) past the
`kexec` handoff for Kickstart media. For media that set the ADR 0038 opt-in it amends the
composition sentence of [ADR 0034](0034-carry-operator-installer-configuration-in-the-manifest.md)
(guard, operator text, marker): that text stays as written and describes media without the opt-in.
[ADR 0040](0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md) extends that amendment to
Ubuntu operator user data. [ADR 0044](0044-watch-anaconda-for-failures-its-error-hook-misses.md)
covers the operator script failures and command errors that the Reach section lists as uncovered.

## Context

After `kexec` a failed Rocky or RHEL installer waits at an interactive prompt or in a dead console,
and ADR 0038 covers only launcher gates (epic #169). QEMU runs of Rocky 9.8 (Anaconda 34.25), with a
fixed `%onerror` section present, found where Anaconda's own hook does and does not run:

- In text mode a missing package or an incomplete storage layout asks a question or opens the
  interactive hub; `%onerror` does not run without operator input.
- A failing `%pre --erroronfail` script, including the blank-disk guard, raises before Anaconda's
  exception handler exists. The console shows a traceback and `%onerror` never runs.
- A failing `%post --erroronfail` script prints "Press ENTER to exit" in text and `cmdline` mode
  alike; `%onerror` is behind that keypress.
- With the Kickstart `cmdline` command Anaconda fails instead of asking, runs `%onerror` for
  those errors, and the hook powers the guest off.

## Decision

- **One opt-in.** The ADR 0038 `failure_poweroff` field; no new field. Without it, derived and
  composed Kickstart is byte-identical to today's.
- **One block.** With the opt-in, derived Rocky and RHEL Kickstart end with, and composed operator
  Kickstart (Fedora, Rocky, RHEL) ends after the completion marker with, a fixed block: the
  `cmdline` command, then `%onerror --interpreter=/bin/sh` printing
  `ISO_CHAIN: failed stage=installer` to the console and powering off with
  `systemctl poweroff --force || :; echo o >/proc/sysrq-trigger`. The second command exists because
  `systemctl` ignores a power-off inside the `%post` chroot ("Running in chroot, ignoring command");
  the kernel's sysrq power-off does not sync, which a failed install does not need.
  `cmdline` comes last, so it overrides an operator `text` (measured); `graphical` and `vnc` are
  unmeasured. The stage is
  always `installer`: `%onerror` cannot name the failing section.
- **Script traps.** With the opt-in, each tool-owned script (the blank-disk guard of ADR 0018, the
  derived `%post`, the completion marker of ADR 0021) gets one `EXIT` trap, after its `set -eu`,
  that prints the same marker and powers off on a nonzero status, because `%onerror` never follows
  a `%pre` or `%post --erroronfail` failure. The scripts' commands are unchanged. Operator scripts
  are not trapped, because the tool does not edit operator text (ADR 0034).
- **Refusal.** With the opt-in, `load_manifest_bytes` (so `validate-config`, `build`,
  `container-build` and request composition, before any external command) refuses an operator
  Kickstart with a line whose first word is `%onerror`, `%include` or `%ksappend`. Each line is read
  as pykickstart reads it (`shlex` with comments, no line joining, `%ksappend` by prefix), so quoted,
  escaped and commented spellings match; it also matches inside a script body or here-document,
  because refusing costs less than parsing shell. `# %onerror`, `%onerrors`, `%onerror-x`,
  `%OnError`, `echo %onerror` and a `%onerror` after other words on its line are not matches. The
  error names the field and rule and never the file's text. An inclusion's content is unknown at
  build, so its refusal keeps the hook's reach decidable; there is no merge or override.
- **Verifier.** The install verifiers shared through `_install_evidence` (Fedora, Rocky, Ubuntu)
  refuse the marker anywhere in the install or boot console; the launcher log check already
  scans the install console, so the boot console is the new coverage.
  RHEL gains it with its verifier (#97).
- **Fixed Fedora fixtures.** `fedora-44-power9.ks` and `fedora-44-powervm.ks` are unchanged and
  carry no hook; media built from them with the opt-in gets the launcher half only.
- **Ubuntu.** `error-commands` and operator user data belong to #175.

## Reach

Ends in the marker and a power-off (Rocky 9.8, QEMU): a blank-disk guard failure on derived and
operator media, a failing tool-owned `%post` (the completion marker), a missing package and an
incomplete storage layout. Does not, and stays as today: a Kickstart syntax error (console
traceback), an operator `%pre --erroronfail` failure (traceback) or `%post --erroronfail` failure
(waits for ENTER), Fedora's fixed fixtures, hangs without an error, and a guest that fails before
Anaconda starts or after it hands off the installed system. RHEL and Fedora operator
media share the rendering code and carry the same text; their Anaconda behavior is unproven here,
and no armed operator-media success arm ran on Rocky either.
See [the experiment](../experiments/2026-12-14-kickstart-failure-hook.md).

## Consequences

- Armed media installs in cmdline mode, so a Kickstart that depends on an interactive answer now
  fails instead of asking. That is the point of the opt-in; media without it keep text mode.
- An operator who needs `%onerror`, an inclusion or a different display mode leaves the opt-in
  unset; the build says so.
- The launcher's power-off is unproven on native PowerVM and so is this one (#210).
- A marker line can be interleaved with Anaconda's console redraw; the verifier matches the
  marker text anywhere in a line, and the power-off is the signal.

## Considered & rejected

- **Only an `%onerror` section.** verified: the runs above, where it never ran in text mode or after
  a `%pre` failure; a hook that waits for a keypress ends nothing.
- **Edit the operator's display command.** judgment: cost; scanning for `text` and its siblings
  repeats the parser, where a final `cmdline` wins under pykickstart without reading the file.
- **Merge or override an operator `%onerror`.** judgment: fit; the operator's hook may keep the
  guest alive or print other text, and the contract promises one marker and a power-off.
- **Trap operator scripts.** judgment: fit; rewriting operator text breaks its byte-for-byte
  contract (ADR 0034), so an operator script that fails stays uncovered.
- **Do nothing.** judgment: fit; orchestrators keep waiting out deadlines with no cause.
