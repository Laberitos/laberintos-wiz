from contextlib import redirect_stdout
from copy import deepcopy
import heapq
from io import StringIO
from itertools import count
import json
import math
from pathlib import Path
import unittest

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "7C-M1-Cenando_pez"
LAMPS = {f"L{number}" for number in range(8, 19)}
ORANGE = ("colour", 13, 0.9, 4000, 255)
BLUE = ("colour", 240, 1.0, 4000, 180)


class CenandoPezTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        cls.scene = project["datos"][NAME]["scripted_scene"]
        cls.bank_scene = bank["datos"][NAME]["scene_data"]["scripted_scene"]
        cls.next_look = project["datos"]["8C-M1-Barca_y_muerte_Vicente"]["scripted_scene"]["opening_state"]
        cls.runtime = load_functions(
            "run_scripted_cenando_pez_scene", "ease_in_out_sine", "safe_brightness",
            "get_scripted_lamp_ip", "interpolate_value", "interpolate_hue",
        )

    def start(self, script=None, start_ms=0):
        self.now = start_ms
        self.jobs = []
        self.state = {}
        self.history = {ip: [] for ip in LAMPS}
        order = count()

        def schedule(delay, callback):
            heapq.heappush(self.jobs, (self.now + delay, next(order), callback))

        def record(ip, mode, hue, sat, temp, brightness):
            frame = (mode, hue, sat, temp, brightness)
            self.state[ip] = frame
            self.history[ip].append((self.now, frame))

        def nothing(*args):
            pass

        self.runtime.update(
            math=math, fade_token=["test"], panels={}, lamp_status={},
            SCENE_LAMP_IPS=LAMPS, get_lamp_id=lambda ip: ip,
            selected_devices={ip: FakeVar() for ip in LAMPS},
            get_scene_timeline=lambda: (lambda: (self.now - start_ms) / 1000, schedule),
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, send_lamp_white_scene=nothing,
            sync_espacio_laberintos_current_state=nothing, update_lamp_state=record,
            start_scene_progress=nothing, finalizar_escena=nothing,
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_cenando_pez_scene"](
                {"scripted_scene": script or self.scene}, "test", NAME, start_at_ms=start_ms,
            )

    def advance(self, ms):
        while self.jobs and self.jobs[0][0] <= ms:
            self.now, _, callback = heapq.heappop(self.jobs)
            callback()
        self.now = ms

    def on_lamps(self):
        return {ip for ip, state in self.state.items() if state[-1] > 0}

    def test_duet_and_group_entries_match_the_requested_cues(self):
        self.assertEqual(self.scene, self.bank_scene)
        self.start()
        for ms, expected in (
            (10010, {"L18"}), (22999, {"L18"}), (23000, {"L16", "L18"}),
            (39999, {"L16", "L18"}), (40000, LAMPS - {"L8", "L14"}),
        ):
            with self.subTest(ms=ms):
                self.advance(ms)
                self.assertEqual(self.on_lamps(), expected)
                for ip in expected - {"L17"}:
                    self.assertEqual(self.state[ip], ORANGE)
        self.assertEqual(self.state["L17"], (*BLUE[:-1], 235))

    def test_seeking_to_the_duet_has_the_same_look(self):
        self.start(start_ms=31000)
        self.assertEqual(self.on_lamps(), {"L16", "L18"})
        self.assertEqual(self.state["L16"], ORANGE)
        self.advance(40000)
        self.assertEqual(self.on_lamps(), LAMPS - {"L8", "L14"})

    def test_new_lights_follow_the_warm_and_blue_cues(self):
        self.start()
        self.advance(48200)
        self.assertNotEqual(self.state["L17"][1], 240)
        self.advance(102281)
        for ip in ("L11", "L13", "L17", "L18"):
            self.assertEqual(self.state[ip], BLUE)
        for ip in ("L9", "L10", "L12", "L15", "L16"):
            self.assertEqual(self.state[ip], ORANGE)
        self.advance(150280)
        before_white = self.state.copy()
        self.advance(150281)
        self.assertEqual(self.on_lamps(), LAMPS - {"L8", "L14"})
        self.assertEqual({self.state[ip] for ip in self.on_lamps()}, {("white", 34, 0.0, 129, 255)})
        self.advance(158181)
        self.assertEqual(self.state, before_white)
        self.advance(165378)
        self.assertEqual({self.state[ip] for ip in self.on_lamps()}, {ORANGE})
        self.advance(220000)
        self.assertEqual(self.state["L11"], self.state["L18"])
        self.assertLess(self.state["L11"][1], 13)

    def test_opening_changes_do_not_shift_the_impact_or_later_cues(self):
        prior = deepcopy(self.scene)
        del prior["opening_duet"]
        del prior["l17_blue_change"]["lead_in"]
        prior["first_group_entry"].update(at_ms=21500, lamps=["L16", "L17", "L15", "L13", "L12"])
        for cue in ("blue_expansion", "unify_l16", "red_tension_transition"):
            prior[cue]["lamps"] = [ip for ip in prior[cue]["lamps"] if ip not in {"L9", "L10", "L11"}]
        self.start(prior)
        self.advance(390281)
        before = self.history
        self.start()
        self.advance(390281)
        for ip in LAMPS:
            unchanged = lambda item: item[0] < 21500 or item[0] >= 232304
            self.assertEqual(list(filter(unchanged, self.history[ip])), list(filter(unchanged, before[ip])))
        self.assertEqual(self.on_lamps(), {"L13", "L14", "L15"})

    def test_brightness_recovers_after_the_unchanged_impact(self):
        prior = deepcopy(self.scene)
        del prior["post_impact_transition"]["brightness_rise_ms"]
        self.start(prior)
        self.advance(260000)
        before = self.history
        self.start()
        self.advance(260000)
        for ip in LAMPS:
            old_impact = [entry for entry in before[ip] if 232304 <= entry[0] <= 235304]
            new_impact = [entry for entry in self.history[ip] if 232304 <= entry[0] <= 235304]
            self.assertEqual(new_impact, old_impact)
            self.assertEqual(
                [(ms, frame[:-1]) for ms, frame in before[ip]],
                [(ms, frame[:-1]) for ms, frame in self.history[ip]],
            )
        self.assertEqual(self.state["L13"][-1], 255)
        self.assertLess(before["L13"][-1][1][-1], 220)

    def test_deep_breathing_and_fixed_wave_lamps_then_original_handoff_to_8c(self):
        self.start()
        self.advance(390281)

        def brightness_between(ip, start, end):
            return [frame[-1] for ms, frame in self.history[ip] if start <= ms < end]

        for start_ms in (323281, 330281, 337281):
            breath = [frame[-1] for ms, frame in self.history["L8"] if start_ms <= ms < start_ms + 7000 and frame[1] == 294]
            self.assertEqual(min(breath), 28)
            self.assertEqual(max(breath), 255)
            self.assertGreaterEqual(breath.count(255), 4)
            peak_index = breath.index(255)
            self.assertEqual(breath[:peak_index], sorted(breath[:peak_index]))
            self.assertEqual(breath[peak_index:], sorted(breath[peak_index:], reverse=True))
            self.assertLessEqual(max(abs(b - a) for a, b in zip(breath, breath[1:])), 10)
        for ip in ("L9", "L11", "L13"):
            self.assertEqual(set(brightness_between(ip, 344281, 374281)), {255})
        for ip in ("L10", "L12", "L17", "L18"):
            wave = brightness_between(ip, 344281, 374281)
            self.assertTrue(110 <= min(wave) < 116)
            self.assertGreaterEqual(max(wave), 250)

        end = self.next_look["colour"]
        self.assertEqual(self.on_lamps(), set(self.next_look["colour_lamps"]))
        for ip in self.on_lamps():
            self.assertGreaterEqual(max(brightness_between(ip, 382500, 384000)), 253)
            self.assertEqual(self.state[ip], ("colour", end["h"], end["s"], 4000, end["brillo"]))


if __name__ == "__main__":
    unittest.main()
