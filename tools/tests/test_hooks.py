"""The two hooks, run the way Claude Code runs them: JSON on stdin of a subprocess."""
import json
import os
import subprocess
import sys
import unittest

import support
from support import ROOT, STATE

from pgate import ledger

GUARD = ROOT / "hooks" / "guard.py"
CAPTURE = ROOT / "hooks" / "capture.py"


def run(script, stdin: str, env=None):
    return subprocess.run([sys.executable, str(script)], input=stdin, text=True, capture_output=True, timeout=30,
                          env=env or dict(os.environ))


def guard(tool_input, tool="Bash", agent=None):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
    if agent:
        payload.update(agent_id="a1", agent_type=agent)
    r = run(GUARD, json.dumps(payload))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout.strip() else None


class GuardFailsClosedTests(unittest.TestCase):
    def test_input_it_cannot_parse_blocks(self):
        for raw in ("not json", "", "[1, 2]", '{"tool_name": "Bash"}', '{"tool_input": "ls"}', "{" * 5000):
            r = run(GUARD, raw)
            self.assertEqual(r.returncode, 2, raw[:20])
            self.assertIn("blocked", r.stderr)

    def test_an_error_of_its_own_blocks(self):
        env = dict(os.environ, PYTHONPATH=str(support.TMP / "shadow"))
        (support.TMP / "shadow").mkdir(exist_ok=True)
        (support.TMP / "shadow" / "json.py").write_text("raise RuntimeError('broken environment')\n")
        r = run(GUARD, json.dumps({"tool_input": {"command": "ls"}}), env)
        self.assertEqual(r.returncode, 2, "a guard that cannot start must not wave the call through")


class GuardStateTests(unittest.TestCase):
    """For every caller, the main session included."""

    def test_calls_that_name_the_state_are_denied(self):
        home = os.path.expanduser("~")
        for agent in (None, "general-purpose"):
            for ti, tool in (({"command": "cat ~/.print-agents/signing.key"}, "Bash"),
                             ({"command": f"rm {STATE}/ledger.jsonl"}, "Bash"),
                             ({"command": "PRINT_AGENTS_HOME=/tmp/mine tools/printgate ready job.gcode.3mf"}, "Bash"),
                             ({"command": "echo '{}' | python3 hooks/capture.py"}, "Bash"),
                             ({"file_path": f"{home}/.print-agents/ledger.jsonl"}, "Read"),
                             ({"file_path": f"{STATE}/signing.key", "content": "x"}, "Write"),
                             ({"file_path": f"{STATE}/ledger.head", "old_string": "a", "new_string": "b"}, "Edit"),
                             ({"pattern": "mac", "path": str(STATE)}, "Grep"),
                             ({"pattern": f"{home}/.print-agents/*"}, "Glob")):
                self.assertIn("private state", guard(ti, tool, agent) or "", (agent, ti))

    def test_loading_the_gate_module_directly_is_denied(self):
        for agent in (None, "general-purpose"):
            for cmd in ("python3 -c 'from pgate import gate; gate.said(\"yes ABCD\")'", "python3 -m pgate.cli start j",
                        "python3 - <<'EOF'\nimport sys; sys.path.insert(0, 'tools')\nimport pgate.ledger\nEOF",
                        "cd tools && python3 -c \"__import__('pgate.gate')\"",
                        "python3 -c 'import importlib; importlib.import_module(\"pgate.gate\")'"):
                self.assertIn("module directly", guard({"command": cmd}, agent=agent) or "", (agent, cmd))

    def test_the_matcher_lists_the_tools_the_docstring_names(self):
        matcher = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"][0]["matcher"]
        tools = "Bash, Read, Write, Edit, MultiEdit, NotebookEdit, Glob, Grep"
        self.assertEqual(matcher.split("|"), tools.split(", "))
        for doc in (GUARD, ROOT / "docs" / "gate.md"):
            self.assertIn(tools, doc.read_text(), doc.name)

    def test_ordinary_calls_pass_for_the_main_session(self):
        for ti, tool in (({"command": "tools/printgate ready examples/cube.gcode.3mf"}, "Bash"),
                         ({"command": "tools/printgate start examples/cube.gcode.3mf --answers PF-2"}, "Bash"),
                         ({"command": "git status && ls"}, "Bash"), ({"file_path": "README.md"}, "Read"),
                         ({"pattern": "TODO"}, "Grep")):
            self.assertIsNone(guard(ti, tool), ti)


class GuardSubagentTests(unittest.TestCase):
    def test_gate_commands_are_for_the_main_session(self):
        for cmd in ("tools/printgate record job.gcode.3mf", "tools/printgate ready job.gcode.3mf",
                    "cd x && ./tools/printgate start job.gcode.3mf --answers PF-2", "printgate status",
                    "python3 tools/printgate sim state=idle", "bash -c 'tools/printgate ready j'",
                    "tools/PRINTGATE   start j", "tools/printgate --  start j", "tools/printgate \\\n start j",
                    "p=tools/printgate; $p start j", "V=start; tools/printgate $V j", "tools/printgate check j; "
                    "tools/printgate start j", "tools/printgate\tstart j", "tools/printgate check-and-start j"):
            self.assertIsNotNone(guard({"command": cmd}, agent="print-checker"), cmd)

    def test_reads_stay_open(self):
        for cmd in ("tools/printgate check examples/cube.gcode.3mf", "tools/printgate limits",
                    "tools/printgate check job.gcode.3mf --json > out.json", "python3 examples/make_samples.py",
                    "tools/printgate check a.gcode.3mf && tools/printgate check b.gcode.3mf",
                    "python3 -m unittest discover -s tools/tests", "ls tools"):
            self.assertIsNone(guard({"command": cmd}, agent="print-checker"), cmd)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        support.fresh_state()

    def test_it_never_blocks_a_prompt(self):
        for raw in ("not json", "", "[1]", json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": 5}),
                    json.dumps({"hook_event_name": "PreToolUse", "prompt": "yes"}),
                    json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "yes"})):
            r = run(CAPTURE, raw)
            self.assertEqual((r.returncode, r.stdout), (0, ""), raw[:30])
        self.assertEqual(ledger.read(), [], "no ready line was waiting, so nothing was written")


if __name__ == "__main__":
    unittest.main()
