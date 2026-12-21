"""The limit scan: the sample cube passes; one changed line or value per case is refused by name."""
import contextlib
import io
import json
import os
import shutil
import unittest

import support
from support import samples, with_line

from pgate import cli, ledger, limits, paths, scan

LIM = {k: v[0] for k, v in limits.DEFAULTS.items()}


def problems(data: bytes, lim=None) -> str:
    return " | ".join(scan.check(data, lim or LIM)["problems"])


class ScanTests(unittest.TestCase):
    def test_the_sample_cube_passes(self):
        r = scan.check(samples.package(samples.gcode()), LIM)
        self.assertEqual(r["problems"], [])
        self.assertEqual((r["facts"]["nozzle_max"], r["facts"]["bed_max"], r["material"]), (230.0, 70.0, "PETG"))
        self.assertLess(r["facts"]["flow_max"], 3.0)

    def test_nozzle_above_the_maximum(self):
        self.assertIn("nozzle 275 C: above 260 C", problems(with_line("M104 S275")))
        self.assertIn("nozzle 261 C", problems(with_line("M109 S261")))
        self.assertEqual(problems(with_line("M104 S260")), "")
        self.assertIn("settings ask for nozzle 300 C", problems(samples.package(samples.gcode(
            settings={**samples.SETTINGS, "nozzle_temperature": "300"}))))

    def test_bed_above_the_maximum(self):
        self.assertIn("bed 95 C: above 90 C", problems(with_line("M140 S95")))
        self.assertIn("bed 91 C", problems(with_line("M190 S91")))

    def test_extruding_below_the_nozzle_minimum(self):
        self.assertIn("nozzle set to 180 C: below 210 C", problems(samples.package(samples.gcode(nozzle=180))))
        self.assertEqual(problems(samples.package(samples.gcode(nozzle=210))), "")

    def test_material_must_be_on_the_list(self):
        pla = samples.package(samples.gcode(settings={**samples.SETTINGS, "filament_type": "PLA"}), material="PLA")
        self.assertIn("sliced for PLA", problems(pla))
        self.assertIn("sliced for ABS", problems(samples.package(samples.gcode(), material="ABS")), "slice_info counts")
        self.assertEqual(problems(pla, {**LIM, "nozzle_min_c": 180.0, "materials": ["PLA", "PETG"]}), "")

    def test_flow_is_worked_out_on_every_move_that_pushes_plastic(self):
        self.assertIn("mm3/s: above 15 mm3/s", problems(with_line("G1 X160 Y5 E40 F6000")))
        self.assertIn("mm3/s: above 15 mm3/s", problems(with_line("G1 X120.9 Y5 E50 F6000")), "a move under 1 mm")
        self.assertIn("mm3/s: above 15 mm3/s", problems(with_line("G1 Z0.5 E50 F600")), "a Z-only move")
        self.assertIn("mm3/s: above 15 mm3/s", problems(with_line("G1 X121 Y5 Z5 E9 F6000")), "a diagonal move")

    def test_filament_pushed_without_moving(self):
        self.assertIn("pushes 100 mm of filament without moving", problems(with_line("G1 E100 F30000")))
        self.assertIn("without moving", problems(with_line("G1 E-0.8 F2400\nG1 E2 F2400")), "beyond the pull-back")
        self.assertEqual(problems(with_line("G1 E-0.8 F2400\nG1 E0.8 F2400")), "", "undoing a retraction is fine")
        self.assertEqual(problems(with_line("G1 E1 F300")), "")
        self.assertIn("without moving sideways", problems(with_line("\n".join(["G1 E1 F300"] * 50))), "added up")
        self.assertIn("without moving sideways", problems(with_line("G1 E0.6 F300\nG1 Z1 E0.6 F300")), "Z moves too")
        self.assertIn("mm3/s: above 15 mm3/s", problems(with_line("G1 E1 F30000")), "an E-only push has a flow too")

    def test_e_values_need_relative_mode_first(self):
        text = samples.gcode()
        self.assertIn("an E value before M83", problems(samples.package(text.replace("M83\n", "", 1))))
        self.assertNotEqual(problems(samples.package(text.replace("M83\n", "M82\n", 1))), "", "M82 is not accepted")

    def test_no_long_travel_close_to_the_plate(self):
        self.assertIn("a travel of 223.6 mm with the nozzle below 0.25 mm", problems(with_line("G1 Z0.2 F600\nG1 X20 Y205 F9000")))
        self.assertIn("could drag across", problems(samples.package(samples.gcode().replace("G1 Z0.3 F600\n", "", 1))),
                      "a travel before any height was set")
        self.assertEqual(problems(with_line("G1 Z0.2 F600\nG1 X124 Y5 F9000")), "", "a short hop is allowed")
        hops = "\n".join(f"G1 X{120 - 5 * k} Y5 F9000" for k in range(1, 21))
        self.assertIn("with the nozzle below 0.25 mm", problems(with_line("G1 Z0.2 F600\n" + hops)), "hops add up")
        early = samples.gcode().replace("G1 Z0.3 F600\n", "G1 Z0 F600\n" + "\n".join(
            f"G1 X{5 * k} Y5 F9000" for k in range(1, 41)) + "\nG1 Z0.3 F600\n", 1)
        self.assertIn("with the nozzle below 0.25 mm", problems(samples.package(early)), "before the first extrusion")
        self.assertEqual(problems(with_line("G1 Z0.25 F600\nG1 X20 Y205 F9000")), "", "at the clearance height")

    def test_feed_rate_cap(self):
        self.assertIn("feed rate F999999", problems(with_line("G1 X30 Y30 F999999")))
        self.assertIn("feed rate F0", problems(with_line("G1 X30 Y30 F0")))
        self.assertEqual(problems(with_line("G1 X30 Y30 F30000")), "")

    def test_moves_stay_inside_the_machine_and_the_top_is_inclusive(self):
        self.assertIn("Z251 is outside the machine", problems(with_line("G1 Z251 F600")))
        self.assertIn("Z250.001 is outside", problems(with_line("G1 Z250.001 F600")))
        self.assertEqual(problems(with_line("G1 Z250 F600")), "")
        self.assertIn("X250.5 is outside", problems(with_line("G1 X250.5 Y5 F9000")))
        self.assertIn("Y-1 is outside", problems(with_line("G1 X5 Y-1 F9000")))

    def test_no_move_into_the_plate(self):
        self.assertIn("Z0.05 is below 0.1 mm: into the plate", problems(with_line("G1 Z0.05 F600")))

    def test_retraction_is_added_up_across_moves(self):
        self.assertIn("a retraction of 3.5 mm", problems(with_line("G1 E-2 F2400\nG1 E-1.5 F2400\nG1 E3.5 F2400")))
        self.assertEqual(problems(with_line("G1 E-3 F2400\nG1 E3 F2400")), "")

    def test_machine_setting_commands_are_refused(self):
        for line in ("M92 E400", "M220 S150", "M221 S110", "M500", "M906 E800", "M851 Z-1.2", "M203 X900",
                     "SAVE_CONFIG", "SET_PRESSURE_ADVANCE ADVANCE=0.5", "M900 K9"):
            self.assertIn("machine-setting command", problems(with_line(line)), line)

    def test_anything_not_on_the_allowlist_is_refused(self):
        for line in ("M999", "G2 X1 Y1 I1 J1", "G1 X1e3", "G1  X1", "G1 X1 X2 F600", "M104 S230 T1", "M82", "G91",
                     "g1 x10", "M106 S256", "T1", "G1 X+5"):
            self.assertNotEqual(problems(with_line(line)), "", line)

    def test_no_homing_after_printing_began_and_no_moves_after_motors_off(self):
        text = samples.gcode()
        mid = text.replace("; layer 50\n", "; layer 50\nG28\n")
        self.assertIn("homes the axes after printing began", problems(samples.package(mid)))
        late = text.replace("M84\n", "M84\nG1 X5 Y5 F600\n")
        self.assertIn("after the motors were switched off", problems(samples.package(late)))

    def test_the_settings_block_is_required_and_unambiguous(self):
        text = samples.gcode()
        self.assertIn("no settings block", problems(samples.package(text.split("; CONFIG_BLOCK_START")[0])))
        twice = text.replace("; filament_type = PETG", "; filament_type = PETG\n; filament_type = PLA")
        self.assertIn("sets filament_type twice", problems(samples.package(twice)))
        self.assertIn("does not give bed_temperature", problems(samples.package(samples.gcode(
            settings={k: v for k, v in samples.SETTINGS.items() if k != "bed_temperature"}))))

    def test_the_list_of_problems_is_bounded(self):
        r = scan.check(samples.package(samples.gcode().replace("F1800", "F99999")), LIM)
        self.assertLessEqual(len(r["problems"]), scan.MAX_PROBLEMS + 1)


