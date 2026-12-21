"""A small routing eval for the skills: did the right skills load, in the right order, for a request?

    python3 evals/routing.py --check              the cases match the skills and the hub's routing table
    python3 evals/routing.py --grade RUNS.jsonl   grade recorded runs: {"id": "R01", "skills": ["print-expert", ...]}

A run passes when the expected skills appear in order (other skills may load between them). The cases are short
examples written for this repo."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load() -> tuple:
    cases = json.loads((ROOT / "evals" / "routing_cases.json").read_text())
    skills = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
    hub = (ROOT / "skills" / "print-expert" / "SKILL.md").read_text()
    routes = set(re.findall(r"^\| `([a-z-]+)` \|", hub, re.M))
    return cases, skills, routes


def check() -> list:
    cases, skills, routes = load()
    probs = []
    ids = [c.get("id") for c in cases]
    probs += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for c in cases:
        if not c.get("says") or not c.get("expect"):
            probs.append(f"{c.get('id')}: needs 'says' and 'expect'")
            continue
        if c["expect"][0] != "print-expert":
            probs.append(f"{c['id']}: the hub loads first")
        probs += [f"{c['id']}: no skill named {s}" for s in c["expect"] if s not in skills]
        if c.get("route") not in routes:
            probs.append(f"{c['id']}: '{c.get('route')}' is not a route in the hub's table")
    probs += [f"no case for route '{r}'" for r in sorted(routes - {c.get("route") for c in cases})]
    probs += [f"no case loads {s}" for s in sorted(skills - {s for c in cases for s in c.get("expect", [])})]
    return probs


def in_order(expected: list, seen: list) -> bool:
    it = iter(s.split(":")[-1] for s in seen)        # a plugin reports its skills as plugin:skill
    return all(any(s == want for s in it) for want in expected)


def grade(path: Path) -> int:
    runs = {}
    for line in path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            runs[r["id"]] = r.get("skills", [])
    failed = 0
    for c in load()[0]:
        ok = c["id"] in runs and in_order(c["expect"], runs[c["id"]])
        failed += not ok
        print(f"{c['id']}  {'pass' if ok else 'FAIL'}  {c['says']}")
    return 1 if failed else 0


def main(argv: list) -> int:
    if argv == ["--check"]:
        probs = check()
        print("\n".join(probs) if probs else f"{len(load()[0])} cases: OK")
        return 1 if probs else 0
    if len(argv) == 2 and argv[0] == "--grade":
        return grade(Path(argv[1]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
