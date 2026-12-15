# ADR 0037: Grant the Login User Passwordless Sudo on Request

## Status

Accepted. Amends [ADR 0023](0023-grant-the-login-user-no-administrative-access.md): its no-grant
default stands, and this decision adds one opt-in.

## Context

ADR 0023 gave the login user no administrative access because the media's one consumer, hmcpctl's
built mode, never used the account, and it rejected an opt-in field as a cost without a consumer.
Bunson, a lab provisioning server, is a second consumer. It hands the installed partition to a
person or a test run that needs root. Its only other route is operator mode (ADR 0034), where it
would write the whole Kickstart or user data, including the network, user and keys the derived
templates already render, and operator mode refuses the login values. Manifests carry no credential
(ADR 0017), so a password-based grant stays unavailable.

## Decision

- **One optional root field.** `login_admin` is a boolean accepted in target request v1 and v2 and
  in manifest v4. Only `true` is valid: the field is omitted rather than `false`, so one behavior has
  one canonical form. It requires `login_user` and `ssh_authorized_keys`, and a manifest with
  operator configuration refuses it (ADR 0034). The shared block does not carry it. It is digest
  bound, and without it canonical bytes, rendered answers and ISO digests are unchanged.
- **One fixed rule.** The derived Rocky and RHEL Kickstart `%post` writes
  `<login_user> ALL=(ALL) NOPASSWD:ALL` to `/etc/sudoers.d/90-iso-chain-login` with mode 0440 and
  checks it with `visudo -cf`. The Ubuntu user data sets the login user's cloud-init `sudo` key to
  `ALL=(ALL) NOPASSWD:ALL`. Nothing else is configurable.
- **Nothing else changes.** Root stays locked (`rootpw --lock`, `disable_root: true`), the account
  keeps no password and no group, and Fedora, openSUSE and operator-mode media offer no grant.
- **Threat-model change.** With the opt-in, every holder of a listed private key is root on that
  guest. The consumer chooses it per system and accepts that; the default stays no grant.

## Consequences

- ADR 0023's tests keep holding the default; opt-in renders are tested against the exact rule.
- The manifest stays credential-free (ADR 0017); the field is a flag, not a secret.
- Rendered answers carry the grant on the ISO, so the media digest differs when it is set.
- A narrower or configurable rule, a password, or a root unlock needs a new decision.
- The QEMU proof is recorded in the
  [experiment](../experiments/2026-12-14-login-admin-installs.md).

## Considered & rejected

- **Operator mode for the consumer.** judgment: fit; it moves the whole Kickstart, network and key
  rendering to the consumer and refuses the login values this project already validates.
- **`wheel` or `sudo` group membership.** judgment: fit; the distributions' group rules ask for a
  password the account does not have, as ADR 0023 recorded.
- **A configurable sudoers rule.** judgment: cost; a free-text field in a digest-bound manifest is an
  injection surface for a need one fixed rule meets.
- **Accept `login_admin: false`.** judgment: cost; two canonical forms for one behavior.
- **Carry the field in the shared block.** judgment: fit; a block is shared across systems, and the
  grant is a per-system root decision.
- **A password-bearing grant.** judgment: fit; it reopens ADR 0017's credential-free manifest.
- **Do nothing.** judgment: fit; the consumer's only route would be operator mode, above.
