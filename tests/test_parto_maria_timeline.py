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
NAME = "3C-M1-Parto_de_Maria"
PERIMETER = ("L16", "L17", "L18", "L9", "L10", "L11", "L12", "L13", "L14", "L15")
SUPPORT = set(PERIMETER[1::2])
MOVING = set(PERIMETER[::2])


class PartoMariaTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        active = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.scene = active["datos"][NAME]["scripted_scene"]
        cls.bank_scene = bank["datos"][NAME]["scene_data"]["scripted_scene"]
        cls.runtime = load_functions(
            "run_scripted_maria_birth_scene", "get_scripted_lamp_ip", "safe_brightness",
        )

    def start_scene(self, scene, start_ms=0, offline=()):
        self.state = {}
        self.events = []
        self.now_ms = start_ms
        self.jobs = []
        self.finished = []
        self.online = {ip: ip not in offline for ip in (*PERIMETER, "L19", "L20")}
        order = count()

        def schedule(delay, callback):
            heapq.heappush(self.jobs, (self.now_ms + delay, next(order), callback))

        def record(ip, mode, hue, saturation, temp, brightness):
            state = (mode, hue, saturation, temp, brightness)
            self.state[ip] = state
            self.events.append((self.now_ms, ip, state))

        def nothing(*args):
            pass

        self.runtime.update(
            math=math, fade_token=["test"], panels={}, lamp_status=self.online,
            SCENE_LAMP_IPS=PERIMETER, get_lamp_id=lambda ip: ip,
            get_sequence_ordered_lamp_ips=lambda ips: ips,
            get_lamp_group=lambda ip: "efectos",
            selected_devices={ip: FakeVar() for ip in PERIMETER},
            get_scene_timeline=lambda: (lambda: self.now_ms / 1000, schedule),
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, send_lamp_white_scene=nothing, send_color_to_lamps=nothing,
            sync_espacio_laberintos_current_state=nothing, update_lamp_state=record,
            get_current_fade_state=lambda ip: {"mode": "white", "temp": 4, "brightness": 255},
            finalizar_escena=lambda token, name: self.finished.append(name),
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_maria_birth_scene"](
                {"scripted_scene": scene}, "test", NAME, start_at_ms=start_ms,
            )

    def advance(self, absolute_ms):
        while self.jobs and self.jobs[0][0] <= absolute_ms:
            self.now_ms, _, callback = heapq.heappop(self.jobs)
            callback()
        self.now_ms = absolute_ms

    def test_bank_and_project_keep_the_same_alternating_fixture_map(self):
        self.assertEqual(self.scene, self.bank_scene)
        config = self.scene["opening_fixed_support"]
        self.assertEqual(config["start_ms"], 90000)
        self.assertEqual(set(config["lamps"]), SUPPORT)

    def test_only_support_lamps_change_and_not_before_130_or_after_435(self):
        prior = {key: value for key, value in self.scene.items() if key != "opening_fixed_support"}
        self.start_scene(prior)
        self.advance(325200)
        original = self.events
        self.start_scene(self.scene)
        self.advance(325200)

        def unchanged(event):
            time, ip, _ = event
            return time < 90000 or time >= 275000 or ip in MOVING

        self.assertEqual(list(filter(unchanged, self.events)), list(filter(unchanged, original)))
        self.assertEqual(self.finished, [NAME])
        self.assertFalse({"L19", "L20"} & self.state.keys())

    def test_support_holds_full_brightness_for_each_phase_then_releases(self):
        self.start_scene(self.scene)
        for ms, expected in (
            (90180, ("white", 30, 0.0, 0, 255)),
            (116000, ("white", 30, 0.0, 0, 255)),
            (151000, ("colour", 13, 0.99, 4, 255)),
            (215500, ("colour", 32, 0.98, 4, 255)),
            (255000, ("colour", 48, 1.0, 4, 255)),
            (275160, ("white", 30, 0.0, 0, 8)),
            (292160, ("white", 30, 0.0, 0, 0)),
        ):
            with self.subTest(ms=ms):
                self.advance(ms)
                self.assertEqual({self.state[ip] for ip in SUPPORT}, {expected})
        during_strobe = {
            state[-1] for time, ip, state in self.events
            if 240000 <= time < 275000 and ip in MOVING
        }
        self.assertEqual(during_strobe, {8, 255})

    def test_support_resumes_at_its_current_look_if_it_reconnects(self):
        self.start_scene(self.scene, start_ms=209000, offline=("L13",))
        self.assertNotIn("L13", self.state)
        self.online["L13"] = True
        self.advance(209160)
        self.assertEqual(self.state["L13"], ("colour", 32, 0.98, 4, 255))


if __name__ == "__main__":
    unittest.main()
