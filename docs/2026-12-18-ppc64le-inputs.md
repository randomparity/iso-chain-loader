# Which ppc64le inputs are worth reusing?

For POWER9 builds, **ship guidance for private reuse, defer a public launcher pair and
decline installer packs**. This assessment for #223 covers the
[supported releases](../README.md#support-matrix) on 2026-12-18. It proposes no downloads
or changes to the CLI. Maintainers retain the release decision.

## Ship guidance for private reuse

The first build still needs [launcher preparation](guides/building-media.md) and the
selected distro's source preparation. On repeat builds the operator can retain the matched
launcher files and prepared profile with its supporting files. This saves another dracut run
and, for unchanged inputs, release acquisition and extraction. It adds zero pack bytes
to transfer. Local storage still includes the retained files and any mirror.

Keep inputs private under `umask 077`. Record their sizes and SHA-256 values separately
in trusted storage alongside the project commit, kernel version, release verification
evidence and exact tree paths. Recheck before reuse. Rebuild the pair together when kernel,
modules, tools, CA bundle or launcher code change. Prepare fresh pins after release or tree
changes. If evidence is missing, a digest differs or upstream withdraws an input, quarantine
the affected files and derived media until replaced from verified sources.

For each build select the source explicitly, review the target and answer file, validate
the new manifest and [check the source pins](guides/sources.md#validate-source-pins).
Build to a fresh destination. Keep credentials, manifests and finished ISOs out of shared packs.

## Defer a matched launcher kernel and initramfs

This option alone would spare a new operator the ppc64le Linux environment for dracut.
The [emulated route](guides/building-media.md#building-the-launcher-initramfs-on-macos)
took about three minutes on macOS arm64 including image construction. The
[Ubuntu trial](experiments/2026-10-02-ubuntu-installer.md) recorded 109,826,048 bytes for
the entire launcher ISO including GRUB and configuration. Standalone pack size is unknown.
Installer preparation and ISO construction remain.

The [Fedora 44 builder](../Containerfile.initramfs) pins the base image but installs
packages by name. A tag alone cannot identify the installed kernel, matching modules or
dracut contents. The launcher can serve different installer families because it loads
their own kernels. Compatibility still depends on drivers, POWER9 firmware and agreement
between the CLI and embedded launcher. [`build_iso`](../scripts/iso_chain.py) copies the
two files without authenticating their origin or proving they match.

Reconsider when maintainers can inventory licenses, notices and corresponding sources,
measure the pair and document testing by platform and CLI revision. A release owner would
need to sign a record binding both sizes and hashes to the kernel release, package versions,
builder digest and project commit. Operators would verify it against an independently
trusted key before use. No such release process is assumed.

## Decline distro installer packs

A separate download could seed a mirror, but a loose pair cannot replace the evidence
used by the preparation commands. The launcher still fetches pinned files from the
specified origin under [ADR 0011](adr/0011-carry-installer-artifacts-on-the-launcher-iso.md).
Operators would still need to verify the pair against the release inputs below and
check the served files against the prepared sizes and SHA-256 digests. Even a byte-identical
kernel and initrd leave other dependencies.

The table sums installer kernel and initrd bytes from individual experiments. It excludes
metadata, later downloads and packaging. Release names alone do not identify these bytes.

| Recorded build | Pair bytes | Required preparation evidence and remaining source |
| --- | ---: | --- |
| [Fedora 44](experiments/2026-10-03-fedora-v4-qemu-install.md) | 290,918,484 | [Signed netinst checksum](guides/fedora.md), matching Everything or Server tree and stage2 |
| [Rocky 9.8](experiments/2026-10-02-rocky-installer.md) | 256,664,473 | [Signed boot ISO checksum](guides/rocky.md), BaseOS and AppStream |
| [RHEL 9.8 and 10.2](experiments/2026-10-15-rhel-installer.md) | 259,157,203 and 252,193,679 | [Unsigned mirror checksum](guides/rhel.md) compared with Red Hat's digest, matching BaseOS and AppStream |
| [Ubuntu 26.04.1](experiments/2026-10-02-ubuntu-installer.md) | 149,116,889 | [Signed live ISO checksum](guides/ubuntu.md), netboot files and 1,647,902,720-byte ISO for casper |
| [Leap 15.6](experiments/2026-10-02-opensuse-installer.md) | 248,930,860 | [Signed tree checksums](guides/opensuse.md), product metadata and installation repository |

RHEL sizes for the other supported minors remain unknown. Keep the explicit unsigned
digest acknowledgement for each RHEL preparation. Leap's signing key expired in June 2026.
Source validation also cannot guarantee later downloads such as [casper's ISO](guides/ubuntu.md).
Reconsider only if upstream supplies verifiable sets that remove a preparation step while
preserving the existing anchors and exact source layout.

## Redistribution evidence and withdrawal

These policies identify questions for a release owner. Permission for the exact file
sets, including embedded firmware and branding, remains unverified.

- [Fedora distribution guidance](https://fedoraproject.org/wiki/Distribution) distinguishes
  unmodified media from derivatives. Review branding and component licenses separately for
  extracted files and for the custom dracut image.
- [Rocky licensing](https://rockylinux.org/legal/licensing) applies BSD terms to project
  contributions and leaves pre-existing components under their individual licenses.
- [Red Hat's November 2026 EULA](https://www.redhat.com/licenses/Red-Hat-EndUserLicenseAgreement_Global-English_202611.pdf)
  grants distribution rights but requires mark removal for open source redistribution
  and identifies separate firmware terms. Check the applicable release and service agreements.
  Changing marked files would break the pins. Keep RHEL inputs operator-supplied.
- [Canonical's policy](https://canonical.com/legal/intellectual-property-policy) covers
  complete unmodified Ubuntu and preserves component licenses. Check extracted files separately.
- [openSUSE trademark rules](https://en.opensuse.org/OpenSUSE_Trademark_Guidelines)
  cover unchanged official distributions. Check subset branding and component terms.
  [Leap 15.6 maintenance ended](https://news.opensuse.org/2026/04/01/leap-15-eol/).

For either public option, a named maintainer would have to monitor upstream fixes,
recheck rights and provenance, retest and issue new immutable versions. For compromised
or obsolete builds, withdraw downloads and announce affected hashes and replacements
through an authenticated channel. Operators must retire local copies and rebuild affected
media. Removing a download cannot recall an ISO.
