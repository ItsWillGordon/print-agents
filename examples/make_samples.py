"""Make the sample jobs: a 20 mm cube as a sliced .gcode.3mf, and the same cube with one line that breaks a limit.

    python3 examples/make_samples.py

Everything in the samples is written here: the toolpath (two square walls and a few fill lines per layer), the start
and end lines, the settings block and the package around them. No slicer and no printer profile was used, so the
G-code is a plain dialect made for the limit scan, not something to send to a machine. The tests build their broken
and hostile packages from the same functions."""
from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAMP = (2026, 1, 1, 0, 0, 0)    # a fixed time on every entry, so the samples do not change from run to run
SIZE, LAYER, WIDTH, LAYERS = 20.0, 0.2, 0.45, 100
E_PER_MM = WIDTH * LAYER / (3.141592653589793 * (1.75 / 2) ** 2)
SETTINGS = {"filament_type": "PETG", "nozzle_temperature": "230", "bed_temperature": "70", "nozzle_diameter": "0.4",
            "printer_model": "Anycubic Kobra S1", "layer_height": "0.2"}


def gcode(nozzle: int = 230, bed: int = 70, extra_after_start: str = "", settings: dict | None = None) -> str:
    """The cube's G-code as text."""
    out = ["; sample job made by examples/make_samples.py", "; a 20 mm cube, 100 layers of 0.2 mm",
           f"M140 S{bed}", f"M104 S{nozzle}", "G28", f"M190 S{bed}", f"M109 S{nozzle}", "G21", "G90", "M83", "G92 E0",
           "M106 S0", "G1 Z0.3 F600", "G1 X20 Y5 F9000", "G1 X120 Y5 E3.74 F1500 ; a line to prime the nozzle"]
    if extra_after_start:
        out.append(extra_after_start)

    def line(x, y):
        nonlocal px, py
        dist = abs(x - px) + abs(y - py)
        out.append(f"G1 X{x:.3f} Y{y:.3f} E{dist * E_PER_MM:.5f} F1800")
        px, py = x, y

    x0 = y0 = 125.0 - SIZE / 2
    for n in range(LAYERS):
        z = LAYER * (n + 1)
        out += [f"; layer {n + 1}", "G1 E-0.8 F2400", f"G1 Z{z + 0.4:.2f} F600"]
        for inset in (0.0, WIDTH):
            a, b = x0 + inset, x0 + SIZE - inset
            out += [f"G1 X{a:.3f} Y{a:.3f} F9000"]
            if inset == 0.0:
                out += [f"G1 Z{z:.2f} F600", "G1 E0.8 F2400"]
            px, py = a, a
            for x, y in ((b, a), (b, b), (a, b), (a, a)):
                line(x, y)
        a, b = x0 + 2 * WIDTH, x0 + SIZE - 2 * WIDTH
        for k in range(8):                               # a sparse fill: eight straight lines
            y = a + (b - a) * k / 7
            out.append(f"G1 X{a if k % 2 == 0 else b:.3f} Y{y:.3f} F9000")
            px, py = (a if k % 2 == 0 else b), y
            line(b if k % 2 == 0 else a, y)
        if n == 0:
            out.append("M106 S128")
    out += ["; end", "G1 E-0.8 F2400", f"G1 Z{LAYER * LAYERS + 10:.2f} F600", "G1 X10 Y240 F9000", "M104 S0", "M140 S0",
            "M107", "M84", "; CONFIG_BLOCK_START"]
    out += [f"; {k} = {v}" for k, v in (settings or SETTINGS).items()]
    out += ["; CONFIG_BLOCK_END", ""]
    return "\n".join(out)


def slice_info(material: str = "PETG") -> bytes:
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<config>\n <plate>\n  <metadata key="index" value="1"/>\n'
            f'  <filament id="1" type="{material}" color="#808080"/>\n </plate>\n</config>\n').encode()


def package(text: str, entries: dict | None = None, md5: bytes | None = None, material: str = "PETG") -> bytes:
    """The .gcode.3mf bytes for a plate's G-code text. `entries` adds or replaces zip entries {name: bytes};
    `md5` replaces the checksum (to make a package whose G-code was changed after slicing)."""
    plate = text.encode()
    items = {"Metadata/plate_1.gcode": plate,
             "Metadata/plate_1.gcode.md5": md5 if md5 is not None else hashlib.md5(plate).hexdigest().encode(),
             "Metadata/slice_info.config": slice_info(material)}
    items.update(entries or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in items.items():
            z.writestr(zipfile.ZipInfo(name, STAMP), body, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


SAMPLES = {
    "cube.gcode.3mf": lambda: package(gcode()),
    "cube-too-hot.gcode.3mf": lambda: package(gcode(extra_after_start="M104 S275")),
}


def main() -> int:
    for name, make in SAMPLES.items():
        data = make()
        (HERE / name).write_bytes(data)
        print(f"wrote examples/{name} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
