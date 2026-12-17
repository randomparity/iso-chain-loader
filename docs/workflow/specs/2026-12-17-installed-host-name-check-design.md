# Confirm the Installed Host Name on Fedora and openSUSE

Issue #177. [ADR 0036](../../adr/0036-accept-an-installed-host-name-separate-from-the-partition-name.md)
defines `hostname`; this design adds no contract.

## Problem

Fedora and openSUSE media pass `hostname` only to the installer. Nothing shows that the installed
system keeps it or tells the collector to look.

## Scope

- Install Fedora 44 and openSUSE Leap 15.6 under QEMU pSeries/POWER9 from launcher media with a
  four-label `hostname` that differs from `lpar`. Read `/etc/hostname` read-only from each disk as
  its run left it: Fedora after `install-fedora`'s boot, openSUSE after the installer exits, from
  the default btrfs subvolume.
- Fedora uses the unchanged fixture, `install-fedora` and its verifier. openSUSE installs
  interactively, as the profile supports, with a persistent disk and the host name left untouched.
- Both distributions use a recorded procedure, not a verifier check. Fedora's installed console has
  no login prompt; its one candidate line, systemd's `Hostname set to <...>`, is printed by the
  initramfs from a copy made at install time. The run must show the line only before the switch to
  the installed root; if one follows it, return to this decision. openSUSE has no install verifier.
- Add the procedure to `docs/guides/verification.md`, a pointer in `docs/guides/opensuse.md` that
  `smoke` leaves no installed disk, one record under `docs/experiments/`, and its entry in each
  guide's proof list.

No ownership transition is needed. Out of scope: an openSUSE verifier check or unattended mode,
fixture edits, RHEL (#97) and native PowerVM.

### Failure model

- **Actors and deployments:** an operator collecting evidence on a Linux host with libguestfs and
  btrfs-progs; QEMU pSeries/POWER9 with TCG.
- **Invariants:** the disk image is not modified; a wrong, short or missing name is recorded as
  measured; private inputs stay out of the repository.
- **Accepted:** an operator can edit the name in YaST; the check then compares that choice with the
  manifest and fails. One run per arm, as in #170.
- **Covered elsewhere:** Rocky and Ubuntu names (#170 record); installer arguments (launcher harness
  and unit tests).

## Success

1. Each arm's record states the manifest name, the `/etc/hostname` bytes read, whether they match,
   and the disk's SHA-256, equal before and after the read. The interactive openSUSE arm took
   none before its read; its record says so.
2. The record states the per-distribution decision with console evidence for Fedora.
3. The guide's commands, run as written on the final disks, print the installed name, and it says
   that a difference from the manifest fails the check.
4. A mismatch is recorded as a media defect and reported, not fixed here.

## Validation

- **Installed names (1, 2):** `task-test-not-applicable`: unit tests do not run a QEMU
  installation. The arms are evidence.
- **Guide procedure (3):** `task-test-not-applicable`: the commands need an installed disk image that
  the repository cannot hold. They are run against the final disks before the record is written.
- **Record (1, 2, 4):** `task-test-not-applicable`: no executable consumer reads its prose.

`just check` covers Markdown form, links, secrets and the unchanged code.
