# Failure End State VM Experiment

Date: 2026-12-14

Issue #173. Decision:
[ADR 0038](../adr/0038-end-failed-launcher-gates-in-poweroff-on-request.md).

## Result

Launcher media built from a target-v2 request that carries `failure_poweroff: true` ended three
injected launcher gate failures under QEMU pSeries/POWER9 with one `ISO_CHAIN: failed stage=<stage>`
console line and a guest power-off, with no operator input. Media built without the field and
given the same non-blank disk printed no marker and waited in the emergency shell until the
harness stopped it. `verify-launcher-log` refused each armed console with
`console log contains failure evidence`. This is emulator evidence only: native PowerVM was not
run, and only the stages below were exercised.

| Arm | Injection | Stage | Result | Wall time |
| --- | --- | --- | --- | --- |
| armed, memory | default 4,096 MiB guest, below the Rocky profile minimum | `memory` | marker, `reboot: Power down`, exit 0 | 181 s |
| armed, disk | non-blank first 4 KiB on the target disk, 8,192 MiB guest | `disk` | marker, `reboot: Power down`, exit 0 | 177 s |
| armed, adapter | `smoke --adapter-state missing`, blank disk, 8,192 MiB guest | `adapter-match` | marker, `reboot: Power down`, exit 0 | 177 s |
| plain, disk | the disk arm on media without the field | none | no marker; emergency target; stopped by `timeout` at 300 s | 300 s |

Wall times are the `smoke` command's, including GRUB and kernel boot under TCG; the marker appeared
about 14 s after kernel start and power-off about one second later. Each armed console held
exactly one marker line, directly after the stage's own `<stage>: failed` line.

## Inputs and environment

- **Host and emulator.** An x86_64 Fedora 44 host ran QEMU 10.2.2 with TCG, pSeries, POWER9, two
  CPUs and QEMU's user-mode network, through `smoke`, which runs with `-snapshot` so the disk was
  never written.
- **Build.** Commit `71bea8e744f2a452ad874826a92c300782fd73cf`, checked out clean and detached,
  rebuilt the launcher initramfs in the `iso-chain-initramfs:44` image and ran `container-build`
  for two ISOs, both with `--security-opt label=disable`; the embedded launcher compared byte for
  byte with the commit's asset. Each ISO was 109,862,912 bytes: armed SHA-256
  `c8e1478138ca65a6afa92ac706019a323f8ed536d65c3261feb39ab3ca03ed31`, plain
  `270e9901bbde734643cd3c2e96e87b1a092ea6d5c4c785ce105eca3d9d19cba1`. The armed manifest digest
  was `239a09c99c43c970a3fb1f43858349a28a33fd601994e5e2dd3b7fff298bf08a`; its kernel command line
  carried `iso_chain.failure_poweroff=1` directly after `iso_chain.lpar`.
- **Inputs.** The base held the prepared Rocky 9.8 profile from the
  [Rocky preset experiment](2026-10-26-rocky-preset-install.md), whose signature and digest checks
  it records, with the source URL on loopback; the launcher failed before any download, so no
  source was served, fetched or mirrored. The shared block and the two system requests matched the
  [login admin experiment](2026-12-14-login-admin-installs.md), minus `login_admin`; they differed
  only in `lpar` and in `failure_poweroff`.
- **Console digests.** The memory, disk, adapter and plain-disk consoles had SHA-256
  `932d68d5f5143b5750f01cfae199c17a3da527eaeaf41bc0bebbb2490937fc39`,
  `54de18f252f3edaa002081eb8237e600b0411243e0c1f76bf48b364ebe9f7cf2`,
  `8bd5e2c9f4bd30db802f8babf9a1c2030b2d8f29a8adf364c08b2ddaca494150` and
  `32a09eaa91458b6aadf9adc98dfaea989c3cb7f9ad2e0311d506559e4cd96bfb`.

Raw manifests, media, consoles, captures and disks remain in private storage.

## Limits

- Three of seven covered stages ran. `configuration`, `network`, `kexec-load` and `launcher` are
  covered by the launcher harness only, which fakes `systemctl`.
- No install ran, no installer hook exists yet, and the completion marker path was not exercised.
  A power-off after a launcher failure is the only end state shown.
- The runs are `smoke` runs, not canonical install evidence records. A single run per arm; QEMU
  results are not native PowerVM proof, and PowerVM's handling of `poweroff` is unproven (#210).
