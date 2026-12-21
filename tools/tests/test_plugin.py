"""The plugin's own shape: manifests, skill and agent frontmatter, and every cross-reference in the docs."""
import json
import re
import subprocess
import sys
import unittest
import zipfile
import io

import support  # noqa: F401
from support import ROOT, samples

from pgate import cli

NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SKILLS = sorted(p.parent for p in (ROOT / "skills").glob("*/SKILL.md"))
AGENTS = sorted((ROOT / "agents").glob("*.md"))
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "skills").rglob("*.md")), *AGENTS]
COMMANDS = set(cli.parser()._subparsers._group_actions[0].choices)


def frontmatter(path) -> tuple:
    m = re.match(r"---\n(.*?)\n---\n(.*)", path.read_text(), re.S)
    assert m, f"{path}: no frontmatter"
    meta = {}
    for ln in m.group(1).splitlines():
        k, sep, v = ln.partition(": ")
        assert sep and re.fullmatch(r"[a-z-]+", k), f"{path}: {ln!r}"
        meta[k] = json.loads(v) if v.startswith('"') else v.strip()
    return meta, m.group(2)


class ManifestTests(unittest.TestCase):
    def test_plugin_and_marketplace(self):
        p = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        m = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        self.assertRegex(p["name"], NAME)
        self.assertFalse(p["name"].startswith(("claude-", "anthropic-", "cc-plugin-")))
        self.assertRegex(p["version"], r"\d+\.\d+\.\d+")
        self.assertEqual([x["name"] for x in m["plugins"]], [p["name"]])
        self.assertTrue(m["owner"]["name"])
        self.assertIn(f"/plugin install {p['name']}@{m['name']}", (ROOT / "README.md").read_text())

    def test_hooks_point_at_real_scripts(self):
        h = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(h), {"UserPromptSubmit", "PreToolUse"})
        for event in h.values():
            for entry in event:
                for hook in entry["hooks"]:
                    script = re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/(hooks/\w+\.py)", hook["command"]).group(1)
                    self.assertTrue((ROOT / script).is_file(), script)
        self.assertIn("Read", h["PreToolUse"][0]["matcher"])

    def test_example_config_loads_as_the_defaults(self):
        from pgate import limits
        ex = json.loads((ROOT / "printer.example.json").read_text())
        self.assertEqual(ex["limits"], {k: (v[0] if not isinstance(v[0], float) or v[0] % 1 else int(v[0]))
                                        for k, v in limits.DEFAULTS.items()})

    def test_committed_samples_are_what_the_script_makes(self):
        for name, make in samples.SAMPLES.items():
            want, have = make(), (ROOT / "examples" / name).read_bytes()
            for data in (want, have):
                self.assertLess(len(data), 20000)
            a, b = (zipfile.ZipFile(io.BytesIO(d)) for d in (want, have))
            self.assertEqual({n: a.read(n) for n in a.namelist()}, {n: b.read(n) for n in b.namelist()}, name)


class SkillTests(unittest.TestCase):
    def test_skills_meet_the_agent_skills_spec(self):
        self.assertEqual([d.name for d in SKILLS], ["print-check", "print-expert", "print-run"])
        for d in SKILLS:
            meta, body = frontmatter(d / "SKILL.md")
            self.assertEqual(set(meta), {"name", "description"}, d.name)
            self.assertEqual(meta["name"], d.name)
            self.assertRegex(meta["name"], NAME)
            self.assertTrue(0 < len(meta["description"]) <= 1024)
            self.assertLessEqual(len(body.splitlines()), 500)

    def test_agents(self):
        self.assertEqual([a.stem for a in AGENTS], ["print-checker", "print-scout"])
        for a in AGENTS:
            meta, body = frontmatter(a)
            self.assertEqual(meta["name"], a.stem)
            self.assertTrue(meta["description"] and body.strip())
        self.assertEqual(frontmatter(ROOT / "agents" / "print-scout.md")[0]["tools"], "WebSearch, WebFetch")


class CrossReferenceTests(unittest.TestCase):
    def test_relative_links_resolve(self):
        for f in DOCS:
            for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", f.read_text()):
                if not re.match(r"[a-z]+:", target):
                    self.assertTrue((f.parent / target).exists(), f"{f.relative_to(ROOT)} links to {target}")

    def test_named_skills_and_agents_exist(self):
        have = {d.name for d in SKILLS} | {a.stem for a in AGENTS} | {"print-agents"}
        for f in DOCS:
            for name in set(re.findall(r"(?<![\w/.-])print-[a-z]+(?![\w-])", f.read_text())):
                self.assertIn(name, have, f"{f.relative_to(ROOT)} names {name}")

    def test_named_commands_exist(self):
        for f in DOCS:
            for verb in set(re.findall(r"tools/printgate ([a-z]+)", f.read_text())):
                self.assertIn(verb, COMMANDS, f"{f.relative_to(ROOT)} names printgate {verb}")

    def test_routing_cases_match_the_skills(self):
        r = subprocess.run([sys.executable, str(ROOT / "evals" / "routing.py"), "--check"], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_the_rules_table_points_at_real_files_and_tests(self):
        rows = re.findall(r"^\| .*? \| \[`[^`]+`\]\(([^)]+)\) \| \[`([\w.]+)`\]\(([^)]+)\) \|$",
                          (ROOT / "docs" / "safety-rules.md").read_text(), re.M)
        self.assertGreater(len(rows), 40)
        for code, test, test_file in rows:
            self.assertTrue((ROOT / "docs" / code).is_file(), code)
            cls, _, fn = test.partition(".")
            src = (ROOT / "docs" / test_file).read_text()
            self.assertIn(f"class {cls}(", src, test)
            self.assertIn(f"def {fn}(", src, test)


if __name__ == "__main__":
    unittest.main()
