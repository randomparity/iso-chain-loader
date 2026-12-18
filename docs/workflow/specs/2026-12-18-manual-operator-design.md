# Preserve operator answers during manual assembly

## Problem

Replacing a profile can silently switch installation mode. Fedora preparation also
supplies a fixture pin that conflicts with an operator Kickstart.

## Scope

The building guide will show one Python procedure for a private copy of a single-profile
operator example and matching preparation output. Keep the exact embedded answer and
use fresh profile data, dropping Fedora's fixture pin. Show how to substitute a private
answer file. Link the four distribution guides here and clarify conditional syntax checks.
Preparation and validation retain ownership. No caller or contract changes are needed.

### Failure model

- Local operators use checkout examples. CI runs the procedure on synthetic data.
- Preserve private operator text, selected profile and all prepared pins except the
  superseded Fedora fixture. Write a fresh private manifest.
- Operators own matching reviewed inputs and installer semantics. An incorrect answer
  can pass offline validation because the validator cannot establish installer intent.
- Existing validation covers manifest rules. Build verifies local inputs.

## Success

Fedora, Rocky, RHEL and Ubuntu retain operator mode and exact answers with replacement
pins. Fedora fixture instructions keep the fixture separate. Guides distinguish checks
enabled by `failure_poweroff` from unconditional checks.

## Validation

- Mode: focused-test. Run the guide procedure in
  `tests/test_iso_chain.py` (`ExampleConfigurationTests`). Expect a missing recipe
  before the change. Check exact profile contents and offline validation for all four
  families with `.venv/bin/python -m unittest tests.test_iso_chain.ExampleConfigurationTests`.
- Mode: task-test-not-applicable. Check fixture and syntax explanations against preparation
  and validation code by inspection. Wording has no executable behavior.
