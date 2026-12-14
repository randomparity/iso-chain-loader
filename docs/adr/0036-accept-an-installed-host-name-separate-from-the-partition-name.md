# ADR 0036: Accept an Installed Host Name Separate from the Partition Name

## Status

Accepted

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
- **Format.** A lower-case DNS name of at most 253 characters, no trailing dot, each label 1 to 63
  characters of `[a-z0-9-]` that neither starts nor ends with `-`. Upper-case, IDN and underscore
  names are rejected.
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
- The issue's DNS limits admit names longer than Linux's 64-byte host name limit. Build accepts them
  as specified; such a name is expected to fail on the installer or installed system. A tighter
  bound is a later decision, since loosening a bound is compatible and tightening it is not.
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
- **Cap the host name at Linux's 64 bytes.** judgment: fit; the issue's Expected section sets the
  DNS limits of 253 characters and 63 per label, and the cap can be added later, whereas removing
  one cannot.
