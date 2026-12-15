# Installed Host Name VM Experiment

Date: 2026-12-14

Issue #170. Decision:
[ADR 0036](../adr/0036-accept-an-installed-host-name-separate-from-the-partition-name.md).

## Result

Launcher media built from target-v2 requests that carry `hostname` installed Rocky Linux 9.8 and
Ubuntu 26.04.1 unattended under QEMU pSeries/POWER9 and booted to the login prompt. In each run the
installed system's `/etc/hostname` held the fully qualified name, read from the final disk with
`virt-cat`, while `lpar` stayed the partition identifier. Both matching canonical installation
verifiers passed. The console prompt showed only the first label (`node-r login:`, `node-u login:`),
as agetty prints a host name up to its first dot, so the verifiers expect that label. This is
emulator evidence only: native PowerVM was not run.

| Arm | Media-building commit | `hostname` | Installed `/etc/hostname` | Install run time |
| --- | --- | --- | --- | --- |
| Rocky 9.8, derived Kickstart | `ccbc0a306a80a02a3ad557bdd6293a41043f4da3` | `node-r.lab.example.test` | `node-r.lab.example.test` | 35 min 5 s |
| Ubuntu 26.04.1, first run | `ccbc0a306a80a02a3ad557bdd6293a41043f4da3` | `node-u.lab.example.test` | `node-u` (defect, below) | 28 min 21 s |
| Ubuntu 26.04.1, after the fix | `16b41c9dc0775bbea4dd69b68f1ce5c40fce4e69` | `node-u.lab.example.test` | `node-u.lab.example.test` | 27 min 21 s |

Run times are the `install-*` commands' wall times. Each run's verifier ran from the commit that
built its media and printed `installed-disk-boot: passed`.

## Defect found

The first Ubuntu run passed its verifier but left `/etc/hostname` as `node-u`: cloud-init keeps only
the first label of `hostname` unless the user data also sets `fqdn` and
`prefer_fqdn_over_hostname: true`. The prompt, which shows the first label either way, could not
reveal it. Commit `16b41c9` adds both keys when the manifest carries `hostname`; the second run
shows the full name. User data without `hostname` is unchanged.

## Inputs and environment

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs and 8,192 MiB, directly through `install-rocky` and `install-ubuntu`, each with a fresh
  20 GiB disk. The guest used QEMU's user-mode network with its documented default addresses
  (`10.0.2.15/24`, gateway `10.0.2.2`, DNS `10.0.2.3`) and the MAC `52:54:00:12:34:56`. The Rocky
  run and the first Ubuntu run ran at the same time on loopback ports of their own.
- **Sources.** Both served trees and prepared profiles were kept from the
  [Rocky](2026-10-26-rocky-preset-install.md) and
  [Ubuntu](2026-10-26-ubuntu-preset-install.md) preset experiments, whose signature and digest
  checks they record; nothing was fetched for this experiment, and no implicit mirror was used.
  `serve-source` served each tree on loopback.
- **Inputs.** Each base held the version, source and prepared profile. The shared block held the
  route, DNS and a test login user with one fresh Ed25519 key. The system request chose the
  preset, MAC and address, `lpar` (`rocky-hn`, `ubuntu-hn`) and the `hostname` above. The
  canonical manifest digests were `a8e1b499a6c465e29bceb3a1d2c708e27b9543180ffafd0d4db50222d4aa9215`
  (Rocky) and `02f0beab33b2ab1d2a70d03578df9fd06495d0de71b0f79133b09b602e48f526` (Ubuntu).
- **Launcher build.** Each commit, with a clean tree, rebuilt the launcher initramfs in the
  `iso-chain-initramfs:44` image and ran `container-build`, both with
  `--security-opt label=disable`; the embedded launcher compared byte for byte with the commit's
  asset. The ISOs were 109,862,912 bytes (Rocky, SHA-256
  `43a173277f8327df8ba78b1df075dd861b4a8a9b04f437fc7ccc46610605f5b6`) and 109,858,816 bytes (Ubuntu,
  `307228f07a30659cdb2e314dab2e10c3cb62156644972aa3513912c9c0ff4082` first, then
  `478c348685372cef36158102090784ef027f0e9e9130bfaf2bb10dc2ae4441fa`).

Raw manifests, media, keys, logs, captures and disks remain in private storage.

## Run and evidence

- **Launcher handoff.** Each launcher printed `memory: passed`, `disk: passed` and `media: passed`.
  Anaconda's command line carried `ip=10.0.2.15::10.0.2.2:255.255.255.0:node-r.lab.example.test:iso0:none`,
  and casper's `ip=10.0.2.15::10.0.2.2:255.255.255.0:node-u.lab.example.test::off:10.0.2.3`.
- **Install.** Each run ended with one installer `reboot: Restarting system`.
- **Boot.** The second QEMU run attached the same ISO, disk and NIC and showed one
  `ISO_CHAIN: GRUB installed-disk handoff` and the login prompt, at which the harness stopped QEMU.
- **Verifiers.** `verify-rocky-install-evidence` and `verify-ubuntu-install-evidence` bound the
  console, access-log, capture and disk-hash digests of each run and passed
  (`manifest`, `kickstart` or `user-data`, `network-config`, `http-evidence`, `installation`,
  `reboot`, `disk-mutation`, `installed-disk-boot`).

## Limits

- Fedora and openSUSE pass the host name only to the installer (`ip=` and `hostname=`); neither was
  installed here. Fedora's verifier observes no host name, and openSUSE's compares the installer's
  `hostname=` argument against the manifest, not an installed system. Their handoffs are covered by
  the launcher harness and unit tests. RHEL's unattended proof waits for #97.
- The Rocky arm ran at `ccbc0a3` and was not repeated at `16b41c9`, whose change touches only the
  Ubuntu user data.
- The names stayed under Linux's 64-byte host name limit. A later change capped `hostname` at 64
  characters (ADR 0036); it touches only the length check in the build and launcher validators, which
  both arms' 23-character names already satisfied, so neither arm was re-run.
- The console prompt cannot tell a short name from a qualified one; the `/etc/hostname` reads came
  from a manual inspection of each final disk, not from a verifier.
- A single acceptance run per arm; QEMU results are not native PowerVM proof.
