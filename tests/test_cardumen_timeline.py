from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import unittest

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "1C-M1-Vicente-cardumen"
RECTANGLE = {f"L{number}" for number in range(9, 19)}
SUPPORT = {
    "L13": (185, 0.98, 255), "L16": (149, 0.98, 255), "L17": (149, 0.98, 255),
}
WARM_SUPPORT = {"L14", "L15"}


class CardumenTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        active = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.scene = active["datos"][NAME]["scripted_scene"]
        cls.bank_scene = bank["datos"][NAME]["scene_data"]["scripted_scene"]
        cls.runtime = load_functions(
            "run_scripted_sunset_sequence_scene", "safe_brightness",
            "get_scripted_lamp_ip", "interpolate_value", "interpolate_hue",
        )

    def snapshot(self, ms, *, script=None, white_commands=None):
        lamps = RECTANGLE | {"L8"}
        state = {}

        def nothing(*args):
            pass

        def record(ip, mode, hue, saturation, temp, brightness):
            state[ip] = (hue, saturation, brightness)

        def record_white(ip, brightness, temp):
            if white_commands is not None:
                white_commands[ip] = (temp, brightness)

        self.runtime.update(
            math=math, fade_token=["test"], panels={},
            SCENE_LAMP_IPS=lamps, get_lamp_id=lambda ip: ip,
            active_scene_runtime={},
            selected_devices={ip: FakeVar() for ip in lamps},
            get_scene_timeline=lambda: (lambda: 0, nothing),
            claim_lamps_for_manual_control=nothing,
            send_off=nothing, send_lamp_color_safe=nothing, send_lamp_white_scene=record_white,
            sync_espacio_laberintos_current_state=nothing,
            get_espacio_midi_flower_overlay_state=nothing,
            update_lamp_state=record,
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_sunset_sequence_scene"](
                {"scripted_scene": self.scene if script is None else script}, "test", NAME,
                start_at_ms=ms, manage_progress=False,
            )
        return state

    def test_bank_and_active_timeline_match(self):
        self.assertEqual(self.scene, self.bank_scene)

    def test_opening_trio_is_already_on_at_the_first_impact(self):
        opening = self.snapshot(1500)
        self.assertGreater(opening["L11"][2], 0)
        self.assertTrue(all(opening[lamp][2] == 0 for lamp in RECTANGLE - {"L11"}))
        for ms, expected in ((12500, 255), (30940, 255), (31290, 38)):
            with self.subTest(ms=ms):
                actual = self.snapshot(ms)
                self.assertEqual({actual[lamp] for lamp in ("L10", "L11", "L12")}, {(190, 0.98, expected)})
                self.assertEqual(actual["L16"][2], 0)

    def test_l16_joins_the_fifth_impact_and_then_follows_the_cardumen(self):
        self.assertEqual(self.snapshot(71009)["L16"][2], 0)
        for ms, expected in ((71010, 255), (71360, 20), (159200, 235)):
            with self.subTest(ms=ms):
                actual = self.snapshot(ms)
                self.assertEqual(actual["L16"], actual["L17"])
                self.assertEqual(actual["L16"][2], expected)

    def test_support_stays_at_full_brightness_during_the_final_strobe(self):
        for ms in (262000, 262180, 270000, 278700, 279140, 282990, 283699):
            with self.subTest(ms=ms):
                actual = self.snapshot(ms)
                self.assertEqual({lamp: actual[lamp] for lamp in SUPPORT}, SUPPORT)
        first_pulse = self.snapshot(262100)["L9"][2]
        self.assertNotEqual(self.snapshot(262250)["L9"][2], first_pulse)
        self.assertNotEqual(self.snapshot(279170)["L9"][2], self.snapshot(279330)["L9"][2])

    def test_l14_and_l15_hold_warm_white_only_between_the_impact_sequences(self):
        before = dict(self.scene)
        del before["accent_windows"]

        for ms in (74909, 74910, 100000, 159200, 175500, 190000, 240000, 262180, 283699, 283700, 283800, 289250):
            with self.subTest(ms=ms):
                white = {}
                original = self.snapshot(ms, script=before)
                current = self.snapshot(ms, white_commands=white)
                if 74910 <= ms < 283700:
                    self.assertEqual(white, {lamp: (95, 255) for lamp in WARM_SUPPORT})
                    self.assertEqual({lamp: current[lamp] for lamp in WARM_SUPPORT},
                                     {lamp: (38, 0.25, 255) for lamp in WARM_SUPPORT})
                    self.assertEqual({lamp: current[lamp] for lamp in current.keys() - WARM_SUPPORT},
                                     {lamp: original[lamp] for lamp in original.keys() - WARM_SUPPORT})
                else:
                    self.assertEqual(white, {})
                    self.assertEqual(current, original)

    def test_every_lamp_joins_the_last_impact_holds_blue_and_fades_off(self):
        self.assertEqual(self.scene["duration_ms"], 289285)
        self.assertTrue(self.scene["hard_stop_at_duration"])
        self.assertEqual(self.scene["final_fade_out"]["start_ms"], 288550)
        self.assertEqual(set(self.scene["final_fade_out"]["lamps"]), RECTANGLE)
        for ms, expected in ((283800, 255), (284200, 62), (286550, 150), (288549, 150), (288900, 75), (289250, 0)):
            with self.subTest(ms=ms):
                actual = self.snapshot(ms)
                self.assertEqual({actual[lamp] for lamp in RECTANGLE}, {(240, 1.0, expected)})
                self.assertEqual(actual["L8"][2], 0)


if __name__ == "__main__":
    unittest.main()
