"""The limit scan: read every line of a plate's G-code and refuse anything outside the limits.

It is an allowlist. A line passes only if it is one of the few commands below, spelled exactly; everything else is
refused because it is unknown. Values are read from the moves themselves (flow from E, distance and feed rate), not
from comments. This scanner was written for this repo and reads a small dialect; it is not a general G-code parser."""
from __future__ import annotations

import math
import re

from . import package

_N = r"-?(?:\d{1,6}(?:\.\d{1,6})?|\.\d{1,6})"
_MOVE = re.compile(rf"G[01]((?: [XYZEF]{_N})+)")
_WORD = re.compile(rf"([XYZEF])({_N})")
_FORMS = {  # command -> exact pattern of the rest of the line
    "G21": r"", "G90": r"", "M83": r"", "G92": r" E0", "M107": r"", "M84": r"", "T0": r"", "G28": r"",
    "M104": r" S\d{1,3}", "M109": r" S\d{1,3}", "M140": r" S\d{1,3}", "M190": r" S\d{1,3}",
    "M106": r" S\d{1,3}", "M73": r" P\d{1,3}(?: R\d{1,5})?",
}
# Commands that change how the machine itself behaves. They are refused like any unknown line; naming them makes the
# refusal say why.
MACHINE_SETTING = ("M92", "M201", "M203", "M204", "M205", "M220", "M221", "M290", "M301", "M303", "M500", "M501",
                   "M502", "M851", "M906", "SAVE_CONFIG", "SET_VELOCITY_LIMIT", "SET_PRESSURE_ADVANCE", "M900",
                   "FIRMWARE_RESTART", "SET_GCODE_OFFSET")
SETTINGS = ("filament_type", "nozzle_temperature", "bed_temperature")
MAX_PROBLEMS = 50


