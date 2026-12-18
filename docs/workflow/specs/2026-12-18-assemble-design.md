# Assemble one installer manifest offline

## Contract

For #225, add assemble to checkout and wheel. Require --distro, --release and --mode
as for export-template, --settings pointing at edited config.json, --profile pointing at
prepared profile.json, --answer only and always for operator mode and --output for a new file.
Refuse repeated options. Update exported instructions. No prompting, downloads or build.

Use one exact catalog choice and compare settings profiles with template_config using canonical
JSON equality. Require the selected name to match. Allow editing identity, static network,
source and v4 options including explicit opt-ins, excluding install and operation_binding.
Require login values exactly in keyed mode. Inputs are explicit files. Offline validation
cannot establish whether a value is synthetic, trustworthy or suitable for a live system.

Validate the raw prepared profile before replacement. Require matching distro and release
and no operator field. Keep all pins except Fedora operator mode, where the validated
Kickstart pin gives way to the explicit answer. Decode answers as UTF-8 preserving newlines.
Pass canonical v4 bytes through the same renderability and command-line gates as validate-config.
Share assembly and publication with the future wizard.

Report a safe next step in text. With --json emit iso-chain-assemble-v1 with outcome passed
or failed, error null or a fixed category, and next_step naming build or corrective action.
Usage and validation exit 2, output I/O 1. No paths, manifest values or hashes in reports.

## Failure and threat model

Trust installed assets and parent directories. Bound both JSON files and the final manifest to
2 MiB each and answers to 1 MiB. Reject duplicate keys, malformed data, unsafe types, symlink
leaves and nonregular inputs. Keep private files in operator-controlled directories. Stage
mode 0600 under a private temporary directory beside the destination. Link only complete
validated bytes. A racing creator wins without overwrite. Clean staging on handled errors.
Interruption can leave private staging. Failure after linking can leave the complete output.

## Verification

Test all twelve modes with synthetic pins, real exported examples, changed answers and
settings, exact canonical bytes, installed invocation and validation parity. Exercise malformed,
oversized, conflicting and private inputs, output collisions, permissions and safe reporting.
Existing build, validation, proof, target and preset workflows retain their contracts.
