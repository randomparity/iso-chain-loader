# First build (#227)

## Problem

A valid example can still point to synthetic inputs. New users need a clear stopping
point offline and a route to a real build without splicing JSON or losing operator mode.

## Scope

Link the README and agent task chooser to one guide for Rocky 9.8 interactive and operator
Kickstart. Use existing release and launcher recipes, with explicit directories, verification,
reuse and optional direct Linux or checkout container builds. Show wheel and macOS limits,
recovery, links to other distributions and the separate evidence path. Route humans to
wizard and automation to catalog, export-template and assemble with their output contracts.
No ownership transition or CLI change. Presets, target publication and live runs stay separate.

### Failure model

- Actors and deployments — local operators and agents on Linux or macOS, checkout or wheel.
- Invariants and assets at stake — private files, intended mode and pins, explicit build consent.
- Accepted failure classes — missing payloads prevent a build by design. Stop after offline checks.
- Covered elsewhere — assembly and wizard tests cover refusal, cancellation and build delegation.
  Distribution guides own release trust. Verification guides own QEMU evidence.

## Success

Both examples validate offline. Given corresponding prepared inputs the guided and scripted
paths save identical manifests. Operators can identify when network access begins, when a
build is authorized and what remains unproven. Agents can select commands without prompts.

## Validation

- focused-test — exercise the guide's offline commands and wizard inputs with synthetic
  preparation, compare saved bytes and check operator text and pins in tests/test_iso_chain.py.
- focused-test — check agent routing, flags and JSON versions against the CLI in AgentSkillTests.
- task-test-not-applicable — remote verification and builds need trusted payloads outside this
  documentation change. Check their arguments against help and linked recipes. Check navigation
  with just check-markdown. Run just check for the changed tests.

Run both focused checks with
`.venv/bin/python -m unittest -v tests.test_iso_chain.AgentSkillTests`.
Expect a missing guide and missing agent routes before implementation, then a pass.
