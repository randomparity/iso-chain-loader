# Optical Launcher Policy

Issue #236; charter q236-16a308a9; full-spec; M/250.
Authority: operator decisions and exclusions in the issue's matching WORK:SCOPE.

## Problem

The old four searches delay optical boot and are no longer approved boot selectors.
Existing generic install helpers depend on their handoff marker, so removing only the menu
would break supported verification.

## Scope

Remove INSTALLED_DISK_MENU and COMPLETION_MENU and their selection in _grub_config.
Use existing install_qemu_commands disk-only foundation for phase two, retaining the NIC
and capture required by generic install evidence (derived Rocky/Ubuntu and operator
Fedora/Rocky/Ubuntu). Explicitly index only the disk with strict
boot order. Require the SLOF witness to identify that disk class, never a network load.
Replace the old operator boot_stop and console verdict with disk-firmware-load.
No new input, configuration or compatibility format. Fixed Fedora keeps its separate disk-only
phase with no NIC or boot capture, first-phase `install.pcap`, successful phase exit-status
evidence and canonical `installed-boot: passed boot_id=...` witness; no login/SLOF check.
Update current guides/contracts, ADR status annotations and CHANGELOG; retain history.

## Success

- All plain, keyed, operator and overwrite menus have only optical launcher entries, no
  search/load_env/configfile/grubenv; default and CAS entry limits stay unchanged.
- Controller/count/head-tail guard failures still precede media/download/kexec; overwrite
  skips only zero checking. No disk writes are introduced in the launcher.
- Generic phase two has no ISO, one disk, existing captured network, and strict disk boot.
- Generic boot evidence has one same-line SLOF virtio-block successful load, no launcher activity.
  Derived answers need a later manifest hostname login; operator answers claim only load.
- Positive disk load and blank disk negative run with pinned QEMU/SLOF. Fresh media boots
  blank optical launcher; nonblank media is refused; relevant overwrite edge remains tested.

## Failure model

Actors are local operators and existing bounded evidence consumers; deployments are the
supported QEMU pseries POWER9 helpers and newly built ppc64le optical media. Protect disk
contents, completion production, privacy and evidence truth. Reject missing, duplicate,
network/optical or failed firmware load and launcher contamination. Reject wrong or early
login. Firmware load accepts later OS failure for operator answers because no universal
operator login exists; this is explicitly not OS readiness. Head/tail checks accept interior
nonzero data under the unchanged blank-disk contract. Firmware/hardware hangs have no new
bound; native boot selection and approvals belong to operator/orchestration, CAS to #108,
progress to #188 and measurement findings to #235.

## Validation

BuildTests covers menu matrix and CAS bounds; InstallTests covers command topology and
stops; HostNamePromptTests and Fedora/Rocky/Ubuntu install evidence classes cover valid
load, invalid paths, duplicates, launcher contamination and login ordering. Controlled old
menu injection and network witness substitution must fail the focused tests. Existing
launcher harness covers controller/count/blank and overwrite guards. Real QEMU arms use
fresh private files and pinned images; record exact tested commit and limits. just check
provides final integrated verification; no native proof is inferred.

In generic evidence, operator reports omit `installation: passed` and retain `reboot: passed`,
disk mutation and `disk-firmware-load: passed`; derived Rocky/Ubuntu retains installed-login
proof. Fixed Fedora retains its existing installation proof through the boot-ID witness.

Operator closure decision: finish #236 after review and CI; native startup timing/CAS replay
is tracked in #108, with no further native run required for #236.
