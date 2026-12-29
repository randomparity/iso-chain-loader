# Verification and evidence

This guide runs the QEMU smoke and installation proofs and checks their evidence with the
existing verifiers. Each distribution guide names its stop point and harness differences.

## Installer smoke proof

Start in the shell that built the ISO in [Build the ISO](building-media.md#build-the-iso), which
set `umask 077` and created the private run directory with `PRIVATE=$(mktemp -d)`; the commands
below write their evidence under `$PRIVATE`. They read the ISO as `$PRIVATE/launcher.iso`: build it
there, or pass the path your build wrote as `--iso`.

A local QEMU run can serve the repository itself instead of a public mirror: hold a full copy of the
same Fedora tree, serve it with `serve-source`, and set `source` and `repository.path` to that
server. The bundled server writes the JSONL access log that the evidence verifiers read; an ordinary
external web server's logs must be adapted to its `method`, `path`, `status`, `bytes`, and monotonic
`index` fields, a weaker evidence boundary.

```sh
scripts/iso_chain.py serve-source --directory TREE-PARENT --bind ADDRESS --port PORT \
  --access-log "$PRIVATE/access.jsonl"
```

In another shell, with the same `umask 077` and `PRIVATE` value, create a fresh blank test disk and
hash it, boot with enough RAM to meet the manifest profile, and stop with Ctrl-a x after the text
installer shows the intended source and disk but before beginning the installation. The launcher
refuses a disk that is not blank. The optical menu selects a launcher profile; boot an installed
system by selecting its disk in firmware or detaching the ISO:

```sh
qemu-img create -f qcow2 DISK.qcow2 8G
sha256sum DISK.qcow2 | cut -d' ' -f1 > "$PRIVATE/disk-before.sha256"
set -o pipefail
scripts/iso_chain.py smoke --iso "$PRIVATE/launcher.iso" --disk DISK.qcow2 \
  --config MANIFEST --capture-prefix "$PRIVATE/boot" --adapter-state matched \
  --memory-mib MIB 2>&1 | \
  tee "$PRIVATE/console.log"
sha256sum DISK.qcow2 | cut -d' ' -f1 > "$PRIVATE/disk-after.sha256"
scripts/iso_chain.py verify-launcher-log "$PRIVATE/console.log" --config MANIFEST \
  --expected-profile PROFILE
tcpdump -r "$PRIVATE/boot-net0.pcap" -w "$PRIVATE/forbidden.pcap" \
  'ip6 or (udp and (port 67 or port 68))'
scripts/iso_chain.py verify-pcap "$PRIVATE/forbidden.pcap"
```

QEMU uses pSeries/POWER9, two CPUs, a disposable snapshot overlay for disk writes, and only the
requested virtio adapters. Each netdev has a separate capture. `missing` uses a different MAC;
`duplicate` creates two adapters with the configured MAC and a second capture. The profile's memory
threshold is necessary but may not be sufficient when `/run` is a RAM-backed filesystem; the
launcher separately checks available memory and staging space before downloading artifacts.

### Optical boot and disk guards

New optical media skips all installed-disk searches and offers launcher profiles only
([ADR 0054](../adr/0054-boot-installed-systems-directly-from-disk.md)). After five seconds it
starts the manifest's selected profile; use the arrows and Enter to select another profile,
and name that profile when verifying. Select the installed disk in firmware or detach the ISO
after installation. Installer completion markers remain outputs, not boot selectors.

The [old measured search workload](../experiments/2026-12-19-grub-probe-costs.md) is retired.
Its synchronous firmware timings establish no cancellation bound or native latency promise.
Historical evidence must be verified with its building commit.

Before any media mount, download, or kexec, the launcher counts the non-optical disks in
`/sys/block`, which covers virtio, vSCSI, NPIV, and NVMe disks, and requires exactly one, whose
first and last MiB read as zero bytes. Otherwise it prints `disk-settle: failed`, `disk-count:
failed count=<n>`, or `disk-blank: failed`, then `disk: failed`, and stops without writing to any
disk; to reinstall, zero the disk's first and last MiB first. VIOS `mklv` does not zero a newly
created logical volume: residual data can trigger `disk-blank: failed` even before its first
install. Zero the intended install target's first and last MiB before that first install too, or
[opt in to overwriting it](#install-over-a-disk-that-is-not-blank).
A disk that needs another driver is
not counted, so while a PCI mass-storage or Fibre Channel controller, or a VIO vSCSI or NPIV
adapter, has no bound driver, the launcher refuses first with `disk-controller: failed unbound=<n>`,
then `disk: failed` (ADR 0022); remove that adapter from the partition before an install. On success
it prints `disk: passed`, which `verify-launcher-log` requires. A successful launcher then mounts
the one optical device that carries its own manifest and checks the Kickstart there by size and
SHA-256. It then downloads and checks Fedora's kernel and initrd and the pinned `.treeinfo` and
`repomd.xml` from `source`, loads the kernel with kexec, and starts Fedora Anaconda with
`inst.ks=cdrom:LABEL=<volume ID>:<path>`, static IPv4, and the manifest's repository. It does not
fall back to DHCP, IPv6, another source, another device, or another profile.

### Install over a disk that is not blank

A manifest or target request with `overwrite_disk: true`, never `false`, lets the ISO install over
a disk that still holds data, such as a recycled virtual disk or a VIOS logical volume
([ADR 0045](../adr/0045-install-over-a-disk-that-is-not-blank-on-request.md)). The digest binds it,
the shared block cannot carry it, and any media accept it, including interactive and operator-file
media. The option preserves the existing explicit zero-check bypass.

- **It destroys the disk's contents.** The installer repartitions the one disk. It is not secure
  erasure: the installer overwrites only what its partitioning and file systems write.
- **Every boot from the ISO reinstalls.** The menu has no `installed disk` entry, so its default is
  the selected profile whatever the disk holds, including a finished install from the same ISO.
  Derived unattended installs end in a reboot, so a still-attached ISO starts another install with
  nobody present. Detach the ISO or change the boot order once the install finishes.
- **Only the zero check is skipped.** The launcher (it still prints `disk: passed` and writes no
  disk) and the Rocky, RHEL and Ubuntu guards, derived or operator-composed, skip the zero first and
  last MiB check. The controller check and the exactly-one-disk count still refuse.
- **Interactive media and operator files.** On interactive media the person at the installer
  chooses to reuse or erase the disk. An operator file must clear the disk itself, for example with
  `zerombr` and `clearpart --all --initlabel`; `build` does not check that.
- **End an operator Kickstart in `poweroff`.** With this option use `poweroff` instead of the
  `reboot` the distribution guides give, and unload the ISO before the next power-on. Power state
  then does not show success, because a failed install with `failure_poweroff` also powers off.
  Check that the console has no `ISO_CHAIN: failed stage=` line, which only media with
  `failure_poweroff` print and which some failures never reach. Then check that the installed system
  boots with `iso_chain_installed=1` in `/boot/grub2/grubenv`. A disk from an earlier install can
  already carry that marker, so also confirm the expected release and that
  `/root/anaconda-ks.cfg` dates from this run.
- **Install harnesses.** `install-rocky`, `install-ubuntu` and `install-fedora` with operator
  configuration retain their refusal of such media; use ordinary guarded media for those proofs.

### Installer evidence

For a reviewable run, write the canonical evidence record described in the
[verification contract](../workflow/specs/2026-09-09-fedora-installer-profile-design.md#verification),
including SHA-256 digests of its six inputs and the four operator-reviewed observations. Then run:

```sh
scripts/iso_chain.py verify-installer-evidence --record RECORD --config MANIFEST \
  --console-log "$PRIVATE/console.log" --access-log "$PRIVATE/access.jsonl" \
  --pcap "$PRIVATE/forbidden.pcap" --disk-hash-before "$PRIVATE/disk-before.sha256" \
  --disk-hash-after "$PRIVATE/disk-after.sha256"
```

The verifier binds the manifest, console, HTTP requests, filtered network evidence, and unchanged
backing disk into one record. Operator-reviewed flags establish the record's same-run and capture
provenance and distinguish installer UI observations from machine-detected claims. Native PowerVM,
HMC/VIOS mappings, real-P9 storage, and firmware security require separate native evidence.

## Unattended installation proof

`install-fedora` is separate from the non-persistent `smoke` command. It accepts no existing disk,
creates a fresh standalone qcow2 in private staging, installs from the launcher ISO, then boots that
disk without the ISO or a network adapter. Success requires both QEMU phases to exit zero, the disk
digest to change, and the installed system to emit exactly one canonical boot marker. The raw
install capture is retained through a private FIFO with an 8 GiB hard ceiling; each console log has
a 16 MiB ceiling. SIGHUP or SIGTERM stops a running install command's QEMU, removes its private
staging directory, and exits with 128 plus the signal number, unless the command started with that
signal ignored (`nohup`); a result already published stays. After SIGKILL or a crash, delete any
`.iso-chain-install-*` directory left in the output parent.

Keep the HTTP server from the [installer smoke proof](#installer-smoke-proof) running, then use a
new output path:

```sh
scripts/iso_chain.py install-fedora --iso "$PRIVATE/launcher.iso" --config MANIFEST \
  --output "$PRIVATE/install" --disk-size-gib 20 --memory-mib 32768 \
  --install-timeout-seconds 7200 --boot-timeout-seconds 600
tcpdump -r "$PRIVATE/install/install.pcap" -w "$PRIVATE/install-forbidden.pcap" \
  'ip6 or (udp and (port 67 or port 68))'
jq -r '.disk_sha256_before' "$PRIVATE/install/result.json" \
  >"$PRIVATE/disk-before.sha256"
jq -r '.disk_sha256_after' "$PRIVATE/install/result.json" \
  >"$PRIVATE/disk-after.sha256"
```

Create a canonical version-1 installation record with `version`, `manifest_sha256`, `profile`,
`qemu_memory_mib`, `disk_label`, `same_run_collection`, and `evidence_sha256`. The digest map must
bind exactly `manifest`, `kickstart`, `install_console`, `boot_console`, `access_log`, `result`,
`install_pcap`, `disk_before`, and `disk_after`. Set `same_run_collection` only after checking that
all inputs came from this run. Then verify the bound set:

```sh
scripts/iso_chain.py verify-fedora-install-evidence --record RECORD --config MANIFEST \
  --kickstart assets/kickstart/fedora-44-power9.ks \
  --install-console-log "$PRIVATE/install/install-console.log" \
  --boot-console-log "$PRIVATE/install/boot-console.log" --access-log "$PRIVATE/access.jsonl" \
  --result "$PRIVATE/install/result.json" --install-pcap "$PRIVATE/install-forbidden.pcap" \
  --disk-hash-before "$PRIVATE/disk-before.sha256" \
  --disk-hash-after "$PRIVATE/disk-after.sha256"
```

### Operator-file media

`install-fedora`, `install-rocky` and `install-ubuntu` also accept a manifest that carries
`operator_kickstart` or `operator_user_data` and no login values
([ADR 0034](../adr/0034-carry-operator-installer-configuration-in-the-manifest.md)). Every such
install runs the two-phase `-no-reboot` flow, including Fedora, and writes `boot.pcap` beside
`install.pcap`. Phase two detaches the ISO and boots one explicitly indexed disk under strict
firmware boot selection, retaining the captured NIC. It stops at SLOF's same-line
`Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded` witness.
`result.json` records `boot_stop: disk-firmware-load`. This proves firmware loaded the disk
program; it does not prove execution, completion-marker presence, OS readiness or login.
Operator text verifier reports omit `installation: passed` and retain `reboot: passed` and disk mutation.

The verifiers keep the canonical manifest, the launcher log with the composed bytes' `media: passed`,
one installer `reboot: Restarting system`, Ubuntu's `autoinstall-disk: passed` marker, disk
mutation, traffic rules and both captures. They require one canonical disk firmware load, no other
firmware load attempt and no launcher, and drop
the installed-system observations: the `<lpar> login:` prompt for Rocky and Ubuntu (the first label
of `hostname` when set), and for Fedora
the `installed-boot: passed` marker and the `--kickstart` input. They print
`disk-firmware-load: passed` in place of `installed-disk-boot: passed` (Rocky and Ubuntu) or
`disk-only-boot: passed` (Fedora). `verify-fedora-install-evidence` takes `--boot-pcap` instead of
`--kickstart` for operator media and binds `boot_pcap` in place of `kickstart` in the digest map;
give exactly one of the two. Derived media retains its result shape and login requirements, now
after direct disk load.
Earlier evidence uses its building commit; the old optical handoff format is not accepted.

For an authenticated FTP manifest, the three installation verifiers use the same `--access-log`
option and version-1 record, but the file must be the **untouched standard xferlog**, not HTTP
JSON lines or a conversion to GET records. `evidence_sha256.access_log` hashes those raw bytes;
the digest-bound manifest source selects the format. Successful FTP verification prints
`ftp-evidence: passed`; HTTP(S) keeps `http-evidence: passed`.

Collect a fresh, private log for the run's dedicated read-only account. A vsftpd server can emit
this format with `xferlog_enable=YES`, `xferlog_std_format=YES`, and `xferlog_file` naming that fresh
log. The supported subset has 18 whitespace-separated tokens (five for the timestamp), an IPv4
client, positive transferred bytes, and `b _ o r USER ftp 0 * c`: complete binary outbound
real-user transfers with no transformation. The decoded username must match the manifest and be
printable ASCII without whitespace. An anonymous, guest, incomplete, ASCII or upload record is
refused; the [FTP install evidence design](../workflow/specs/2026-10-27-ftp-install-evidence-design.md)
defines this grammar. The server/account configuration remains the operator's responsibility.

The logged filename must be absolute **inside the account's chroot namespace**, as with
`chroot_local_user=YES`, and use the existing canonical access-log path grammar. If `source` ends
in `/pub`, a profile's `/repository/file` must appear as `/pub/repository/file` in the raw log.
Host filesystem prefixes, path rewriting and escaped filenames are unsupported. Fedora and Rocky
require the launcher's ordered pins at exact sizes, followed only by selected repository traffic
(BaseOS and AppStream for Rocky); Ubuntu requires exactly kernel, initramfs and live ISO. Missing
optional-file probes produce no successful transfer record and need no invented entries.

Review the entire same-run set before asserting `same_run_collection`: xferlog does not prove the
absence of failed control commands, independently authenticate the server, or replace the console,
process, capture and disk proofs. Keep this log, account, manifests and console/capture private.
This support covers installation verification; `verify-installer-evidence` readiness expansion
requires a separate decision. The [FTP experiment](../experiments/2026-10-27-ftp-installs-and-residue.md)
records Fedora, Rocky and Ubuntu installs, openSUSE readiness, and installed credential residue
under QEMU pSeries/POWER9. The [RHEL 10.3 record](../experiments/2026-12-29-rhel-10.3-operator-install.md)
covers one observed native PowerVM install from an authenticated FTP source, on Power11 with an
operator Kickstart and no canonical evidence record. Follow the
[FTP operator runbook](../ftp-operator-runbook.md) for account and media cleanup. See
[ADR 0027](../adr/0027-accept-plain-ftp-sources-with-userinfo.md).

`install-rocky`, `install-ubuntu` and their verifiers follow this harness; their differences are in
the [Rocky](rocky.md#unattended-installation) and [Ubuntu](ubuntu.md#unattended-installation)
guides.

### Installed host name on Fedora and openSUSE

No verifier checks the installed host name of these two distributions. When the manifest carries
`hostname`, read `/etc/hostname` from the installed disk and compare it with the manifest. The check
passes only when both hold the same full name; a different, shortened or missing name fails it. The
commands open the disk image read-only. Fedora's needs `virt-cat`, openSUSE's `guestfish` and
btrfs-progs; a Fedora host packages the first two as `guestfs-tools` and `libguestfs`. For Fedora,
after `install-fedora`:

```sh
jq -r .hostname MANIFEST
virt-cat -a "$PRIVATE/install/disk.qcow2" /etc/hostname
```

The Fedora boot console cannot replace this: its `Hostname set to <...>` line comes from the
initramfs's copy of the file and looks the same when the installed root has none.

For openSUSE, use the disk of a completed interactive installation. No command here provides one;
`smoke` discards disk writes. Leap's btrfs root uses 64 KiB sectors, which a host with 4 KiB pages
may not mount, so copy the partition out. In YaST's guided layout it is `/dev/sda2`, for which
`vfs-type` prints `btrfs`. The copy, `root.img`, is about the virtual disk's size, not the qcow2
file's, and holds the whole installed root filesystem. Before running it, check with `df` that
`$PRIVATE` has that much free space (a tmpfs `/tmp` often has not), and remove `root.img` and
`root` once the name is read:

```sh
guestfish --ro -a DISK.qcow2 run : vfs-type /dev/sda2 : download /dev/sda2 "$PRIVATE/root.img"
btrfs inspect-internal dump-tree -t root "$PRIVATE/root.img" | grep -A3 'ROOT_TREE_DIR DIR_ITEM'
```

The second command prints the default subvolume as `location key (ID ROOT_ITEM 0)`. Give that ID to
`-r`, because snapshots hold their own copies of the file:

```sh
mkdir "$PRIVATE/root"
btrfs restore -r ID --path-regex '^/(|etc(|/hostname))$' "$PRIVATE/root.img" "$PRIVATE/root"
jq -r .hostname MANIFEST
cat "$PRIVATE/root/etc/hostname"
```

The [host name record](../experiments/2026-12-17-fedora-opensuse-host-names.md) holds one QEMU run of
each distribution.

## Failure end state

Media whose manifest sets `failure_poweroff: true`
([ADR 0038](../adr/0038-end-failed-launcher-gates-in-poweroff-on-request.md)) ends a failed launcher
gate in one console line, `ISO_CHAIN: failed stage=<stage>`, and a guest power-off. Without the
setting a failed gate prints its own `<stage>: failed` line and waits in the emergency shell.

| Covered stage | Failure |
| --- | --- |
| `configuration` | The kernel arguments do not validate; covered when the exact opt-in token is present |
| `adapter-match` | No or several adapters carry the manifest MAC |
| `network` | Static IPv4 or resolver setup failed |
| `memory` | The profile's memory or run-space checks failed |
| `disk` | The controller, disk count or blank-disk guard failed |
| `installer-command-line` | The installer's kernel command line exceeds the 2,048-byte PowerPC limit ([ADR 0042](../adr/0042-bound-the-installer-command-line-at-build-and-launch.md)) |
| `kexec-load` | Loading the installer kernel failed |
| `launcher` | Media, download, digest or `kexec` execution failed |

The marker follows the stage's own failure line, once. On keyed and operator media, a guest powered
off without the [completion marker](../adr/0021-require-a-completion-marker-on-keyed-media.md) after
this line is a failed install for these stages; other unkeyed media have only the console line.

Not covered, and unchanged: firmware, GRUB or kernel failures before the launcher; a launcher
aborted outside `fail` (a shell error or a signal); a command line with no exact
`iso_chain.failure_poweroff=1` token; and any failure or hang after `kexec` hands off to the
installer, except the Kickstart and Ubuntu autoinstall classes below. Every install verifier
refuses a console carrying the marker line. The [QEMU record](../experiments/2026-12-14-failure-end-state.md) shows three
stages end in power-off on pSeries/POWER9; native PowerVM is unproven.

### A marker split by console interleaving

The marker check is a per-line search over the visible console (escape sequences and the service
prefix removed). On a shared serial console, kernel output can land inside another writer's line, and
a marker split that way would not match. That has not been reproduced, and the verifiers do not
collapse line breaks to look for it ([ADR 0039](../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md)
treats the power-off as the signal). A failed install is refused by other checks that do not read
the marker, and this guide records them as the accepted answer instead of a tolerant check.

| Check | What it requires | Why a failed run is refused |
| --- | --- | --- |
| Installer reboot, Rocky, Ubuntu and Fedora operator media | Exactly one kernel `reboot: Restarting system` line and no `reboot: Power down` line | The marker hook powers the guest off, so a run it ends has no restart line |
| Installed-disk boot, same verifiers | One canonical SLOF disk load and no other load attempt, optical-handoff or `configuration passed` line; on non-operator media also the installed system's login prompt after it | Derived media must reach login. Operator firmware load alone cannot exclude a failed or incomplete OS installation ([ADR 0054](../adr/0054-boot-installed-systems-directly-from-disk.md)) |
| Launcher log verifier | The ordered success markers, and no `<stage>: failed` line or line with `failed` or `emergency` between `ISO_CHAIN: configuration passed` and `kexec-exec: started` | `fail` prints its own `<stage>: failed` line before the marker |

Limits: Fedora carried-Kickstart media have no failure hook (see below) and skip the first two
checks; their verifier reads the installed boot identity instead. The reboot and login lines are
single-line matches too, so interleaving fails the positive requirements closed (the run is
refused, never passed); the negative ones (`Power down`, the optical-handoff and `configuration
passed` lines) can be escaped the same way, and a split power-off still leaves no restart line. A
split `failed` or `emergency` word can escape the launcher check's own line search, though a log
without its success markers, such as `kexec-exec: started`, is refused anyway. A run refused by
these checks cites their messages, not the marker. This records existing behavior only; no verifier
or test changed.

### Kickstart installers

With the same setting ([ADR 0039](../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md)),
derived Rocky and RHEL Kickstart and composed operator Kickstart (Fedora, Rocky, RHEL) end with the
`cmdline` command and a fixed `%onerror` section that prints `ISO_CHAIN: failed stage=installer`
and powers the guest off (`systemctl poweroff --force || :`, then the kernel's sysrq power-off for the
`%post` chroot, where `systemctl` ignores it); the tool-owned `%pre` blank-disk guard, the derived `%post`
and the completion marker end the same way through an `EXIT` trap, because Anaconda never runs
`%onerror` after a failing `%pre` or `%post --erroronfail`. In composed operator Kickstart that guard
also starts a fixed background watcher
([ADR 0044](../adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md)), which ends the
install the same way within a few seconds of a failed operator script that carries `--erroronfail`,
or of Anaconda exiting with an error, such as a Kickstart command it does not know. `cmdline`
makes Anaconda fail instead of asking, and it overrides an operator `text` or `graphical`. An
operator `vnc` still starts Anaconda's VNC server. In one
[instrumented Rocky 9.8 run](../experiments/2026-12-18-rocky-vpkg.md) with no client connected,
a missing package triggered `%onerror`. The hook printed the only marker and the guest powered
off. The ordinary marker alone cannot identify its writer. The stage is always `installer`.

With the setting, `build` and `validate-config` refuse an operator Kickstart with a line that
starts `%onerror`, `%traceback`, `%include` or `%ksappend`, or starts `%` and cannot be tokenized,
read as pykickstart reads a line (quoted or commented spellings count, and so does a match inside a
script body, including a `%` line there with an unbalanced quote), naming the field and never the
file ([ADR 0041](../adr/0041-refuse-traceback-and-unreadable-section-lines-under-poweroff.md)).
They also require balanced quotes on top-level commands and a literal `%end` word before
another section or the end of the file. Use `%pre`, `%pre-install`, `%post`, `%packages`,
`%addon`, `%anaconda` or `%certificate`. A misspelling like `%onerrors` is an unknown section
at top level. Script quotes may span lines. Check options, script behavior and support in the
target installer separately ([ADR 0048](../adr/0048-validate-operator-kickstart-before-installation.md)).
Without the setting nothing changes.

| Failure | Marker and power-off | Observed on |
| --- | --- | --- |
| Blank-disk guard fails (derived or operator media) | Yes, `EXIT` trap | Rocky 9.8, QEMU |
| Tool-owned completion-marker `%post` fails | Yes, `EXIT` trap | Rocky 9.8, QEMU |
| Derived network `%post` fails | Yes, `EXIT` trap, then sysrq | Rocky 9.8, QEMU (a `false` line added at build) |
| Missing package, incomplete storage layout | Yes, `%onerror` under `cmdline` | Rocky 9.8, QEMU |
| Missing package with an operator `graphical` | Yes | Rocky 9.8, QEMU |
| Missing package with an operator `vnc`, no client | Yes, `%onerror` in the instrumented run | Rocky 9.8, QEMU |
| Operator `%pre --erroronfail` or `%post --erroronfail` fails | Yes, watcher (Fedora `%post`: watcher or `%onerror`) | Rocky 9.8 and Fedora 44, QEMU |
| Operator script without `--erroronfail` fails | No: Anaconda continues | Rocky 9.8 and Fedora 44, QEMU |
| Command error in operator Kickstart, such as an unknown command | Yes, watcher | Rocky 9.8, QEMU (unknown command) |
| Missing `%end`, unknown top-level section or unbalanced command quote | Refused before build, no guest marker | Offline tests. Earlier Rocky 9.8 QEMU runs stopped before `%pre` for the missing terminator and quote. Unknown section not run in QEMU. |
| Fedora 44 fixed fixtures (`fedora-44-power9.ks`, `fedora-44-powervm.ks`) | No: unchanged, no hook | Not run |
| RHEL operator media | Same text as Rocky; Anaconda behavior unproven | Not run (#97) |
| A hang without an error, a failure after the installed system boots | No | Not run |

Successful current operator proofs stop at disk firmware load. Earlier Rocky 9.8 and Fedora 44
failure-hook proofs stopped at the retired optical handoff. The [hook record](../experiments/2026-12-14-kickstart-failure-hook.md),
the [watcher record](../experiments/2026-12-17-operator-kickstart-failures.md) and the
[open-arms record](../experiments/2026-12-17-failure-hook-open-arms.md) hold arms and limits.
An unreached class stays as it was before the setting: an orchestrator needs its own deadline. Every
install verifier refuses an install or boot console carrying the marker; RHEL gains the check with
its verifier (#97).

### Ubuntu autoinstall

With the same setting ([ADR 0040](../adr/0040-end-failed-ubuntu-autoinstalls-in-poweroff-on-request.md)),
derived Ubuntu user data and composed operator user data carry one fixed autoinstall
`error-commands` entry: it prints `ISO_CHAIN: failed stage=installer` to the console and runs
`systemctl poweroff --force`. Subiquity runs `error-commands` from its top-level error handler, in
the installer environment, so no chroot fallback is needed. The stage is always `installer`.

With the setting, `build` and `validate-config` refuse operator user data whose autoinstall object
has an `error-commands` key, whatever its value, naming the field and never the file. The same key
under `user-data` or `early-commands` text, `error_commands` and `Error-Commands` are not matches,
because subiquity reads only the exact top-level key. Without the setting nothing changes.

| Failure | Marker and power-off | Observed on |
| --- | --- | --- |
| Blank-disk guard fails (derived or operator media) | Yes | Ubuntu 26.04.1, QEMU |
| Operator `early-commands` entry fails | Yes | Ubuntu 26.04.1, QEMU |
| Operator `late-commands` entry fails | Yes | Ubuntu 26.04.1, QEMU |
| Package the offline install cannot find | Yes | Ubuntu 26.04.1, QEMU |
| Schema-invalid autoinstall value (`shutdown: bogus`) | Yes | Ubuntu 26.04.1, QEMU |
| Unrecognised top-level key, unknown storage layout name | Not a failure: subiquity warns or installs anyway | Ubuntu 26.04.1, QEMU (design probes) |
| Operator `interactive-sections` that makes subiquity ask | No: it asks instead of failing | Not run |
| Failure before subiquity starts, or after the installed system boots | No | Not run |
| A hang without an error | No | Not run |

The [QEMU record](../experiments/2026-12-15-ubuntu-failure-hook.md) holds commands and limits. An
unreached class stays as it was before the setting: an orchestrator needs its own deadline. Every
install verifier refuses an install or boot console carrying the marker. An armed derived install
and an armed operator install that succeed passed `verify-ubuntu-install-evidence`, the operator
one to the installed-disk handoff ([open-arms record](../experiments/2026-12-17-failure-hook-open-arms.md)).

## JSON reports for validation and verification

Add `--json` after `validate-config` or any of `verify-log`, `verify-launcher-log`, `verify-pcap`,
`verify-installer-evidence`, `verify-fedora-install-evidence`, `verify-rocky-install-evidence`
and `verify-ubuntu-install-evidence`. The preparation commands `prepare-fedora-source`,
`prepare-rocky-source`, `prepare-rhel-source`, `prepare-opensuse-source`,
`prepare-ubuntu-source` and `prepare-initramfs`, the installs `install-fedora`, `install-rocky`
and `install-ubuntu`, and `validate-external-source` accept it too. For example:

```sh
python scripts/iso_chain.py validate-config --config manifest.json --json
python scripts/iso_chain.py verify-log console.log --json
```

Normal completion writes one compact, sorted UTF-8 JSON object and newline to stdout. Stderr is
empty, except that in JSON mode `xorriso` and `dracut` write their own output there rather than
to stdout. That child output is diagnostic, outside the report contract, and can name private
paths. These synthetic reports illustrate success and validation failure:

```json
{"checks":["configuration","renderability"],"command":"validate-config","error":null,"outcome":"passed","version":"iso-chain-report-v1"}
{"checks":[],"command":"verify-log","error":{"category":"validation","field":null},"outcome":"failed","version":"iso-chain-report-v1"}
```

`command` identifies the check's contract; `outcome` is `passed` or `failed`. Successful offline
validation completes `configuration` and `renderability`; each successful verifier completes
`verification`, meaning its existing whole-command checks, including operator-reviewed assertions.
A successful preparation command completes `preparation`: its input checks, digest pins and
no-replace publication. A successful install completes the atomic command check `installation`:
command completion through its mode-specific stop, the changed-disk check and result publication.
For operator media this stop is firmware disk load, not installed OS readiness or completed
installation. This JSON vocabulary stays unchanged; use `result.json` and the evidence verifier
for the proof boundary. Only the operator text verifier omits the `installation: passed` line.
A successful `validate-external-source` completes `source`,
the size and SHA-256 check of every pinned artifact of the selected profile; its report omits the
profile name and artifact list. Without `--json` it prints its unversioned
`{"artifacts":[...],"profile":...}` object as before.
Failures report no completed atomic checks (`[]`), even when internal prerequisites completed.
The report does not strengthen evidence or prove the offline command's explicitly untested properties.

`error` is null on success, otherwise `{ "category": ..., "field": ... }`. Categories are
`usage`, `validation`, `external-tool` and `io`; `field` is a known static schema path or null.
Reports omit error prose, input values, paths and tool output. Success exits 0; usage/validation
exit 2; tcpdump launch/failure/timeout retains exit 2 with `external-tool`; uncaught filesystem
errors exit 1 (`io`), including a missing `xorriso`; uncaught child failures such as a nonzero
`xorriso` or `dracut` exit preserve their exit code (`external-tool`). The installs report QEMU and
`qemu-img` failures as `validation`, and a missing `dracut` is `validation` too.
A SIGHUP or SIGTERM during an install prints the fixed `error: interrupted by SIG...` line on
stderr and no report; an empty stdout with a nonzero exit means no report was produced.

`--help` remains human help on stdout with exit 0, including with `--json`. Parse errors use JSON
only when the first argument is an exact supported command and standalone `--json` precedes `--`.
`build`, `inspect`, `container-build`, `container-prepare-initramfs`, `smoke` and `serve-source`
reject `--json` with a text usage error and exit 2. Default text, canonical evidence files,
`iso-chain-media-v1` and `inspect --result` remain unchanged.
Consumers must recognize `iso-chain-report-v1`; see [ADR 0030](../adr/0030-report-validation-as-json.md).

## Privacy and proof limits

Keep manifests, media, source trees, console logs, access logs, disk hashes and packet captures in
private storage (`umask 077`), using fresh output paths for every run, because they can contain
machine or network identifiers. Local checks and CI do not build or boot media. Emulator results
establish only their recorded QEMU boundary; native PowerVM requires separate proof.

[Issue #210](https://github.com/randomparity/iso-chain-loader/issues/210) tracks native evidence
by distribution, release and installer mode. Distinguish installer readiness from installation,
installed-disk handoff, successful boot and failure handling. Each live run requires separate
operator approval.
