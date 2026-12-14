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
  installer `ip=` host name field for Fedora, Rocky, RHEL and Ubuntu, and openSUSE's `hostname=`.
  `lpar` still identifies the partition and stays in `iso_chain.lpar`. The `-` ending rule applies
  to `lpar` only when it is the rendered value; a `hostname` cannot end in `-`.
- **Launcher.** The build emits `iso_chain.hostname=<name>` only when the field is present. The
  launcher accepts at most one, validates it with the same rule and refuses an empty value. The
  2,048-byte kernel argument bound still applies at build.
- **Operator mode.** A manifest carrying operator configuration refuses `hostname`, as it refuses
  login values: the operator's file owns the installed host name (ADR 0034).
- **Evidence.** Installed-disk boot verification expects `<host name> login:`.
- **Not reported.** The producer result does not carry the field; the consumer supplied it.

## Consequences

- Older tooling rejects a manifest carrying `hostname` as an unknown field, so a consumer sends it
  only to a tool that has this change.
- The installed system's kernel host name may be a fully qualified name; the console prompt shows it.
- Nothing resolves or registers the name; the consumer owns DNS.

## Considered & rejected

- **Raise the `lpar` limits to DNS limits.** judgment: fit; `lpar` is also a profile-shaped
  identifier the launcher bounds at 32 characters, and the partition identifier rule is excluded
  from this change.
- **Manifest version 5.** judgment: cost; the field is optional and absent leaves digests unchanged,
  so a version bump would force regenerating every existing manifest for no behavior change.
- **Render only the first label as the host name.** judgment: fit; the consumer asked for the
  fully qualified name on the installed system.
- **Accept `hostname` in operator mode and ignore it.** judgment: fit; a field that is carried and
  silently unused misleads, and ADR 0034 leaves the installed network to the operator's file.
