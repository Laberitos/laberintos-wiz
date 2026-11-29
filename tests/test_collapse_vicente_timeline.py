from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import math
from pathlib import Path
import unittest

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
SCENE_NAME = "6C-M1-Colapso_de_Vicente"
PREVIOUS_SCENE_NAME = "5C-M1-Separación_Vicente_Maria"


class CollapseVicenteTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        cls.bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.active_script = cls.project["datos"][SCENE_NAME]["scripted_scene"]
        cls.bank_script = cls.bank["datos"][SCENE_NAME]["scene_data"]["scripted_scene"]
        cls.previous_active_script = cls.project["datos"][PREVIOUS_SCENE_NAME]["scripted_scene"]
        cls.previous_bank_script = cls.bank["datos"][PREVIOUS_SCENE_NAME]["scene_data"]["scripted_scene"]

    def test_previous_scene_rectangular_lights_end_only_with_l15_and_l17(self):
        expected = {
            "start_ms": 500000,
            "end_ms": 510000,
            "keep_lamps": ["L15", "L17"],
            "keep_brightness": 8,
            "groups": [
                {"at_ms": 500000, "fade_ms": 4000, "lamps": ["L16", "L9"]},
                {"at_ms": 502000, "fade_ms": 4000, "lamps": ["L14", "L11"]},
                {"at_ms": 504000, "fade_ms": 4000, "lamps": ["L18", "L13"]},
                {"at_ms": 506000, "fade_ms": 4000, "lamps": ["L10", "L12"]},
            ],
        }
        for script in (self.previous_active_script, self.previous_bank_script):
            self.assertEqual(script["final_isolation"], expected)

    def test_previous_scene_sustains_l8_breath_to_the_blue_ending(self):
        expected = {
            "lamp": "L8",
            "start_ms": 216000,
            "end_ms": 510000,
            "h": 190,
            "s": 0.98,
            "brillo_max": 255,
            "brillo_min": 48,
            "white_hold_brightness_min": 230,
            "decay": False,
            "period_ms": 8000,
            "end_look": {"start_ms": 245000, "h": 240, "s": 1.0, "brillo": 255},
        }
        for script in (self.previous_active_script, self.previous_bank_script):
            self.assertEqual(script["puppet_breath"], expected)

        source = (ROOT / "tablero" / "main.py").read_text(encoding="utf-8")
        self.assertIn("def apply_puppet_breath(elapsed_ms):", source)
        self.assertIn("puppet_hold_floor if elapsed_ms >= white_end_ms", source)

    def test_l15_and_l17_bridge_blue_to_warm_during_opening(self):
        for script in (self.active_script, self.bank_script):
            self.assertEqual(script["opening_initial_lamps"], ["L15", "L17"])
            self.assertEqual(
                script["initial_states"]["L15"],
                {"h": 195.54, "s": 0.911, "brillo": 8},
            )
            self.assertEqual(
                script["initial_states"]["L17"],
                {"h": 228.46, "s": 0.969, "brillo": 8},
            )
            self.assertNotIn("opening_blue_bridge", script)

    def test_existing_warm_sequence_is_preserved(self):
        for script in (self.active_script, self.bank_script):
            first_step = script["steps"][0]
            self.assertEqual(first_step["at_ms"], 1000)
            self.assertEqual(first_step["lamps"], ["L14", "L15", "L17"])

            second_step = script["steps"][1]
            self.assertEqual(second_step["at_ms"], 10000)
            self.assertEqual(second_step["lamps"], ["L13", "L16"])

            step_at_30 = next(
                step for step in script["steps"] if step["at_ms"] == 30000
            )
            self.assertEqual(step_at_30["lamps"], ["L11", "L18"])

    def test_runtime_supports_grouped_selective_ending(self):
        source = (ROOT / "tablero" / "main.py").read_text(encoding="utf-8")
        self.assertIn('scripted.get("final_isolation")', source)
        self.assertIn("def apply_final_isolation(elapsed_ms):", source)
        self.assertIn('final_isolation.get("groups")', source)

    def test_l8_nervous_heartbeat_grows_until_358_500(self):
        expected = {
            "lamp": "L8",
            "start_ms": 140000,
            "end_ms": 238500,
            "h": 13,
            "s": 0.9,
            "brillo_min": 8,
            "brillo_max_start": 150,
            "brillo_max": 255,
            "period_start_ms": 1100,
            "period_ms": 520,
            "second_peak_factor": 0.88,
        }
        for script in (self.active_script, self.bank_script):
            self.assertEqual(script["final_puppet"]["heartbeat"], expected)

        source = (ROOT / "tablero" / "main.py").read_text(encoding="utf-8")
        self.assertIn("def apply_extra_puppet_heartbeat(elapsed_ms):", source)
        self.assertIn("heartbeat_start_ms <= elapsed_ms < heartbeat_end_ms", source)

    def test_bank_and_active_scripts_match(self):
        self.assertEqual(self.previous_active_script, self.previous_bank_script)
        self.assertEqual(self.active_script, self.bank_script)

    def render(self, scripted):
        namespace = load_functions(
            "run_scripted_collapse_vicente_scene", "get_scripted_lamp_ip",
            "safe_brightness", "ease_in_out_sine", "interpolate_value",
        )
        now = 0
        pending = []
        ips = [f"L{number}" for number in range(8, 19)]
        frames = {ip: [] for ip in ips}

        def nothing(*args):
            pass

        def record(ip, mode, h, s, temp, brightness):
            frames[ip].append((now, mode, h, s, temp, brightness))

        namespace.update(
            math=math, fade_token=["test"], panels={}, lamp_status={},
            SCENE_LAMP_IPS=ips, get_lamp_id=lambda ip: ip,
            selected_devices={ip: FakeVar() for ip in ips},
            get_scene_timeline=lambda: (lambda: now / 1000, lambda delay, cb: pending.append((delay, cb))),
            active_scene_runtime={}, espacio_midi_hold_states={},
            espacio_midi_action_var=FakeVar(), espacio_midi_trigger_var=FakeVar(),
            espacio_status_var=FakeVar(), refresh_espacio_midi_leds=nothing,
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, send_lamp_white_scene=nothing,
            sync_espacio_laberintos_current_state=nothing, update_lamp_state=record,
            start_scene_progress=nothing, finalizar_escena=nothing,
        )
        with redirect_stdout(StringIO()):
            namespace["run_scripted_collapse_vicente_scene"]({"scripted_scene": scripted}, "test", SCENE_NAME)
            while pending:
                delay, callback = pending.pop()
                now += delay
                callback()
        return frames

    def test_fixed_corners_retain_their_palette_without_changing_the_other_wave_lamps(self):
        baseline = deepcopy(self.active_script)
        del baseline["dance"]["fixed_lamps"]
        prior = self.render(baseline)
        actual = self.render(self.active_script)
        fixed = {"L9", "L11", "L14", "L16"}
        for lamp in actual:
            old = [frame for frame in prior[lamp] if 360000 <= frame[0] < 486700]
            new = [frame for frame in actual[lamp] if 360000 <= frame[0] < 486700]
            if lamp in fixed:
                self.assertTrue(new)
                self.assertEqual([frame[:-1] for frame in old], [frame[:-1] for frame in new])
                self.assertEqual({frame[-1] for frame in new}, {255})
            else:
                self.assertEqual(new, old)
        for lamp in ("L15", "L17"):
            self.assertGreater(len({frame[-1] for frame in actual[lamp] if 360000 <= frame[0] < 416000}), 5)

    def test_brighter_warm_hold_is_limited_to_the_interval_before_the_first_late_thunder(self):
        baseline = deepcopy(self.active_script)
        baseline["late_warm_hold"]["fill_brightness_before_thunder"] = 38
        del baseline["late_warm_hold"]["temp_before_thunder"]
        prior = self.render(baseline)
        actual = self.render(self.active_script)
        primaries = {"L12", "L13", "L17", "L18"}
        first_thunder = 591580
        for lamp in actual:
            unchanged = lambda frame: frame[0] < 486700 or frame[0] >= first_thunder
            self.assertEqual(list(filter(unchanged, prior[lamp])), list(filter(unchanged, actual[lamp])))
            if lamp == "L8":
                self.assertFalse([frame for frame in actual[lamp] if frame[0] >= 360000 and frame[-1] > 0])
                continue
            hold = {frame[1:] for frame in actual[lamp] if 486700 <= frame[0] < first_thunder}
            self.assertEqual(hold, {("white", 34, 0.0, 72, 255 if lamp in primaries else 140)})

    def test_brighter_warm_palette_and_wave_are_limited_to_the_mixed_dance(self):
        baseline = deepcopy(self.active_script)
        palette = baseline["dance"]["mixed_palette"]
        palette["warm"]["temp"] = 22
        del palette["brillo_base"]
        before = self.render(baseline)
        after = self.render(self.active_script)
        fixed = set(baseline["dance"]["fixed_lamps"])
        warm = set(palette["warm_lamps"])
        start, end = 416000, 486700

        for lamp in after:
            with self.subTest(lamp=lamp):
                self.assertEqual([frame[0] for frame in after[lamp]], [frame[0] for frame in before[lamp]])
                wave = []
                for new, old in zip(after[lamp], before[lamp]):
                    if lamp == "L8" or not start <= new[0] < end:
                        self.assertEqual(new, old)
                        continue
                    self.assertEqual(new[:4], old[:4])
                    self.assertEqual(new[4], 72 if lamp in warm else old[4])
                    self.assertGreaterEqual(new[-1], old[-1])
                    if new[0] >= start + 3500:
                        wave.append(new[-1])
                if lamp in fixed:
                    self.assertEqual(set(wave), {255})
                elif lamp != "L8":
                    self.assertEqual(min(wave), 150)
                    self.assertGreaterEqual(max(wave), 250)
                    self.assertGreater(len(set(wave)), 5)


if __name__ == "__main__":
    unittest.main()
