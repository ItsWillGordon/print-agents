"""The signed record chain: a line typed by hand, removed, reordered or replayed does not verify."""
import json
import os
import shutil
import unittest

import support
from support import STATE

from pgate import ledger, paths


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.clock = support.fresh_state()
        for n in range(3):
            ledger.append("slice", sha256=f"{n}" * 64, name=f"job{n}")

    def lines(self):
        return paths.ledger_file().read_bytes().splitlines()

    def write(self, lines):
        paths.ledger_file().write_bytes(b"\n".join(lines) + b"\n")

    def broken(self, word):
        with self.assertRaises(ledger.LedgerError) as e:
            ledger.read()
        self.assertIn(word, str(e.exception))
        with self.assertRaises(ledger.LedgerError):
            ledger.append("slice", sha256="f" * 64, name="after")

    def test_reads_back_in_order_and_files_are_private(self):
        recs = ledger.read()
        self.assertEqual([r["seq"] for r in recs], [1, 2, 3])
        for f in (paths.key_file(), paths.ledger_file(), paths.head_file()):
            self.assertEqual(f.stat().st_mode & 0o077, 0, f.name)
        self.assertEqual(STATE.stat().st_mode & 0o077, 0)

    def test_a_line_typed_by_hand(self):
        forged = {"seq": 4, "prev": "0" * 64, "kind": "said", "t": self.clock.t, "verdict": "yes", "mac": "0" * 64}
        self.write(self.lines() + [json.dumps(forged).encode()])
        self.broken("signature")

    def test_a_signed_line_changed(self):
        ls = self.lines()
        ls[1] = ls[1].replace(b"job1", b"jobX")
        self.write(ls)
        self.broken("signature")

    def test_a_line_removed_from_the_middle_or_the_end(self):
        ls = self.lines()
        self.write([ls[0], ls[2]])
        self.broken("out of order")
        self.write(ls[:2])
        self.broken("does not match its head")
        self.write(ls)
        self.assertEqual(len(ledger.read()), 3)

    def test_a_line_replayed(self):
        ls = self.lines()
        self.write(ls + [ls[2]])
        self.broken("out of order")

    def test_the_record_file_deleted(self):
        paths.ledger_file().unlink()
        self.broken("chain is missing")
        paths.head_file().unlink()
        self.broken("chain is missing")

    def test_the_head_deleted_or_forged(self):
        head = paths.head_file().read_text()
        paths.head_file().unlink()
        self.broken("chain is missing")
        paths.head_file().write_text(json.dumps({**json.loads(head), "seq": 2}))
        self.broken("head")

    def test_the_key_deleted(self):
        paths.key_file().unlink()
        self.broken("signing key")

    def test_everything_deleted_is_an_empty_start_not_a_reset_of_what_was_spent(self):
        shutil.rmtree(STATE)
        self.assertEqual(ledger.read(), [], "nothing is recorded, so nothing can be started from it")

    def test_a_key_others_can_read_is_refused(self):
        os.chmod(paths.key_file(), 0o644)
        self.broken("closed to others")
        os.chmod(paths.key_file(), 0o600)
        self.assertEqual(len(ledger.read()), 3)

    def test_an_old_copy_of_the_records_with_the_current_head(self):
        old = self.lines()
        ledger.append("slice", sha256="a" * 64, name="newer")
        self.write(old)
        self.broken("does not match its head")

    def test_a_crash_between_the_record_and_the_head_is_tolerated(self):
        head = paths.head_file().read_bytes()
        ledger.append("slice", sha256="b" * 64, name="one more")
        paths.head_file().write_bytes(head)                  # the head from before the last append
        self.assertEqual(len(ledger.read()), 4)
        ledger.append("slice", sha256="c" * 64, name="and on")
        self.assertEqual(len(ledger.read()), 5)

    def test_a_state_folder_others_can_enter_is_refused(self):
        os.chmod(STATE, 0o755)
        self.broken("closed to others")
        os.chmod(STATE, 0o700)

    def test_record_files_that_are_links_are_not_followed(self):
        for f in (paths.ledger_file(), paths.head_file(), paths.key_file()):
            moved = f.with_suffix(".moved")
            os.rename(f, moved)
            os.symlink(moved, f)
            self.broken("link")
            os.unlink(f)
            os.rename(moved, f)
        self.assertEqual(len(ledger.read()), 3)


if __name__ == "__main__":
    unittest.main()
