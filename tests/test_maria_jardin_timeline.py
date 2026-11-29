from contextlib import redirect_stdout
from copy import deepcopy
import heapq
from io import StringIO
from itertools import count
import json
import math
from pathlib import Path
import unittest

from tablero.scene_timing import get_scene_timing
from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "4C-M1-Maria_en_su_jardin"
SUPPORT = {"L9", "L10", "L15", "L17"}
FINAL_HIGH = {"L12", "L13", "L17", "L18"}
RECTANGLE = {f"L{number}" for number in range(9, 19)}


class MariaJardinTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        cls.bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.scene = cls.project["datos"][NAME]
        cls.runtime = load_functions(
            "run_scripted_composite_scene", "load_composite_scene_phase", "fit_composite_phase_duration",
            "run_scripted_sunset_sequence_scene", "run_scripted_flower_wither_scene",
            "run_scripted_firefly_petals_scene", "complete_scripted_stage", "build_scripted_support_brightness",
            "get_scripted_scene_target_ips", "get_scripted_lamp_ip", "safe_brightness",
            "interpolate_value", "interpolate_hue", "scripted_color_at",
        )

    def render(self, scene):
        now = 0
        order = count()
        jobs = []
        frames = {ip: [] for ip in RECTANGLE}
        white = {ip: [] for ip in RECTANGLE}
        phases = []

        def schedule(delay, callback):
            heapq.heappush(jobs, (now + delay, next(order), callback))

        def record(ip, mode, hue, saturation, temp, brightness):
            frames[ip].append((now, hue, saturation, brightness))

        def nothing(*args):
            pass

        self.runtime.update(
            json=json, math=math, fade_token=["test"], panels={}, lamp_status={},
            SCENE_LAMP_IPS=sorted(RECTANGLE), get_lamp_id=lambda ip: ip,
            get_sequence_ordered_lamp_ips=lambda ips: ips, get_lamp_group=lambda ip: "efectos",
            selected_devices={ip: FakeVar() for ip in RECTANGLE},
            get_scene_timeline=lambda: (lambda: now / 1000, schedule),
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, sync_espacio_laberintos_current_state=nothing,
            send_lamp_white_scene=lambda ip, level, temp: white[ip].append((now, level, temp)),
            get_scene_timing=get_scene_timing, start_scene_progress=nothing, finalizar_escena=nothing,
            update_lamp_state=record, set_estado_escena=lambda *args: phases.append(now),
            load_escenas=lambda: self.project, load_bank_scenes=lambda: self.bank,
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_composite_scene"](scene, "test", NAME)
            while jobs:
                now, _, callback = heapq.heappop(jobs)
                callback()
        return phases, frames, white

    def test_support_is_only_configured_in_the_composite(self):
        script = self.scene["scripted_scene"]
        self.assertEqual(script, self.bank["datos"][NAME]["scene_data"]["scripted_scene"])
        self.assertEqual([phase["duration_ms"] for phase in script["phases"]], [120000, 60000, 114500])
        garden, wither, fireflies = script["phases"]
        self.assertEqual(garden["scripted_overrides"]["dance_fixed_looks"], [
            {"lamps": ["L9", "L10", "L15", "L17"], "mode": "white", "temp": 72, "brillo": 255},
        ])
        for phase in script["phases"]:
            source = self.project["datos"][phase["source_scene"]]["scripted_scene"]
            self.assertNotIn("brightness_support", source)
            self.assertNotIn("dance_fixed_looks", source)
        for phase in (wither, fireflies):
            self.assertEqual(set(phase["scripted_overrides"]["brightness_support"]["lamp_ids"]), SUPPORT)

    def test_dance_support_and_brighter_wither_preserve_the_timeline_and_ending(self):
        prior = deepcopy(self.scene)
        garden, wither, _ = prior["scripted_scene"]["phases"]
        del garden["scripted_overrides"]["dance_fixed_looks"]
        garden["scripted_overrides"]["brightness_support"] = {"lamp_ids": sorted(SUPPORT), "floor": 230}
        del wither["scripted_overrides"]["keyframes"]
        old_phases, before, _ = self.render(prior)
        phases, after, white = self.render(self.scene)
        self.assertEqual(phases, old_phases)
        self.assertEqual(phases[:2], [0, 120000])
        self.assertTrue(180000 <= phases[2] <= 180250)
        _, wither_start, firefly_start = phases
        outro_start = firefly_start + 60000

        for ip in RECTANGLE:
            with self.subTest(ip=ip):
                unchanged = lambda frame: frame[0] < 60000 or frame[0] >= firefly_start
                self.assertEqual(list(filter(unchanged, after[ip])), list(filter(unchanged, before[ip])))
                dance = [frame for frame in after[ip] if 60000 <= frame[0] < wither_start]
                if ip in SUPPORT:
                    self.assertEqual(white[ip][0], (60000, 255, 72))
                    self.assertEqual({(b, t) for _, b, t in white[ip]}, {(255, 72)})
                    self.assertTrue(all(ms < wither_start for ms, _, _ in white[ip]))
                else:
                    self.assertEqual(white[ip], [])
                    self.assertEqual(dance, [frame for frame in before[ip] if 60000 <= frame[0] < wither_start])
                    self.assertGreater(len({frame[-1] for frame in dance}), 2)

                old_wither = [frame for frame in before[ip] if wither_start <= frame[0] < firefly_start]
                new_wither = [frame for frame in after[ip] if wither_start <= frame[0] < firefly_start]
                self.assertEqual([frame[:3] for frame in new_wither], [frame[:3] for frame in old_wither])
                self.assertTrue(all(new[-1] >= old[-1] for new, old in zip(new_wither, old_wither)))
                self.assertGreater(max(new[-1] - old[-1] for new, old in zip(new_wither, old_wither)), 0)
                self.assertEqual(new_wither[0][1:], (285, 1.0, 255))
                self.assertEqual(new_wither[-1], old_wither[-1])

        for ip in SUPPORT:
            with self.subTest(ip=ip):
                background = {(h, s, b) for t, h, s, b in after[ip] if firefly_start <= t < outro_start}
                self.assertTrue(background)
                self.assertEqual(background, {(82, 0.38, 230)})
        for ip in RECTANGLE:
            self.assertEqual(after[ip][-1][1:], (16, 1.0, 255 if ip in FINAL_HIGH else 8))


if __name__ == "__main__":
    unittest.main()
