# Native PowerVM GRUB search measurement design

## Purpose and hold

Issue [#235](https://github.com/randomparity/iso-chain-loader/issues/235), part of
[#109](https://github.com/randomparity/iso-chain-loader/issues/109), requires attribution before
optimization. This is a measurement design, not measured findings or authorization to run.
The operator requested source inspection before experimentation and preparation of the design
before any live run. Each later native activation needs separate operator approval.
No build, hardware operation or runtime change is part of this design phase.

The eventual experiment produces a source-matched, redacted record identifying the dominant
device, path or shared operation, or explicitly reporting insufficient evidence. Record build,
disk state, clock, controls, uncertainty and limits; keep raw evidence private. Design completion
does not complete #235 or unblock [#236](https://github.com/randomparity/iso-chain-loader/issues/236).

## Scope and ownership

Preserve the four-path priority `/grub2`, `/boot/grub2`, `/grub`, `/boot/grub`, each with `/grubenv`,
`search --no-floppy --file --set=iso_chain_disk`, and `btrfs_relative_path=y`. Production search,
completion-marker, overwrite and CAS behavior remain unchanged. Existing ownership in
`scripts/iso_chain.py` remains coherent; no caller migration or compatibility path is needed.

Search policy and ADR 0018 belong to #236;
CAS replay proof — #108; progress redesign — #188; HMC/VIOS configuration and LPAR operations —
orchestration project/operator. Broader platform claims are outside #235.
No ADR, dependency, public interface or repository tool floor changes.
The persistent spec belongs here; a future redacted result belongs in `docs/experiments/`.
Instrumentation, source copies, run plan, identity maps and raw records remain private.

## Source attribution before measurement

Inspect the exact RPM sources and applied patches for the modules carried by the proposed media,
not merely upstream GRUB. The inspected Fedora source packages are
[2.12-64.fc44](https://kojipkgs.fedoraproject.org/packages/grub2/2.12/64.fc44/src/grub2-2.12-64.fc44.src.rpm)
and
[2.12-66.fc44](https://kojipkgs.fedoraproject.org/packages/grub2/2.12/66.fc44/src/grub2-2.12-66.fc44.src.rpm).
Their upstream tarball and patch payloads match in the inspected inputs. That observation does
not establish which binary booted in October or the identity of a later build.

The current `Containerfile` pins the Fedora base image but installs GRUB with unversioned `dnf`.
A locally inspected builder carried 2.12-64.fc44;
[ADR 0018](../../adr/0018-boot-installed-disk-and-require-blank-target.md) records
2.12-66.fc44 in its module-inspection evidence (line 91 at the design base).
The historical boot package is unknown. Do not retrofit either package as its
provenance. The [October record](../../experiments/2026-10-17-powervm-cas-reboot.md) supplies
coarse 8–11 minute search observations, not causal measurements or a matched source baseline.

Before proposing an activation, privately bind repository commit, image digest, package NEVRA,
architecture, RPM/source digests and verification result, ordered applied patches, configure/build
options, instrumented patch digest, module inventory/digests and embedded GRUB core/config to the
measurement ISO digest. Inspect the final ISO, not only the container. If package-to-source or
module-to-media attribution is missing, stop before run approval. Retain a source-location map
for the exact prepared tree; line numbers below describe the inspected Fedora trees only.

### Source map and hypotheses

| Boundary | Inspected source and implication |
| --- | --- |
| Four outer searches | `scripts/iso_chain.py`, `INSTALLED_DISK_MENU` and `COMPLETION_MENU`; later searches are skipped after a match. |
| Search passes | `grub-core/commands/search.c:491–527`, `FUNC_NAME`: with a destination variable, `try` first disables filesystem autoload; a no-error miss retries with it restored. An error or match can suppress pass two. |
| Discovery before callback | `grub-core/disk/ieee1275/ofdisk.c:394–417`: `grub_ofdisk_iterate` calls `scan` before invoking device hooks. Callback-only timing misses discovery. |
| vSCSI discovery | `ofdisk.c:225–257`, `dev_iterate`: retrying adapter open precedes `vscsi-report-luns`; tree traversal and other discovery branches also need attribution. |
| Device and partition traversal | `grub-core/kern/device.c`, `grub_device_iterate` / `iterate_disk`; device opens and `grub_partition_iterate` can precede partition callbacks. Inspect `grub-core/kern/partition.c` in the exact prepared tree before instrumenting. |
| File and filesystem work | `search.c`, `iterate_device`; `grub-core/kern/file.c`, `grub_file_open`; `grub-core/kern/fs.c`, `grub_fs_probe`: include filesystem candidate probes and autoload work, not only a final open. |
| Firmware I/O | `ofdisk.c`, `grub_ofdisk_open` / `grub_ofdisk_prepare`; `RETRY_IEEE1275_OFDISK_OPEN` at its definition; `grub_ofdisk_read:629–657` separately retries short reads and may reopen/reseek. `grub_ofdisk_get_block_size:760–800` can call firmware too. |
| Clock | `grub-core/kern/ieee1275/init.c`, `grub_rtc_get_time_ms`, widens a 32-bit firmware counter and ignores a failed call; `grub_ieee1275_milliseconds` reports failure. A widened value alone is insufficient clock validation. |

These are competing hypotheses, not conclusions: discovery/report-luns, a particular disk or
partition probe, repeated opens, reads/retries, filesystem/autoload work, or shared overhead.
Do not infer a slow blank disk from the historical console gap.

## Measurement architecture

Prefer a private, narrowly instrumented source-matched GRUB with bounded in-memory timing over
unbounded serial debug. Console-only timing has low implementation cost but cannot attribute
nested work. Broad `debug=all` can expose paths and make serial output dominate the result.
Keep production configuration untouched; extract the search sequence into private measurement
media with the safety boundary below. Instrumentation must preserve return values, error state,
callback order, cache behavior and original retry counts/delays.

Use one bounded aggregate table, fixed before boot, keyed by activation, GRUB entry epoch,
outer path index, actual search pass, layer, ephemeral device ordinal, partition ordinal,
filesystem kind and operation/result class. Ordinals map to real devices only in a separate
private map. Merge aliases of one device only when the prepared tree establishes equivalence;
otherwise retain ambiguity. No raw firmware path, serial, UUID, partition label, address,
manifest value or disk content enters trace output. Use allowlisted numeric results/classes.

Capture count, total/inclusive and exclusive elapsed milliseconds, maximum and retry counts.
A bounded active stack holds parent event IDs and start times; it attributes nested calls.
Record table/stack overflow and lost samples; overflow invalidates attribution, not a partial
"success". Instrumentation performs no allocation, serial output or disk writes in the measured
inner loop; existing search allocations and I/O remain unchanged.
Emit compact aggregates and completeness counters only after the measured search region.
Retain a bounded event sequence only for unmatched active operations; a hang can therefore
remain unlocalized and must be reported incomplete rather than enabling verbose hot-path output.

Instrument these entry/exit boundaries, including error and early-return paths:

1. Search command and each actual `try` call, labelled autoload-disabled/restored; cached/hint
   paths remain separately visible if reached. Count skipped second passes and their reason.
2. `grub_device_iterate`, `grub_ofdisk_iterate`, `scan`, alias/tree traversal,
   adapter discovery, adapter open and the `vscsi-report-luns` firmware call itself.
3. Each device callback and pre-callback device open, partition-map candidate iteration/probe,
   filesystem candidate probe/autoload, file open and close. Propagate the outer search context
   through callbacks and retain an unknown/shared bucket where no device exists yet.
4. Firmware open attempts (including retry-wrapper elapsed time and waits), close, seek, read,
   block-size and other observed firmware calls. Separate caller retries from firmware-call
   duration. Preserve initial read versus short-read retry counters; a retry can contain another
   open retry sequence, which is nested time rather than a second additive cost.

For an interval, exclusive time is inclusive time minus the union of instrumented child
intervals. Sum exclusive categories exactly once to the search root; show inclusive parent and
child values only as drill-down. Reconcile each pass, outer path and complete sequence against
its root timer; retain residual/uninstrumented time with a stated clock-resolution tolerance.
A discovery cost is shared discovery until a device mapping exists, not charged to every device.
Rank both device totals and shared-operation totals. Do not add inclusive file/fs/disk/firmware
totals together. Define a dominant category only when its exclusive time exceeds half the root
sequence time and its lead over the next disjoint category exceeds residual time plus the
observed enabled/disabled overhead bound plus the across-observation spread. Apply that rule
separately to anonymous device totals and shared-operation totals, retaining shared time in the
root denominator. Without that margin, report a candidate or inconclusive result, not dominance.
Preserve cache state between the four paths as production does; identify warm
repeats separately rather than clearing caches to make runs appear independent.

### Clock and overhead

Use a status-checked firmware millisecond accessor with uint32 modular deltas and explicit
wrap tracking; retain timer-failure and discontinuity counters. Do not silently substitute zero.
A full counter period is about 49.7 days. Require the operator's capture bound to be below one
period, and reject ambiguous intervals, firmware failures or discontinuities inconsistent with
that bound. Report millisecond quantization. Do not compare absolute clock values across reboot.

Measure back-to-back timer calls and empty instrumentation regions before and after the search
sequence; retain counts and calibration ranges. Compare the same safe search-only workload with
inner instrumentation disabled and enabled; retain identical outer start/finish timers in both
arms. Match build/settings, filesystem modules and autoload state, device enumeration (including
optical media), topology and disk state. Removing boot payload must preserve the searched optical
filesystem layout/read behavior with inert non-loadable content; inspect layout and module
inventories. Record unavoidable differences and withhold equivalence claims where they affect
search costs. Each activation still needs approval; do not assume permission for a control.
Use cold activations for the primary comparison; report warm sequences separately. Obtain three
matched observations per arm if approved; fewer observations are descriptive only. Report the
observed spread and measured overhead rather than subtracting an assumed constant per event.
If enabled/disabled spread overlaps the proposed dominant difference, or overhead prevents a
stable ranking, report inconclusive and propose a narrower approved measurement. Do not claim
sub-millisecond precision or statistical confidence from a few activations.

## Fail-closed search-only boundary

The measurement image must stop inside GRUB regardless of search result, error, or timeout.
Carry no installer/launcher kernel, initramfs, installed-disk menu, `configfile`, chainloader,
`linux`, `initrd`, `boot`, network fetch or automatic firmware exit/reboot path. An embedded
terminal measurement configuration runs the copied search sequence then enters a non-exiting
GRUB stop loop. A search match is recorded and stops further paths exactly as production does;
it never opens the discovered `grub.cfg`. Refuse inherited menu/replay input and external config
loading before the measurement program begins. Module and embedded configuration inspection
must show that no normal handoff survives and errors return to the terminal stop boundary.
Retain and review this private patch/image evidence before requesting native approval.

Use an operator-designated sacrificial or read-only target with unchanged, documented state.
The orchestration operator owns mappings and protection against writes, watchdog bounds,
capture lifetime and power-off. Do not zero, repartition or prepare a target in this task.
Private GRUB instrumentation must issue no write calls; verify that boundary before activation.
Firmware/provider reads may still have side effects outside GRUB's control; record that limit.
A watchdog ends an approved activation without boot fallback. A hung firmware call cannot be
made safe by a GRUB timeout alone, so an operator-owned out-of-band stop is a prerequisite.

A GRUB-only image cannot exercise kernel-triggered CAS or prove menu replay. Record GRUB epochs
and native CAS messages separately if a firmware/GRUB restart occurs before measurement; restart
loses in-memory timing. No completed pre-restart aggregate means that epoch is incomplete.
Never boot a kernel to induce CAS for #235. Existing CAS observations and replay validation stay
with #108. Do not combine searches across epochs into one continuous interval.

## Validation and eventual record

Before a future build: confirm operator-approved scope, host OS/architecture/tool versions,
`powerpc-ieee1275` target, exact source/build prerequisites and a fresh private output directory
with `umask 077`. A macOS arm64 development host is not the ppc64le POWER9 runtime target.
The repository supports Python 3.12 and later; this design adds no dependencies.

Private pre-native checks must demonstrate the stop boundary for match, miss, search error,
malformed input and trace overflow; verify paired timing exits, exclusive sums, wraps/invalid
clock handling and no write/handoff reachability. A deliberately injected accounting or stop
fault must make its check fail, then be restored. Available emulator checks prove only that
emulator boundary, not native timing. Stop if the operator cannot supply the protected target,
source/media identity, capture and out-of-band termination controls.

The eventual redacted experiment record binds the build/patch/media and private console,
access-log/capture/disk evidence through the repository's applicable canonical evidence rules.
This GRUB-only run has no installer/network path: mark non-applicable artifacts explicitly,
without fabricating empty evidence or treating an install verifier as proof. Keep private disk
hashes private. Report disk state and verification method using anonymous roles, firmware and
VIOS versions, topology class, clock/calibration, arm/epoch/sample completeness, per-path/pass
counts, exclusive cost table, residual, dominant candidate and counterevidence. Inspect the
record for identifiers before commit. No persisted comparison format or new verifier is implied.

For this prose phase, validation is `just check-markdown`, whitespace checking and the
tracked pre-commit gate. There is no runtime implementation or new
machine contract to exercise. Full unit/launcher suites and native/emulator/build arms do not
prove this design; no such arms run in this phase. #235 remains open until separately approved
native evidence identifies the dominant cost. An inconclusive finding leaves #235 open and
does not authorize a search-policy change.

## Failure model

1. **Actors and deployments:** trusted local author and source reviewer now; later, authorized
   orchestration operator and one nominated native POWER9 PowerVM partition. Package/source
   payloads and device metadata are untrusted input, not execution authority.
2. **Invariants and assets:** source/media identity, unchanged search semantics, target contents,
   private infrastructure identity and honest timing. No installer or installed-disk handoff.
3. **Accepted classes:** unavailable historical package identity prevents historical attribution;
   firmware hangs or missing epoch data produce incomplete results; small samples do not support
   broad statistical claims. These are reported limitations, not acceptance of causal guesses.
4. **Covered elsewhere:** search policy/ADR 0018 (#236), CAS replay (#108), progress redesign
   (#188), HMC/VIOS/mapping/LPAR control (orchestration operator), code/doc gates (Justfile).

## Threat model

- Boundaries added: private patched GRUB consumes source/device metadata and emits aggregate
  trace; a redacted document crosses into the repository. No production boundary is widened.
- Actors: trust the authorized builder/operator; do not trust metadata strings, source archives
  or collected console text as commands or permission. Firmware itself remains a platform trust.
- Controls: verify package/source provenance before building; retain fixed-capacity aggregates,
  numeric allowlists and private ordinal maps; review the stop-only image and no-write patch;
  apply owner-only evidence permissions and manual redaction before committing findings.
  A failed identity, timer or completeness check produces no causal success claim.
- Outside scope: compromised firmware, hostile hypervisor, cryptographic weaknesses and physical
  attacks; these are outside the nominated trusted native platform and #235's attribution task.
