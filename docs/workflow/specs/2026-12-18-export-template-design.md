# Export editable installer templates

## Scope

For #224 add an offline command to the checkout and wheel. Require exact catalog
`--distro`, `--release`, `--mode` and a new `--output` directory. Existing CLI contracts,
source preparation, proof fixtures, builds and multi-system composition stay unchanged.

## Contract

Select through `installer_choices`. Map fixture to fedora.json and keyed to unattended,
otherwise use the distribution and mode. Package the twelve indexed JSON examples from
their current location. Adjust the RHEL release and synthetic repository and artifact paths
for the selected release. Use the real offline validator before publication.

Write an editable synthetic `config.json` and `README.txt` with replacement instructions.
In operator mode
extract the uncomposed answer as `operator.ks` or Ubuntu `user-data`. The Fedora starter
is already embedded. Standalone edits do not update the example automatically.

## Failure model

Treat installed files and the existing parent directory as trusted. Reject invalid selections
and existing destinations including dangling links. Stage privately on the same filesystem,
create exclusive owner-only files and publish by no-replace rename so a competing creator
wins safely or loses without touching the winner. Clean staging on normal errors. Abrupt
termination may leave private staging. Keep diagnostics free of supplied values and paths.
Validation exits 2, operating system failures 1. No downloads, hardware or credentials required.

## Verification

Exercise all twelve choices through checkout and installed wheel. Compare answers and
configs to fixtures, validate exported manifests and cover a different RHEL release.
Check replacement instructions, permissions under a permissive mask, invalid selections,
existing outputs and a competing destination. Run repository checks and the documented example.