class LimitsConfigTests(unittest.TestCase):
    def setUp(self):
        support.fresh_state()

    def write(self, obj):
        paths.state_dir()
        paths.write_private(paths.config_file(), (obj if isinstance(obj, str) else json.dumps(obj)).encode())

    def test_reading_never_creates_the_state_folder(self):
        self.assertFalse(support.STATE.exists())
        with contextlib.redirect_stdout(io.StringIO()):
            for argv in (["check", str(support.ROOT / "examples" / "cube.gcode.3mf")], ["limits"], ["doctor"]):
                self.assertEqual(cli.main(argv), 0, argv)
        self.assertFalse(support.STATE.exists(), "check, limits and doctor only read")

    def test_every_default_says_where_it_comes_from(self):
        for k, (value, source, meaning) in limits.DEFAULTS.items():
            self.assertIn(source, ("maker", "example"), k)
            self.assertTrue(meaning)
        self.assertEqual({k for k, v in limits.DEFAULTS.items() if v[1] == "maker"}, {"bed_x_mm", "bed_y_mm", "max_z_mm"})

    def test_your_own_limits_replace_the_examples(self):
        self.write({"limits": {"nozzle_max_c": 240, "materials": ["petg", "PLA"]}})
        lim = limits.load()
        self.assertEqual((lim["nozzle_max_c"], lim["materials"]), (240.0, ["PETG", "PLA"]))
        self.assertIn("nozzle 250 C: above 240 C", problems(with_line("M104 S250"), lim))
        self.assertNotEqual(limits.fingerprint(lim), limits.fingerprint(LIM))

    def test_a_config_others_could_have_written_is_refused(self):
        """A planted printer.json with looser limits must not be read."""
        loose = json.dumps({"limits": {"nozzle_max_c": 400}})
        hot = with_line("M104 S275")
        self.write(loose)
        os.chmod(paths.config_file(), 0o644)
        with self.assertRaises(limits.ConfigError):
            limits.load()
        os.chmod(paths.config_file(), 0o600)
        os.chmod(support.STATE, 0o777)
        with self.assertRaises(limits.ConfigError):
            limits.load()
        os.chmod(support.STATE, 0o700)
        paths.config_file().unlink()
        elsewhere = support.TMP / "planted.json"
        elsewhere.write_text(loose)
        os.symlink(elsewhere, paths.config_file())
        with self.assertRaises(limits.ConfigError):
            limits.load()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = cli.main(["check", str(support.job("hot.gcode.3mf", hot))])
        self.assertEqual(rc, 2, out.getvalue())
        self.assertNotIn("PASS", out.getvalue())

    def test_a_state_folder_that_is_a_link_is_refused(self):
        shutil.rmtree(support.STATE, ignore_errors=True)
        real = support.TMP / "real-state"
        real.mkdir(mode=0o700, exist_ok=True)
        os.symlink(real, support.STATE)
        try:
            with self.assertRaises(limits.ConfigError):
                limits.load()
            with self.assertRaises(ledger.LedgerError):
                ledger.append("slice", sha256="0" * 64, name="x")
        finally:
            os.unlink(support.STATE)

    def test_a_limit_that_cannot_be_read_is_an_error_not_a_default(self):
        for bad in ("not json", "[1]", {"limits": 5}, {"limits": {"nozzle_max_c": "hot"}}, {"limits": {"nozzle_max_c": True}},
                    {"limits": {"speed": 5}}, {"limits": {"materials": []}}, {"limits": {"nozzle_max_c": -5}},
                    {"limits": {"nozzle_min_c": 300}}, {"limits": {"bed_max_c": float("inf")}}):
            self.write(bad)
            with self.assertRaises(limits.ConfigError, msg=bad):
                limits.load()


if __name__ == "__main__":
    unittest.main()
