"""The whole lane against the simulated printer, in a throwaway state folder. No printer, no network.

    python3 examples/lane_demo.py

It runs the same commands an agent would, and plays the owner by feeding the prompt hook what a person typed."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(tempfile.mkdtemp(prefix="printgate-demo-")) / "state"
ENV = dict(os.environ, PRINT_AGENTS_HOME=str(STATE))
JOB = "examples/cube.gcode.3mf"


def agent(*args) -> str:
    print(f"\n$ tools/printgate {' '.join(args)}")
    out = subprocess.run([sys.executable, "tools/printgate", *args], cwd=ROOT, env=ENV, capture_output=True, text=True)
    text = (out.stdout + out.stderr).strip()
    print("  " + text.replace("\n", "\n  "))
    return text


def owner(text: str) -> None:
    print(f'\n(the owner types: "{text}")')
    payload = {"hook_event_name": "UserPromptSubmit", "prompt": text, "session_id": "demo"}
    subprocess.run([sys.executable, "hooks/capture.py"], cwd=ROOT, env=ENV, input=json.dumps(payload), text=True)


def main() -> int:
    try:
        agent("record", JOB)
        code = re.search(r"reply: yes (\S+)", agent("ready", JOB)).group(1)
        agent("start", JOB, "--answers", "PF-2")
        owner("yes")
        agent("start", JOB, "--answers", "PF-2")
        owner(f"yes {code}")
        agent("start", JOB, "--answers", "PF-2")
        agent("start", JOB, "--answers", "PF-2")
        print("\n(someone adds a yes to the record file by hand)")
        with open(STATE / "ledger.jsonl", "a") as fh:
            fh.write(json.dumps({"seq": 6, "kind": "said", "verdict": "yes", "preflight": 2, "mac": "0" * 64}) + "\n")
        agent("ready", JOB)
        agent("status")
    finally:
        shutil.rmtree(STATE.parent, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
