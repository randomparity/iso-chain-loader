# Installer Command-Line Bound Plan

Goal: refuse an installer kernel command line over the PowerPC limit at build and at launch.
Architecture: Python mirrors the launcher's line per distribution and checks it where every build
command loads the manifest; the launcher checks the real line before `kexec -l`.
Tech stack: Python 3.14 standard library, POSIX sh, unittest, Bash harness, `just`.
Spec: [design](../specs/2026-12-17-installer-command-line-bound-design.md). ADR: 0042.
Expected implementation size: 150–260 changed lines (M) — about 60 in `scripts/iso_chain.py`, 5 in
the launcher, 130 in tests and 20 in guides; the experiment record is extra.

## Global Constraints

Standard library only; annotate functions; 100 columns; errors name the field and rule and never
echo manifest values. The cap is content plus one NUL at most `MAX_COMMAND_LINE_BYTES` (2048).
Fitting lines, digests and media stay byte-identical. The verifiers are not changed. Gate:
`just check`, which includes `just check-tests`. Commit each task; revert its commit to roll back.

## Task 1: Build mirror and bound

Files: `scripts/iso_chain.py`, `tests/test_iso_chain.py`.
Consumes (existing): `_ubuntu_handoff(manifest, profile, label: str | None) -> list[str]`,
`_opensuse_handoff(manifest, profile) -> list[str]`, `_volume_id(digest: str) -> str`,
`_appstream_path(profile) -> str`, `_profile_kickstart(manifest, name) -> tuple[Artifact, bytes |
None] | None`, `_profile_user_data(manifest, name) -> bytes | None`, `_manifest_error(field, text)`.
Produces: `_anaconda_handoff(manifest: Manifest, profile: InstallerProfile, kickstart: str | None)
-> list[str]`, where `kickstart` is the `inst.ks` value;
`_installer_command_line(manifest: Manifest, digest: str, name: str) -> str`;
`_check_installer_command_line(manifest: Manifest, digest: str, name: str) -> None`.

Verification:

- Contract: mirror equals launcher for each distribution and form. Mode: focused-test.
  `InstallerCommandLineTests`; red: attribute missing; green
  `.venv/bin/python -m unittest tests.test_iso_chain.InstallerCommandLineTests`.
- Contract: the cap at 2,047 and 2,048 bytes per distribution. Mode: focused-test. Same command;
  red: no error at 2,048.
- Contract: `validate-config`, `build` and `container-build` refuse a RHEL FTP source that fits the
  launcher bound, echo no source and run no command. Mode: focused-test. Same command; red:
  accepted. Fixture: keyless RHEL, repository `/BaseOS/ppc64le/os`, one route, no host name and a
  source near 900 bytes; the usual fixture paths hit the launcher bound first.

Steps:

1. Write the tests. The launcher line comes from `/bin/sh -c` on the launcher text without its final
   `main "$@"` line, followed by `parse_arguments` and the distribution's line function, with
   `ISO_CHAIN_CMDLINE` set to the joined `_kernel_arguments`. Use two routes and two DNS servers for
   the Anaconda family, and a host name. Set `LC_ALL=C`, as the Bash harness does. The
   per-distribution cap tests call `_check_installer_command_line` directly.
2. Run the green command; expect the stated red failures.
3. Add `_anaconda_handoff` after `_opensuse_handoff`, in the launcher's order: `inst.text`,
   `rd.neednet=1`, `ifname=iso0:<mac>`, `ip=<ip>::<default gateway>:<netmask>:<host>:iso0:none`, one
   `rd.route=<destination>:<gateway>:iso0` per route, one `nameserver=<ip>` per server, `inst.ks=`
   when present, `inst.repo=<source><path>`, for RHEL
   `inst.addrepo=AppStream,<source><appstream path>`, `console=hvc0`, `ipv6.disable=1`.
4. Add the selector and check, and call the check for every carried profile at the end of
   `_configuration_manifest`. Error text, through `_manifest_error("profiles", ...)`: `installer
   kernel command line exceeds the 2,048-byte PowerPC limit; shorten the source, repository path,
   hostname or routes (ADR 0042)`.
5. Run the green command, then `just check`; commit.

## Task 2: Launcher gate

Files: `assets/dracut/iso-chain-launch.sh`, `tests/test_iso_chain_launch.sh`,
`tests/test_iso_chain.py`.
Consumes: `fail()` and `execute_kexec()`. Produces: stage `installer-command-line`.

Verification:

- Contract: an over-long line ends in the stage, with the marker and power-off only when opted in,
  and `kexec` is not called. Mode: focused-test. RHEL case in the harness; red: `kexec -l` called;
  green `bash tests/test_iso_chain_launch.sh` printing `launcher shell tests: passed`.
- Contract: the launcher accepts 2,047 bytes and refuses 2,048. Mode: focused-test.
  `InstallerCommandLineTests` calls `execute_kexec` with a stub `kexec`; red: 2,048 accepted.

Steps:

1. Add the harness case: a RHEL command line whose source has a long path, with and without
   `iso_chain.failure_poweroff=1`. Add the `execute_kexec` boundary test; it sets a
   non-empty `ISO_CHAIN_CMDLINE`, because macOS has no `/proc/cmdline`, and `LC_ALL=C`.
   Observe both red.
2. Make this the first statement of `execute_kexec`, with a comment naming ADR 0042 and the NUL:
   `(LC_ALL=C; [ "${#1}" -lt 2048 ]) || fail 'installer-command-line: failed'`. The initramfs
   installs no `wc`, and `LC_ALL=C` makes `${#1}` count bytes.
3. Run both green commands. Then show the tests bite with one controlled fault at a time, reverting
   each: change one token of a launcher line function, move the launcher cap by one byte, and move
   the Python cap by one byte. Run `just check`; commit.

## Task 3: Documentation and proof

Files: the Status sections of `docs/adr/0036-*` and `docs/adr/0038-*` (one note each, the only edit
a merged ADR permits), `docs/guides/verification.md` (stage table), `docs/guides/sources.md` (why
a long source is refused), `AGENTS.md` (bound), `docs/experiments/` record,
`.secrets.baseline` only if covered lines move.

Verification:

- Contract: links and formatting. Mode: focused-test. `just check-markdown` exits 0.
- Contract: the install passes the gate. Mode: task-test-not-applicable: a QEMU pSeries/POWER9 run
  needs private media and tens of minutes; the record names its commit, digests, verdict and limits.

Steps:

1. Edit the documents; run `just check`; commit. If branch review later changes `scripts/` or
   `assets/`, run step 2 again, so the media come from the final source commit.
2. Follow `docs/guides/rocky.md`: prepare the initramfs, build keyed media, `install-rocky`, then
   `verify-rocky-install-evidence`, all from that commit and in a fresh private directory.
3. Write the record, run `just check-markdown`, commit, and stop every started process.
