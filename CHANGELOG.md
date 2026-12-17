# Changelog

Each version lists the formats it supports and the contract changes since the version before it.
[ADR 0043](docs/adr/0043-package-the-cli-as-an-installable-wheel.md) says what counts as a contract
and how the version number changes. The first section is the version in `pyproject.toml`; it is
marked unreleased until the maintainer tags it.

## 0.1.0 (unreleased)

The first version. No tag or release exists yet, so pin a commit until one does.

| Contract | Supported | Use |
| --- | --- | --- |
| Manifest | `version` 4 | Read, and embedded in media. Version 3 is refused with a regeneration hint. |
| Target request | `iso-chain-target-v1`, `iso-chain-target-v2` | Read with `--target`. |
| Shared block | `iso-chain-block-v1` | Read with `--block-config`, for a v2 target request. |
| Producer result | `iso-chain-media-v1` | Printed by `build`, `container-build` and `inspect --result`. |
| JSON report | `iso-chain-report-v1` | Printed with `--json`. |
| Task description | `iso-chain-describe-v1` | Printed by `describe`. |
| Install `result.json` | `version` 1 | Written by the `install-*` commands and read by their verifiers. |
| Evidence record | `version` 1 | Read by the `verify-*-evidence` commands. |

- Add the installable `iso-chain-loader` distribution with the `iso-chain` command. It carries the
  installer templates and launcher assets.
- `container-build` and `container-prepare-initramfs` need a repository checkout and refuse to run
  from an installed copy.
- Support Python 3.12 and later. Before, the script needed Python 3.14.
