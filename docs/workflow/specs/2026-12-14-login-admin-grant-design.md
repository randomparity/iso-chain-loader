# Login User Administrative Grant Design

ADR: [0037](../../adr/0037-grant-the-login-user-passwordless-sudo-on-request.md). Issue #168.

## Problem

Keyed media installs a login user who cannot administer the guest (ADR 0023). A second consumer,
a lab provisioning server, hands the installed partition to people who need root and has no route
short of writing a whole operator file.

## Success

1. Target requests v1 and v2 and manifest v4 accept optional `login_admin`; only `true` is valid.
   Without it canonical bytes, digests, rendered answers and ISO digests are unchanged.
2. It requires `login_user` and `ssh_authorized_keys`; operator configuration, a non-boolean, a
   `false`, and a shared block carrying it are refused with errors that omit the value.
3. Opted-in Rocky and RHEL Kickstarts hold exactly one sudoers drop-in for the login user,
   `<login_user> ALL=(ALL) NOPASSWD: ALL`, inside the generated `%post`, before the completion
   marker; opted-in Ubuntu user data sets that user's `sudo` to
   `ALL=(ALL) NOPASSWD:ALL`. Root stays locked; no password, group or second rule appears.
4. QEMU pSeries/POWER9 installs of Rocky 9.8 and Ubuntu 26.04.1 with the opt-in pass their
   verifiers. A separate operator observation, tied to the run's disk-image SHA-256 and no
   verifier, shows the login user running `sudo -n` and root locked. The record states commands,
   build commit and limits, without private identifiers.

## Scope

Surface: `scripts/iso_chain.py`, tests, `docs/adr/0037`, guides, README, AGENTS.md, the agent
skill, `docs/experiments/`. Owner: `scripts/iso_chain.py` validates, composes and renders, as for
`hostname`; a clean extension with no ownership change. The launcher does not see the field.
Excluded: password, group or wheel grants and any credential; root unlock or root SSH; Fedora,
openSUSE and operator-mode grants (Fedora and openSUSE ride the existing `login_user`
distribution check in `validate-config`); configurable sudoers content; native PowerVM proof; RHEL
unattended install proof (#97).

### Failure model

1. Actors and deployments: a local operator or consumer composing requests on macOS or Linux
   hosts; the installed guest on ppc64le POWER9 under QEMU or PowerVM.
2. Invariants: default renders and digests unchanged; no credential in the manifest; root locked;
   the rule is fixed text with a login user already bound to `[a-z_][a-z0-9_-]{0,31}`.
3. Accepted: every listed key holder is root on an opted-in guest, which is the requested
   behavior; a guest without `sudo` installed fails the install at `visudo -cf` rather than
   skipping the grant; the Ubuntu rule is cloud-init's own file, not checked at build.
4. Covered elsewhere: operator-file grants (ADR 0034); RHEL unattended proof (#97); native PowerVM.

## Validation

- Contract: validation and composition. Mode: focused-test. `TargetRequestTests` and
  `ManifestV4Tests` accept, refuse and digest cases; red `unknown field login_admin`; green
  `python -m unittest tests.test_iso_chain.TargetRequestTests tests.test_iso_chain.ManifestV4Tests`.
- Contract: renders. Mode: focused-test. `RockyKickstartTests`, `RhelKickstartTests`,
  `UbuntuUserDataTests` default-unchanged and exact-rule cases; red missing rule; green the same
  module run with those classes.
- Contract: exclusions. Mode: focused-test. Operator-mode case in `ManifestV4Tests`, a Fedora
  `validate-config` refusal case, and default kernel arguments unchanged; green with the module run.
- Contract: documentation. Mode: task-test-not-applicable: prose; `just check-markdown` covers links.
- Contract: QEMU proof. Mode: task-test-not-applicable: emulator runs are not unit-testable; the
  experiment record states commands, commit, results and limits.
