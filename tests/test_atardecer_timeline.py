from contextlib import redirect_stdout
import heapq
from io import StringIO
from itertools import count
import json
import math
from pathlib import Path
import unittest

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "3C-M2-Vicente_navega_con_Franc"
STATIC = "3C-M2.2-Francisco_saca_la_mano_atardecer"
CUES = (
    (0, 3000, ("L14",), 57, 0.96),
    (5000, 5000, ("L13", "L15"), 49, 0.58),
    (16000, 5000, ("L16", "L12"), 43, 0.64),
    (27000, 5000, ("L17", "L11"), 37, 0.68),
    (38000, 5000, ("L18", "L10"), 32, 0.72),
    (49000, 5000, ("L9",), 28, 0.76),
)
LAMPS = {lamp for _, _, group, _, _ in CUES for lamp in group}


class AtardecerTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.active = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))["datos"]
        cls.bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))["datos"]
        cls.scene = cls.active[NAME]["scripted_scene"]

    def test_original_entrances_keep_their_fades_and_hold_full_brightness(self):
        self.assertEqual(self.scene, self.bank[NAME]["scene_data"]["scripted_scene"])
        self.assertEqual(self.scene["duration_ms"], 60000)
        self.assertEqual(len(self.scene["steps"]), len(CUES))
        now = 0
        state = {}
        jobs = []
        order = count()
        finished_at = []

        def schedule(delay, callback):
            heapq.heappush(jobs, (now + delay, next(order), callback))

        def advance(until):
            nonlocal now
            while jobs and jobs[0][0] <= until:
                now, _, callback = heapq.heappop(jobs)
                callback()

        def record(ip, mode, hue, sat, temp, brightness):
            state[ip] = (mode, hue, sat, brightness)

        def nothing(*args):
            pass

        runtime = load_functions("run_scripted_sunset_sequence_scene", "safe_brightness", "get_scripted_lamp_ip")
        runtime.update(
            math=math, fade_token=["test"], panels={}, SCENE_LAMP_IPS=LAMPS,
            get_lamp_id=lambda ip: ip, selected_devices={ip: FakeVar() for ip in LAMPS},
            get_scene_timeline=lambda: (lambda: now / 1000, schedule),
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, sync_espacio_laberintos_current_state=nothing,
            update_lamp_state=record, complete_scripted_stage=lambda *_: finished_at.append(now),
        )
        with redirect_stdout(StringIO()):
            runtime["run_scripted_sunset_sequence_scene"](
                {"scripted_scene": self.scene}, "test", NAME, manage_progress=False,
            )
            lit = {}
            for step, (at, fade, group, hue, sat) in zip(self.scene["steps"], CUES):
                with self.subTest(at=at):
                    self.assertEqual((step["at_ms"], step["fade_ms"], tuple(step["lamps"])), (at, fade, group))
                    advance(at)
                    self.assertEqual({ip: look for ip, look in state.items() if look[-1] > 0}, lit)
                    advance(at + fade // 2)
                    for ip in group:
                        self.assertEqual(state[ip][:3], ("colour", hue, sat))
                        self.assertTrue(100 <= state[ip][-1] <= 155)
                    lit.update(dict.fromkeys(group, ("colour", hue, sat, 255)))
                    advance(at + fade)
                    self.assertEqual({ip: look for ip, look in state.items() if look[-1] > 0}, lit)
            advance(60000)
        self.assertEqual(finished_at, [60000])
        self.assertEqual(state, lit)

    def test_the_static_return_matches_the_final_sunset_in_both_storage_formats(self):
        final = {lamp: step["color"] for step in self.scene["steps"] for lamp in step["lamps"]}
        for scene in (self.active[STATIC], self.bank[STATIC]["scene_data"]):
            self.assertFalse(scene.get("scripted_scene"))
            self.assertEqual((scene["fade_in"], scene["fade_out"]), (0, 0))
            self.assertEqual(set(scene["lamparas"]), LAMPS)
            for lamp, colour in final.items():
                static = scene["lamparas"][lamp]
                expected = dict(colour, state="on", modo="colour")
                self.assertEqual(scene[static["ip"]], expected)
                self.assertEqual(static, dict(expected, ip=static["ip"]))
