# Installed Host Name Implementation Plan

Goal: accept optional `hostname` in target requests v1/v2 and manifest v4 and use it as the installed
host name. Spec: `docs/workflow/specs/2026-12-14-installed-host-name-design.md`; ADR 0036.

Architecture: one validated optional root field on `Manifest`, a `host_name` property returning
`hostname or lpar`, used at every render site, a conditional `iso_chain.hostname` kernel argument
mirrored by a launcher validator, and the evidence prompt.

Tech stack: Python 3.14 stdlib `unittest`; POSIX sh launcher.

Expected implementation size: 200–300 changed lines (M) — about 70 source lines across Python and
the launcher, 150 test lines, plus guides and README.

## Global Constraints

- Standard library only; annotate functions; ruff 100 columns; errors never echo the value.
- Name rule: at most 253 characters; labels fullmatch `[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?`.
- Kernel arguments under 2,048 bytes; `iso_chain.lpar` unchanged; absent field leaves bytes unchanged.
- `.secrets.baseline` holds line numbers; refresh only shifted ones.

## File map

- `scripts/iso_chain.py` (validator, composition, render sites, evidence prompt) extended.
- `assets/dracut/iso-chain-launch.sh` (parse, validate, handoff) extended.
- `tests/test_iso_chain.py`, `tests/test_iso_chain_launch.sh` extended.
- `README.md`, `docs/guides/{target-bound-media,rocky,ubuntu,fedora,opensuse,verification}.md`,
  `AGENTS.md`, `.agents/skills/iso-chain/SKILL.md`: one sentence each;
  `presets.md` and `building-media.md` stay unchanged; `docs/experiments/` record.

## Task 1: Python contract

Files: `scripts/iso_chain.py`, `tests/test_iso_chain.py`.

Interfaces: `HOSTNAME_LABEL: re.Pattern`; `_hostname(value: object) -> str`;
`Manifest.hostname: str | None = None`; `Manifest.host_name -> str`;
`_require_valid_host_name(manifest: Manifest, what: str) -> None`.

Verification:

- Contract: field validation, composition and digest. Mode: focused-test. `ManifestV4Tests` and
  `TargetRequestTests` cases (accept FQDN, 253/254 characters, 63/64 label, upper-case, underscore,
  trailing dot, empty label, leading/trailing `-`, non-string, operator configuration, v1 and v2
  composition, absent field digest equals the pre-change digest). Red: unknown field `hostname`.
  Green: `.venv/bin/python -m unittest tests.test_iso_chain.ManifestV4Tests tests.test_iso_chain.TargetRequestTests`.
- Contract: renders, kernel argument, handoffs, prompt. Mode: focused-test. Rocky, RHEL, Ubuntu
  render cases; `BuildTests` kernel argument present only with the field and over-bound failure;
  evidence cases for the Ubuntu/openSUSE handoffs and login prompt. Green: the same module runs.

Steps: add `"hostname"` to `OPTIONAL_ROOT_FIELDS` and the `_manifest_error` safe fields; write
`_hostname`; read it in `load_manifest_bytes`; refuse it when operator configuration is present;
copy it in `_compose_target_v2`; replace `manifest.lpar` at the Kickstart, Ubuntu user data,
`_ubuntu_handoff`, `_opensuse_handoff`, boot `until=` and `_verify_installed_disk_boot` call with
`manifest.host_name`, the prompt using its first label; emit `iso_chain.hostname` after
`iso_chain.lpar` when present; replace the
three `-` checks with `_require_valid_host_name`. `_manifest_data` emits the field only when set.

## Task 2: Launcher

Files: `assets/dracut/iso-chain-launch.sh`, `tests/test_iso_chain_launch.sh`.

Interfaces: `valid_hostname()`; variables `hostname`, `hostname_seen`;
`host_name=${hostname:-$lpar}` used by
`anaconda_command_line`, `ubuntu_command_line`, `opensuse_command_line`.

Verification:

- Contract: parse, validation, handoff. Mode: focused-test. Harness cases: FQDN reaches `ip=` for
  each distribution and `hostname=` for openSUSE; bad characters, 254 characters, 64-character
  label, empty, empty-then-value, repeated and `-`-edged names fail before downloads; absent keeps
  `lpar`. Red: the
  argument is rejected as unknown. Green: `bash tests/test_iso_chain_launch.sh`.

## Task 3: Documentation and proof

Files: the docs listed in the file map. Contract: documentation, Mode: task-test-not-applicable:
prose checked by `just check-markdown`. Then `just check`, and QEMU arms in the spec's criterion 7;
the experiment record is written after the runs from the recorded commit.
