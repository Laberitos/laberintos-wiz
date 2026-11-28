import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCENE_NAME = "10C-M1-Final"


def load_json(name):
    with (ROOT / name).open(encoding="utf-8") as handle:
        return json.load(handle)


class Scene10TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bank = load_json("banco_escenas.json")
        scenes = load_json("escenas.json")
        cls.bank_scene = bank["datos"][SCENE_NAME]["scene_data"]["scripted_scene"]
        cls.active_scene = scenes["datos"][SCENE_NAME]["scripted_scene"]

    def test_active_scene_matches_bank(self):
        self.assertEqual(self.active_scene, self.bank_scene)

    def test_post_234_accent_windows_are_contiguous(self):
        windows = self.active_scene["accent_windows"]
        self.assertEqual(
            [(window["start_ms"], window["end_ms"]) for window in windows[:4]],
            [(154000, 162000), (162000, 200000), (200000, 246000), (246000, 274000)],
        )
        self.assertEqual([len(window["peaks_ms"]) for window in windows[:4]], [6, 30, 13, 35])

    def test_underwater_palette_and_final_fades(self):
        steps = self.active_scene["steps"]
        at_320 = {step["mode"]: step["lamps"] for step in steps if step["at_ms"] == 200000}
        self.assertEqual(
            at_320,
            {
                "colour": ["L9", "L10", "L11", "L12", "L13", "L14", "L15", "L16"],
                "white": ["L18"],
                "off": ["L17"],
            },
        )

        warm_steps = [step for step in steps if step["mode"] == "white" and step["at_ms"] >= 200000]
        self.assertEqual({step["color"]["temp"] for step in warm_steps}, {4})

        fades = {
            (step["at_ms"], tuple(step["lamps"])): step["fade_ms"]
            for step in steps
            if step["at_ms"] >= 274000 and step["fade_ms"] > 0
        }
        self.assertEqual(fades, {
            (274000, ("L14", "L17")): 10000,
            (284000, ("L18",)): 10000,
            (294000, ("L8",)): 10000,
        })
        self.assertEqual(self.active_scene["duration_ms"], 304000)


if __name__ == "__main__":
    unittest.main()
