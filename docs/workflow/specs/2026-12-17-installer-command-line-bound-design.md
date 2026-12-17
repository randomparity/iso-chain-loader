# Installer Command-Line Bound Design

ADR: [0042](../../adr/0042-bound-the-installer-command-line-at-build-and-launch.md). Issue #176.

## Problem

The 2,048-byte PowerPC limit is checked for the launcher's kernel arguments only. The line that
`assets/dracut/iso-chain-launch.sh` builds for the installer kernel reaches `kexec` unchecked, and
a RHEL manifest with a long source can overflow it while passing the launcher bound.

## Success

1. `validate-config`, `build` and `container-build` refuse a manifest when the installer line of a
   carried profile has more than 2,047 bytes, before any external command. The error names the
   fields to shorten and echoes no source, path, host name or profile name.
2. `execute_kexec` refuses a line of more than 2,047 bytes before `kexec -l`, printing
   `installer-command-line: failed` through `fail`, with the ADR 0038 marker when opted in.
3. For Fedora, Rocky, RHEL, Ubuntu and openSUSE, in each keyless and unattended form the build
   supports, the Python line equals the line the launcher's own functions emit for the kernel
   arguments the build writes.
4. A line of 2,047 bytes passes both checks and one of 2,048 bytes fails both.
5. Lines within the cap, digests, media bytes and launcher output are unchanged.
6. One unattended Rocky 9.8 install under QEMU pSeries/POWER9 passes the new gate on media and an
   initramfs built from the final source commit, recorded with its limits.

## Scope

The launcher stays the owner of the line; `scripts/iso_chain.py` gains `_anaconda_handoff` beside
`_ubuntu_handoff` and `_opensuse_handoff`, one selector over the three, and one check called from
`_configuration_manifest`, which `validate-config`, `build` and `container-build` already share. A
clean extension: no caller moves and no path becomes obsolete. The launcher gains one gate. Also
changed: tests, ADR 0042 and the Status notes in ADR 0036 and ADR 0038, the stage table in
`docs/guides/verification.md`, the bound in `AGENTS.md`, and the experiment record. Excluded:
moving verifier key checks onto the mirror, the limit itself, GRUB entry bounds, and native
PowerVM proof (#6, now closed).

## Failure model

1. Actors and deployments: an operator or orchestrator building media on macOS or Linux from a
   manifest it wrote; the launcher in the ppc64le initramfs, under QEMU or PowerVM, in the C locale.
2. Invariants: the source credential never reaches an error; build and launcher agree on the cap;
   manifests whose lines fit keep their digests and media.
3. Accepted: the launcher gate runs after the downloads, because the cost is one failed boot that
   the build check already prevents for its own media; a launcher line changed without its mirror
   is caught by tests, not at run time.
4. Covered elsewhere: the launcher's own line (`_kernel_arguments`); the content of each value
   (manifest and launcher validation); native PowerVM (#6, now closed).

### Threat model

Boundary widened: none; no new input is read. Actors: the operator who writes the manifest is
trusted, and anyone who reads build output is not trusted with the source credential. Control: the
error text is fixed. Out of scope: a hostile launcher ISO,
which the digest binding covers.

## Validation

- Contract: mirror equals launcher. Mode: focused-test. `InstallerCommandLineTests` runs the
  launcher's `parse_arguments` and line functions under `/bin/sh` per distribution and form; red:
  `_installer_command_line` is missing.
- Contract: both caps at the bound and one over. Mode: focused-test. Same class, per distribution.
- Contract: build-side refusal, privacy and no external command. Mode: focused-test. A RHEL FTP
  source that passes `_kernel_arguments` is refused by the three commands; red: it is accepted.
  The fixture is keyless with a short repository path; other layouts hit the launcher bound first.
- Contract: launcher stage, marker and no `kexec` call. Mode: focused-test.
  `tests/test_iso_chain_launch.sh`; red: `kexec -l` is called.
- Contract: documentation and QEMU proof. Mode: task-test-not-applicable: the prose has no
  executable reader and an emulator run is not a unit test; `just check-markdown` checks links and
  the experiment states its evidence.
