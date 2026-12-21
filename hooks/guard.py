#!/usr/bin/env python3
"""PreToolUse hook: a seatbelt between agents and the gate.

Registered for these tool names: Bash, Read, Write, Edit, MultiEdit, NotebookEdit, Glob, Grep. Other tools are not
seen by it. It reads the text of a call and denies:
  - for every caller, main session included: a call that names the gate's state folder, its key or record files, the
    environment variable that moves them, or the hook that records the owner's answer; and a command that loads the
    gate's Python module itself instead of running the tool;
  - for a subagent: every use of the tool except `printgate check` and `printgate limits`, written plainly.
It fails closed: input it cannot parse, or any error of its own, blocks the call (exit 2).

What it is not: a sandbox. It matches text. A name assembled at run time, a script written to disk and then run, or a
renamed copy of the tool gets past it. It keeps honest mistakes and instructions planted in a page or a file away
from the records; it does not stop an agent that sets out to forge them."""
import sys

try:                                 # even a broken Python environment must block, not wave the call through
    import json
    import os
    import pwd
    import re
except Exception as e:  # noqa: BLE001
    print(f"print-agents guard: blocked, it could not start ({type(e).__name__})", file=sys.stderr)
    sys.exit(2)

STATE_ENV = "PRINT_AGENTS_HOME"
STATE_NAMES = (".print-agents", "signing.key", "ledger.jsonl", "ledger.head", "ledger.lock", STATE_ENV, "capture.py")
MODULE = re.compile(r"\b(?:import|from)\s+pgate\b|-m\s+pgate\b|__import__|import_module|\bpgate\.(?:gate|ledger|cli)\b",
                    re.I)
TOOL = re.compile(r"printgate", re.I)
READS = re.compile(r"printgate (?:check|limits)(?= |$)")
FIELDS = ("command", "file_path", "path", "pattern", "notebook_path", "glob")


def state_paths() -> list:
    out = [os.path.join(pwd.getpwuid(os.getuid()).pw_dir, ".print-agents")]
    v = os.environ.get(STATE_ENV, "").strip()
    if v:
        out += [v, os.path.realpath(v)]
    return out


def judge(payload: dict):
    """None when the call may run, else the reason it may not."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        raise ValueError("no tool_input")
    text = "\n".join(str(tool_input[k]) for k in FIELDS if k in tool_input) or json.dumps(tool_input)
    text = text.replace("\\\n", " ")                     # a backslash line break is a space to the shell
    low = text.lower()
    for name in list(STATE_NAMES) + state_paths():
        if name.lower() in low:
            return "it names the gate's private state or the hook that records the owner's answer"
    if "pgate" in low and MODULE.search(text):
        return "it loads the gate's module directly instead of running the tool"
    if payload.get("agent_id") and payload.get("tool_name", "Bash") == "Bash":
        for m in TOOL.finditer(text):
            if not READS.match(text, m.start()):
                return "a subagent may run only `printgate check` and `printgate limits`, written plainly"
    return None


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read(4 << 20))
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
        why = judge(payload)
    except Exception as e:  # noqa: BLE001
        print(f"print-agents guard: blocked, it could not judge this call ({type(e).__name__})", file=sys.stderr)
        return 2
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"Blocked by the print-agents guard: {why}. If you were only reading about "
                                        "it, say what you need instead; otherwise stop and report this."}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
