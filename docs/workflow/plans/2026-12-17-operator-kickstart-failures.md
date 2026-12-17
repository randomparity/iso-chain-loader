# Operator Kickstart Failure Watcher Plan

Goal: opted-in operator Kickstart media end a fatal operator script or a Kickstart command error in
the failure marker and a power-off.
Architecture: one fixed shell block at the end of the composed guard `%pre`; nothing else renders
differently.
Tech stack: Python standard library, POSIX shell, unittest, `just`.
Spec: [design](../specs/2026-12-17-operator-kickstart-failures-design.md).
ADR: [0044](../../adr/0044-watch-anaconda-for-failures-its-error-hook-misses.md).

Expected implementation size: 150–300 changed lines (M) — one constant, two
tests, rule text in six documents, one experiment record

## Global Constraints

- Standard library only in `scripts/`; Python 3.12 syntax floor; 100 columns; functions annotated.
- Operator text is copied unchanged. Media without `failure_poweroff` stay byte-identical.
- The watcher reuses `FAILURE_KICKSTART_MARKER` and `FAILURE_KICKSTART_POWEROFF`.
- Gate: `just check` (includes tests). Refresh only shifted line numbers in `.secrets.baseline`.

## Task 1: Compose the watcher

Files: modify `scripts/iso_chain.py` (constants after `FAILURE_KICKSTART_TRAP`, then
`_operator_kickstart`); test `tests/test_iso_chain.py` (`OperatorKickstartTests`).

Interfaces: produces `FAILURE_KICKSTART_WATCH: str`; consumes the two constants above and
`_operator_kickstart(text: str, *, failure_poweroff: bool) -> bytes`, whose signature is unchanged.

Verification:

- Contract: the armed composition is the plain one plus the traps, the watcher before the guard's
  `%end`, and the hook; plain and derived text unchanged. Mode: focused-test. Extend
  `test_failure_poweroff_traps_the_guard_and_adds_the_hook_only_when_set`; red: the expected watcher
  is missing. Green:
  `.venv/bin/python -m unittest tests.test_iso_chain.OperatorKickstartTests
  tests.test_iso_chain.RockyKickstartTests tests.test_iso_chain.RhelKickstartTests`.
- Contract: watcher decisions. Mode: focused-test.
  `test_watcher_powers_off_only_after_a_fatal_anaconda_failure`; red: no watcher in the composed
  text; same green command.

Steps:

1. Write both tests. The second takes the text between the guard's disk checks and its `%end`,
   replaces `/tmp/anaconda.log`, `/run/install/ks.cfg`, `/dev/console` and `/proc/sysrq-trigger`
   with files in a temporary directory, and runs it with `/bin/sh`, `wait` appended, and a `PATH`
   whose fake `sleep` fails on its third call, so a silent watcher also ends. Run; expect failures.
2. Add the constant:

   ```python
   FAILURE_KICKSTART_WATCH = (
       "# ADR 0044: Anaconda runs no %onerror after a failed %pre or %post script or a command\n"
       "# error, so watch for both from outside it.\n"
       "(\n"
       "    trap '' HUP\n"
       "    set +eu\n"
       "    while sleep 2; do\n"
       "        failed=\n"
       "        for line in $(sed -n 's/.*Error code [0-9-]* running the kickstart script at line"
       " \\([0-9]*\\)$/\\1/p' /tmp/anaconda.log); do\n"
       '            sed -n "${line}p" /run/install/ks.cfg |'
       " grep -Eq '^[^#]*[[:space:]]--erroronfail([[:space:]]|$)' && failed=1\n"
       "        done\n"
       "        case \"$(tmux list-panes -t anaconda:main -F '#{pane_dead} #{pane_dead_status}')\""
       " in\n"
       "        '1 0') [ -n \"$failed\" ] || exit ;;\n"
       "        '1 '*) failed=1 ;;\n"
       "        esac\n"
       '        [ -n "$failed" ] || continue\n'
       '        [ "$(systemctl is-system-running)" != stopping ] || exit\n'
       f"        {FAILURE_KICKSTART_MARKER}\n"
       f"        {FAILURE_KICKSTART_POWEROFF}\n"
       "        exit\n"
       "    done\n"
       ") </dev/null >/dev/null 2>&1 &\n"
   )
   ```

3. In `_operator_kickstart`, set `watch = FAILURE_KICKSTART_WATCH if failure_poweroff else ""` and
   end the guard with `f"{check}{watch}%end\n"`. Run the tests; expect them to pass.
4. Refresh shifted baseline lines, run `just check`, commit.

Rollback: revert the commit; media without the opt-in are unaffected.

## Task 2: Prove it and state the result

Files: create `docs/experiments/2026-12-17-operator-kickstart-failures.md`; modify
`docs/guides/verification.md` (Kickstart section and table), `docs/guides/rocky.md`, `rhel.md` and
`fedora.md` where they describe the failure block, `AGENTS.md`,
`.agents/skills/iso-chain/SKILL.md` if it states the rule, and `CHANGELOG.md`.

Interfaces: consumes the commit from Task 1 as the media build commit.

Verification:

- Contract: Anaconda behavior. Mode: task-test-not-applicable: an emulated install is not a unit
  test. QEMU arms on media built from Task 1's commit: Rocky `%pre`, command error and `%post` each
  show the marker and QEMU exit 0; the Rocky and Fedora success arms pass their install verifiers.
- Contract: links and formatting. Mode: focused-test. `just check-markdown`; red: a broken link;
  green: exit 0.

Steps: build media from a clean detached checkout; run the arms one at a time with fresh disks;
write the record with commit, digests, times and limits; update the rule text; run `just check`;
commit. If review later changes `scripts/` or `assets/`, rebuild and rerun the affected arms.
