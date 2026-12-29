# Changelog

Each version lists the formats it supports and the contract changes since the version before it.
[ADR 0043](docs/adr/0043-package-the-cli-as-an-installable-wheel.md) says what counts as a contract
and how the version number changes. The first section is the version in `pyproject.toml`; it is
marked unreleased until the maintainer tags it.

## 0.1.0 (unreleased)

The first version.

| Contract | Supported | Use |
| --- | --- | --- |
| Manifest | `version` 4 | Read, and embedded in media. Version 3 is refused with a regeneration hint. |
| Target request | `iso-chain-target-v1`, `iso-chain-target-v2` | Read with `--target`. |
| Shared block | `iso-chain-block-v1` | Read with `--block-config`, for a v2 target request. |
| Producer result | `iso-chain-media-v1` | Printed by `build`, `container-build`, confirmed wizard builds and `inspect --result`. |
| JSON report | `iso-chain-report-v1` | Printed with `--json`. |
| Manifest assembly | `iso-chain-assemble-v1` | Printed by `assemble --json`. |
| Installer choices | `iso-chain-catalog-v1` | Printed by `catalog --format json`. |
| Task description | `iso-chain-describe-v1` | Printed by `describe`. |
| Install `result.json` | `version` 1 | Written by the `install-*` commands and read by their verifiers. |
| Evidence record | `version` 1 | Read by the `verify-*-evidence` commands. |

- Accept RHEL `10.3` as a profile release. Rebuild the launcher initramfs with this version first:
  an older one refuses the release at `configuration`.
- Add `wizard` to prompt for assembly inputs and optionally run one local ISO build after
  confirmation. Declining returns 0, cancellation returns 130 and child failures retain the
  saved manifest and propagate the exit status.
- Add `assemble` to validate and save one canonical manifest from edited exported settings,
  a prepared profile and an operator answer when applicable.
- Add `export-template` to write a private example and any standalone operator answer
  for one catalog choice from a checkout or wheel.
- Add [catalog](README.md#support-matrix) for offline selection by distro, release and mode.
- Manifests, target requests and shared blocks reject
  [base system account names](docs/adr/0049-reserve-base-account-names.md) as `login_user`
  on every profile, extending the existing `root` refusal.
- With `failure_poweroff`, manifest validation rejects operator Kickstart with a missing `%end`,
  unknown top-level section or unbalanced command quote on Fedora, Rocky and RHEL.
- Newly built optical media offers only launcher profiles, with no installed-disk search or
  automatic disk menu. Select the disk in firmware or detach the ISO after installation
  ([ADR 0054](docs/adr/0054-boot-installed-systems-directly-from-disk.md)).
- Generic unattended install proofs detach the ISO for phase two and boot one explicitly
  indexed disk with strict firmware boot selection, retaining the captured NIC. Operator
  media now record `boot_stop: disk-firmware-load` and `disk-firmware-load: passed`, proving
  SLOF firmware load only and omitting `installation: passed`; derived media still require
  the manifest host's login prompt.
  Firmware-load and login witnesses reject guest-service-only messages and mixed launcher
  transcripts. Verify earlier evidence with its building commit.
- Add the installable `iso-chain-loader` distribution with the `iso-chain` command. It carries the
  installer templates and launcher assets.
- Add `--version` to print `iso-chain VERSION` and exit 0 from a checkout or installed wheel.
- `container-build` and `container-prepare-initramfs` need a repository checkout and refuse to run
  from an installed copy.
- With `failure_poweroff`, composed operator Kickstart also prints `ISO_CHAIN: failed
  stage=installer` and powers off after a failed operator `%pre` or `%post --erroronfail` or a
  Kickstart command error. Before, Anaconda waited without the marker. Operator Kickstart media
  without the setting are unchanged.
- Support Python 3.12 and later. Before, the script needed Python 3.14.
- Add the optional manifest and target-request field `overwrite_disk`, only `true`. With it the
  kernel command line carries `iso_chain.overwrite_disk=1`, the menu has no `installed disk` entry
  so every boot from the ISO starts the installer, and the launcher and the rendered Rocky, RHEL and
  Ubuntu guards skip the zero first and last MiB check. It destroys the disk's contents and is not
  secure erasure. `install-rocky`, `install-ubuntu` and `install-fedora` with operator
  configuration retain their refusal of such media with exit status 2.
- `describe` lists the tools for checking the installed host name on Fedora and openSUSE and
  links to the verification steps.
