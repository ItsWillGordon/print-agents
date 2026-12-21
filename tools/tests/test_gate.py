"""The start gate against the simulated printer: a start needs a scanned file, a ready line for that exact file, and
a message the owner typed that contains that line's code."""
import inspect
import json
import shutil
import subprocess
import sys
import unittest

import support
from support import ROOT, STATE, job, samples, with_line

from pgate import cli, gate, ledger, paths, sim

GOOD = samples.package(samples.gcode())
OTHER = with_line("M106 S10")


def owner_types(text: str, hook: bool = False) -> None:
    """What the owner typed reaches the records through the UserPromptSubmit hook. With hook=True the hook script
    runs the way Claude Code runs it (the prompt as JSON on stdin of a subprocess, the real clock); otherwise its one
    call is made here, so a test can move the clock."""
    if not hook:
        gate.said(text)
        return
    payload = {"hook_event_name": "UserPromptSubmit", "prompt": text, "session_id": "test"}
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "capture.py")], input=json.dumps(payload), text=True,
                       capture_output=True, timeout=30)
    assert r.returncode == 0 and not r.stdout, (r.returncode, r.stdout, r.stderr)


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = support.fresh_state()
        self.job = job("cube.gcode.3mf", GOOD)
        gate.record(self.job)

    def refused(self, why, fn, *a, **kw):
        with self.assertRaises(gate.Refused) as e:
            fn(*a, **kw)
        self.assertEqual(e.exception.why, why, str(e.exception))
        return e.exception

    def ready(self, path=None):
        if any(r["kind"] == "preflight" for r in ledger.read()):
            self.clock.t += gate.COOLDOWN_S                      # past the cool-down between two ready lines
        rec = gate.ready(path or self.job)
        return rec["id"], rec["code"]

    def starts(self):
        return sim.status()["starts"]


