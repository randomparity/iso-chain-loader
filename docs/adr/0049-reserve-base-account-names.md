# ADR 0049: Reserve base account names for keyed installations

## Status

Accepted. Narrows the [login grammar in ADR 0017](0017-carry-login-values-in-the-manifest.md).

## Context

A valid login name can already belong to a system account. As
[ADR 0020](0020-install-ubuntu-unattended-from-iso-carried-user-data.md) explains for `root`,
cloud-init can skip creating an existing user and still give it the supplied keys.

## Decision

Reject the union of names in these base package files before rendering a derived answer.
The following groups partition the first colon-delimited fields by source.

- Both families include `bin`, `daemon`, `games`, `lp`, `mail`, `nobody`, `root` and `sync`.
- Rocky 9.8 and RHEL add `adm`, `ftp`, `halt`, `operator` and `shutdown`. We read `/etc/passwd`
  from Rocky BaseOS and [Red Hat UBI 9](https://cdn-ubi.redhat.com/content/public/ubi/dist/ubi9/9/ppc64le/baseos/os/Packages/s/)
  `setup-2.13.7-10.el9` and [UBI 10](https://cdn-ubi.redhat.com/content/public/ubi/dist/ubi10/10/ppc64le/baseos/os/Packages/s/)
  `setup-2.14.5-7.el10` in the ppc64le repositories.
- Ubuntu Server 26.04.1 adds `_apt`, `backup`, `irc`, `list`, `man`, `news`, `proxy`, `sys`,
  `uucp` and `www-data`. We read `/usr/share/base-passwd/passwd.master` from `base-passwd`
  3.6.8 in the ppc64el ISO's `casper/ubuntu-server-minimal.squashfs`.

## Consequences

The list applies across profiles, even where a name would be free. These package snapshots
cannot predict every minor release, site or package selection. Operators must check for
additional collisions and choose another name for affected requests or manifests.

## Considered & rejected

- **Keep only the root check.** verified: the base files above also contain `daemon`.
- **Separate profile lists.** judgment: the extra policy branches would make a shared login
  depend on profile selection.
