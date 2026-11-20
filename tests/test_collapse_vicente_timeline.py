import json
from pathlib import Path
import unittest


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

    def test_previous_scene_ends_only_with_l15_and_l17(self):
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

    def test_previous_scene_adds_declining_l8_breath_until_405(self):
        expected = {
            "lamp": "L8",
            "start_ms": 216000,
            "end_ms": 245000,
            "h": 190,
            "s": 0.98,
            "brillo_max": 255,
            "brillo_min": 48,
            "period_ms": 8000,
        }
        for script in (self.previous_active_script, self.previous_bank_script):
            self.assertEqual(script["puppet_breath"], expected)

        source = (ROOT / "tablero" / "main.py").read_text(encoding="utf-8")
        self.assertIn("def apply_puppet_breath(elapsed_ms):", source)
        self.assertIn("decay = 1.0 - progress", source)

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


if __name__ == "__main__":
    unittest.main()
