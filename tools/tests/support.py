"""Shared setup for the tests: a private throwaway state folder, no network, and the sample generator."""
import atexit
import os
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="printgate-test-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
STATE = TMP / "state"
os.environ["PRINT_AGENTS_HOME"] = str(STATE)
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "examples"))


def _no_net(*a, **k):
    raise AssertionError("a test tried to open a network connection")


socket.socket.connect = _no_net
socket.create_connection = _no_net

import make_samples as samples  # noqa: E402
from pgate import ledger  # noqa: E402


class Clock:
    def __init__(self):
        self.t = time.time()                             # starts at the real time: the hook subprocess uses that

    def now(self):
        return self.t


def fresh_state() -> Clock:
    """An empty state folder and a clock the test moves by hand."""
    shutil.rmtree(STATE, ignore_errors=True)
    clock = Clock()
    ledger.NOW = clock.now
    return clock


def job(name: str, data: bytes) -> Path:
    p = TMP / "jobs" / name
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(data)
    return p


def with_line(line: str, **kw) -> bytes:
    """The sample cube with one extra line right after its start lines."""
    return samples.package(samples.gcode(extra_after_start=line, **kw))
