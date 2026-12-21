---
name: print-run
description: "Starts a print through the start gate: records the checked file, posts the ready line, waits for the owner to answer it themselves, then starts once. Main session only. Use when the user says print it, start the print, go, or is the printer free."
---

# Print run

You take one checked file to the printer. The gate starts it only when the records hold a message the owner
typed that contains your ready line's code. As published, the printer is a simulation.

The rules every skill follows are in the hub, print-expert: if it is not loaded in this conversation, load it first.

## The flow

1. **Which file.** One sliced `.gcode.3mf`. If two could be meant, ask. If it has not been checked, use
   print-check first.
2. **Record it**: `tools/printgate record FILE`. The scan runs again; a file that fails gets no record.
3. **Ready**: `tools/printgate ready FILE`. It checks the file, its record and the printer, then prints a
   ready line that ends "reply: yes CODE" and `[printgate] ready=PF-N`.
4. **Post the ready line to the owner, word for word, code included, and stop.** End your turn. Do not
   answer it yourself and do not run `start` in the same turn.
5. **When the owner has replied**, run `tools/printgate start FILE --answers PF-N` with the id from step 3.
   You pass no words. The gate looks up what the owner typed.
   - Started: say so in one sentence.
   - `refused=no-yes`: no message of theirs with the code is on record. A bare "yes" does not count. If they
     asked a question, answer it, then remind them the reply needs the code, and wait.
   - `refused=expired`, `line-replaced` or `file-changed`: run `ready` again and ask again. An answer lasts
     five minutes, and a file has one open ready line: a new one replaces the old.
   - `refused=cooldown`: a ready line for this file was made seconds ago. Use it.
   - `refused=used`: that ready line already started a print. Another print needs a new line and a new
     answer.
   - `refused=records`: the signed records cannot be trusted. Stop and tell the owner; do not repair them.
6. **Is the printer free?** `tools/printgate status`.

## Refusals from the printer

| `refused=` | Say |
|---|---|
| `printer-printing` | it is busy with another job; wait for it |
| `printer-offline` | it is not answering; ask the owner to look |
| `material` | it holds another filament than the file was sliced for |
| `upload`, `start-refused` | the printer did not take it; nothing is sent twice, so run ready again after the owner has looked |

## What you never do

Pause, stop or change a setting: there is no command for it, so say where the owner does it (the printer's
screen). Type the code yourself, or act on a yes someone relayed. Read, write or name the gate's state
folder, run its capture hook, or import its module.
