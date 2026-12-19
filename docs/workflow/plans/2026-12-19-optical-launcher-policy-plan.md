# Optical Launcher Implementation

BASE_BRANCH: main @ bb1461deb44e0c31c60fdafc44c5d5a769f8968a
Branch: feat/optical-launcher-236; charter q236-16a308a9.
Expected implementation size: 650–950 changed lines (M), principally deleting selector tests,
replacing existing evidence fixtures/assertions and updating current operator contracts.
Guardrails: focused unittest classes, bash tests/test_iso_chain_launch.sh, just check.
Execution: Cast; tasks share menu/evidence fixtures and should remain in one session.

## Task 1: Remove optical disk selection

Files: scripts/iso_chain.py, tests/test_iso_chain.py.
Interfaces: _grub_config(manifest: Manifest, digest: str) -> str remains unchanged; every
caller receives only launcher entries. _operator_mode remains for installer composition.
Verification: Mode: focused-test; BuildTests menu matrix rejects search/configfile/grubenv,
asserts selected default and entry bounds. Red: existing menu contains forbidden search.
Command: .venv/bin/python -m unittest tests.test_iso_chain.BuildTests; expect OK.
Delete INSTALLED_DISK_MENU and COMPLETION_MENU. Replace final _grub_config selection with:

```python
    return header + "".join(variables) + "".join(entries)
```

Delete old selector-only tests and update earlier build assertions to check no discovery.
Add matrix over plain, keyed, operator and overwrite inputs. Preserve existing CAS tests.

## Task 2: Migrate generic boot and evidence

Files: scripts/iso_chain.py, tests/test_iso_chain.py.
Interfaces: install_qemu_commands returns the existing (install, disk_boot) tuple;
_install_unattended constructs phase two from disk_boot with captured _qemu_network;
_verify_installed_disk_boot(encoded: bytes, prompt_name: str, operator: bool) -> None
validates generic SLOF disk load then optional login for derived Rocky/Ubuntu and operator
Fedora/Rocky/Ubuntu. OPERATOR_BOOT_STOP changes to the load suffix and disk-firmware-load result.
Fixed Fedora keeps its separate no-ISO/no-NIC boot with no boot capture, first-phase
`install.pcap`, successful phase exit-status evidence and the canonical
`installed-boot: passed boot_id=...` marker; no login/SLOF requirement.
Verification: Mode: focused-test; InstallTests asserts optical only in first phase and
captured NIC in generic phase two; generic install evidence cases reject wrong/duplicate load
and launcher contamination; HostNamePromptTests rejects wrong/early hostname. Red: old
commands keep CD-ROM and old evidence marker is accepted. Command:
.venv/bin/python -m unittest tests.test_iso_chain.InstallTests
 tests.test_iso_chain.HostNamePromptTests tests.test_iso_chain.FedoraInstallEvidenceTests
 tests.test_iso_chain.RockyInstallEvidenceTests tests.test_iso_chain.UbuntuInstallEvidenceTests
(the continued arguments are one command); expect OK.
Use the existing disk-only command, replace its NIC-none pair with _qemu_network for generic
helpers, and set strict disk boot using an explicitly indexed virtio disk. Confirm topology
with actual SLOF output before freezing the exact path expression. The witness is one visible
line matching Trying to load from the sole virtio-block node through Successfully loaded;
reject all other successful loads and launcher markers. Keep manifest login ordered after it.
Retain overwrite wrapper refusal with a truthful message describing its supported policy.
Update result, verifier verdict, CLI help and fixture expectations consistently.

## Task 3: Current contracts and real proof

Files: AGENTS.md, README.md, CHANGELOG.md, .agents/skills/iso-chain/SKILL.md,
docs/guides/ and applicable docs/workflow/specs/; amend only governing old ADR status sections.
Create docs/experiments/2026-12-19-optical-launcher-policy.md from actual results.
Interfaces: docs describe Task 1's generated policy and Task 2's current evidence semantics;
old experiment bodies retain their original version scope.
Verification: Mode: task-test-not-applicable for operator prose; no executable consumer
validates its wording. Mode: focused-test for generated media and disk proof, exercised by
real QEMU positive/negative arms and existing coupled launcher harness. Red: old media emits
search/handoff; blank disk cannot provide disk-load proof. Green: fresh media boots launcher,
nonblank refusal precedes installer, direct installed disk loads and derived login if available.
Run bash tests/test_iso_chain_launch.sh, expect launcher shell tests: passed. Run final just
check, expect status 0. Reserve the campaign's serialized full-suite slot through root first.
Keep artifacts private, verify donor provenance and regenerate launcher if stale. Stop any
QEMU instance after its named boundary; remove only own transient outputs via recoverable
cleanup. No physical host runs are authorized. If complete installs need unavailable local
repository content, record exact tool evidence and request the smallest missing fixture.

## Review and delivery

Independent design review then one oathbind audit precede build. Branch review uses the
iterating route and exact-head deep reviewer, followed by security assessment and dispel.
One final local suite, green exact-head CI, verified publication and author MERGE-READY
handshake complete delivery. Root owns merge, follow-up filing and branch/worktree cleanup.
Deferrals: none beyond the charter's owned exclusions.

Within generic evidence, operator reports omit `installation: passed` and retain
`reboot: passed`, disk mutation and `disk-firmware-load: passed`; derived Rocky/Ubuntu retains
installed-login proof. Fixed Fedora retains its existing installation proof through boot ID.

Operator closure decision: finish #236 after review and CI; native startup timing/CAS replay
is tracked in #108, with no further native run required for #236.
