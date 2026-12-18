# ADR 0047: Announce each grubenv search

## Status

Accepted.

## Context

On PowerVM, minutes can pass between failed searches without a clue to the current path (#188).

## Decision

Immediately before each installed-disk search, print `ISO_CHAIN: GRUB searching <path>`.
Use only the full candidate path from the fixed GRUB loop, including `/grubenv`.

## Consequences

A fresh pass can repeat the messages. Skipped searches stay silent. The message indicates
an attempt and leaves both handoff markers and boot selection unchanged.

## Considered & rejected

- Keep silent. verified: #188 records console gaps of about eleven minutes between misses.
- Print an ordinal. judgment: operators would need a separate path list to interpret it.
