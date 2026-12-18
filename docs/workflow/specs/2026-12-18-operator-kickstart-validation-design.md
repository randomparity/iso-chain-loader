# Operator Kickstart validation for failure power-off

## Problem and scope

For issue #201, reject three forms of unreadable operator Kickstart before starting a build.
[ADR 0048](../../adr/0048-validate-operator-kickstart-before-installation.md) defines the grammar.
Extend the shared manifest check for Fedora, Rocky and RHEL. No caller or media change is needed.

## Global Constraints

Python 3.12 or later, standard library only. Support macOS arm64 and Linux x86_64 hosts
targeting ppc64le POWER9. Keep operator data private and preserve the file bytes.

## Success

- With `failure_poweroff`, `build` and `validate-config` reject a missing `%end`, unknown
  top-level section or unbalanced command quote with exit 2 before starting a child.
- Replace unordered first words with a scan that tracks whether a section is open.
  Use the decoded first word at top level. In a body, test the raw first word for a
  section boundary. Quoted terminators and `%end#comment` stay body text.
- Preserve hook and include refusals even within scripts. Accept multiline script quotes
  and comments on commands. Without the flag keep existing validation unchanged.

## Failure model

- **Actors and deployments** — local operators and CI validating or building launcher media.
- **Invariants and assets at stake** — private input, opt-in behavior and reliable early refusal.
- **Accepted failure classes** — installer version differences and malformed arguments outside
  the structural checks remain possible because the offline check uses one section vocabulary.
- **Covered elsewhere** — the operator and Anaconda own script behavior and full syntax.
  The external orchestrator owns deadlines.

## Threat model

- **Boundary inventory** — existing manifest and composed target input to diagnostics and
  media preparation. No added or widened trust boundary.
- **Actor model** — a local operator can supply malformed or sensitive configuration.
- **Controls** — retain the 2 MiB manifest and 1 MiB operator text limits. Inspect text
  without evaluation. Use fixed rules and the masked field in errors.
- **Out of scope** — operators choose the scripts that run at installation and must review them.
