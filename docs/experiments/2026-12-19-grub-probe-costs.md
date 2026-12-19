# PowerVM GRUB Search Cost Observations

Date: 2026-12-19

Issue [#235](https://github.com/randomparity/iso-chain-loader/issues/235).
[Measurement design](../workflow/specs/2026-12-18-grub-probe-measurement-design.md).

## Observed comparison

Shared firmware-close wrappers were the principal observed operation in the captured
workload, accounting for 90.39% of each complete enabled diagnostic summary.

A private GRUB-only diagnostic pair ran the existing installed-disk search under native POWER9
PowerVM. One arm type enabled inner instrumentation; the control retained the same outer
whole-sequence and path timers with inner instrumentation disabled. Three complete numeric
summaries were archived. All three have zero lost-sample, clock-failure, wrap and active-depth
counters, and their exclusive accounting reconciles exactly at millisecond resolution.
Numeric completeness and capture-arm qualification are recorded separately.

| Observation | Whole sequence | Numeric rows | Capture arm |
| --- | ---: | ---: | --- |
| Enabled, initial | 2,026,908 ms | 1,393 | Passed |
| Disabled control | 2,025,670 ms | 5 | Passed |
| Enabled replicate | 2,028,076 ms | 1,393 | Failed: release witness unproven |

The initial enabled observation was 1,238 ms longer, or 0.061% of the disabled observation.
This is an observed difference from the initial two passing capture arms. It does not establish
an instrumentation-overhead bound: there is no fully qualified paired repeat, the volumes have
unverified contents, and individual path times differ substantially between arms.

In the initial enabled observation, the shared firmware-close wrapper accounts for **1,832,118 ms
(90.39%)** of the whole sequence, across 1,529 calls. Its largest inclusive call is 1,431 ms;
all recorded close outcomes are entry-success class 0. This is the largest observed exclusive
category in this capture. Stable dominance or a physical-device cause is not established.

### Complete replicate summary from a failed capture-release arm

The separately approved enabled replicate produced a complete diagnostic summary. Its shared
firmware-close wrapper accounts for 1,833,173 ms (90.39%) across 1,529 calls, again with a
1,431 ms maximum and all close outcomes in class 0. The measured sequence is 1,168 ms longer
than the initial enabled observation. This arithmetic comparison does not establish a
qualified repeat, an overhead bound or stable dominance.

The capture arm exited 1 because its independent lease-release witness was false. The
sanitized logger recorded no output within the 10.0-second release-probe window, leaving
release unproven; the collector reported `interrupted` with a complete `Q235-END` block
archived. The coordinator reported no evidence of another holder and no operator-side
terminal takeover. Provisioning assertions and fixture teardown passed; independent recovery
and filtered-evidence gates returned zero. Those results do not retroactively qualify the
capture-release witness.

The archived bytes independently pass exact-media binding, all numeric row/status/count
checks, and whole-sequence, path and actual-try accounting. The sample is retained as a
**complete diagnostic sample from a failed capture-release arm**, not a fully qualified
paired repeat. No foreign-console action or further repeat was authorized or performed.

## Path and operation accounting

The table covers the initial enabled/control pair with passing capture arms. Paths follow the
[design's measurement architecture](../workflow/specs/2026-12-18-grub-probe-measurement-design.md#measurement-architecture).
They are search paths, not device-role labels.

| Path | Enabled ms | Disabled ms | Enabled minus disabled ms | Enabled shared close ms |
| --- | ---: | ---: | ---: | ---: |
| 1 | 208,480 | 208,415 | +65 | 180,198 |
| 2 | 641,627 | 519,425 | +122,202 | 586,047 |
| 3 | 592,709 | 636,795 | −44,086 | 537,248 |
| 4 | 584,092 | 661,035 | −76,943 | 528,625 |

The enabled trace records two actual search tries for each path. Their durations were
2,064/206,416 ms, 311,160/330,467 ms, 330,467/262,242 ms and 253,578/330,514 ms, respectively.
Each pair sums to its path, and all paths sum to the whole sequence. The outer residual is
0 ms at the recorded resolution. These eight tries are internal work in one captured epoch;
they are neither independent repeated measurements nor CAS epochs. The disabled control
does not emit inner try or operation rows.

The diagnostic replicate's four path totals are 208,552, 642,544, 660,921 and 516,059 ms.
Its actual-try pairs are 2,065/206,487 ms, 311,987/330,557 ms, 330,430/330,491 ms and
206,072/309,987 ms. They reconcile within that diagnostic sample; the capture-release limit
above applies to using it as repeat evidence.

| Initial enabled operation | Exclusive ms | Share of whole sequence | Calls |
| --- | ---: | ---: | ---: |
| Shared firmware-close wrapper | 1,832,118 | 90.3898% | 1,529 |
| Firmware-open wrapper | 182,247 | 8.9914% | 1,529 |
| Firmware-read wrapper | 6,439 | 0.3177% | 1,851 |
| Firmware-seek wrapper | 5,631 | 0.2778% | 1,851 |
| All other operations | 473 | 0.0233% | — |

Inclusive drill-down times overlap; they are not added to this exclusive denominator. Close
is deliberately shared because the instrumentation does not retain the previous handle's
identity. Its time cannot be assigned to the current caller, target or physical role from
these aggregates. Anonymous device ordinals can also retain aliases of the same device.

The firmware-read outcomes in each enabled diagnostic sample comprise 311 full outcomes and
1,540 non-full outcomes. The first actual try has three opens and closes. Each of the seven
later tries has 218 opens and closes, 220 short-read decisions and ten exhausted decisions.
Thus each diagnostic trace has 70 exhausted read episodes and 1,470 extra firmware reads,
21 per episode. The latter also equals firmware-read calls minus the 381 OF-disk read
invocations. No open-attempt retry after the first attempt is recorded.

The retained source clears the last-device-path cache on each non-exhausted read retry.
Preparation then closes the existing valid handle and reopens before rereading. Counts and
source therefore support read-retry/open-close amplification within these diagnostic samples.
The aggregates cannot pair individual handle calls, identify the adverse offset or physical disk,
or establish why reads are non-full. Returned byte lengths are not retained. All four paths
ran and each path ended with a nonzero ambient-error flag; that boolean identifies neither
the exact error nor the contents or absence of a search file. No retry-policy change follows.

## Source and exact media attribution

The base is the Fedora 44 GRUB2 source RPM, epoch 1, version `2.12-64.fc44`. Build preparation
verified its signature and digests with the trusted Fedora 44 package-signing key, matched
all 439 extracted payloads to that signed input, and applied its 423 ordered patch entries.
The signed source anchors the base; a retained private patch defines the diagnostic build.
This does not establish the package identity of an earlier historical boot.

- Repository layout/design baseline: `5ef7de6627742ff1c135f1ffaa14a13b374cea20`.
- Signed source RPM SHA-256:
  `68ad54dfa71385dd2c4f2fe3cd7205ad60306527283912a0fe248838bad318a4`.
- Private instrumentation patch SHA-256:
  `d615970e3dca211fadfff65578cabb05b9b64adf54a74a3a3d234dd7341a1e92`.
- Enabled diagnostic ISO SHA-256:
  `0c520f9bbf0f7007ea8fb9ba0844fe32a9686513627a4132e50899177aec054a`.
- Disabled diagnostic ISO SHA-256:
  `5d4a969eca2918ab4efad7eb608aeb909b032f28a69dd6ef7bca5a6679a6ab2a`.

Both ISOs are 35,088,384 bytes. Their final optical inventories have the same 82 file paths,
LBAs and sector allocations. Each carries the same filesystem-module list and 59-module
dependency closure. The arm-specific cores differ in length by eight bytes within the same
allocation; core aliases and build metadata carry the arm difference. The matched layout
uses representative inert content: an 8 MiB kernel stand-in, a 24 MiB initramfs stand-in and
one Fedora 44 profile. No reference ISO was supplied, so production or historical optical
read-behavior equivalence is not claimed.

The build host was macOS arm64 with a Linux arm64 container and a cross compiler targeting
`powerpc-ieee1275` GRUB, ELF32 big-endian; the runtime target is ppc64le POWER9. Independent
review reconstructed all 14 instrumented files and inspected both final ISO payloads and
closures. Bootstrap-generated tree differences and third-party build warnings remain
recorded privately. Whole generated-tree reproducibility and an independent binary rebuild
are not established by those checks.

## Controls, bounds and evidence

The activations used the same provisioning configuration: 2,048 MiB desired memory, one
desired virtual CPU, 0.5 shared processor units in uncapped mode, one serving VIOS and a
1,024 MiB scratch volume. They used distinct fresh volumes; their contents were not verified,
so the comparison does not establish matched disk state. Coordinator-retained pre-run
readbacks reported platform firmware `VL950_FW950.00` and VIOS `4.1.2.00`; those versions were
not repeated in every raw trace. Resource requests and pre-run inventory do not establish
equal cache history or background platform load. No original machine identifier, device-role
map or infrastructure path is included here.

Each activation required separate approval. The coordinator owned mapping/protection,
provisioning, capture, out-of-band termination and recovery. The source/media worker performed
none of those native operations. The initial enabled and disabled arms, their recoveries and
filtered-evidence gates returned zero. The additional enabled arm's release-witness failure
is recorded separately above; its recovery and filtered-evidence gates returned zero. An
earlier preparation attempt stopped before PowerOn at optical mapping and yielded no GRUB
timing; it is excluded from these measurements.

The private diagnostic preserves the original search/cache/autoload/retry behavior. It ignores
inherited boot arguments and embedded/external configuration, carries no loadable installer,
launcher, installed-disk handoff or network/boot/reboot module, and refuses OF-disk writes.
After measurement it prints a bounded summary ending with `Q235-END`, repeats it once after
120 seconds, then stays in a non-exiting stop loop. Each native capture contains one complete
block; no replay or post-summary dwell interval is established by these captures. Firmware
and provider reads remain outside a guarantee of side-effect freedom.

- The product boot-start observation is bounded by 300 seconds and may end sooner with
  incomplete refcode history; it does not provide complete boot chronology. Private passive
  capture uses the remaining overall 3,600-second budget after provisioning, reserving
  90 seconds at the end for release before teardown. Its console cap is 1 MiB. A provider
  hang needs the coordinator's out-of-band stop; a GRUB timeout alone cannot terminate a
  synchronous call.
- A measured interval exceeding one hour, clock failure/discontinuity, lost sample, active
  depth, table overflow or incomplete summary invalidates attribution. Modular 32-bit
  millisecond deltas and explicit wrap tracking are used; all three summaries recorded zero wraps.
- Hot instrumentation uses fixed capacities: 3,072 aggregate rows, 64 active scopes,
  64 device ordinals and 128 full partition identities of maximum depth 32. Capacity or
  identity failures increment invalidity; numeric rows do not disclose the private role map.
- Calibration samples 64 timer pairs and empty regions before and after the sequence.
  Timer-pair minima/maxima were 0/0 ms in all three summaries. Empty-region ranges were
  0/0 ms before and 0/1 ms after the initial enabled sequence, 0/1 ms before and after the
  diagnostic replicate, and 0/0 ms for the control. These are millisecond observations, not
  evidence of zero overhead. Calibration rows are excluded from totals.
- Source fixtures cover accounting, actual search branches, preparation errors, firmware
  outcomes and the terminal boundary, including controlled faults. Three complete QEMU
  arms exercised the stop-only media before native use; they establish their emulator
  boundaries only. SAS method failures were exercised by an actual-source host fixture,
  not attributed to QEMU's topology or inferred in the native observations.

Private bindings retain exact source/media and console/capture/recovery digests. Local numeric
summaries, status and filtered-evidence artifacts were independently checked against those
bindings. Detailed HMC records remain protected and were verified by the coordinator. Raw
logs, captures, disk data and infrastructure identities remain private. No installer/network
workload ran, and installer, access-log, guest-packet and disk-image proof is not fabricated
for this GRUB-only measurement. The install verifiers do not verify this private trace.

## Limits and pending evidence

The passive captures do not include GRUB startup or complete boot/refcode/CAS history. The
recorded intervals therefore measure the captured search sequence, not whole-platform boot
latency or CAS replay. Disk blankness, installed state and physical-device attribution remain
unverified. Similar internal-pass timings or a repeated summary block would not supply an
independent repeat.

This launcher's four installed-marker searches, with up to two actual tries each, are a
distinct workload from booting a stock distribution DVD. Menu policy, module loading and
optical layout can select different work. No stock DVD was measured, so these observations
do not quantify or explain a reported DVD timing difference.

One enabled/control pair with passing capture arms and one additional complete diagnostic sample
from a failed capture-release arm are available. The
[design's clock and overhead criteria](../workflow/specs/2026-12-18-grub-probe-measurement-design.md#clock-and-overhead)
call for three matched observations per arm if separately approved, observed spread and a
measured overhead bound before a stable ranking. The diagnostic samples support the reported
close shares and arithmetic differences; they do not meet those repeatability criteria. No
further activation or console action is authorized by this record.

The [operator's completion disposition](https://github.com/randomparity/iso-chain-loader/issues/235#issuecomment-7873017045)
accepts this scoped timing record and observed principal shared operation as the result for
issue #235. The design's stable-ranking and matched-repeat criteria remain unmet; the completion
disposition does not reinterpret them as satisfied. Attribution is limited to the captured
workload and tested diagnostic layout.

Search-policy work and ADR 0018 remain with
[#236](https://github.com/randomparity/iso-chain-loader/issues/236), and the broader
measurement/optimization parent [#109](https://github.com/randomparity/iso-chain-loader/issues/109)
remains open. This record authorizes no optimization, policy change, broader platform claim,
installer handoff or further activation.
