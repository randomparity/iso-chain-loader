# ADR 0036: Accept an Installed Host Name Separate from the Partition Name

## Status

Accepted

> **Amended by [ADR 0042](0042-bound-the-installer-command-line-at-build-and-launch.md)**
> (2026-12-17): the installer command line is now bounded at build and at launch.

## Context

`lpar` identifies a partition: lower-case, at most 32 characters, no dots. The build also renders it
as the installed system's host name in the derived Kickstart and Ubuntu user data, and the launcher
passes it as the installer's host name. A consumer that allocates a DNS name for the address it
assigns cannot give the installed system that name, and cannot use a fully qualified name at all
(issue #170).

## Decision

- **One optional field.** `hostname` is an optional root field of manifest v4 and of target requests
  v1 and v2, copied through composition. The manifest digest covers it; with the field absent the
  canonical bytes, digests and rendered files are unchanged. Manifest v4 stays version 4.
- **Format.** A lower-case DNS name of at most 64 characters in total, no trailing dot, each label 1
  to 63 characters of `[a-z0-9-]` that neither starts nor ends with `-`. Upper-case, IDN and
  underscore names are rejected. The 64-character total is narrower than the 253 of DNS and of the
  issue's Expected section: the operator chose Linux's 64-byte host name limit, so the build
  refuses a name the installer or installed system could not set.
- **Rendered value.** The host name is `hostname` when present, otherwise `lpar`. It replaces `lpar`
  in the Rocky and RHEL Kickstart `network --hostname`, the Ubuntu user data `hostname`, the
  installer `ip=` host name field for Fedora, Rocky, RHEL and Ubuntu, and openSUSE's `hostname=`. For
  Fedora and openSUSE this is the name passed to the installer; neither verifier observes an
  installed host name.
  With `hostname`, the Ubuntu user data also sets `fqdn` and `prefer_fqdn_over_hostname`, since
  cloud-init otherwise writes only the first label (QEMU run, `/etc/hostname` was the short name).
  `lpar` still identifies the partition and stays in `iso_chain.lpar`. The `-` ending rule applies
  to `lpar` only when it is the rendered value; a `hostname` cannot end in `-`.
- **Launcher.** The build emits `iso_chain.hostname=<name>` only when the field is present. The
  launcher accepts at most one, validates it with the same rule and refuses an empty value. The
  2,048-byte kernel argument bound still applies at build.
- **Operator mode.** A manifest carrying operator configuration refuses `hostname`, as it refuses
  login values: the operator's file owns the installed host name (ADR 0034).
- **Evidence.** Installed-disk boot verification expects `<first label> login:`, because agetty
  prints the host name up to its first dot.
- **Not reported.** The producer result does not carry the field; the consumer supplied it.

## Consequences

- Older tooling rejects a manifest carrying `hostname` as an unknown field, so a consumer sends it
  only to a tool that has this change.
- The installed system's kernel host name may be a fully qualified name; the console prompt shows
  only its first label, so the evidence cannot tell a short name from a qualified one.
- A name of 65 to 253 characters is valid DNS and was in the issue's Expected section, but the
  build and launcher refuse it. A consumer allocating longer DNS names must give the installed
  system a shorter host name. Raising the bound later is compatible.
- The installer command line is not bounded at build; only the launcher's own line is.
- Nothing resolves or registers the name; the consumer owns DNS.

## Considered & rejected

- **Raise the `lpar` limits to DNS limits.** judgment: fit; `lpar` is also a profile-shaped
  identifier the launcher bounds at 32 characters, and the partition identifier rule is excluded
  from this change.
- **Manifest version 5.** judgment: cost; the field is optional and absent leaves digests unchanged,
  so a version bump would force regenerating every existing manifest for no behavior change. The
  accepted trade-off is no discriminator between tools that know the field and tools that do not.
- **Render only the first label as the host name.** judgment: fit; the consumer asked for the
  fully qualified name on the installed system, and the first label is still what the prompt shows.
- **Accept `hostname` in operator mode and ignore it.** judgment: fit; a field that is carried and
  silently unused misleads, and ADR 0034 leaves the installed network to the operator's file.
- **Accept the full 253 DNS characters.** judgment: fit; the first design did, and the operator
  then chose the 64-byte cap, since a name over Linux's limit could only fail on the target, after
  an install, and tightening a published bound later would be incompatible.
