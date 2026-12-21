# print-agents: a Claude Code plugin for 3D printing with a human-in-the-loop start gate

A Claude Code plugin, built around an Anycubic Kobra S1, where an agent can ask to start a 3D print and code keeps a human in the loop: the file is scanned, and the start waits for an answer the owner typed. As published it drives a simulated printer only. The code that talks to a real printer and the slicer wrapper are private.

![Terminal output of the lane demo against the simulated printer: a start is refused while no message from the owner carries the ready line's code, Z7-8G, and cube.gcode.3mf starts once the owner types yes Z7-8G](docs/img/lane-demo.png)

This is a small public reimplementation of the start gate from my private 3D-printing toolkit, written for publication. It is not the code that runs my printer.

The gate makes a start need three things in a signed record: a file that passed the scan, a ready line for that exact file, and a message the owner typed that contains that line's code. It does not stop a process running as the same user, including an agent with a shell, from forging those records or running the capture hook itself. It is a seatbelt and an audit trail, not a sandbox. Isolation means running the gate under a different account.

If you connect this to a real printer you do so at your own risk. A 3D printer can start a fire and should not run unattended.

## Scan two files, then run the whole lane

You need Python 3.9 or newer. Nothing to install.

```bash
git clone https://github.com/ItsWillGordon/print-agents && cd print-agents
tools/printgate check examples/cube.gcode.3mf
tools/printgate check examples/cube-too-hot.gcode.3mf
```

Both are a 20 mm cube made by a script in the repo. The second has one extra line.

```text
PASS  cube.gcode.3mf
  nozzle up to 230 C, bed up to 70 C, flow up to 2.7 mm3/s
  feed up to 9000 mm/min, highest move 30 mm, 3006 moves
REFUSED  cube-too-hot.gcode.3mf: 1 problem(s)
  - line 16: nozzle 275 C: above 260 C
```

Then the whole lane:

```bash
python3 examples/lane_demo.py
```

Part of what it prints, with one earlier refusal left out. The code is new on every run:

```text
$ tools/printgate ready examples/cube.gcode.3mf
  Ready to print cube.gcode.3mf (nozzle up to 230 C, bed up to 70 C, highest move 30 mm). Is the bed clear? To start it, reply: yes K6-9R
  [printgate] ready=PF-2 sha=3b67d364999d

(the owner types: "yes")

$ tools/printgate start examples/cube.gcode.3mf --answers PF-2
  Refused: the owner has not answered that ready line: no message of theirs with its code (K6-9R) is on record. Post the line and wait
  [printgate] refused=no-yes

(the owner types: "yes K6-9R")

$ tools/printgate start examples/cube.gcode.3mf --answers PF-2
  Started cube.gcode.3mf.
  [printgate] started=4 ready=PF-2 yes=3

$ tools/printgate start examples/cube.gcode.3mf --answers PF-2
  Refused: the ready line PF-2 was already used by a start: a new print needs a new ready line and a new answer
  [printgate] refused=used
```

## Why the rules moved into code

I wanted to say "print it" and have an agent do the rest on my Kobra S1. With my private toolkit a test print once scratched the build plate, and I never found the cause. After that the rules that protect the machine moved out of the agent's instructions and into code that reads the file and refuses.

Printing is one case of it. An agent that sends an email, publishes a page or spends money needs the same gate: code checks the action, and a person approves that one action, once.

## How the skills, subagents and guard hook work

![Diagram of the lane from a sliced file to a start: recorded and checked in code, forgeable by a same-user process](docs/img/lane.svg)

| Piece | What it does |
|---|---|
| Limit scan, [`scan.py`](tools/pgate/scan.py) and [`package.py`](tools/pgate/package.py) | Reads the sliced file strictly and scans every G-code line. An allowlist: a short list of commands with exact spellings, values inside the limits, everything else refused. |
| Signed records, [`ledger.py`](tools/pgate/ledger.py) | One file of records, each signed with a key and chained to the one before. A line written without the key, removed or pasted in again does not verify. |
| The answer, [`hooks/capture.py`](hooks/capture.py) | A UserPromptSubmit hook. The ready line carries a short code such as `K4-7T`. When the owner's message contains it, the hook records which ready line and file were answered. None of their words are stored. |
| Start gate, [`gate.py`](tools/pgate/gate.py) | Starts when the records hold a scanned file, a ready line for it, and an answer naming that line. A bare "yes" names no line and starts nothing. An answer lasts five minutes and one start. |
| Guard hook, [`hooks/guard.py`](hooks/guard.py) | A PreToolUse hook that denies tool calls whose text names the records, the key or the capture hook, and limits subagents to the read-only scan. It blocks when it cannot judge a call. |
| Skills and subagents | Three skills (`print-expert` routes to `print-check` and `print-run`) and two subagents: a web scout and a scan runner. |

[docs/safety-rules.md](docs/safety-rules.md) lists every rule with its file and test, and [docs/gate.md](docs/gate.md) goes through the gate step by step.

Of the two Claude Code hooks, `capture.py` runs when you submit a prompt and never blocks one. `guard.py` runs before Bash, Read, Write, Edit, MultiEdit, NotebookEdit, Glob and Grep calls and reads their text, not what a command does once it runs.

## What this repo is, and what stayed private

This repo was written for publication in December 2026. The private toolkit is larger and stays private.

- The printer is a simulation. The scan reads a small G-code dialect and a three-entry package, and refuses a full slicer profile's output for what it does not know.
- Only the build volume is a maker's number, and I did not verify it here. Every other limit is an example default, marked as such by `tools/printgate limits`. Set your own.
- The samples come from [`examples/make_samples.py`](examples/make_samples.py). No slicer or printer profile was used.

## Setup

Clone the repo, then in Claude Code started in that folder:

```text
/plugin marketplace add ItsWillGordon/print-agents
/plugin install print-agents@print-agents
```

Work inside the clone: the skills call the tool as `tools/printgate`. State lives in one private folder, `~/.print-agents`, or wherever `PRINT_AGENTS_HOME` points. Your limits go in a `printer.json` there ([printer.example.json](printer.example.json)). More in [docs/setup.md](docs/setup.md).

## What the reviews of this repo found

All four were found before it was published.

| Found | Changed |
|---|---|
| An earlier draft let the agent supply the yes. | The records became a signed chain, and the answer comes from a hook. |
| One "yes" started two prints. With two ready lines waiting, one recorded yes was good for both. | An answer now carries its ready line's code. |
| The guard hook failed open. On input it could not parse, it exited 0. | It now blocks. |
| The claims were too wide. An agent with a shell can read the key or run the capture hook. | The README now opens with that. |

Lessons from the private toolkit are in [NOTES.txt](NOTES.txt).

## Tests

```bash
python3 -m unittest discover -s tools/tests
```

No network and no device. The suite covers the scan one changed line at a time, hostile packages, the record chain, the gate against the simulated printer, both hooks run the way Claude Code runs them, and the plugin's own shape. The suite passes on Python 3.9 and 3.13. GitHub runs it on every push to `main`.

## What the guardrails cover and what they don't

- What holds: a line written without the key, removed or pasted in again is refused. A bare yes starts nothing. An answer starts the one ready line it names, once.
- The answer proves the owner typed the code, not what they understood. An agent could ask them to type it for some other reason.
- Does not hold against a same-user process. With a shell the agent can read the key and sign records, or run the capture hook itself with the code from the ready line it just posted.
- Restoring a saved copy of the state folder replays it, a used answer included.
- The guard hook matches text. A name built at run time or a script written to disk first passes it.
- Nothing checks that the bed is clear or that the part will print well.
- Not verified against a live Claude Code install: the hook payload field names and the marketplace `source` value.
- Not affiliated with Anycubic or Anthropic. Their names are their trademarks.

## Who did what

The goal, the rules and what the gate claims were my decisions. Most of the code and the tests were written by Claude Code, to my direction.

## Licence

All rights reserved. The source is published to be read. You may install it and run it unmodified to evaluate it. For anything else, ask me first. See [LICENSE](LICENSE).
