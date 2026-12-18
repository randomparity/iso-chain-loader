# Reserve base account names

## Scope and success

[Issue #202](https://github.com/randomparity/iso-chain-loader/issues/202) extends the root
refusal to the fixed [ADR 0049](../../adr/0049-reserve-base-account-names.md) union.
Keep the existing root diagnostic. In `_login`, after syntax checks, reject an exact match
for another listed name with `manifest login_user: must not be a system account`.
This covers manifest v4, composed v1 targets and both v2 layers, including a shared
block overridden by the request. No caller moves. Valid near matches keep their spelling.
List the names in the target-bound media guide and announce the validation change.

## Global Constraints

Python 3.12+ standard library on macOS arm64 and Linux x86_64, targeting ppc64le POWER9.
Use just 1.57+ and uv 0.12.12 or compatible. Never echo private inputs.

## Failure model

- Actors and deployments — local operators and automation preparing keyed Rocky, RHEL or
  Ubuntu media via the CLI.
- Invariants and assets — refuse the fixed names before child processes, with or without
  administrative access. Protect the account receiving SSH keys.
- Accepted failure classes — a reserved name may be unused locally. Choosing a different
  name keeps requests portable across the reviewed base packages.
- Covered elsewhere — operators check custom and additional package accounts. Installers
  own runtime account discovery.

## Threat model

- Boundaries — untrusted login and key fields in JSON enter the existing validator.
  No boundary added or widened.
- Actors — trust the local CLI and fixed package evidence, treat submitted fields as untrusted.
- Control — keep the paired key, length and login syntax checks. Test exact membership before
  the name reaches Kickstart, cloud-init or the optional sudoers rule. Report only the rule.
- Outside scope — site-specific account collisions and runtime discovery have the owners above.
