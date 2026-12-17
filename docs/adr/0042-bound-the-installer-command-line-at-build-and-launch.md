# ADR 0042: Bound the Installer Command Line at Build and Launch

## Status

Accepted. Supersedes the sentence of
[ADR 0036](0036-accept-an-installed-host-name-separate-from-the-partition-name.md) that the
installer command line is not bounded at build, and adds one stage to the covered list of
[ADR 0038](0038-end-failed-launcher-gates-in-poweroff-on-request.md). The rest of both decisions
stands.

## Context

PowerPC kernels take a command line of at most 2,048 bytes including the final NUL. The build
bounds the launcher's own line, but the launcher builds a second line for the installer kernel and
gave it to `kexec` unchecked (issue #176). For RHEL that line repeats the source and the repository
path in `inst.addrepo`, so a manifest with a long source can pass the launcher bound and still
overflow it. The guest result was undefined: a failed load or a truncated installer line.

## Decision

- **One cap.** Both checks refuse more than 2,047 bytes of content, the launcher line's existing
  rule: content plus one NUL must not exceed `MAX_COMMAND_LINE_BYTES`.
- **Build.** The launcher owns the line. `scripts/iso_chain.py` mirrors it for each supported
  distribution and checks every carried profile where `validate-config`, `build` and
  `container-build` load the manifest, before any external command. The error names the fields to
  shorten, never their values or the profile name, which manifest errors already withhold: an FTP
  source carries a credential (ADR 0027).
- **Launcher.** `execute_kexec` counts the bytes of the line it is about to load and ends an
  over-long one in `fail 'installer-command-line: failed'`, before `kexec -l`. With
  `failure_poweroff` the marker is `ISO_CHAIN: failed stage=installer-command-line`.
- **Alignment.** Tests run the launcher's own functions on the build's kernel arguments and compare
  the whole line to the mirror, for every distribution, keyless and unattended.

## Consequences

- A manifest whose installer line is over the cap was accepted before and is now refused. No
  shorter line changes, and neither do digests or media. In the layouts measured only keyless RHEL
  with a source near 900 bytes reaches this refusal; elsewhere the launcher bound is hit first.
- A change to a launcher command-line function must change its mirror; the tests fail otherwise.
- The launcher gate matters only for media built by other tooling or an older build with a newer
  initramfs, because this build refuses such a manifest. It runs after the downloads, since the
  line is complete only at the handoff.
- The evidence verifiers still compare selected Anaconda keys, not the whole mirrored line.

## Considered & rejected

- **Check only in the launcher.** judgment: cost; every value is known at build, and a failure on
  the target costs a boot and the downloads.
- **Check only at build.** judgment: fit; the issue asks for both, and the initramfs is prepared
  separately from the ISO, so the launcher cannot assume which build produced its arguments.
- **Bound the RHEL source length instead.** judgment: fit; routes, DNS, host name and repository
  path share the line, so a per-field limit would refuse lines that fit or miss ones that do not.
- **Do nothing.** judgment: fit; a truncated line can drop `inst.ks` or `ipv6.disable=1` with no
  failure the launcher reports.