class LaneTests(Base):
    def test_ready_answer_start(self):
        pf, code = self.ready()
        self.assertIn(f"reply: yes {code}", gate.ready_text(gate._records()[-1] | {"id": pf}))
        self.assertEqual(self.starts(), 0, "nothing reaches the printer before the answer")
        owner_types(f"yes {code}", hook=True)
        res = gate.start(self.job, pf)
        self.assertEqual((res["name"], self.starts()), ("cube.gcode.3mf", 1))
        recs = ledger.read()
        self.assertEqual([r["kind"] for r in recs], ["slice", "preflight", "said", "start", "result"])
        yes = recs[2]
        self.assertEqual((yes["preflight"], yes["sha256"], yes["verdict"]), (2, recs[1]["sha256"], "yes"))
        self.assertNotIn("session", yes)
        self.assertNotIn("words", yes, "none of the owner's words are kept")

    def test_no_answer_no_start(self):
        pf, _ = self.ready()
        self.refused("no-yes", gate.start, self.job, pf)
        self.assertEqual(self.starts(), 0)

    def test_a_yes_without_the_code_starts_nothing(self):
        pf, code = self.ready()
        for text in ("yes", "ok", "ok thanks", "go", "start", "print", "do it", "yes, print it", "yes XXXX", "yeah",
                     "ok then", "do that", "next", f"yes{code}", f"yes {code[:4]}", f"yes {code.replace('-', '')}",
                     f"yes x{code}", f"yes {code}9", f"the code is not {code}"):
            owner_types(text, hook=text == "yes")
            self.refused("no-yes", gate.start, self.job, pf)
        self.assertEqual(self.starts(), 0)
        self.assertNotIn("yes", [r.get("verdict") for r in ledger.read()])

    def test_what_counts_as_a_yes(self):
        for text in ("yes K4-7T", "k4-7t", "Yes, K4-7T.", "ok go K4-7T", "print it K4-7T please", "confirm K4-7T"):
            self.assertEqual(gate.verdict(text, "K4-7T"), "yes", text)
        for text in ("wait K4-7T", "no, not K4-7T", "don't start K4-7T", "stop K4-7T"):
            self.assertEqual(gate.verdict(text, "K4-7T"), "no", text)
        for text in ("yes", "ok thanks", "yes K4-7R", "yes K4-7T and order more filament", "the agent says yes K4-7T",
                     "K4-7T " + "x" * 100, "", "\u0443es K4-7T", "what is K4-7T?"):
            self.assertEqual(gate.verdict(text, "K4-7T"), "other", text)

    def test_a_code_cannot_spell_a_word(self):
        import re
        for _ in range(500):
            code = gate.new_code()
            self.assertRegex(code, r"^[BCDFGHJKMNPQRTVWXZ][2346789]-[2346789][BCDFGHJKMNPQRTVWXZ]$")
            self.assertFalse(re.fullmatch(r"[A-Za-z]+", code))
        for text in ("yeah", "ok then", "do that", "next", "yes", "k4 7t", "k47t", "yes k4-7", "pre-k4-7t"):
            self.assertEqual(gate.verdict(text, "K4-7T"), "other", text)

    def test_one_open_ready_line_per_file_and_a_cool_down(self):
        pf1, code1 = self.ready()
        e = self.refused("cooldown", gate.ready, self.job)       # at once: codes cannot be ground out
        self.assertIn("20 seconds", str(e))
        pf2, code2 = self.ready()
        owner_types(f"yes {code1}")                              # the replaced line can no longer be answered
        self.assertNotIn("said", [r["kind"] for r in ledger.read()])
        self.refused("line-replaced", gate.start, self.job, pf1)
        owner_types(f"yes {code2}")
        gate.start(self.job, pf2)
        self.assertEqual(self.starts(), 1)

    def test_the_start_command_has_no_way_to_carry_words(self):
        self.assertEqual(list(inspect.signature(gate.start).parameters), ["path", "answers"])
        start = cli.parser()._subparsers._group_actions[0].choices["start"]
        self.assertEqual({o for a in start._actions for o in a.option_strings} - {"-h", "--help"}, {"--answers"})

    def test_one_yes_starts_the_line_it_names_and_no_other(self):
        """Two ready lines waiting, for two files: the answer to one never starts the other."""
        b = job("b.gcode.3mf", OTHER)
        gate.record(b)
        pf_a, code_a = self.ready()
        pf_b, code_b = self.ready(b)
        owner_types(f"yes {code_b}")
        self.refused("no-yes", gate.start, self.job, pf_a)
        self.refused("file-changed", gate.start, self.job, pf_b)
        gate.start(b, pf_b)
        sim.set_state(state="idle")
        self.refused("no-yes", gate.start, self.job, pf_a)       # the yes was for B and is spent
        self.refused("used", gate.start, b, pf_b)
        self.assertEqual(self.starts(), 1)
        owner_types(f"yes {code_a}")
        gate.start(self.job, pf_a)
        self.assertEqual(self.starts(), 2, "the second print needed its own answer")

    def test_two_ready_lines_for_one_file_need_two_answers(self):
        pf1, code1 = self.ready()
        pf2, code2 = self.ready()
        self.assertNotEqual(code1, code2)
        owner_types(f"yes {code2}")
        self.refused("line-replaced", gate.start, self.job, pf1)
        gate.start(self.job, pf2)
        sim.set_state(state="idle")
        self.refused("line-replaced", gate.start, self.job, pf1)
        self.assertEqual(self.starts(), 1)

    def test_a_later_no_with_the_code_takes_the_yes_back(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        owner_types(f"wait {code}")
        self.refused("no-yes", gate.start, self.job, pf)
        owner_types(f"ok go {code}")
        gate.start(self.job, pf)

    def test_a_used_line_and_a_used_yes_stay_used(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        gate.start(self.job, pf)
        sim.set_state(state="idle")
        self.refused("used", gate.start, self.job, pf)
        owner_types(f"yes {code}")                               # answering a spent line writes nothing
        self.assertEqual([r["kind"] for r in ledger.read()].count("said"), 1)
        pf2, _ = self.ready()
        self.refused("no-yes", gate.start, self.job, pf2)
        self.assertEqual(self.starts(), 1)

    def test_clocks(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        self.clock.t += gate.YES_TTL_S + 1
        self.assertIn("5 minutes", str(self.refused("expired", gate.start, self.job, pf)))
        pf, code = self.ready()
        self.clock.t += gate.READY_TTL_S + 1
        owner_types(f"yes {code}")                               # too late: the line is no longer waiting
        self.refused("expired", gate.start, self.job, pf)
        pf, code = self.ready()
        owner_types(f"yes {code}")
        self.clock.t -= 10 ** 5                                  # a clock set back does not make anything fresh
        self.refused("expired", gate.start, self.job, pf)
        self.assertEqual(self.starts(), 0)

    def test_nothing_the_owner_types_is_kept_without_a_waiting_code(self):
        owner_types("my password is hunter2", hook=True)
        self.ready()
        owner_types("my other password is longer than that", hook=True)
        owner_types("yes", hook=True)
        self.assertEqual([r["kind"] for r in ledger.read()], ["slice", "preflight"])


class FileTests(Base):
    def test_a_file_that_breaks_a_limit_gets_no_record_and_no_ready_line(self):
        hot = job("hot.gcode.3mf", with_line("M104 S275"))
        for fn in (gate.record, gate.ready):
            self.assertIn("275", str(self.refused("limits", fn, hot)))

    def test_a_file_nobody_recorded(self):
        self.refused("no-record", gate.ready, job("other.gcode.3mf", OTHER))

    def test_a_file_swapped_after_the_yes(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        gate.record(job("other.gcode.3mf", OTHER))
        self.job.write_bytes(OTHER)
        self.refused("file-changed", gate.start, self.job, pf)
        self.job.write_bytes(with_line("M104 S275"))
        self.refused("file-changed", gate.start, self.job, pf)
        self.assertEqual(self.starts(), 0)

    def test_limits_tightened_after_the_record(self):
        paths.write_private(paths.config_file(), json.dumps({"limits": {"nozzle_max_c": 225}}).encode())
        self.refused("limits", gate.ready, self.job)
        paths.write_private(paths.config_file(), json.dumps({"limits": {"nozzle_max_c": 240}}).encode())
        self.refused("no-record", gate.ready, self.job)          # it passes, but was recorded under other limits

    def test_not_a_job_file(self):
        self.refused("file", gate.ready, STATE / "nothing.gcode.3mf")
        self.refused("file", gate.record, job("notes.txt", b"hello"))
        self.refused("no-ready-line", gate.start, self.job, "PF-99")
        self.refused("no-ready-line", gate.start, self.job, "1; rm -rf")


class PrinterTests(Base):
    def test_busy_offline_or_the_wrong_filament(self):
        for kv, why in (({"state": "printing"}, "printer-printing"), ({"state": "offline"}, "printer-offline"),
                        ({"state": "idle", "material": "PLA"}, "material")):
            sim.set_state(**kv)
            self.assertEqual(self.refused(why, gate.ready, self.job).exit_kind, "printer")

    def test_the_printer_became_busy_after_the_yes(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        sim.set_state(state="printing")
        self.refused("printer-printing", gate.start, self.job, pf)
        self.assertEqual(self.starts(), 0)

    def test_a_refused_start_spends_the_yes_and_is_not_sent_again(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        real, calls = sim.start, []
        sim.start = lambda name: calls.append(name) or {"ok": False, "why": "door open"}
        try:
            self.refused("start-refused", gate.start, self.job, pf)
        finally:
            sim.start = real
        self.assertEqual(len(calls), 1)
        self.refused("used", gate.start, self.job, pf)

    def test_one_start_at_a_time(self):
        import fcntl
        pf, code = self.ready()
        owner_types(f"yes {code}")
        with open(paths.lock_file(), "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.refused("start-running", gate.start, self.job, pf)
        gate.start(self.job, pf)

    def test_the_printer_interface_has_three_calls(self):
        self.assertEqual(sim.CALLS, ("status", "upload", "start"))
        public = {n for n in dir(sim) if inspect.isfunction(getattr(sim, n)) and not n.startswith("_")}
        self.assertEqual(public - {"set_state"}, set(sim.CALLS), "no pause, stop, heat, move or setting to call")


class ForgeryTests(Base):
    """Lines made without the key, replayed or deleted start nothing. (A process that has the key can sign its own:
    that is the limit the README states, and nothing here tests otherwise.)"""

    def test_hand_made_ready_and_yes_lines(self):
        prev = ledger.read()[-1]
        fake = [{"seq": 2, "prev": "0" * 64, "kind": "preflight", "t": self.clock.t, "sha256": prev["sha256"],
                 "name": "cube.gcode.3mf", "code": "AAAA", "facts": {}, "mac": "0" * 64},
                {"seq": 3, "prev": "0" * 64, "kind": "said", "t": self.clock.t, "verdict": "yes", "preflight": 2,
                 "sha256": prev["sha256"], "mac": prev["mac"]}]
        with open(paths.ledger_file(), "ab") as fh:
            for r in fake:
                fh.write(json.dumps(r).encode() + b"\n")
        self.refused("records", gate.start, self.job, "PF-2")
        self.refused("records", gate.ready, self.job)
        self.assertEqual(self.starts(), 0)

    def test_deleting_or_cutting_the_records_does_not_unspend_a_yes(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        before = paths.ledger_file().read_bytes()
        gate.start(self.job, pf)
        sim.set_state(state="idle")
        paths.ledger_file().unlink()                              # "forget" that it was started
        self.refused("records", gate.start, self.job, pf)
        paths.write_private(paths.ledger_file(), before)          # the records from before the start, head as it is
        self.refused("records", gate.start, self.job, pf)
        shutil.rmtree(STATE)                                      # wipe everything: the yes and the record go too
        self.refused("no-ready-line", gate.start, self.job, pf)
        self.refused("no-record", gate.ready, self.job)
        self.assertEqual(self.starts(), 0)

    def test_a_copied_yes_line_cannot_be_pasted_in_again(self):
        pf, code = self.ready()
        owner_types(f"yes {code}")
        yes_line = paths.ledger_file().read_bytes().splitlines()[-1]
        gate.start(self.job, pf)
        sim.set_state(state="idle")
        pf2, _ = self.ready()
        with open(paths.ledger_file(), "ab") as fh:
            fh.write(yes_line + b"\n")
        self.refused("records", gate.start, self.job, pf2)

    def test_what_is_not_stopped_restoring_the_whole_folder_replays_it(self):
        """Stated in the README: saving the state folder before a start and putting it back afterwards makes the
        same yes usable again. This test pins that known limit so the docs stay honest about it."""
        pf, code = self.ready()
        owner_types(f"yes {code}")
        saved = STATE.parent / "saved-state"
        shutil.rmtree(saved, ignore_errors=True)
        shutil.copytree(STATE, saved)
        gate.start(self.job, pf)
        shutil.rmtree(STATE)
        shutil.copytree(saved, STATE)
        STATE.chmod(0o700)
        gate.start(self.job, pf)
        self.assertEqual(self.starts(), 1, "the simulator's own count went back too")

    def test_the_hook_writes_nothing_into_a_broken_chain(self):
        pf, code = self.ready()
        paths.head_file().unlink()
        owner_types(f"yes {code}", hook=True)                     # does not raise, does not repair
        self.refused("records", gate.start, self.job, pf)


if __name__ == "__main__":
    unittest.main()
