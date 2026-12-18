# Wheel project links

## Problem and scope

Package tools cannot show consumers where to find the source, report a bug or read release
notes. For [#207](https://github.com/randomparity/iso-chain-loader/issues/207), extend the
package metadata owned by `pyproject.toml`. The [wheel build](../../adr/0043-package-the-cli-as-an-installable-wheel.md)
already transfers project metadata through setuptools. No ownership change is needed.

## Success

The `[project.urls]` table supplies these `Project-URL` entries in the built wheel.

| Label | Destination |
| --- | --- |
| Repository | <https://github.com/randomparity/iso-chain-loader> |
| Issues | <https://github.com/randomparity/iso-chain-loader/issues> |
| Changelog | <https://github.com/randomparity/iso-chain-loader/blob/main/CHANGELOG.md> |

## Global Constraints

Keep Python 3.12+, standard library only, on macOS arm64 and x86_64 Linux.
The ppc64le target and CLI contracts stay unchanged.

## Failure model

Consumers read the installed wheel outside the checkout. A missing or incorrect link misdirects
them. Check the three labelled destinations with the existing isolated installation fixture,
independent of header order. GitHub availability and client rendering are outside the package's
control, so tests stay offline. The changelog follows main as requested. Release tagging belongs
to [#171](https://github.com/randomparity/iso-chain-loader/issues/171).
