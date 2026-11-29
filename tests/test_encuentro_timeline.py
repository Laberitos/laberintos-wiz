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
NAME = "2C-M1-Encuentro-Maria_Vicente"
PERIMETER = ("L16", "L17", "L18", "L9", "L10", "L11", "L12", "L13", "L14", "L15")
MOVING = set(PERIMETER[::2])
SUPPORT = set(PERIMETER[1::2])
WARM_IMPACT_TEMP = 72


class EncuentroTimelineTests(unittest.TestCase):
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

    def start_scene(self, start_ms=0):
        self.state = {}
        self.events = []
        self.now_ms = start_ms
        self.jobs = []
        order = count()

        def schedule(delay, callback):
            heapq.heappush(self.jobs, (self.now_ms + delay, next(order), callback))

        def record(ip, mode, hue, saturation, temp, brightness):
            self.state[ip] = (mode, hue, saturation, temp, brightness)
            self.events.append((self.now_ms, ip, mode, brightness))

        def nothing(*args):
            pass

        self.runtime.update(
            math=math, fade_token=["test"], panels={}, lamp_status={},
            SCENE_LAMP_IPS=PERIMETER, get_lamp_id=lambda ip: ip,
            selected_devices={ip: FakeVar() for ip in PERIMETER},
            get_scene_timeline=lambda: (lambda: (self.now_ms - start_ms) / 1000, schedule),
            claim_lamps_for_manual_control=nothing,
            send_off=nothing, send_lamp_color_safe=nothing, send_lamp_white_scene=nothing,
            sync_espacio_laberintos_current_state=nothing,
            update_lamp_state=record, complete_scripted_stage=nothing,
        )
        self.runtime["run_scripted_sunset_sequence_scene"](
            {"scripted_scene": self.scene}, "test", NAME,
            start_at_ms=start_ms, manage_progress=False,
        )

    def advance(self, absolute_ms):
        with redirect_stdout(StringIO()):
            while self.jobs and self.jobs[0][0] <= absolute_ms:
                self.now_ms, _, callback = heapq.heappop(self.jobs)
                callback()
        self.now_ms = absolute_ms

    def test_bank_and_project_scripts_are_equal(self):
        self.assertEqual(self.scene, self.bank_scene)

    def test_opening_keeps_its_tone_until_the_brighter_warm_impact_at_150(self):
        self.start_scene()
        self.advance(30000)
        on = {ip for ip, state in self.state.items() if state[-1] > 0}
        self.assertEqual(on, {"L9", "L14", "L15"})
        self.assertEqual((self.state["L9"][0], self.state["L9"][3]), ("white", 4))
        self.assertEqual(self.state["L14"][1:3], (166, 1.0))
        self.advance(76000)
        self.assertEqual(self.state["L17"][1:3], (166, 1.0))
        self.assertEqual(self.state["L17"][-1], 255)
        self.assertEqual(self.state["L16"][-1], 0)
        self.advance(109999)
        self.assertEqual((self.state["L9"][0], self.state["L9"][3]), ("white", 4))
        self.assertEqual(self.state["L14"][0], "colour")
        self.assertEqual(self.state["L16"][-1], 0)
        self.advance(110000)
        self.assertEqual({(mode, temp, level) for mode, _, _, temp, level in self.state.values()},
                         {("white", WARM_IMPACT_TEMP, 255)})

    def test_chase_keeps_alternate_lamps_fixed_from_205(self):
        self.assertEqual(set(self.scene["clockwise_chase"]["lamps"]), MOVING)
        self.start_scene(start_ms=124999)
        self.advance(124999)
        self.assertTrue(all(self.state[ip][-1] == 255 for ip in PERIMETER))
        self.advance(125000)
        early = {ip: self.state[ip][-1] for ip in MOVING}
        self.advance(126600)
        self.assertNotEqual({ip: self.state[ip][-1] for ip in MOVING}, early)
        self.assertEqual({self.state[ip][3] for ip in PERIMETER}, {WARM_IMPACT_TEMP})
        self.advance(273999)
        fixed_events = [level for time, ip, _, level in self.events if time >= 125000 and ip in SUPPORT]
        self.assertTrue(all(level == 255 for level in fixed_events))
        self.assertTrue(all(self.state[ip][3:] == (WARM_IMPACT_TEMP, 255) for ip in SUPPORT))
        self.assertEqual({(self.state[ip][0], self.state[ip][3]) for ip in MOVING},
                         {("white", WARM_IMPACT_TEMP)})
        self.assertGreater(len({self.state[ip][-1] for ip in MOVING}), 1)

    def test_fast_red_sigh_never_returns_to_warm_during_handoff(self):
        self.start_scene(start_ms=273750)
        self.advance(274000)
        self.assertTrue(all(self.state[ip][:3] == ("colour", 6, 0.89) for ip in PERIMETER))
        self.assertTrue(all(self.state[ip][-1] == 24 for ip in PERIMETER))
        self.advance(277100)
        self.assertTrue(all(195 <= self.state[ip][-1] <= 210 for ip in PERIMETER))
        self.advance(278800)
        self.assertGreater(len({self.state[ip][-1] for ip in PERIMETER}), 1)
        self.assertFalse(any(time >= 274000 and mode == "white" for time, _, mode, _ in self.events))

    def test_ending_keeps_fuchsia_fade_and_warm_l18(self):
        self.start_scene(start_ms=323900)
        self.advance(324100)
        self.assertTrue(all(self.state[ip][:3] == ("colour", 349, 0.96) for ip in PERIMETER))
        self.advance(352250)
        self.assertTrue(all(self.state[ip][-1] == 0 for ip in PERIMETER if ip != "L18"))
        self.advance(357200)
        self.assertEqual(self.state["L18"][0], "white")
        self.assertTrue(110 <= self.state["L18"][-1] <= 145)
        self.advance(362300)
        self.assertEqual(self.state["L18"][3:], (4, 255))
        self.assertTrue(all(self.state[ip][-1] == 0 for ip in PERIMETER if ip != "L18"))


if __name__ == "__main__":
    unittest.main()
