from contextlib import redirect_stdout
from io import StringIO
import json
import math
import unittest
from pathlib import Path

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
SCENE_NAME = "0C-M3-Lucha_pieles"
SUPPORT_COLOURS = {
    "L12": (6, 0.29), "L18": (6, 0.29),
    "L13": (97, 0.13), "L17": (97, 0.13),
}
RECTANGLE = {f"L{number}" for number in range(9, 19)}


def load_scripted_scene(file_name, from_bank=False):
    with (ROOT / file_name).open(encoding="utf-8") as handle:
        data = json.load(handle)["datos"][SCENE_NAME]
    if from_bank:
        data = data["scene_data"]
    return data["scripted_scene"]


class LuchaPielesTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenes = [
            load_scripted_scene("banco_escenas.json", from_bank=True),
            load_scripted_scene("escenas.json"),
        ]

    def test_wave_and_strobe_do_not_overlap(self):
        for scene in self.scenes:
            wave = scene["perimeter_wave"]
            strobe = scene["simultaneous_strobe"]
            self.assertEqual(wave["end_ms"], 359000)
            self.assertEqual(strobe["start_ms"], 359000)
            self.assertEqual(wave["end_ms"], strobe["start_ms"])

    def test_bank_and_active_timeline_match(self):
        self.assertEqual(*self.scenes)

    def test_l15_leaves_the_effect_group_only_for_the_final_strobe(self):
        effect_lamps = RECTANGLE - SUPPORT_COLOURS.keys()
        for scene in self.scenes:
            self.assertEqual(
                {ip for group in scene["peak_strobe"]["groups"] for ip in group["lamps"]},
                effect_lamps,
            )
            self.assertEqual(set(scene["perimeter_wave"]["lamps"]), effect_lamps)
            self.assertEqual(set(scene["simultaneous_strobe"]["lamps"]), effect_lamps - {"L15"})
            self.assertEqual(set(scene["candle_atmosphere"]["lamps"]), RECTANGLE)
            self.assertEqual(set(scene["final_fire"]["lamps"]), RECTANGLE)

    def test_fixed_support_and_rising_candle_at_runtime(self):
        scene = self.scenes[1]
        namespace = load_functions(
            "run_scripted_sunset_sequence_scene", "safe_brightness",
            "get_scripted_lamp_ip", "interpolate_value", "interpolate_hue",
        )
        lamps = RECTANGLE | {"L8"}
        state = {}
        white_commands = {}

        def nothing(*args):
            pass

        namespace.update(
            math=math, fade_token=["test"], panels={},
            SCENE_LAMP_IPS=lamps, get_lamp_id=lambda ip: ip,
            active_scene_runtime={},
            selected_devices={ip: FakeVar() for ip in lamps},
            get_scene_timeline=lambda: (lambda: 0, nothing),
            claim_lamps_for_manual_control=nothing,
            send_off=nothing, send_lamp_color_safe=nothing,
            send_lamp_white_scene=lambda ip, brightness, temp: white_commands.update({ip: (temp, brightness)}),
            sync_espacio_laberintos_current_state=nothing,
            get_espacio_midi_flower_overlay_state=nothing,
            update_lamp_state=lambda ip, mode, h, s, temp, brightness: state.update({ip: (h, s, brightness)}),
        )

        def snapshot(ms):
            state.clear()
            white_commands.clear()
            with redirect_stdout(StringIO()):
                namespace["run_scripted_sunset_sequence_scene"](
                    {"scripted_scene": scene}, "test", SCENE_NAME,
                    start_at_ms=ms, manage_progress=False,
                )
            return state.copy()

        for ms in (30000, 31100, 31290, 62000, 91999, 92000):
            with self.subTest(ms=ms):
                look = snapshot(ms)
                for lamp, colour in SUPPORT_COLOURS.items():
                    self.assertEqual(look[lamp], (*colour, 255))
        self.assertEqual(snapshot(31100)["L9"][2], 255)
        self.assertEqual(snapshot(31290)["L9"][2], 32)

        for ms, lower, upper in ((110000, 110, 160), (205000, 140, 210), (300000, 185, 255)):
            with self.subTest(ms=ms):
                look = snapshot(ms)
                levels = [look[lamp][2] for lamp in RECTANGLE]
                self.assertTrue(all(lower <= value <= upper for value in levels), levels)
        near_end = snapshot(309999)
        self.assertTrue(all(near_end[lamp][2] >= 253 for lamp in RECTANGLE))

        for ms in (310000, 336000, 358999):
            with self.subTest(ms=ms):
                look = snapshot(ms)
                for lamp in SUPPORT_COLOURS:
                    self.assertEqual(look[lamp], (28, 0.92, 255))
        wave = snapshot(336000)
        wave_levels = {wave[lamp][2] for lamp in RECTANGLE - SUPPORT_COLOURS.keys()}
        self.assertGreater(len(wave_levels), 1)
        self.assertEqual(snapshot(359130)["L9"][2], 48)
        for ms in (359000, 379999, 380000, 402320, 407499):
            with self.subTest(ms=ms):
                look = snapshot(ms)
                for lamp in ("L12", "L17", "L18"):
                    self.assertEqual(look[lamp], (28, 0.92, 255))
                self.assertEqual(look["L13"][2], 230)
                self.assertEqual(look["L15"][2], 230)
                self.assertEqual(white_commands, {"L13": (95, 230), "L15": (95, 230)})
        impact = snapshot(407500)
        self.assertEqual(impact["L13"], (2, 0.79, 3))
        self.assertEqual(impact["L15"], (2, 0.79, 3))
        self.assertEqual(white_commands, {})
        final = snapshot(408700)
        self.assertTrue(all(final[lamp][:2] == (2, 0.79) for lamp in RECTANGLE))
        self.assertTrue(all(8 <= final[lamp][2] <= 24 for lamp in RECTANGLE))
        self.assertEqual(final["L8"][2], 0)

    def test_wave_remains_spatial_before_strobe(self):
        for scene in self.scenes:
            wave = scene["perimeter_wave"]
            self.assertEqual(wave["period_start_ms"], 5000)
            self.assertEqual(wave["period_end_ms"], 1600)

    def test_final_impact_is_unchanged(self):
        for scene in self.scenes:
            strobe = scene["simultaneous_strobe"]
            self.assertEqual(strobe["end_ms"], 407500)
            impact = next(step for step in scene["steps"] if step["at_ms"] == 407500)
            self.assertEqual(impact["color"]["h"], 2)
            self.assertEqual(impact["color"]["s"], 0.79)
            self.assertEqual(impact["color"]["brillo"], 3)

    def test_strobe_is_visible_on_wiz_lamps(self):
        for scene in self.scenes:
            strobe = scene["simultaneous_strobe"]
            self.assertEqual(strobe["brillo_on"], 255)
            self.assertEqual(strobe["brillo_off"], 48)
            self.assertEqual(strobe["on_ms"], 110)
            self.assertEqual(strobe["off_ms"], 50)
            self.assertEqual((strobe["h"], strobe["s"]), (28, 0.92))
            self.assertEqual(strobe["rhythm_burst_ms"], 500)
            self.assertEqual(strobe["rhythm_accent_ms"], 180)
            self.assertEqual(
                strobe["rhythm_peaks_ms"],
                [398720, 399920, 401120, 402320, 403520, 404720, 405920],
            )

    def test_final_fire_stays_low_and_keeps_color(self):
        for scene in self.scenes:
            fire = scene["final_fire"]
            self.assertEqual((fire["start_ms"], fire["end_ms"]), (407500, 544000))
            self.assertEqual((fire["h"], fire["s"]), (2, 0.79))
            self.assertEqual((fire["brillo_min"], fire["brillo_max"]), (8, 24))
            self.assertLessEqual(fire["brillo_max"], 24)


if __name__ == "__main__":
    unittest.main()
