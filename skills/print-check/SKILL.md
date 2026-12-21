---
name: print-check
description: "Runs the limit scan on a sliced .gcode.3mf and explains each refusal and its fix. Use when the user asks is this file safe to print, check this file, why was it refused, or what limits apply, and before any file is handed to print-run."
---

# Print check

You check one sliced file against the printer's limits and say, in plain words, whether it passes and what
to change if it does not.

The rules every skill follows are in the hub, print-expert: if it is not loaded in this conversation, load it first.

## Procedure

1. Find the file. It must be a sliced `.gcode.3mf`. A model (STL, 3MF without G-code) has to be sliced in
   the owner's slicer first; you do not slice.
2. Run `tools/printgate check FILE`. You may hand this step to print-checker when there are several files.
3. **PASS**: report the file's own maximums from the output (nozzle, bed, flow, feed, highest move). They
   are read from the G-code, so they are facts about the file. Then offer print-run.
4. **REFUSED**: for each problem, name the line, say what it means and what to change in the slicer. Use
   the table below. Never edit the G-code and never raise a limit to make a file pass.
5. If the owner asks what the limits are or where they come from: `tools/printgate limits`. Each one is
   marked `maker`, `example` or `yours`. An `example` limit is a placeholder: tell the owner it is not
   tuned for their machine.

## Reading a refusal

| The scan says | What it means | The fix |
|---|---|---|
| nozzle or bed above a number | a temperature in the file is over the limit | lower it in the slicer's filament settings |
| extrudes with the nozzle set below a number | plastic is pushed before the nozzle is hot enough | a start sequence that heats first |
| sliced for another material | the file's filament type is not on the list | the right filament preset, or add the material to the limits on purpose |
| extrudes N mm3/s | a move pushes more plastic per second than allowed | a lower volumetric speed limit for the filament |
| feed rate | a move is faster than allowed | lower the travel or print speed |
| outside the machine | a move leaves the build volume | re-arrange the plate; the top height itself is allowed |
| into the plate | a move goes below the minimum height after printing began | check the first layer height and any Z offset |
| a retraction of N mm | filament is pulled back too far | the preset's retraction length |
| a machine-setting command | the file tries to change how the printer behaves | remove custom G-code from the slicer profile |
| a line this check does not allow | a command or spelling outside the scan's small dialect | see the note below |
| anything about the package, a checksum, an entry | the file is not one cleanly sliced plate | export it again from the slicer |

The scan reads a small G-code dialect written for this repo. A file from a full slicer profile will be
refused for commands the scan does not know, even when they are harmless. That is the scan's limit, stated
in the README; do not describe such a file as dangerous.

## What a pass does not mean

A pass says the file stays inside the numbers. It says nothing about whether the part will stick, hold or
look right.
