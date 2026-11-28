from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import unittest

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "3C-M3-Francisco_toca_el_mar"
HIGHLIGHTS = {"L9", "L10"}
EXCLUDED = {"L15", "L16", "L17"}


class FranciscoMarTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        active = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.scene = active["datos"][NAME]["scripted_scene"]
        cls.bank_scene = bank["datos"][NAME]["scene_data"]["scripted_scene"]
        cls.runtime = load_functions(
            "run_scripted_blue_ocean_pulse_scene", "safe_brightness",
            "interpolate_value", "interpolate_hue", "resolve_scripted_scene_target_ips",
        )

    def render(self, scene):
        lamps = [f"L{number}" for number in range(9, 19)]
        now = 0
        results = {ip: [] for ip in lamps}
        callbacks = []

        def nothing(*args):
            pass

        def record(ip, mode, hue, saturation, temp, brightness):
            results[ip].append((now, hue, saturation, brightness))

        self.runtime.update(
            math=math, fade_token=["test"], panels={}, lamp_status={},
            SCENE_LAMP_IPS=lamps, get_lamp_id=lambda ip: ip,
            get_sequence_ordered_lamp_ips=lambda ips: ips, get_lamp_group=lambda ip: "efectos",
            selected_devices={ip: FakeVar() for ip in lamps},
            get_scene_timeline=lambda: (lambda: now / 1000, lambda delay, cb: callbacks.append((delay, cb))),
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, sync_espacio_laberintos_current_state=nothing,
            start_scene_progress=nothing, finalizar_escena=nothing, update_lamp_state=record,
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_blue_ocean_pulse_scene"]({"scripted_scene": scene}, "test", NAME)
            while callbacks:
                delay, callback = callbacks.pop()
                now += delay
                callback()
        return results

    def test_active_and_bank_settings_match(self):
        self.assertEqual(self.scene, self.bank_scene)
        profiles = self.scene["highlight_brightness_profiles"]
        self.assertEqual({profile["id"] for profile in profiles}, HIGHLIGHTS)
        self.assertEqual(self.scene["duration_ms"], 90000)

    def test_brightness_profiles_do_not_change_colours_or_other_lamps(self):
        prior = {key: value for key, value in self.scene.items() if not key.startswith("highlight_")}
        before = self.render(prior)
        after = self.render(self.scene)
        resolve_targets = self.runtime["resolve_scripted_scene_target_ips"]
        self.assertEqual(
            resolve_targets({"scripted_scene": self.scene}),
            resolve_targets({"scripted_scene": prior}),
        )

        for lamp in HIGHLIGHTS:
            with self.subTest(lamp=lamp):
                self.assertEqual([frame[:3] for frame in after[lamp]], [frame[:3] for frame in before[lamp]])
        for lamp in after.keys() - HIGHLIGHTS:
            self.assertEqual(after[lamp], before[lamp])
        for lamp in EXCLUDED:
            self.assertEqual(after[lamp], [(0, 0, 1, 0)])

    def test_only_l10_is_lower_than_the_previous_highlight(self):
        prior = dict(self.scene, highlight_brightness_profiles=[
            {"id": lamp, "min": 160, "max": 250} for lamp in HIGHLIGHTS
        ])
        before = self.render(prior)
        after = self.render(self.scene)
        for lamp in after.keys() - {"L10"}:
            self.assertEqual(after[lamp], before[lamp])
        l9 = [frame[-1] for frame in after["L9"]]
        l10 = [frame[-1] for frame in after["L10"]]
        self.assertTrue(all(low < high for low, high in zip(l10, l9)))
        self.assertTrue(247 <= max(l9) <= 250)
        self.assertTrue(212 <= max(l10) <= 215)


if __name__ == "__main__":
    unittest.main()
