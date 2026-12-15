# Login Admin Grant Plan

Goal: opt-in passwordless sudo for the login user on Rocky, RHEL and Ubuntu keyed media.
Architecture: one optional digest-bound root field `login_admin`, carried like `hostname` through
`OPTIONAL_ROOT_FIELDS`, `Manifest`, `_manifest_data` and v2 composition, validated in
`load_manifest_bytes`, rendered by `_kickstart` and `_ubuntu_user_data`.
Tech stack: Python 3.14 standard library, unittest, `just`.
Spec: [design](../specs/2026-12-14-login-admin-grant-design.md). ADR: 0037.
Expected implementation size: 90–140 changed lines (M) — field plumbing, two renders and the tests.

## Global Constraints

Standard library only; annotate functions; 100 columns; errors raise `ValidationError` via
`_manifest_error(field, rule)` and omit values; `login_admin` joins `_manifest_error`'s safe fields;
ADR 0023's no-grant tests stay unchanged. Gate: `just check`, `just check-tests`.

## Task 1: Field, validation, composition

Files: `scripts/iso_chain.py`, `tests/test_iso_chain.py`.
Interfaces: `Manifest.login_admin: bool = False`; later tasks read it.

Verification:

- Contract: field acceptance and refusal. Mode: focused-test. `TargetRequestTests`
  `test_composes_login_admin_for_v1_and_v2`, `ManifestV4Tests`
  `test_login_admin_is_optional_digest_bound_and_exact`; red `unknown field login_admin`; green
  `python -m unittest tests.test_iso_chain.TargetRequestTests tests.test_iso_chain.ManifestV4Tests`.

Steps:

1. Write the tests: `true` loads with `login_admin` in canonical bytes and a changed digest; absent
   leaves bytes unchanged; `false`, `1`, `"true"`, a missing `login_user`, operator configuration
   and a Fedora profile (through `validate-config`) fail with `login_admin` named and no value
   echoed; a block carrying it fails as an unknown `block` field. Assert
   `_canonical_bytes(_manifest_data(m)) == canonical` and unchanged default `_kernel_arguments`.
2. Confirm red.
3. Add `login_admin` to `OPTIONAL_ROOT_FIELDS` and `_manifest_error`'s safe fields; add
   `login_admin: bool = False` to `Manifest`; in `load_manifest_bytes` require
   `type(value) is bool and value` when present, require `login_user`, add it to the operator
   refusal tuple; emit `"login_admin": True` in `_manifest_data` when set; add it to the v2
   `composed.update` key tuple.
4. Confirm green; commit.

## Task 2: Renders

Files: `scripts/iso_chain.py`, `tests/test_iso_chain.py`.
Consumes `Manifest.login_admin`.

Verification:

- Contract: Kickstart and user data rendering. Mode: focused-test. `RockyKickstartTests`,
  `RhelKickstartTests`, `UbuntuUserDataTests` cases `test_login_admin_renders_the_fixed_rule`
  and default-unchanged; red rule absent; green
  `python -m unittest` over `tests.test_iso_chain.RockyKickstartTests`, `RhelKickstartTests` and
  `UbuntuUserDataTests`.

Steps:

1. Write tests: default render equals the render of a manifest without the field; opted-in Rocky and
   RHEL add exactly the drop-in lines inside the one generated `%post`, keep `rootpw --lock` and one
   `user --name=<user>` line; Ubuntu's user gains only `sudo`.
2. Confirm red.
3. In `_kickstart` append, before the `%end` of the generated `%post` and so before ADR 0021's
   marker, lines writing the drop-in through a quoted heredoc, `chmod 0440`, `restorecon` and
   `visudo -cf`; in `_ubuntu_user_data` add `"sudo": "ALL=(ALL) NOPASSWD:ALL"` to the user when set.
4. Confirm green; commit.

## Task 3: Docs and proof

Files: AGENTS.md, README.md, guides, `.agents/skills/iso-chain/SKILL.md`, ADR 0023 status banner,
`docs/experiments/2026-12-14-login-admin-installs.md`.

Verification:

- Contract: documentation. Mode: task-test-not-applicable: prose; `just check-markdown` covers links.
- Contract: QEMU proof. Mode: task-test-not-applicable: emulator runs are not unit-testable; the
  record states commands, commit, results and limits.

Steps: update the AGENTS.md privilege bullet, guides and skill; add ADR 0023's amended banner; build
Rocky and Ubuntu opt-in media from a clean commit, run `install-*` and `verify-*-install-evidence`,
boot the installed disk and run `sudo -n id -u` over SSH, inspect root's lock; write the record;
update the stale text in `docs/guides/rocky.md`, `ubuntu.md`, `presets.md`, `target-bound-media.md`,
the CLI help near `iso_chain.py` lines 4932 and 4949 and ADR 0031's no-grant sentence; run
`just check` and `just check-tests`, which cover `AgentSkillTests` and `CLIHelpTests`.
