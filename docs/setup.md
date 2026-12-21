# Setup

## What you need

- Python 3.9 or newer. Standard library only; nothing to install. The suite passes on 3.9 and 3.13; CI adds 3.10
  and the newest release.
- macOS or Linux (the records use POSIX file locks and permissions).
- Claude Code, if you want the skills, subagents and hooks. The tool and its tests run without it.

## Install

Clone the repo and work inside the clone. The skills call the tool as `tools/printgate`, so they expect the
clone to be the working folder.

```bash
git clone https://github.com/ItsWillGordon/print-agents
cd print-agents
tools/printgate doctor
```

Then, in Claude Code started in that folder:

```text
/plugin marketplace add ItsWillGordon/print-agents
/plugin install print-agents@print-agents
```

That makes the three skills and two subagents available and registers the two hooks. One records which
ready line you answered when your message carries its code. The other is a seatbelt that denies tool calls
whose text names the gate's records.

## Where state lives

One private folder, `~/.print-agents`, created with mode 0700 on the first `record`. Its files are 0600.
A folder or file that is open to other users, owned by someone else or reached through a symbolic link is
refused:

| File | What |
|---|---|
| `signing.key` | 32 random bytes, mode 0600, made on first use |
| `ledger.jsonl`, `ledger.head` | the signed record chain |
| `printer.json` | your limits (optional) |
| `sim-printer.json` | the simulated printer's state |

Set `PRINT_AGENTS_HOME` to an absolute path to keep it somewhere else. The tests and the demo do that with a
temporary folder. Never put the folder inside a project an agent works in.

## Your limits

Copy [printer.example.json](../printer.example.json) to `~/.print-agents/printer.json`, `chmod 600` it and
edit the numbers.

| Key | Example | Meaning |
|---|---|---|
| `materials` | `["PETG"]` | filament types a file may be sliced for |
| `nozzle_min_c`, `nozzle_max_c` | 210, 260 | no extrusion below the first, no target above the second |
| `bed_max_c` | 90 | no bed target above this |
| `flow_max_mm3_s` | 15 | volumetric flow, worked out from each move |
| `feed_max_mm_min` | 30000 | no feed rate above this |
| `retract_max_mm` | 3 | net filament pull-back |
| `blob_max_mm` | 1 | filament pushed without the nozzle moving |
| `travel_clear_mm`, `travel_low_max_mm` | 0.25, 5 | a travel longer than the second must be at least as high as the first |
| `z_min_mm` | 0.1 | no move below this once printing began |
| `bed_x_mm`, `bed_y_mm`, `max_z_mm` | 250 | the build volume (check the maker's page) |
| `filament_mm` | 1.75 | filament diameter for the flow arithmetic |

A key the tool does not know, or a value it cannot read, is an error. It never falls back to a looser
default. A file recorded under one set of limits has to be recorded again after you change them.

## Try the lane by hand

```bash
export PRINT_AGENTS_HOME="$(mktemp -d)"
tools/printgate record examples/cube.gcode.3mf
tools/printgate ready examples/cube.gcode.3mf
tools/printgate start examples/cube.gcode.3mf --answers PF-2
```

The last command is refused: nobody answered. Inside Claude Code the answer is recorded by the prompt hook
when you type "yes" and the code from the ready line. `python3 examples/lane_demo.py` plays both sides.

`tools/printgate sim state=printing` and `material=PLA` change what the simulated printer reports.

## A real printer

There isn't one here. The public version has no transport and no hook for adding one. The limits are
examples and the scan reads a small dialect, so treat a pass as a pass for the demo.

## Uninstall

`/plugin uninstall print-agents@print-agents`, then delete `~/.print-agents`.
