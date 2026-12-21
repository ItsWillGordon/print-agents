#!/usr/bin/env python3
"""UserPromptSubmit hook: record which ready line the owner's message answers.

Claude Code runs this when a person submits a prompt, with the prompt as JSON on stdin. If the message contains the
code of a ready line that is still waiting, one signed record is written: which line, which file hash, yes or no.
A message without a waiting code writes nothing, and none of the owner's words are stored.

This is where an answer is meant to come from. It is not the only place one can come from: any process running as the
same user can run this script with a message of its own, or sign a record directly. The guard hook refuses the plain
ways of doing that; it does not make it impossible.
This hook never blocks a prompt. If it fails, no answer is recorded and the start is refused later."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "tools"))


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read(1 << 20))
        if payload.get("hook_event_name") != "UserPromptSubmit" or not isinstance(payload.get("prompt"), str):
            return 0
        from pgate import gate
        gate.said(payload["prompt"])
    except BaseException:  # noqa: BLE001
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
