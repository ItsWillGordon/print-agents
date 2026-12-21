"""The limits a sliced file is held to.

Every value is marked with where it comes from. "maker" means the printer's maker publishes it. "example" means it is
a placeholder chosen so the scan has something to enforce: set your own in printer.json under "limits" before you
trust it with a machine. Nothing here is a tuned value for any particular printer or filament."""
from __future__ import annotations

import hashlib
import json

from . import paths

DEFAULTS = {
    # key: (value, source, meaning)
    "bed_x_mm": (250.0, "maker", "build volume X, 250 x 250 x 250 mm (check the maker's page; not verified here)"),
    "bed_y_mm": (250.0, "maker", "build volume Y (check the maker's page; not verified here)"),
    "max_z_mm": (250.0, "maker", "build volume Z; a move to exactly this height is allowed"),
    "materials": (["PETG"], "example", "filament types a file may be sliced for"),
    "nozzle_min_c": (210.0, "example", "no extrusion while the nozzle target is below this"),
    "nozzle_max_c": (260.0, "example", "no nozzle target above this"),
    "bed_max_c": (90.0, "example", "no bed target above this"),
    "flow_max_mm3_s": (15.0, "example", "volumetric flow, worked out on every move that pushes plastic"),
    "feed_max_mm_min": (30000.0, "example", "no F word above this"),
    "retract_max_mm": (3.0, "example", "net pull-back of filament in one run of moves"),
    "blob_max_mm": (1.0, "example", "filament pushed in one place, added up, beyond undoing a retraction"),
    "z_min_mm": (0.1, "example", "no move below this height once the print has started"),
    "travel_clear_mm": (0.25, "example", "a travel longer than travel_low_max_mm must be at least this high"),
    "travel_low_max_mm": (5.0, "example", "travel allowed below travel_clear_mm, added up between printed lines"),
    "filament_mm": (1.75, "example", "filament diameter used for the flow arithmetic"),
}
MAX_CONFIG = 65536


class ConfigError(Exception):
    pass


def load_config() -> dict:
    """printer.json from the state folder: {"limits": {...}}. No state folder or no file: {}. The folder and the file
    must be yours and closed to others: a config anyone could have written is refused, never read."""
    try:
        if not paths.exists():
            return {}
        raw = paths.read_private(paths.config_file(), MAX_CONFIG)
    except paths.StateError as e:
        raise ConfigError(str(e)) from None
    if raw is None:
        return {}
    try:
        cfg = json.loads(raw)
    except ValueError:
        raise ConfigError("printer.json can't be read as JSON") from None
    if not isinstance(cfg, dict):
        raise ConfigError("printer.json must hold one JSON object")
    return cfg


def load() -> dict:
    """The limits in force: the defaults with printer.json's "limits" over them. Bad values are an error, never
    silently ignored: a limit that fails to load must not fall back to something looser."""
    out = {k: v[0] for k, v in DEFAULTS.items()}
    over = load_config().get("limits", {})
    if not isinstance(over, dict):
        raise ConfigError('"limits" in printer.json must be an object')
    for k, v in over.items():
        if k not in DEFAULTS:
            raise ConfigError(f'unknown limit "{k}" in printer.json')
        if k == "materials":
            if not (isinstance(v, list) and v and all(isinstance(x, str) and x.isalnum() for x in v)):
                raise ConfigError('"materials" must be a list of plain names such as ["PETG"]')
            out[k] = [x.upper() for x in v]
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1e6:
                raise ConfigError(f'limit "{k}" must be a positive number')
            out[k] = float(v)
    if out["nozzle_min_c"] > out["nozzle_max_c"]:
        raise ConfigError("nozzle_min_c is above nozzle_max_c")
    return out


def fingerprint(lim: dict) -> str:
    """A short hash of the limits, stored in each slice record: a file checked under other limits is checked again."""
    return hashlib.sha256(json.dumps(lim, sort_keys=True).encode()).hexdigest()[:16]
