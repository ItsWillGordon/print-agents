"""The package reader: anything two zip readers could disagree about is refused, and nothing unpacks past its caps."""
import hashlib
import io
import struct
import time
import unittest
import warnings
import zipfile

import support  # noqa: F401
from support import samples, with_line

from pgate import limits, package, scan

LIM = {k: v[0] for k, v in limits.DEFAULTS.items()}
TEXT = samples.gcode()
GOOD = samples.package(TEXT)
HOT = with_line("M104 S275")
PLATE = "Metadata/plate_1.gcode"


def why(data: bytes) -> str:
    r = scan.check(data, LIM)
    assert not r["ok"], "the package passed"
    return " | ".join(r["problems"])


def raw_zip(items, comment=b"", extra=b"", entry_comment=b"") -> bytes:
    """A zip written entry by entry, so a test can add what make_samples never writes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, body in items:
            info = zipfile.ZipInfo(name, samples.STAMP)
            info.extra, info.comment = extra, entry_comment
            z.writestr(info, body, zipfile.ZIP_DEFLATED)
        z.comment = comment
    return buf.getvalue()


def entries(text=TEXT, **over) -> list:
    plate = text.encode()
    d = {PLATE: plate, PLATE + ".md5": hashlib.md5(plate).hexdigest().encode(),
         "Metadata/slice_info.config": samples.slice_info()}
    d.update(over)
    return list(d.items())


def with_plate(plate: bytes) -> bytes:
    return samples.package("", {PLATE: plate, PLATE + ".md5": hashlib.md5(plate).hexdigest().encode()})


class LayoutTests(unittest.TestCase):
    def test_the_sample_reads_and_a_hand_built_copy_reads_the_same(self):
        self.assertEqual(package.read(GOOD)["material"], "PETG")
        self.assertEqual(package.read(raw_zip(entries()))["plate"], TEXT.encode())

    def test_a_second_package_glued_on_either_side(self):
        """Some readers take the first archive in a file and some the last."""
        for name, data in (("the refused job in front", HOT + GOOD), ("the refused job behind", GOOD + HOT)):
            self.assertRegex(why(data), "in front of it|after its end record|not where its end record", name)

    def test_bytes_before_after_or_between(self):
        self.assertIn("does not start as a zip", why(b"junk" + GOOD))
        self.assertIn("after its end record", why(GOOD + b"\0"))
        first_len = 30 + len(PLATE) + struct.unpack_from("<I", GOOD, 18)[0]
        self.assertFalse(scan.check(GOOD[:first_len] + b"gap!" + GOOD[first_len:], LIM)["ok"])

    def test_no_comments_and_no_extra_fields(self):
        self.assertRegex(why(raw_zip(entries(), comment=b"note")), "comment")
        self.assertIn("extra field or a comment", why(raw_zip(entries(), entry_comment=b"note")))
        self.assertIn("extra field or a comment", why(raw_zip(entries(), extra=struct.pack("<HH4s", 0xCAFE, 4, b"data"))))

    def test_the_two_listings_of_an_entry_must_agree(self):
        for offset, fmt, value, what in ((22, "<I", 5, "unpacked size"), (18, "<I", 5, "packed size"),
                                         (14, "<I", 0xDEADBEEF, "checksum"), (8, "<H", 0, "method")):
            lying = bytearray(GOOD)
            struct.pack_into(fmt, lying, offset, value)          # a field of the first local header
            self.assertFalse(scan.check(bytes(lying), LIM)["ok"], what)
        lying = bytearray(GOOD)
        struct.pack_into("<I", lying, 14, 0xDEADBEEF)
        self.assertIn("disagree", why(bytes(lying)))

    def test_only_the_three_known_entry_names(self):
        for name in ("Metadata/plate_2.gcode", "extra/run.GCODE", "Metadata/plate_1.gcode ", "Metadata/plate_1.gcode.bak",
                     "metadata/plate_1.gcode", "3D/model.bin", "../up.txt", "/abs.txt", "a\nb.txt", "caf\u00e9.txt",
                     "Metadata/plate_1.gcode\x00.txt", "thumbnail.png"):
            self.assertRegex(why(raw_zip(entries() + [(name, b"G28\n")])), "does not accept|same name", repr(name))
        self.assertIn("same name", why(raw_zip([(PLATE, b"G28\n")] + entries())))

    def test_no_archive_inside_an_entry(self):
        self.assertIn("another archive", why(raw_zip(entries(**{"Metadata/slice_info.config": GOOD}))))
        self.assertIn("another archive", why(raw_zip(entries(**{"Metadata/slice_info.config": b"<config/>\n" + GOOD}))))
        self.assertIn("another archive", why(with_plate(b"; hello\n" + GOOD[:200].replace(b"\n", b" "))))

    def test_checksum_and_required_entries(self):
        self.assertIn(".md5 does not match", why(samples.package(TEXT, md5=b"0" * 32)))
        self.assertIn("has no Metadata/plate_1.gcode.md5", why(raw_zip([(PLATE, TEXT)])))
        self.assertIn("has no Metadata/plate_1.gcode", why(raw_zip([("Metadata/slice_info.config", b"<config/>")])))

    def test_not_a_package(self):
        for data in (b"", b"PK\x03\x04", b"not a zip at all", GOOD[:600]):
            self.assertFalse(scan.check(data, LIM)["ok"])


class BoundTests(unittest.TestCase):
    def timed(self, data: bytes, word: str, seconds: float = 5.0):
        t0 = time.monotonic()
        self.assertRegex(why(data), word)
        self.assertLess(time.monotonic() - t0, seconds)

    def test_an_entry_that_inflates_far_past_its_cap(self):
        """A few hundred kilobytes of packed zeros would unpack to hundreds of megabytes."""
        bomb = raw_zip(entries(**{"Metadata/slice_info.config": bytes(300 << 20)}))
        self.assertLess(len(bomb), 2 << 20)
        self.timed(bomb, "larger than this check reads")
        self.timed(samples.package("G1 X1 F600\n" * (7 << 20)), "larger than this check reads")
        self.timed(raw_zip(entries(**{PLATE + ".md5": b"0" * 4096})), "larger than this check reads")

    def test_a_size_field_that_lies_low(self):
        """The header says 100 bytes; the stream holds megabytes. The read is bounded either way."""
        bomb = bytearray(raw_zip(entries(**{"Metadata/slice_info.config": bytes(8 << 20)})))
        at = bytes(bomb).find(b"PK\x03\x04", 10 + bytes(bomb).find(b"plate_1.gcode.md5"))
        struct.pack_into("<I", bomb, at + 22, 100)
        cd = bytes(bomb).rfind(b"PK\x01\x02")
        struct.pack_into("<I", bomb, cd + 24, 100)
        self.timed(bytes(bomb), "can't be unpacked|more than it says")

    def test_a_single_enormous_line(self):
        self.timed(with_plate(TEXT.encode() + b"G1 X1 " + b"E1 " * (10 << 20)), "line longer than")

    def test_too_many_lines(self):
        self.timed(with_plate(TEXT.encode() + b"\n" * (package.MAX_LINES + 5)), "more than")

    def test_only_printable_text_and_line_feeds_in_the_plate(self):
        for raw in (b"\x00", "\u00e9".encode(), b"\x1b[2J", b"\xff\xfe", b"\t", b"\r\n"):
            self.assertIn("not plain text", why(with_plate(TEXT.encode() + raw)), raw)

    def test_a_carriage_return_cannot_hide_a_command(self):
        """One reader ends the comment at the CR and runs what follows; another reads it all as a comment."""
        hidden = TEXT.replace("; layer 50\n", "; layer 50\rM104 S300\n")
        self.assertIn("carriage return", why(with_plate(hidden.encode())))

    def test_no_doctype_or_entities_are_parsed(self):
        bomb = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
                b'<config><plate><filament type="&b;"/></plate></config>')
        self.assertIn("DOCTYPE", why(raw_zip(entries(**{"Metadata/slice_info.config": bomb}))))
        self.assertIn("not readable XML", why(raw_zip(entries(**{"Metadata/slice_info.config": b"<config><plate>"}))))


if __name__ == "__main__":
    unittest.main()
