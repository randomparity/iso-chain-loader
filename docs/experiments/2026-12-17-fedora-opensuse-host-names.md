# Fedora and openSUSE Installed Host Names Under QEMU

Date: 2026-12-17

Issue #177, after #170. Decision:
[ADR 0036](../adr/0036-accept-an-installed-host-name-separate-from-the-partition-name.md).
Procedure:
[Installed host name](../guides/verification.md#installed-host-name-on-fedora-and-opensuse).

## Result

Launcher media whose manifest carries a four-label `hostname` that differs from `lpar` installed
Fedora 44 from the carried Kickstart and openSUSE Leap 15.6 interactively, under QEMU
pSeries/POWER9. Both installed disks hold the full name in `/etc/hostname`. This is emulator
evidence only: native PowerVM was not run.

| Arm | `lpar` | `hostname` | Installed `/etc/hostname` | Install run time |
| --- | --- | --- | --- | --- |
| Fedora 44, `fedora-44-power9.ks` | `fedora-hn` | `node-f.lab.example.test` | `node-f.lab.example.test`, newline | 47 min 2 s, including the boot |
| openSUSE Leap 15.6, interactive | `leap-hn` | `node-s.lab.example.test` | `node-s.lab.example.test`, no newline | 45 min 24 s |

An extra openSUSE run through AutoYaST, which is not a supported mode, installed the short name
`node-s` instead; see [AutoYaST observation](#autoyast-observation).

## Where the check belongs

Both distributions use the recorded procedure, not a verifier check.

- **Fedora.** The fixture masks the serial getty, so the installed console has no login prompt. Its
  candidate is systemd's `Hostname set to <node-f.lab.example.test>.`, printed once, after
  `Running in initrd` and before the switch to the installed root. The installed initramfs holds its
  own `etc/hostname` with that name (`lsinitrd -f etc/hostname`). Two boots of qcow2 overlays of the
  installed disk tested what the line can show:

  | Overlay's `/etc/hostname` | `Hostname set to` lines | `installed-boot: passed` |
  | --- | --- | --- |
  | Changed to `changed.lab.example.test` | The old name, then the changed name after the switch | 1 |
  | Removed | The old name only, as on the unchanged disk | 1 |

  A console check would therefore pass a disk that has no installed name.
- **openSUSE.** It has no unattended mode and no install verifier. The console prompt,
  `node-s login:`, shows the first label only and is the same for both openSUSE disks, the correct
  one and the short one.

## Inputs and environment

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode and
  two CPUs, each run on a fresh 20 GiB qcow2 disk: Fedora with 32,768 MiB through `install-fedora`,
  openSUSE with 8,192 MiB. The guest used QEMU's user-mode network with its documented default
  addresses and the MAC `52:54:00:12:34:56`. The disks were read with libguestfs 1.60.1,
  guestfs-tools 1.56.1 and btrfs-progs 7.1.
- **Media.** Commit `0aa12ec4da463c803baed9b29ea06a8a74d6f7d4`, from a clean clone, built the
  launcher initramfs in the `iso-chain-initramfs:44` image and both ISOs with `container-build`, with
  `--security-opt label=disable`. The embedded launcher compared byte for byte with the commit's
  asset. Later commits of this change touch documentation only.

  | ISO | Bytes | SHA-256 | Manifest digest |
  | --- | --- | --- | --- |
  | Fedora | 109,860,864 | `58815c176661f0b47b6ff3472a66d919bd699fdba10f368a9549ef21201d2d0d` | `7d63bb6b03cef12558f3eaf42dd481e33a9214a1a625ea1bfeae0749f6b486c1` |
  | openSUSE | 109,852,672 | `23da332022e8e7e91479e2028179ba31f208ec15a916584571e81df67d8ac42d` | `310d76216e9d3b63f5419f3372cff84f8a1c051221fa47345037cd3ac9ea0811` |

- **Sources.** `serve-source` served each tree on loopback. Fedora used the tree and pins of the
  [Fedora v4 install](2026-10-03-fedora-v4-qemu-install.md). openSUSE used the content of the DVD of
  the [btrfs record](2026-10-04-opensuse-btrfs-installed-disk.md), under the repository path;
  `gpgv` accepted its `CHECKSUMS` with the openSUSE key, and every listed file matched.

Raw manifests, media, logs, captures and disks remain in private storage.

## Run and evidence

- **Fedora.** `verify-fedora-install-evidence`, from the commit that built the media, passed all its
  checks, including `disk-only-boot`. Anaconda's command line carried
  `ip=10.0.2.15::10.0.2.2:255.255.255.0:node-f.lab.example.test:iso0:none`, so the installed name
  comes from that argument: the fixture sets none.
- **openSUSE.** QEMU ran in `install-fedora`'s install layout with a persistent disk, `-no-reboot`
  and the console on a terminal. The answers were: accept the license, no online repositories,
  Server role, the guided partitioning, the default time zone, no user and a root password. No
  network or host name dialog was opened. QEMU exited 0 at the installer's reboot.
  `verify-launcher-log` passed on a copy of the console whose doubled carriage returns, added by
  the terminal, were removed. YaST's log on the installed disk shows the name read from
  `install.inf` and `/etc/hostname` copied to the target.
- **Captures.** The DHCP and IPv6 filter matched no frame in any install capture.
- **Disks.** The Fedora and AutoYaST digests were the same before and after the read. No digest of
  the interactive disk was taken before its read; its modification time predates the read, and its
  digest after the read, before its boot and at this record's writing is the one below. The AutoYaST
  disk was read while its boot ran; the interactive disk was booted after its read. Both boots
  attached the ISO, used `-snapshot`, which discards writes, and reached the login prompt.

  | Disk | SHA-256 |
  | --- | --- |
  | Fedora | `82921efdec9c4f4c7155cae01c4fe65e209238b3e707e69e32978260b02662d2` |
  | openSUSE, interactive | `dcc70f03fd44d15c251d92a155f2e8f30d367783434e20b4a4f9f6bcdc47f412` |
  | openSUSE, AutoYaST | `ee1d4b7a9af55b669ba6235ac3476d1b744f834482abbabf9f172ff1a3d18bc7` |

## AutoYaST observation

The first openSUSE installation used the same ISO, with a private `autoinst.xml` served in the
repository root, which linuxrc reads by itself. The file set no host name and no network. Its disk
held `node-s` and a newline. YaST's log shows the full name read from `install.inf`, and one second
later AutoYaST's network export already holding `"hostname"=>"node-s"`. Fifteen minutes later it
shows the same copy of `/etc/hostname` to the target, then `hostname node-s`. So the launcher passed
the full name and AutoYaST's network configuration shortened it. That path is not supported: the
openSUSE guide tells the operator to stop when it starts, and the HTTP evidence refuses a served
`autoinst.xml`. An unattended openSUSE mode would have to set the full name itself.

An attempt before that one stopped in YaST with a missing package list, because the DVD had been
unpacked with a tool that shortened long file names. It installed no package, and its tree, log and
disk were replaced.

## Limits

- One accepted run per arm; QEMU results are not native PowerVM proof.
- The openSUSE access log and disk are not bound by a canonical record: no openSUSE install verifier
  exists, and `verify-installer-evidence` covers readiness only.
- Only YaST's guided btrfs layout was read. An operator who edits the name in YaST installs that name.
- RHEL waits for #97.
