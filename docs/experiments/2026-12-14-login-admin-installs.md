# Login User Administrative Grant VM Experiment

Date: 2026-12-14

Issue #168. Decision:
[ADR 0037](../adr/0037-grant-the-login-user-passwordless-sudo-on-request.md).

## Result

Launcher media built from target-v2 requests that carry `login_admin: true` installed Rocky Linux
9.8 and Ubuntu 26.04.1 unattended under QEMU pSeries/POWER9 and booted to the login prompt. Both
matching canonical installation verifiers passed. On each installed disk, the login user signed
in over SSH with the manifest key and ran `sudo -n id -u` with no password, printing `0`; root's
`/etc/shadow` field was locked, and the login user belonged to no group beyond its own. This is
emulator evidence only: native PowerVM was not run.

| Arm | Media-building commit | Installed rule | `sudo -n id -u` | Root | Install run time |
| --- | --- | --- | --- | --- | --- |
| Rocky 9.8, derived Kickstart | `c5df6c569a0e90987907abd8759d3c70f36030d2` | `proofuser ALL=(ALL) NOPASSWD:ALL` in `/etc/sudoers.d/90-iso-chain-login`, mode 0440 | `0` | `passwd -S`: password locked | 34 min 51 s |
| Ubuntu 26.04.1, user data | `c5df6c569a0e90987907abd8759d3c70f36030d2` | the same rule in cloud-init's `/etc/sudoers.d/90-cloud-init-users` | `0` | `passwd -S`: `L` | 27 min 50 s |

Run times are the `install-*` commands' wall times; the two runs ran at the same time on loopback
ports of their own. Each verifier ran from the commit that built its media and printed
`installed-disk-boot: passed`.

## Inputs and environment

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9 mode,
  two CPUs and 8,192 MiB, directly through `install-rocky` and `install-ubuntu`, each with a fresh
  20 GiB disk. The guest used QEMU's user-mode network with its documented default addresses
  (`10.0.2.15/24`, gateway `10.0.2.2`, DNS `10.0.2.3`) and the MAC `52:54:00:12:34:56`.
- **Sources.** Both served trees and prepared profiles were kept from the
  [Rocky](2026-10-26-rocky-preset-install.md) and
  [Ubuntu](2026-10-26-ubuntu-preset-install.md) preset experiments, whose signature and digest
  checks they record; nothing was fetched for this experiment, and no implicit mirror was used.
  `serve-source` served each tree on loopback.
- **Inputs.** Each base held the version, source and prepared profile. The shared block held the
  route, DNS, the test login user `proofuser` with one fresh Ed25519 key, and an empty package
  list. The system request chose the preset, MAC and address, `lpar` (`rocky-adm`, `ubuntu-adm`)
  and `login_admin: true`. The canonical manifest digests were
  `d9148a6df8042b52bd3b80d97490831f7cff0326431056cad84d31c129829fd1` (Rocky) and
  `5a8cec8e24d264b7c548765089d88a3447bd618e6d9f64444ee08b1a007b03ae` (Ubuntu).
- **Launcher build.** Commit `c5df6c5`, checked out clean and detached, rebuilt the launcher
  initramfs in the `iso-chain-initramfs:44` image and ran `container-build`, both with
  `--security-opt label=disable`; the embedded launcher compared byte for byte with the commit's
  asset. The ISOs were 109,862,912 bytes (Rocky, SHA-256
  `560f39e0d24494ceca254e7de8820bf0a7379fc5fa7d220b82b55978c0e171c7`) and 109,858,816 bytes (Ubuntu,
  `6c0fb3ead594ac92543f805701e2b6ade3198ce58617a968e3a27d65edb6ccfc`). The Rocky media's
  `/profiles/rocky/ks.cfg` was 2,935 bytes, SHA-256
  `a8fd06b4f770f62c740c4041aa339eeb8512bc83b157a1dd5cbdd529c02bd245`, and held the drop-in lines
  inside the generated `%post`, before the template's completion marker.

Raw manifests, media, keys, logs, captures and disks remain in private storage.

## Run and evidence

- **Install.** Each launcher printed its three guard results and each run ended with one installer
  `reboot: Restarting system` and `install_exit_status` 0. The Rocky access log held 361 requests
  and the Ubuntu log 3.
- **Boot.** The second QEMU run attached the same ISO, disk and NIC and showed one
  `ISO_CHAIN: GRUB installed-disk handoff` and the login prompt.
- **Verifiers.** `verify-rocky-install-evidence` and `verify-ubuntu-install-evidence` bound the
  console, access-log, capture and disk-hash digests of each run and passed (`manifest`,
  `kickstart` or `user-data`, `network-config`, `http-evidence`, `installation`, `reboot`,
  `disk-mutation`, `installed-disk-boot`).
- **Operator observation.** No verifier checks the grant. After each verifier passed, the final
  disk was read without booting (`virt-cat`): the drop-in or cloud-init sudoers file held the
  rule, root's `/etc/shadow` field began `!` (Rocky) or `*` (Ubuntu), and `/etc/group` listed the
  user in no group. Then a disposable qcow2 overlay on that disk booted with the ISO and NIC
  attached and a loopback host-port forward to SSH; the harness logged in as the login user with
  the manifest key and ran `id` (no supplementary group), `sudo -n id -u` (`0`), `sudo -n true`
  (exit 0), `sudo -n passwd -S root` (locked) and `sudo -n -l` (`(ALL) NOPASSWD: ALL`). The base
  disks' SHA-256 values when read were
  `fa6e8dba85ff2ee416bbe5aed3a4d1e6cc14e962bf849500da6e82b0faf90020` (Rocky) and
  `7e922da943c74e3a4553f7b7b38b87d00a71c0621bb3103426886a072071dcf1` (Ubuntu); the overlay left
  them unchanged. These reads are manual and are not canonical evidence records.

## Limits

- Only Rocky and Ubuntu were installed. RHEL shares Rocky's rendering code and is covered by render
  tests alone; its unattended proof waits for #97. Fedora and openSUSE offer no grant.
- Unit tests, not these runs, show that media without the opt-in is unchanged (default renders,
  canonical bytes and kernel arguments).
- Passwordless sudo and a locked root were observed on a disposable overlay of each installed disk,
  once per arm. A single acceptance run per arm; QEMU results are not native PowerVM proof.