def settings_block(lines: list) -> tuple:
    """({key: value}, problems) from the '; key = value' lines between the CONFIG_BLOCK markers."""
    probs, out = [], {}
    starts = [i for i, ln in enumerate(lines) if ln == "; CONFIG_BLOCK_START"]
    ends = [i for i, ln in enumerate(lines) if ln == "; CONFIG_BLOCK_END"]
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        return {}, ["the file has no settings block (or more than one), so its limits can't be checked"]
    for ln in lines[starts[0] + 1:ends[0]]:
        m = re.fullmatch(r"; ([a-z_]{1,60}) = (.{0,200})", ln)
        if not m:
            probs.append(f"a settings line is not 'key = value': {ln[:40]!r}")
        elif m.group(1) in out:
            probs.append(f"its settings block sets {m.group(1)} twice")
        else:
            out[m.group(1)] = m.group(2).strip()
    probs += [f"its settings block does not give {k}" for k in SETTINGS if k not in out]
    return out, probs


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def scan(lines: list, lim: dict, material: str | None = None) -> dict:
    """{'ok', 'problems', 'facts'} for a plate's lines under the limits `lim`."""
    probs = []

    def bad(n, text):
        if len(probs) < MAX_PROBLEMS:
            probs.append(f"line {n}: {text}" if n else text)

    cfg, cprobs = settings_block(lines)
    probs += cprobs
    mats = {str(cfg.get("filament_type", "")).upper(), (material or cfg.get("filament_type", "")).upper()}
    for m in sorted(mats - set(lim["materials"])):
        bad(0, f"it is sliced for {m or 'no named material'}; this printer is set up for {', '.join(lim['materials'])}")
    for key, cap, what in (("nozzle_temperature", lim["nozzle_max_c"], "nozzle"), ("bed_temperature", lim["bed_max_c"], "bed")):
        v = _num(cfg.get(key))
        if key in cfg and (v is None or v > cap):
            bad(0, f"its settings ask for {what} {cfg[key]} C: above {cap:g} C")
    area = math.pi * (lim["filament_mm"] / 2) ** 2
    x = y = z = None
    feed = None
    nozzle = bed = 0.0
    pulled = 0.0                         # filament currently pulled back
    extruded = ended = relative_e = False
    still_push = 0.0                     # filament pushed since the nozzle last moved sideways
    low_run = 0.0                        # sideways travel made close to the plate since the last printed line
    f = {"nozzle_max": 0.0, "bed_max": 0.0, "flow_max": 0.0, "feed_max": 0.0, "z_max": 0.0, "retract_max": 0.0,
         "moves": 0}
    for n, raw in enumerate(lines, 1):
        code = raw.split(";", 1)[0].rstrip()
        if not code:
            continue
        cmd = code.split(" ", 1)[0]
        if cmd in ("G0", "G1"):
            m = _MOVE.fullmatch(code)
            if not m:
                bad(n, f"a move this check can't read: {code[:40]!r}")
                continue
            w = {}
            for k, v in _WORD.findall(m.group(1)):
                if k in w:
                    bad(n, f"a move names {k} twice")
                w[k] = float(v)
            if ended:
                bad(n, "a move after the motors were switched off")
            if "F" in w:
                feed = w["F"]
                f["feed_max"] = max(f["feed_max"], feed)
                if not 0 < feed <= lim["feed_max_mm_min"]:
                    bad(n, f"feed rate F{feed:g}: outside 0 to {lim['feed_max_mm_min']:g} mm/min")
            for axis, top in (("X", lim["bed_x_mm"]), ("Y", lim["bed_y_mm"]), ("Z", lim["max_z_mm"])):
                if axis in w and not 0 <= w[axis] <= top:
                    bad(n, f"{axis}{w[axis]:g} is outside the machine (0 to {top:g} mm)")
            nx, ny, nz = w.get("X", x), w.get("Y", y), w.get("Z", z)
            if "Z" in w:
                f["z_max"] = max(f["z_max"], nz)
                if extruded and nz < lim["z_min_mm"]:
                    bad(n, f"Z{nz:g} is below {lim['z_min_mm']:g} mm: into the plate")
            e = w.get("E", 0.0)
            if e or "X" in w or "Y" in w or "Z" in w:
                f["moves"] += 1
                if feed is None:
                    bad(n, "a move before any feed rate was set")
            if "E" in w and not relative_e:
                bad(n, "an E value before M83: the scan reads E as relative and would misread this file")
            known = None not in (x, y, z, nx, ny, nz)
            dist = math.dist((x, y, z), (nx, ny, nz)) if known else 0.0
            flat = math.dist((x, y), (nx, ny)) if None not in (x, y, nx, ny) else None
            push = 0.0                                   # filament that leaves the nozzle on this move
            if e < 0:
                pulled -= e
                f["retract_max"] = max(f["retract_max"], pulled)
                if pulled > lim["retract_max_mm"] + 1e-9:
                    bad(n, f"a retraction of {pulled:g} mm: above {lim['retract_max_mm']:g} mm")
            elif e > 0:
                push = max(0.0, e - pulled)              # the first part of a push only undoes the pull-back
                pulled = max(0.0, pulled - e)
            if push > 1e-9:
                if nozzle < lim["nozzle_min_c"]:
                    bad(n, f"it extrudes with the nozzle set to {nozzle:g} C: below {lim['nozzle_min_c']:g} C")
                if nz is None or nz < lim["z_min_mm"]:
                    bad(n, f"it extrudes below {lim['z_min_mm']:g} mm (or before any height was set)")
                extruded = True
                if not flat or flat < 0.01:              # no sideways travel: the plastic lands in one place
                    still_push += push                   # added up over the whole run of such moves
                    if still_push > lim["blob_max_mm"] + 1e-9:
                        bad(n, f"it pushes {still_push:g} mm of filament without moving sideways: above "
                               f"{lim['blob_max_mm']:g} mm")
                else:
                    still_push, low_run = 0.0, 0.0
                if feed:                                 # with no travel at all the feed rate is the filament's own
                    flow = push * area / (max(dist, push) / (feed / 60.0))
                    f["flow_max"] = max(f["flow_max"], flow)
                    if flow > lim["flow_max_mm3_s"] * 1.01:
                        bad(n, f"it extrudes {flow:.1f} mm3/s: above {lim['flow_max_mm3_s']:g} mm3/s")
            elif "X" in w or "Y" in w:                   # a travel: no plastic, the nozzle crosses the plate
                still_push = 0.0
                if nz is None or nz < lim["travel_clear_mm"]:
                    low_run = float("inf") if flat is None else low_run + flat    # added up across hops
                    if low_run > lim["travel_low_max_mm"] + 1e-9:
                        shown = "unknown length" if flat is None else f"{low_run:.1f} mm"
                        bad(n, f"a travel of {shown} with the nozzle below {lim['travel_clear_mm']:g} mm (or before "
                               "any height was set): it could drag across the plate or the part")
                        low_run = 0.0
                else:
                    low_run = 0.0
            x, y, z = nx, ny, nz
            continue
        form = _FORMS.get(cmd)
        if form is None or not re.fullmatch(re.escape(cmd) + form, code):
            why = ("a machine-setting command no job may send" if cmd.upper() in MACHINE_SETTING
                   else "a line this check does not allow")
            bad(n, f"{why}: {code[:40]!r}")
            continue
        if cmd in ("M104", "M109"):
            nozzle = float(code.split("S")[1])
            f["nozzle_max"] = max(f["nozzle_max"], nozzle)
            if nozzle > lim["nozzle_max_c"]:
                bad(n, f"nozzle {nozzle:g} C: above {lim['nozzle_max_c']:g} C")
        elif cmd in ("M140", "M190"):
            bed = float(code.split("S")[1])
            f["bed_max"] = max(f["bed_max"], bed)
            if bed > lim["bed_max_c"]:
                bad(n, f"bed {bed:g} C: above {lim['bed_max_c']:g} C")
        elif cmd == "M106" and int(code.split("S")[1]) > 255:
            bad(n, "a fan value above 255")
        elif cmd == "G28" and extruded:
            bad(n, "it homes the axes after printing began: a hot nozzle would cross the part")
        elif cmd == "M83":
            relative_e = True
        elif cmd == "M84":
            ended = True
    if not extruded:
        bad(0, "it never extrudes: not a print")
    if len(probs) >= MAX_PROBLEMS:
        probs.append("... and more; the list stops here")
    return {"ok": not probs, "problems": probs, "facts": {k: round(v, 2) for k, v in f.items()},
            "material": (material or cfg.get("filament_type", "")).upper()}


def check(data: bytes, lim: dict) -> dict:
    """The whole check on the exact bytes of a .gcode.3mf: the package, then every line. Any error on broken or
    hostile bytes is a refusal, never a traceback."""
    try:
        pkg = package.read(data)
        return scan(package.lines(pkg["plate"]), lim, pkg["material"])
    except package.PackageError as e:
        return {"ok": False, "problems": [str(e)], "facts": {}, "material": ""}
    except Exception as e:  # noqa: BLE001  (fail closed)
        return {"ok": False, "problems": [f"the file can't be read by the check ({type(e).__name__})"], "facts": {},
                "material": ""}
