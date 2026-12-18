# Native PowerVM proof ownership

## Problem

Issue #208 found that pending installer proof still points to closed #6, which covered
the first POWER9 run. The authenticated FTP run in #72 covers only one installation.

## Scope

Point contributors in AGENTS.md and operators in the verification guide to #210 for native
installer evidence beyond readiness. Correct pending proof references in ADR consequences,
experiment limits and design exclusions. Keep first-run history, decisions, observations
and the distinction between QEMU and native evidence.

### Failure model

1. **Actors and deployments** — operators and contributors reading the repository.
2. **Invariants and assets at stake** — an open owner and accurate proof boundaries.
3. **Accepted failure classes** — later tracker changes can date a reference.
   This check covers the ownership decision for #208.
4. **Covered elsewhere** — operators authorize live runs. The orchestration project
   owns HMC/VIOS changes. Issues #72, #108 and #109 retain their narrower scopes.

## Success

Readers can follow both entry points to an open issue covering native installation,
installed-disk handoff, boot and failure handling. No pending proof in scope depends
on closed #6. Historical references still identify the runs they describe.

## Validation

- Mode: task-test-not-applicable. Ownership depends on the meaning of each citation.
  No executable consumer distinguishes historical evidence from a pending assignment.
  Check #210's state and scope, inspect the references in context and compare the diff
  with the original proof limits. Run `just check-markdown` for formatting and links.
