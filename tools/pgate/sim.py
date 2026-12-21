"""A simulated printer. It is the only printer this repo can drive: no network, no device.

The gate reaches a printer through three calls and there is no fourth: status(), upload(name, data) and start(name).
Nothing here, or anywhere in the repo, can pause, stop, heat, move or change a setting. The simulator keeps its state
in a small file so separate commands see the same printer."""
from __future__ import annotations

import hashlib
import json

from . import paths

FRESH = {"state": "idle", "material": "PETG", "job": None, "files": {}, "starts": 0}
CALLS = ("status", "upload", "start")


def _load() -> dict:
    try:
        d = json.loads(paths.read_private(paths.sim_file(), 1 << 20) or b"null")
        if isinstance(d, dict) and isinstance(d.get("files"), dict) and d.get("state") in ("idle", "printing", "offline"):
            return {**FRESH, **d}
    except (OSError, ValueError, paths.StateError):
        pass
    return json.loads(json.dumps(FRESH))


def _save(d: dict) -> None:
    paths.write_private(paths.sim_file(), (json.dumps(d, indent=1) + "\n").encode())


def status() -> dict:
    d = _load()
    return {"state": d["state"], "material": d["material"], "job": d["job"], "starts": d["starts"]}


def upload(name: str, data: bytes) -> dict:
    d = _load()
    if d["state"] == "offline":
        return {"ok": False, "why": "offline"}
    d["files"] = {name: hashlib.sha256(data).hexdigest()}
    _save(d)
    return {"ok": True, "sha256": d["files"][name]}


def start(name: str) -> dict:
    d = _load()
    if d["state"] != "idle" or name not in d["files"]:
        return {"ok": False, "why": "busy" if d["state"] == "printing" else d["state"] if d["state"] != "idle"
                else "no such file"}
    d.update(state="printing", job=name, starts=d["starts"] + 1)
    _save(d)
    return {"ok": True, "job": name}


def set_state(**kv) -> dict:
    """For the demo and the tests: change what the simulated printer reports."""
    d = _load()
    for k, v in kv.items():
        if k not in ("state", "material") or not isinstance(v, str):
            raise ValueError(f"the simulator has no setting {k!r}")
        d[k] = v
    if d["state"] == "idle":
        d["job"] = None
    _save(d)
    return status()
