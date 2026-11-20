import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCENE_NAME = "0C-M3-Lucha_pieles"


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
