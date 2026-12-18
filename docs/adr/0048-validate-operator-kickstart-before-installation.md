# ADR 0048: Validate operator Kickstart structure before installation

## Status

Accepted. Amends the permissive cases in
[ADR 0041](0041-refuse-traceback-and-unreadable-section-lines-under-poweroff.md) and the
[ADR 0044](0044-watch-anaconda-for-failures-its-error-hook-misses.md) coverage limits.

## Context

Anaconda can stop before the first guard script starts its watcher. The
[Rocky 9.8 experiment](../experiments/2026-12-17-operator-kickstart-failures.md) reproduced
this with a missing terminator and an unbalanced quote. It did not test an unknown section.

## Decision

When `failure_poweroff` is set, validate each operator Kickstart during manifest loading.
Keep the existing hook, inclusion and unreadable percent-line refusals. Also require readable
top-level command quoting and closed, known sections. Report the field and rule privately
without quoting input. Leave the file unchanged.

Use the section vocabulary and line boundaries of pykickstart 3.69
(`parser.py`, `setupSections`, `_stateMachine`, `_readSection` and `sections.py`).
At top level use shell-style tokenization with comments. Allow `%pre`, `%pre-install`, `%post`,
`%packages`, `%addon`, `%anaconda` and `%certificate`. Inside a section, require a literal
`%end` word before another literal section header or EOF. Leave other body text alone
subject to the existing refusals.

## Consequences

Unknown top-level sections now include hook misspellings. A new section needs explicit review.
Individual installer versions may support fewer sections. Operators remain responsible for
options, section contents and script behavior. Keep an external deadline for other hangs.

## Considered & rejected

- **Keep the watcher alone.** verified: the Rocky runs above stopped before it could start.
- **Run a release-specific parser.** judgment: too costly for offline, standard-library validation.
- **Require balanced quotes on each script line.** judgment: a poor fit for multiline scripts.
