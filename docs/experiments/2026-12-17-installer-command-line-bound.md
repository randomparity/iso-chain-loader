# Installer Command-Line Bound VM Experiment

Date: 2026-12-17

Issue #176. Decision:
[ADR 0042](../adr/0042-bound-the-installer-command-line-at-build-and-launch.md).

## Result

Keyed Rocky Linux 9.8 media built with the installer command-line bound installed unattended under
QEMU pSeries/POWER9 and booted to the login prompt. The launcher passed the new gate and loaded the
installer, the installer kernel printed the same 324-byte command line that the build checks, and
`verify-rocky-install-evidence` passed. This is emulator evidence only: native PowerVM was not run.

| Arm | Media-building commit | Installer line | Install run time |
| --- | --- | --- | --- |
| Rocky 9.8, derived Kickstart | `06afe3135ebc906411da3b36214fe4ad23f372fc` | 324 bytes, equal to the build's | 33 min 35 s |

The run time is the `install-rocky` command's wall time.

## Inputs and environment

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs and 8,192 MiB through `install-rocky`, with a fresh 20 GiB disk. The guest used QEMU's
  user-mode network with its documented default addresses (`10.0.2.15/24`, gateway `10.0.2.2`, DNS
  `10.0.2.3`) and the MAC `52:54:00:12:34:56`.
- **Source.** The served tree and prepared profile were kept from the
  [Rocky preset experiment](2026-10-26-rocky-preset-install.md), which records their signature and
  digest checks. Nothing was fetched, and `serve-source` served the tree on loopback.
- **Inputs.** A target-v2 request with the `rocky-9.8-minimal` preset, one route, one DNS server, a
  test login user and a fresh Ed25519 key. The canonical manifest digest was
  `4a39b306f2057bd6358dcfb32821d146d86fb828c358ad8a5ce0becc8563dec1`.
- **Launcher build.** A clean, detached checkout of commit `06afe31` rebuilt the launcher initramfs
  in the `iso-chain-initramfs:44` image and ran `container-build`, both with
  `--security-opt label=disable`. The embedded launcher compared byte for byte with the commit's
  asset. The ISO was 109,862,912 bytes, SHA-256
  `f36f740a22c4451cd9d954e71b4eb1102f177556c8805ea661bdc695cfac66ae`.

Raw manifests, media, keys, logs, captures and disks remain in private storage.

## Run and evidence

- **Handoff.** The launcher printed its passed stages through `kexec-load: passed`, which follows
  the new gate, and no `installer-command-line` line. The gate is silent when it passes.
- **Installer line.** The installer kernel's `Kernel command line:` text was compared, outside the
  verifier, with the line `scripts/iso_chain.py` computes from the same manifest: they were equal.
- **Install and boot.** The run had one installer `reboot: Restarting system` and
  `install_exit_status` 0; the access log held 361 requests. The second QEMU run showed one
  `ISO_CHAIN: GRUB installed-disk handoff` and the login prompt.
- **Verifier.** `verify-rocky-install-evidence`, run from the media-building commit, bound the
  console, access-log, capture and disk-hash digests and passed (`manifest`, `kickstart`,
  `network-config`, `http-evidence`, `installation`, `reboot`, `disk-mutation`,
  `installed-disk-boot`).

## Limits

- The refusal was not booted: this build refuses a manifest whose line is too long, so unit and
  launcher shell tests alone cover the failed stage, its `failure_poweroff` marker and the exact
  2,047 and 2,048 byte boundary.
- Only Rocky was installed. Tests compare the Fedora, RHEL, Ubuntu and openSUSE lines with the
  launcher's own functions; no installer of theirs was booted here.
- A single acceptance run; QEMU results are not native PowerVM proof.
