# How the start gate works

The gate makes a start need three things in a signed record: a file that passed the scan, a ready line for that exact file, and a message the owner typed that contains that line's code. It does not stop a process running as the same user, including an agent with a shell, from forging those records or running the capture hook itself. It is a seatbelt and an audit trail, not a sandbox. Real isolation means running the gate under a different account.

## The lane

![The lane from a sliced file to a start: checked in code, and forgeable by a same-user process](img/lane.svg)

| Step | Command | What happens | Record written |
|---|---|---|---|
| Check | `tools/printgate check FILE` | the package is read strictly, every G-code line is scanned | none |
| Record | `tools/printgate record FILE` | the scan again, then the file's SHA-256 goes into the records | `slice` |
| Ready | `tools/printgate ready FILE` | scan, record and printer checks; prints a ready line with a short code | `preflight` (PF-N) |
| Answer | the owner types "yes CODE" in the chat | the prompt hook records which ready line was answered | `said` |
| Start | `tools/printgate start FILE --answers PF-N` | everything again, the answer looked up, one start | `start`, `result` |

## The scan

[`package.py`](../tools/pgate/package.py) reads the `.gcode.3mf`. It is a zip, and two zip readers can disagree
about one file, so every byte has to be accounted for: entries back to back from the first byte, then the
directory, then the end record. No comments and no extra fields. The local header of each entry must agree
with the directory on method, sizes and checksum. Only three entry names are accepted: the plate's G-code,
its checksum and `slice_info.config`. Each is read through a bounded stream with its own cap, and the
G-code is capped in line count and line length and may hold only printable ASCII and line feeds.

[`scan.py`](../tools/pgate/scan.py) then reads each line. It is an allowlist: a short list of commands, each
with one exact spelling. Anything else is refused as unknown. Temperatures, feed rates and positions are
compared with the limits. Flow is worked out on every move that pushes plastic, and filament pushed without
moving is capped. A long travel close to the plate is refused.

This scanner was written for this repo. Its dialect is small on purpose, so it refuses the output of a full
slicer profile for commands it does not know, and a package with thumbnails or model files in it. Growing it
means adding one command or entry at a time, with a test each. Acceleration, jerk and pressure advance are
not modelled; commands that set them are refused.

## The records

[`ledger.py`](../tools/pgate/ledger.py) keeps one file. Each line carries a sequence number, the hash of the
line before it, and an HMAC-SHA256 made with a 32-byte key. A head file holds the last sequence number and
line hash, signed with the same key. Every read verifies the whole chain. The state folder is
`~/.print-agents` unless `PRINT_AGENTS_HOME` names another. The folder must be mode 0700 and its files 0600,
all owned by the user, and none of them is opened through a symbolic link.

- A line written without the key fails its signature.
- A line removed, reordered or pasted in again breaks the sequence or the chain.
- Cutting lines off the end disagrees with the head.
- Deleting the record file while the key remains is refused.
- Deleting everything leaves nothing to start from.

## The answer

`ready` prints a line that ends "To start it, reply: yes CODE". The code looks like `K4-7T`: consonant,
digit, dash, digit, consonant, so it cannot spell a word or turn up in an ordinary sentence, and it is
matched as a whole token. A file has one open ready line at a time: a new one replaces the old, and a second
one for the same file within 20 seconds is refused.

[`hooks/capture.py`](../hooks/capture.py) is a UserPromptSubmit hook. Claude Code runs it when a person
submits a prompt. For each ready line still waiting whose code appears in the message as a word of its own,
it writes one `said` record: the ready line's number, the file's hash, and yes or no. A message with no
waiting code writes nothing, and none of the owner's words are stored.

`start` takes a file and a ready-line id. It has no option that carries words. It starts when:

- the ready line is in the records, is for these exact bytes, is under 10 minutes old and no start names it;
- the last `said` record naming that ready line is a yes for the same file hash, under 5 minutes old, and no
  start names it;
- the file passes the scan again and has a slice record made under the limits now in force;
- the simulated printer is idle and holds the right material.

A bare "yes", "ok" or "go" names no ready line and starts nothing. An answer names one ready line, so with
two lines waiting it starts only the one whose code it carries. The `start` record is written before
anything is sent, so an attempt uses up the line and the answer whether or not it works.

## What this does not stop

The answer proves the owner typed the code. Nothing ties their message to having seen the ready line, or to
understanding what it starts: an agent could ask the owner to type the code for some other stated reason.

The agent also runs as the same user as the gate. So:

- It can read the key with a shell and sign any record.
- It can run `hooks/capture.py` itself and feed it "yes CODE". The code is printed in the ready line the
  agent just posted.
- Anyone who saves the whole state folder and puts it back afterwards replays it, a used answer included.
  There is no counter outside the folder.

[`hooks/guard.py`](../hooks/guard.py) makes those less likely to happen by accident or because a web page said
so. It is registered for these tool names: Bash, Read, Write, Edit, MultiEdit, NotebookEdit, Glob, Grep. For
every caller it denies a call whose text names the state folder, the key, the record files, the variable
that moves them or the capture hook, and a command whose text imports the gate's module. For a subagent it
denies every use of the tool except plain `check` and `limits`. It blocks when it cannot parse a call or
cannot start.

It matches text. A name assembled at run time (quotes in the middle of a word, a variable, command
substitution, base64), a script written to disk and then run, a renamed copy of the tool, or an import built
from pieces passes it. Treat it as a seatbelt.

Isolation that holds means running the gate, its key and the capture step under a different user account or
on another machine, so the agent's account cannot read the key or write the records. This repo does not set
that up.

The ready line asks whether the bed is clear. Nothing checks it.

## What could not be verified while writing this

There was no network access and no Claude Code CLI on the machine this was written on. Two things follow the
documentation as I remember it and were not run against the real thing: the hook payload field names
(`prompt`, `hook_event_name`, `tool_input`, `agent_id`) and the marketplace entry's `"source": "./"`. The
hook tests feed the scripts payloads of that shape.

## The printer

[`sim.py`](../tools/pgate/sim.py) is the only printer here. The gate reaches it through three calls:
`status`, `upload` and `start`. There is no call that pauses, stops, heats, moves or changes a setting, and
no hook for plugging in a real transport in the public version.
