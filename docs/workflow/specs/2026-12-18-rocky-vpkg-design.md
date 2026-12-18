# Identify the Rocky VNC failure marker

## Problem

In [the original vpkg run](../../experiments/2026-12-17-failure-hook-open-arms.md), a
missing package ended in one failure marker and power-off. The console alone cannot identify
the writer because the hook, watcher and script traps print the same line.

## Scope

Repeat that Rocky 9.8 arm once under QEMU pSeries POWER9. Use the original inputs and a
private build from the same revision. Give each marker site a distinct tag in its own
marker write and copy a bounded tail of the Anaconda log to the private console before
the existing power-off commands. Keep the watcher and hook active together. Preserve the
original record and document the observation in a new experiment and the verification guide.
The renderer keeps its current responsibilities. No production or caller changes are needed.

### Failure model

- Actors and deployments: one operator, isolated loopback source, disposable guest disk.
- Invariants and assets at stake: keep all raw evidence private and preserve the failure trigger.
- Accepted failure classes: instrumentation may affect timing, so attribution covers this run only.
- Covered elsewhere: VNC configuration and successful sessions belong to the operator,
  native proof to the #208 owner and the RHEL harness to #97.

## Success

For #203, identify the writer from the tagged marker after VNC startup, correlate it with the
installer log and record how the guest stopped. Treat missing or conflicting evidence as
inconclusive. Do not infer which writer ran in the original arm.

## Validation

- Before boot, require a network namespace with only loopback up, no external route and
  only the prepared source listening. Attach no VNC client. Stop if isolation fails.
- Verify source pins, launcher bytes, operator input and every marker site on the ISO before
  boot. Check the retained log, count markers and distinguish guest power-off from harness
  termination. Record revisions, diagnostic changes and evidence limits.
- Mode: task-test-not-applicable. The experiment and guide interpret a private observation.
  No program consumes the attribution, and a prose assertion cannot establish who wrote the
  marker. Compare both documents with the evidence and run `just check-markdown`.
