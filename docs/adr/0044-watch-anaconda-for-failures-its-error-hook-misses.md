# ADR 0044: Watch Anaconda for Failures Its Error Hook Misses

## Status

Accepted. Extends [ADR 0039](0039-end-failed-kickstart-installs-in-poweroff-on-request.md) for
operator Kickstart media that set `failure_poweroff`. It replaces that record's statement that an
operator `%pre` or `%post --erroronfail` failure and a Kickstart syntax error stay as today; the
rest of ADR 0039 stands.

## Context

ADR 0039's `%onerror` section never runs for three operator failures (issue #184). QEMU runs of
Rocky 9.8 (Anaconda 34.25.7.14) show the states below; where a point comes from that release's
Anaconda source instead, it says so.

- A failing `%pre --erroronfail` and a Kickstart command error end the `anaconda` process with
  status 1 before its exception handler exists. Its tmux pane stays, dead, with that status, while
  `anaconda.service` stays `active (running)`, so no systemd failure state or exit is visible.
- A failing `%post --erroronfail` leaves Anaconda alive at "Press ENTER to exit". The source sets
  `ksprompt` back to true for this dialog, "even for non-interactive".
- From the source: `inst.noninteractive` exists but is missing from the option help. It sets the
  same flag as `cmdline`, which ADR 0039 already selects, so it changes none of the three.
- Every failing script is first logged, untranslated, to `/tmp/anaconda.log` with the line number
  of its section header in `/run/install/ks.cfg`.
- In a QEMU run of Fedora 44 a failing `%post --erroronfail`, which runs in a separate module and
  is logged only to the journal, ended Anaconda in `cmdline` mode without a dialog. ADR 0039's
  hook and the dead pane below are the signals there, not the log line.
- A background process that a `%pre` script starts can outlive that script and Anaconda.

## Decision

With `failure_poweroff`, the tool-owned blank-disk guard that composition puts first in operator
Kickstart (Fedora, Rocky, RHEL) ends by starting one fixed background watcher. Every two seconds it
looks for either terminal state:

- the Anaconda log names a failed script whose header line carries `--erroronfail` as a word of its
  own outside a comment; Anaconda aborts after that;
- the pane that runs Anaconda is dead with a status other than 0.

On either, unless systemd is already stopping the system, it prints ADR 0038's
`ISO_CHAIN: failed stage=installer` and powers off with ADR 0039's two commands. It exits when the
pane is dead with status 0 and no such script failed. It reads no operator text except those header
lines and changes none. Derived Rocky and RHEL Kickstart does not carry it: each of their scripts has
ADR 0039's trap.

On Rocky 9.8 a finished install matches neither state: Anaconda queues the reboot before it exits, so
a status left by the shutdown itself is seen while systemd is stopping, and a script that fails
without `--erroronfail` does not match the header test.

## Consequences

- Still uncovered, with the orchestrator's deadline as the remedy: a file whose section structure or
  quoting Anaconda cannot read (a missing `%end`, an unknown section, an unbalanced quote), because
  it fails before any `%pre` runs; hangs without an error; failures before Anaconda starts or after
  the installed system boots.
- The watcher depends on one Anaconda log message, the Kickstart path and the tmux session name. If
  a release changes one, the class it detects goes back to waiting. A release whose finished
  installer left a nonzero pane status before queuing the reboot would be powered off wrongly; a
  successful opted-in Rocky 9.8 and Fedora 44 install are part of this decision's proof.
- It also ends any other Anaconda exit with a nonzero status that `%onerror` did not end first.
- A second marker line can follow ADR 0039's own when both see one failure; the power-off is the
  signal.
- RHEL operator media carry the same text; their behavior is unproven, as is native PowerVM.

## Considered & rejected

- **Leave the classes uncovered.** judgment: fit; the states above are exact and observable, and a
  script failure is the most likely operator error.
- **`inst.noninteractive` or `cmdline`.** verified: `argument_parsing.py`, `display.py` and
  `kickstart.py` in the Rocky 9.8 installer image, as described in Context.
- **Send ENTER to the waiting dialog.** verified: in the same image `kickstart.py` follows the
  dialog with `sys.exit(0)` and never reaches the code that runs `%onerror`.
- **Match the dialog text on the console.** verified: the source passes it through gettext, so an
  operator `lang` changes it.
- **Add a systemd unit through an updates image.** judgment: cost; it would also cover an unreadable
  file, for a second media artifact and a longer installer command line.
- **Trap or wrap operator scripts.** judgment: fit; ADR 0034 keeps operator text unchanged.
