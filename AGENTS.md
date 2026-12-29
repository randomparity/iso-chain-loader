# Repository Guidelines

## Purpose and authoritative references

This stdlib-only Python CLI builds and exercises an optical bootstrap chain targeting **ppc64le
POWER9**, with `powerpc-ieee1275` GRUB, a dracut/systemd launcher and `kexec` installer handoff.
Development hosts are **macOS arm64 or x86_64 Linux**; host and target architectures are separate.
Supported profiles are Fedora 44, Rocky 9.8, RHEL 9.0 to 10.3 (interactive or
unattended, [ADR 0028](docs/adr/0028-add-rhel-installer-profiles.md),
[ADR 0031](docs/adr/0031-install-rhel-unattended-from-a-derived-kickstart.md)), Ubuntu 26.04.1 and openSUSE Leap 15.6.

Start with the README's [task chooser](README.md#choose-a-task) and
[host/task prerequisites](README.md#host-and-task-prerequisites). Use the [guides'](docs/guides/) worked sequences
for preparation, construction and evidence collection; do not duplicate that operator manual here.
The [manifest/media design](docs/workflow/specs/2026-10-01-iso-carried-artifacts-design.md) and
accepted [ADRs](docs/adr/) govern the contracts; ADR 0011 withdraws the old verified-bundle path.
Issue #6 covered HMC/VIOS orchestration for the first POWER9 run. The orchestration project
owns HMC/VIOS changes. [Issue #210](https://github.com/randomparity/iso-chain-loader/issues/210)
tracks native PowerVM installer evidence beyond readiness. Each live run needs separate operator
approval. Firmware security remains separate.

## Binding safety and data contracts

- **No fallbacks:** no DHCP, IPv6, alternate profile/source, redirects, or credentials outside an
  authenticated `ftp://` source's userinfo. Select the exact MAC and configure static IPv4.
- Public sources require HTTPS. Plain HTTP admits only loopback/RFC 1918 IPv4; plain FTP admits
  bounded userinfo for any host. Reject FTPS, other credentials, queries and fragments. Keep build
  and launcher validation aligned ([HTTP](docs/adr/0026-restrict-plain-http-to-private-ipv4-sources.md),
  [FTP](docs/adr/0027-accept-plain-ftp-sources-with-userinfo.md),
  [credential exposure](docs/adr/0016-assess-authenticated-ftp-sources.md)).
- Manifest v4 is the single source of truth; reject v3 with a regeneration hint. Reject duplicate
  keys, unknown fields, wrong types, noncanonical MAC/IPv4/URL paths and invalid profile lookups.
  Preserve exact profile field sets and supported release/network restrictions; see the
  [profile sequences](README.md#support-matrix) and `ManifestV4Tests`.
- Canonical JSON is UTF-8, `ensure_ascii=False`, sorted keys, separators `(',', ':')`, plus one
  newline. Bind its SHA-256 into the media and kernel arguments. Bound manifests and target
  requests to 2 MiB; reject oversized input rather than truncating it. Retain the other `MAX_*`
  limits for artifacts, metadata, Kickstart, logs and captures.
- Verify exact artifact sizes and SHA-256 values before use. Preserve signed source anchors,
  digest-checked ISO-carried installer content and profile-specific handoff restrictions.
  Keep the launcher's and the installer's kernel command lines within 2,048 bytes including the
  final NUL, checked at build and, for the installer's, again before `kexec`; a change to a launcher
  command-line function changes its Python mirror
  ([ADR 0042](docs/adr/0042-bound-the-installer-command-line-at-build-and-launch.md)). Keep GRUB
  entries under 1,024 bytes, using top-level argument variables for PowerVM CAS replay.
- Preserve no-replace/no-symlink publication: real regular inputs, exclusive output creation,
  no existing destination, hard-link media publication and portable no-replace directory rename
  ([ADR 0010](docs/adr/0010-portable-no-replace-publication.md)).
- Refuse an unbound storage controller and require exactly one non-optical disk with zero first
  and last MiB before installer handoff. Preserve repeated unattended installer guards
  ([blank disk](docs/adr/0018-boot-installed-disk-and-require-blank-target.md),
  [drivers](docs/adr/0022-refuse-a-storage-controller-without-a-driver.md)).
- Newly built optical media starts the selected Linux launcher without installed-disk searches
  or an automatic installed-disk menu. Select the disk in firmware or detach the ISO to boot an
  installed system. Preserve installer completion-marker production; markers no longer select
  boot targets ([ADR 0054](docs/adr/0054-boot-installed-systems-directly-from-disk.md)).
- Manifest and target `overwrite_disk` is optional, only `true`, digest bound and valid with any
  media. Every ISO boot starts the selected launcher; the option skips only the zero
  check in the launcher (`iso_chain.overwrite_disk=1`) and the rendered Rocky, RHEL and Ubuntu
  guards; the count and controller checks stay and the launcher writes no disk. It destroys the
  disk's contents and is not secure erasure; `install-rocky`, `install-ubuntu` and operator
  `install-fedora` refuse it ([ADR 0045](docs/adr/0045-install-over-a-disk-that-is-not-blank-on-request.md),
  [QEMU proof](docs/experiments/2026-12-17-overwrite-disk.md)).
- Login values travel only in the digest-bound manifest; build refuses them unless every carried
  profile applies them. Preserve derived Rocky/RHEL Kickstart and Ubuntu user data and grant the
  login user no administrative access unless the digest-bound `login_admin: true` opts in to one
  fixed passwordless sudoers rule on Rocky, RHEL and Ubuntu keyed media, with root still locked and
  no password in the manifest ([login](docs/adr/0017-carry-login-values-in-the-manifest.md),
  [Rocky](docs/adr/0019-install-rocky-unattended-from-a-derived-kickstart.md),
  [RHEL](docs/adr/0031-install-rhel-unattended-from-a-derived-kickstart.md),
  [Ubuntu](docs/adr/0020-install-ubuntu-unattended-from-iso-carried-user-data.md),
  [privileges](docs/adr/0023-grant-the-login-user-no-administrative-access.md),
  [opt-in grant](docs/adr/0037-grant-the-login-user-passwordless-sudo-on-request.md)). These rules
  govern the manifest's login values and derived answers only. Operator mode (`operator_kickstart`
  for Fedora, Rocky and RHEL; `operator_user_data` for Ubuntu; openSUSE has none) stages the
  operator's file, refuses login values and `install`, and leaves accounts, privileges, installed
  boot, login and network to that file. Composition adds the fixed blank-disk guard and
  completion marker and, only with `failure_poweroff`, the fixed failure block (Kickstart,
  [ADR 0039](docs/adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md)) or fixed
  `error-commands` (Ubuntu,
  [ADR 0040](docs/adr/0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md)). The Fedora,
  Rocky and Ubuntu install commands and verifiers accept operator
  media and record `boot_stop: disk-firmware-load` instead of a login prompt, proving only
  SLOF loading the sole indexed disk with no ISO attached; RHEL waits for
  #97
  ([ADR 0034](docs/adr/0034-carry-operator-installer-configuration-in-the-manifest.md),
  [QEMU proof](docs/experiments/2026-10-29-operator-file-installs.md)).
- Manifest and target `hostname` is optional, a lower-case DNS name (labels 1 to 63, 64 total) that
  replaces `lpar` as the installed host name; `lpar` keeps identifying the partition, absent leaves
  digests unchanged, and operator media refuses it
  ([ADR 0036](docs/adr/0036-accept-an-installed-host-name-separate-from-the-partition-name.md)).
- Manifest and target `failure_poweroff` is optional, only `true`, digest bound, and valid with any
  media including operator mode; with it a launcher `fail` prints `ISO_CHAIN: failed stage=<stage>`
  and powers off. No install verifier passes that marker, and failures outside `fail` stay uncovered
  ([ADR 0038](docs/adr/0038-end-failed-launcher-gates-in-poweroff-on-request.md),
  [QEMU proof](docs/experiments/2026-12-14-failure-end-state.md)). After `kexec`, derived Rocky and
  RHEL and operator Kickstart (Fedora, Rocky, RHEL) with it also select `cmdline` and carry a fixed
  `%onerror` marker and power-off, and the blank-disk guard ends in the same marker; the build
  refuses an operator Kickstart line that starts `%onerror`, `%traceback`, `%include` or `%ksappend`,
  or starts `%` and cannot be tokenized. In operator Kickstart the guard also starts a fixed watcher
  that ends a failed operator `%pre --erroronfail` or `%post --erroronfail` and a Kickstart command
  error the same way. With this setting, `build` and `validate-config` also refuse missing `%end`,
  unknown top-level sections and unbalanced command quotes in operator Kickstart
  ([ADR 0048](docs/adr/0048-validate-operator-kickstart-before-installation.md)).
  Fedora's two fixed fixtures and other errors before the guard runs stay uncovered
  ([ADR 0039](docs/adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md),
  [QEMU proof](docs/experiments/2026-12-14-kickstart-failure-hook.md),
  [ADR 0044](docs/adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md),
  [QEMU proof](docs/experiments/2026-12-17-operator-kickstart-failures.md)). Derived and operator Ubuntu
  user data with it carry fixed autoinstall `error-commands` that print the same marker and power
  off, and the build refuses operator user data that declares `error-commands`; failures subiquity's
  error handler never runs stay uncovered
  ([ADR 0040](docs/adr/0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md),
  [QEMU proof](docs/experiments/2026-12-15-ubuntu-failure-hook.md)).
- Keep manifests, media, source trees, logs, access logs, disk hashes and packet captures private:
  `umask 077`, fresh paths per run, never commit them. Errors must not echo private/untrusted data.
- Claim success only from canonical evidence records binding console, access-log, capture and
  disk-image SHA-256 digests. Verify with the commit that built the media. Existing
  [experiments](docs/experiments/) state their QEMU/PowerVM boundaries; do not broaden them.

The [FTP installation and residue experiment](docs/experiments/2026-10-27-ftp-installs-and-residue.md)
records the four QEMU pSeries/POWER9 FTP-source proof arms and installed credential findings.
The [RHEL 10.3 operator install](docs/experiments/2026-12-29-rhel-10.3-operator-install.md)
records one native PowerVM install from an authenticated FTP source, on Power11 with an operator
Kickstart; it is an observed run without a canonical evidence record.

## Development and verification

Support Python **3.12** and later and develop on 3.12 (`.python-version`); require `just` >=1.57
and uv 0.12.12 or compatible. `just setup` supplies Python when necessary, installs hash-locked
development tools from `requirements-dev.lock` and installs the tracked Git hook. The lock and `requirements-dev.in`
own tool versions; regenerating the lock is a separate review action. No runtime dependencies.
The setuptools build backend is pinned there and in `pyproject.toml`, to the same version.

```sh
just setup
just check
just fix
just check-tests
.venv/bin/pre-commit run --all-files
.venv/bin/python -m unittest -v tests.test_iso_chain.ManifestV4Tests
bash tests/test_iso_chain_launch.sh
```

`Justfile` owns the commands. `just check` runs Justfile formatting, whitespace, Python lint and
format, tests, Markdown and secrets checks. Local commit hooks delegate to six focused recipes
and **omit tests**; run `just check-tests` before shipping. CI runs `just setup` and `just check`
on Linux and macOS, each on Python 3.12 and 3.14. Do not duplicate recipe command strings in
hooks/workflows.

Checks are read-only, deterministic and uncached. Only `just fix` applies lint/format fixes and
then checks again. `.secrets.baseline` stores finding line numbers: refresh shifted numbers when
moving covered content; adding/removing findings requires separate review. Never bypass a red gate.

`just build-wheel DIR` builds the `iso-chain-loader` wheel from the committed tree. It maps
`scripts/` and `assets/` into one package without moving them, and `container-build` and
`container-prepare-initramfs` refuse an installed copy. A change to a contract (request, manifest,
result, report, evidence record, command, option, exit status or console marker) adds an entry to
the first `CHANGELOG.md` section, whose version equals `project.version`. The maintainer tags
releases ([ADR 0043](docs/adr/0043-package-the-cli-as-an-installable-wheel.md)).

Setup does not install target tools. ISO construction needs GRUB/xorriso; macOS uses the pinned
builder container (`just build-image`). Initramfs preparation needs ppc64le Linux, dracut and
matching kernel/modules; the emulated container path uses `just build-initramfs-image`.
Follow the README prerequisite map for source extraction/signatures and QEMU/capture tools.

Unit tests and CI do not build or boot media. Run relevant end-to-end proof when runtime/media
behavior changes and the environment can exercise it; confirm the deployed build matches HEAD.
Report which arms ran and their limits. QEMU results are not native PowerVM proof. Do not run
full suites or remote/media operations for prose-only changes.

## Code and test conventions

- Standard library only in `scripts/`; annotate functions, use snake_case/PascalCase/UPPER_CASE
  and frozen dataclasses for domain values. Keep `parser()`/`main()` as the dispatch boundary.
- Use strict small validators and explicit `Path`, `Manifest`, `Namespace` or byte seams;
  no schema library or DI framework. Validate invalid inputs before spawning external commands.
- Raise actionable `ValidationError`; `main()` prints `error: ...` on stderr and returns 2.
  Translate malformed inputs and filesystem/network/subprocess failures; preserve OSError exit 1
  and failed-child exit codes. Results use stdout `print()` and fixed evidence markers, no logger.
- Ruff and rumdl own formatting: 100 columns, no Black/type checker/coverage tool. Ruff
  takes its Python target from `requires-python`, so it refuses syntax newer than the floor.
  Keep canonical ordering, reproducible dracut generation and no-cache checks.
- Use stdlib unittest and the Bash black-box harness, not pytest. Extend the matching behavior
  class; use existing manifest factories and `valid_log()` in `tests/test_iso_chain.py`.
- Isolate temporary state with `self.enterContext(tempfile.TemporaryDirectory())`; mock external
  tool boundaries and narrow race/limit seams, not logic. Existing server tests use real loopback
  servers with timeouts; FTP patches stdlib `ftpwrapper` rather than adding a server dependency.
- Cover reachable edges, bounds/canonical rejection and privacy-safe errors. Assert external
  commands were not called for invalid input. Prove new/suspect tests bite with a controlled fault.
- `ExternalMirrorOptInTests` runs only with both `ISO_CHAIN_EXTERNAL_MIRROR` and
  `ISO_CHAIN_EXTERNAL_MANIFEST`; never select an implicit mirror.
- The launcher harness uses `LC_ALL=C`, fake commands/devices and injected `ISO_CHAIN_*` paths.
  Keep both dracut scripts executable; success is exactly `launcher shell tests: passed`.
  Asset changes must keep the coupled Python/shell tests green.

## Source, test and document map

| Responsibility | Source | Verification/reference |
| --- | --- | --- |
| Manifest/target parsing, render/build, source preparation, execution and evidence | `scripts/iso_chain.py` | Matching classes in `tests/test_iso_chain.py`; [README tasks](README.md#choose-a-task) |
| Guest argument parsing, static network, disk/media guards, downloads and kexec | `assets/dracut/iso-chain-launch.sh`, service/target and module setup | `tests/test_iso_chain_launch.sh`, `PrepareTests`; [launcher ADR](docs/adr/0004-use-grub-and-dracut-for-launcher.md) |
| Fedora unattended fixtures, `/dev/vda` versus PowerVM `/dev/sda` | `assets/kickstart/fedora-44-power9.ks`, `fedora-44-powervm.ks` | `InstallTests` holds the fixtures identical except disk; [ISO-carried artifacts](docs/adr/0011-carry-installer-artifacts-on-the-launcher-iso.md) |
| Rocky derived unattended content | `assets/kickstart/rocky-9.8-unattended.ks` | `RockyKickstartTests` and install evidence tests; ADR 0019 above |
| RHEL derived unattended content | `assets/kickstart/rhel-unattended.ks` | `RhelKickstartTests`, `RHELEvidenceTests`; ADR 0031 above |
| Ubuntu fixed autoinstall keys, early guard and late completion | `assets/autoinstall/ubuntu-26.04.1.json` | `UbuntuUserDataTests` and install evidence tests; ADR 0020 above |
| Agent task routing, JSON contracts, privacy and proof rules | `.agents/skills/iso-chain/SKILL.md` | `AgentSkillTests`; `just check-markdown` resolves its links and anchors |
| CLI and bounded contributor commands | `parser()`/`main()`, README Development and this file | `CLIHelpTests`; [Development](README.md#development) |
| Packaging, version and supported formats | `pyproject.toml`, `CHANGELOG.md`, `build-wheel` in `Justfile` | `InstalledCommandTests`, `ReleaseMetadataTests`; ADR 0043 above |
| Guardrails and tool pins | `Justfile`, `pyproject.toml`, requirements files | `.githooks/pre-commit`, `.pre-commit-config.yaml`, `.github/workflows/checks.yml` |
| Binding decisions and design contracts | `docs/adr/`, `docs/workflow/specs/` | Read applicable accepted records; full designs may have transient plans in `docs/workflow/plans/` |
| Recorded proof and durable fixes | `docs/experiments/`, `docs/solutions/` | Preserve proof limits; follow the [solution format](docs/solutions/2026-09-10-stream-subprocess-evidence-before-eof.md) |
