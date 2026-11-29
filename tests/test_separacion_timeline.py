from contextlib import redirect_stdout
import heapq
from io import StringIO
from itertools import count
import json
import math
from pathlib import Path
from types import SimpleNamespace
import unittest

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "5C-M1-Separación_Vicente_Maria"
LAMPS = tuple(f"L{number}" for number in range(8, 19))
WHITE_SUPPORT = {"L10", "L12", "L13"}


class SeparacionTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.scene = project["datos"][NAME]
        cls.bank_script = bank["datos"][NAME]["scene_data"]["scripted_scene"]
        cls.runtime = load_functions(
            "run_scripted_separation_scene", "ease_in_out_sine", "safe_brightness",
            "get_scripted_lamp_ip", "interpolate_hue", "interpolate_value",
        )

    def setUp(self):
        self.now = 0
        self.jobs = []
        self.frames = {}
        self.puppet_frames = []
        self.finished = []
        order = count()

        def schedule(delay, callback):
            heapq.heappush(self.jobs, (self.now + delay, next(order), callback))

        def record(ip, mode, hue, saturation, temp, brightness):
            self.frames[ip] = (mode, hue, saturation, temp, brightness)
            if ip == "L8":
                self.puppet_frames.append((self.now, hue, brightness))

        def nothing(*args, **kwargs):
            pass

        panels = {
            ip: SimpleNamespace(
                mode_var=FakeVar(), brillo_var=FakeVar(), temp_var=FakeVar(),
                colorwheel_lamp=SimpleNamespace(set_color=nothing),
                whitewheel_lamp=SimpleNamespace(set_temp_value=nothing),
            )
            for ip in LAMPS
        }
        self.runtime.update(
            math=math, fade_token=["test"], panels=panels, lamp_status={},
            SCENE_LAMP_IPS=LAMPS, get_lamp_id=lambda ip: ip,
            selected_devices={ip: FakeVar() for ip in LAMPS},
            get_scene_timeline=lambda: (lambda: self.now / 1000, schedule),
            claim_lamps_for_manual_control=nothing, start_scene_progress=nothing,
            send_off=nothing, send_lamp_color_safe=nothing, send_color_to_lamps=nothing,
            send_lamp_white_scene=nothing, sync_espacio_laberintos_current_state=nothing,
            set_panel_mode=nothing, update_panel_visual=nothing,
            update_lamp_state=record, finalizar_escena=lambda token, name: self.finished.append(name),
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_separation_scene"](self.scene, "test", NAME)

    def advance(self, ms):
        while self.jobs and self.jobs[0][0] <= ms:
            self.now, _, callback = heapq.heappop(self.jobs)
            callback()
        self.now = ms

    def test_white_support_only_starts_after_the_colour_rise_reaches_full_brightness(self):
        for ip in LAMPS[1:]:
            self.assertEqual(self.frames[ip], ("colour", 16, 1.0, 4000, 8))
        for ms in (19750, 22500, 30000, 59750, 60000, 61999):
            with self.subTest(ms=ms):
                self.advance(ms)
                self.assertTrue(all(self.frames[ip][0] == "colour" for ip in LAMPS[1:]))
                self.assertEqual(self.frames["L12"], self.frames["L9"])
                self.assertEqual(self.frames["L13"], self.frames["L9"])
                if ms >= 60000:
                    self.assertTrue(all(self.frames[ip][-1] == 255 for ip in LAMPS[1:]))
                else:
                    self.assertTrue(all(8 < self.frames[ip][-1] < 255 for ip in LAMPS[1:]))
        self.assertEqual(self.frames["L18"][1:3], (274, 0.99))
        self.assertEqual(self.frames["L14"][1:3], (212, 0.96))
        self.advance(62000)
        for ip in WHITE_SUPPORT:
            self.assertEqual(self.frames[ip], ("white", 34, 0.0, 128, 255))

    def test_three_white_lamps_and_mirrored_zone(self):
        self.assertEqual(self.scene["scripted_scene"], self.bank_script)
        for ms in (62000, 92000, 156750):
            with self.subTest(ms=ms):
                self.advance(ms)
                white = {ip: self.frames[ip] for ip in LAMPS[1:] if self.frames[ip][0] == "white"}
                self.assertEqual(white, dict.fromkeys(WHITE_SUPPORT, ("white", 34, 0.0, 128, 255)))
                self.assertEqual(self.frames["L9"], self.frames["L18"])

    def test_white_transition_fades_others_without_turning_them_white(self):
        self.advance(198000)
        self.assertEqual(self.frames["L13"], ("white", 34, 0.0, 128, 255))
        self.assertEqual(self.frames["L9"][:3], ("colour", 212, 0.96))
        self.assertEqual(self.frames["L9"], self.frames["L18"])
        self.assertEqual(self.frames["L17"][:3], ("colour", 274, 0.99))
        self.assertEqual(self.frames["L12"][0], "white")
        self.assertEqual(self.frames["L10"], self.frames["L12"])
        self.assertTrue(0 < self.frames["L9"][-1] < 255)
        self.assertTrue(0 < self.frames["L12"][-1] < 255)
        self.assertTrue(128 < self.frames["L16"][-1] < 255)

        self.advance(216250)
        self.assertGreater(self.frames["L8"][-1], 0)
        self.advance(240250)
        on = {ip: frame for ip, frame in self.frames.items() if ip != "L8" and frame[-1] > 0}
        self.assertEqual(on, {
            "L13": ("white", 34, 0.0, 128, 255),
            "L14": ("white", 34, 0.0, 128, 255),
            "L16": ("white", 34, 0.0, 128, 128),
        })

    def test_l8_keeps_breathing_near_full_brightness_at_405(self):
        brightness = []
        for ms in (240000, 241250, 242500, 243750, 244750):
            self.advance(ms)
            frame = self.frames["L8"]
            self.assertEqual(frame[:3], ("colour", 190, 0.98))
            self.assertTrue(230 <= frame[-1] <= 255)
            brightness.append(frame[-1])
        self.assertGreater(len(set(brightness)), 2)
        self.assertGreaterEqual(max(brightness), 254)
        self.advance(245000)
        self.assertTrue(230 <= self.frames["L8"][-1] <= 255)

    def test_l8_colour_advances_during_the_static_warm_hold_and_later_cues(self):
        past_hue = 190
        for ms in (255000, 300000, 350000, 370000, 380000, 420000, 480000, 509750):
            with self.subTest(ms=ms):
                self.advance(ms)
                mode, hue, _, _, brightness = self.frames["L8"]
                self.assertEqual(mode, "colour")
                self.assertTrue(past_hue < hue < 240)
                self.assertTrue(230 <= brightness <= 255)
                past_hue = hue
        self.assertTrue(all(brightness > 0 for _, _, brightness in self.puppet_frames))

    def test_warm_rebuild_excludes_four_lamps_until_the_dance(self):
        self.advance(245250)
        on = {ip: frame[-1] for ip, frame in self.frames.items() if ip != "L8" and frame[-1] > 0}
        self.assertEqual(on, {"L13": 255, "L14": 255})
        self.assertTrue(all(self.frames[ip][0] == "white" and self.frames[ip][3] == 14 for ip in on))
        self.advance(254750)
        self.assertEqual(self.frames["L15"][-1], 255)
        self.assertEqual(self.frames["L16"][-1], 0)
        self.assertEqual(self.frames["L12"][-1], 0)
        self.advance(265450)
        self.assertEqual(self.frames["L12"][-1], 255)
        self.advance(273450)
        self.assertEqual(self.frames["L11"][-1], 255)
        excluded = ("L9", "L16", "L17", "L18")
        self.advance(290000)
        self.assertTrue(0 < self.frames["L10"][-1] < 255)
        self.assertTrue(all(self.frames[ip][-1] == 0 for ip in excluded))
        self.advance(299250)
        self.assertTrue(all(self.frames[ip][-1] == 0 for ip in excluded))
        self.advance(300750)
        self.assertTrue(all(self.frames[ip][0] == "colour" and self.frames[ip][-1] > 0 for ip in excluded))

    def test_blue_ending_leaves_l8_on_without_changing_the_rectangular_lights(self):
        self.advance(510500)
        self.assertEqual(self.finished, [NAME])
        on = {ip: frame[-1] for ip, frame in self.frames.items() if frame[-1] > 0}
        self.assertEqual(on, {"L8": 255, "L15": 8, "L17": 8})
        self.assertEqual(self.frames["L8"], ("colour", 240, 1.0, 4000, 255))


if __name__ == "__main__":
    unittest.main()
