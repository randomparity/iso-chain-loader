# Rocky VNC failure under QEMU

On 2026-12-18, **Anaconda ran the `%onerror` hook** in one instrumented repeat of the
[`vpkg` arm](2026-12-17-failure-hook-open-arms.md) for #203. The hook printed the only
installer failure marker. The guest powered off without a VNC client or console input.

## Evidence

1. Anaconda 34.25.7.14 invited a VNC client to connect. The console then showed
   `ISO_CHAIN: failed stage=installer writer=hook` once. No watcher or
   trap marker appeared.
2. The hook copied the final 16,384 bytes of `/tmp/anaconda.log` to the console. The log
   confirmed VNC startup, named `iso-chain-missing-package` as missing, reported
   `NonInteractiveError` and ended with `Running kickstart %%onerror script(s)`.
   The log describes events **before** the marker even though its copy followed the marker.
3. After the log copy the kernel printed `sysrq: Power Off` and `reboot: Power down`.
   QEMU's monitor reported a `SHUTDOWN` event with `guest=true` and
   `reason=guest-shutdown`. QEMU exited 0 after 591.42 seconds, before the harness's
   1,500-second deadline.

## What changed for the probe

The original [hook](../adr/0039-end-failed-kickstart-installs-in-poweroff-on-request.md),
[watcher](../adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md) and two
`EXIT` traps share one marker. A private build at
`bfef9d6ab85770c06eb07b0815c196fe565ecff8` changed only `_operator_kickstart` on top of
the original media revision `22983f0ae9a58ee7f0fc675b09d82b1b7b2878df`.

The Kickstart read back from the ISO differed from the original at four lines. Each
marker's own `printf` appended a writer tag (`guard`, `watcher`, `completion` or `hook`).
Each site then copied up to 16 KiB of the log and printed a tagged end line before the
unchanged power-off commands. All four paths remained active.

## Inputs and limits

- The original operator input selects `vnc`, requests the missing package and sets
  `failure_poweroff: true` in the manifest. The appended `cmdline` and `%onerror` remained.
  The canonical manifest, GRUB configuration and rendered Kickstart matched the private
  build's inputs and rendering. The original launcher kernel and initramfs matched the ISO
  copies, and the embedded launcher matched its source byte for byte.
- The [prepared Rocky 9.8 source](2026-10-26-rocky-preset-install.md) matched all four
  manifest size and SHA-256 pins. A private network namespace contained only loopback
  and the local source listener before boot. QEMU used its user-mode network.
- QEMU 10.2.2 on x86_64 Linux used TCG, pSeries POWER9, two CPUs, 8,192 MiB RAM and a
  fresh 20 GiB disk. SHA-256 prefixes are `dc4bcb74` for the probe ISO and `acd6da4b`
  for the console. Raw evidence stays private.

This failure observation establishes the writer in this run only. Instrumentation can
change timing. The original run remains unattributed. No install verifier, successful VNC
session, native PowerVM run (#210) or RHEL run (#97) was part of this probe.
