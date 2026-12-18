# Assess reusable ppc64le inputs

## Problem

Preparing a launcher and pinning installer files require different tools and evidence.
Which work could operators safely skip on a first or repeat build?

## Scope

One advisory study in `docs/` compares a matched launcher pair, distro installer files
and private reuse. Maintainers retain publication decisions. Preparation, build and
verification keep their owners and callers. No new workflow or migration follows.

### Failure model

- Actors and deployments
  - Maintainers considering distribution and operators building for POWER9.
- Invariants and assets at stake
  - Preserve source verification, kernel compatibility, private inputs and distribution rights.
- Accepted failure classes
  - Missing measurements or permissions stay explicit because the study publishes no binaries.
- Covered elsewhere
  - Existing build and launcher checks govern media and disk safety.

## Success

For each option, recommend ship, defer or decline. Explain steps saved, costs in bytes
where evidenced, compatibility, provenance, verification, updates, withdrawal and owners.
Distinguish distribution policy from permission for specific files across Fedora, Rocky,
RHEL, Ubuntu and openSUSE. Name gaps and what would change the recommendation.

## Validation

- task-test-not-applicable: Advisory prose changes no executable contract.
- Check the comparison against the preparation guides, source, ADR 0011 and upstream
  policies. Trace sizes to evidence and mark estimates and unknowns.
- Run `just check-markdown`, `just check-whitespace` and `just check-secrets`.
