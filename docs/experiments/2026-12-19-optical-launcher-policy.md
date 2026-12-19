# Optical Launcher and Direct Disk Boot Observations

Date: 2026-12-19. Issue [#236](https://github.com/randomparity/iso-chain-loader/issues/236).
Policy: [ADR 0054](../adr/0054-boot-installed-systems-directly-from-disk.md).

## Build and environment

Media and executable observations use commit `e8caae2` on the issue branch. Later documentation
commits do not change these media inputs. Private bindings retain manifest, media, launcher,
console, access-log, capture and disk-image SHA-256 values; none are published here.
These are scoped smoke observations, not complete installation evidence records. The stricter
boot-evidence reader added during review also accepted the saved direct-disk capture. Both saved
optical positives and extracted media configuration equality were rechecked with that reader
revision; media generation and launcher gate logic did not change.

The host was macOS arm64, Darwin 27.2.0, Python 3.12.13. A Linux arm64 container ran QEMU
10.0.13 with SLOF release 20230918, emulating pSeries POWER9 with two CPUs. Optical arms used
16 GiB guest RAM. The builder used GRUB 2.12 and xorriso 1.5.8.pl02. The target remains
ppc64le POWER9 and `powerpc-ieee1275`, separate from both host architectures.
The local QEMU fixture supplied its missing distro `efi-virtio.rom`; no repository dependency
or supported toolchain floor changed. Private TCG commands explicitly disabled unsupported
mitigation capabilities to avoid emulator warnings; this is not a native security claim.

The launcher was regenerated from current assets using `container-prepare-initramfs`.
That container reported no syslog sink (`/dev/log` or `logger`), then returned zero and
published the kernel/initramfs. Actual guest service console markers were collected below;
no claim relies on container syslog. The Fedora 44 ppc64le netinst ISO's signed checksum was
checked with the builder's release key. `prepare-fedora-source` verified the ISO and matching
tree metadata; all four locally served pins matched. Fresh manifests used static IPv4 and a
single explicit local source, with `failure_poweroff: true` for the refusal boundary.

## Observed arms

| Arm | Observed boundary | Host elapsed | Disk image | Traffic |
| --- | --- | ---: | --- | --- |
| Blank disk, ordinary ISO | Optical handoff, all launcher gates, kexec, installer kernel command line; `verify-launcher-log` passed | 41.189 s total arm | Unchanged | Four pinned local GETs; no DHCP/IPv6 |
| Installed donor disk, ordinary ISO attached | `disk-blank: failed`, `disk: failed`, failure end state; no media/download/kexec | 23.640 s total arm | Unchanged | No source requests; no DHCP/IPv6 |
| Installed donor disk, ISO detached | One canonical SLOF indexed virtio-disk load; `_verify_installed_disk_boot(..., operator=True)` passed | 6.013 s total arm | Unchanged | No source requests; no DHCP/IPv6 |
| Installed donor disk, explicit overwrite ISO | Launcher disk gate passed, verified artifacts, kexec, installer kernel command line; launcher verifier passed | 42.084 s QEMU phase; 42.166 s total arm | Unchanged | Four pinned local GETs; no DHCP/IPv6 |

Total-arm clocks include post-stop verification and capture filtering. The overwrite phase
clock ends after QEMU shutdown and capture collection; it is not the exact serial-write
instant. In the ordinary blank arm, the launcher printed `kexec-exec: started` at guest
uptime 20.388505 s, followed by the installer's kernel command line. Kernel uptime is a
separate clock from host elapsed time. These numbers establish no native timing bound.
No arm started installation or wrote guest disk contents.

An initial 6 GiB blank arm reached Linux configuration but the existing `/run` space guard
refused the roughly 1.1 GiB pinned payload plus 1 GiB reserve. At 16 GiB it passed. A first
16 GiB smoke stopped at kexec before the installer command line and therefore did not satisfy
the launcher verifier. The completed blank arm collected that required evidence instead.
These earlier observations are retained privately and are not counted as successful arms.

## Disk-load evidence boundary

The boot command has one virtio disk explicitly at PCI slot 3 with `bootindex=1`, strict boot
selection, no ISO, and a captured NIC. With the pinned firmware, a separate blank-disk negative
attempted only that disk and ended in load failure, without a network attempt or success.
The positive donor produced the same-line witness accepted by the new verifier. Its image
was an official signed-checksum-verified Fedora Cloud 44 donor, not an output of a project
installer run.

SLOF's [load path](https://gitlab.com/slof/slof/-/blob/master/slof/fs/boot.fs) emits success
only after `init-program` establishes valid state; firmware execution follows separately.
The matching logic was also inspected in the pinned firmware binary. The host stops after
observing this witness, and cannot guarantee that execution did not continue before stopping.
The witness proves firmware load, not completion-marker presence, OS readiness, operator-file
completion or login. Operator reports accordingly omit `installation: passed`. Derived
answers retain their later manifest-host login requirement, exercised here by focused tests.

## Verification and limits

Focused menu tests reject searches for plain, keyed, operator and overwrite media and retain
CAS entry-size checks. The old discovery implementation failed the new matrix. A controlled
bypass of firmware-witness validation failed nine negative cases; restoring it passed.
Operator verdict tests first rejected the old installation claim, then passed its removal.
The existing launcher harness passed controller, count, blank and overwrite guard cases.

The local source fixture contains metadata and installer images, without a packages tree.
No complete Fedora, Rocky or Ubuntu installation, derived login, operator-file execution,
native PowerVM run, native latency comparison or CAS replay was performed. Historical install
records remain evidence of their building commits, not this changed boot path.

The operator directed #236 to finish after review and CI; native startup timing and CAS
replay remain with [#108](https://github.com/randomparity/iso-chain-loader/issues/108).
No further native run is required for #236. Any future production-media comparison needs
separate exact candidate/media approval, an exclusive scratch fixture and operator-supplied
adapter/storage binding. The prior diagnostic collector waits for provisioning/boot-start
assertions and succeeds only on `Q235-END`; unchanged, it cannot certify these rapid production
launcher stop points. Capture readiness and native boot selection belong to the orchestration
project/operator. No HMC/VIOS changes or physical run are part of this record.
