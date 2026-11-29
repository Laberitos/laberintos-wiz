import colorsys
from contextlib import redirect_stdout
from copy import deepcopy
import heapq
from io import StringIO
from itertools import count
import json
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
NAME = "8C-M1-Barca_y_muerte_Vicente"
LILAS = "9C-M1-Vicente_y_las_lilas"
FINALE = "10C-M1-Final"
SALUDO = "11C-M1-Saludo_final"
LAMPS = {f"L{number}" for number in range(8, 19)}
SUPPORT = {"L11", "L16"}
LILAS_WHITE = {"L9": 255, "L10": 230, "L18": 255}


class BarcaVicenteTimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        projects = json.loads((ROOT / "proyectos.json").read_text(encoding="utf-8"))
        cls.scene = project["datos"][NAME]["scripted_scene"]
        cls.bank_scene = bank["datos"][NAME]["scene_data"]["scripted_scene"]
        cls.lilas = project["datos"][LILAS]["scripted_scene"]
        cls.bank_lilas = bank["datos"][LILAS]["scene_data"]["scripted_scene"]
        cls.final = project["datos"][FINALE]["scripted_scene"]
        cls.bank_final = bank["datos"][FINALE]["scene_data"]["scripted_scene"]
        cls.saludo = project["datos"][SALUDO]["scripted_scene"]
        cls.bank_saludo = bank["datos"][SALUDO]["scene_data"]["scripted_scene"]
        cls.show_order = projects["datos"]["LABERINTOS_2026"]["escenas"]
        cls.scene_order = project["orden"]
        cls.runtime = load_functions(
            "run_scripted_barca_muerte_vicente_scene", "ease_in_out_sine", "safe_brightness",
            "get_scripted_lamp_ip", "interpolate_value", "interpolate_hue",
            "run_scripted_sunset_sequence_scene",
            "get_espacio_midi_flower_overlay_state", "active_scene_allows_flower_sink",
            "get_active_flower_sink_window", "active_scene_uses_realtime_timeline",
            "start_espacio_midi_flower_sink", "trigger_all_espacio_midi_flower_sink",
            "get_espacio_midi_flower_moment", "flower_color_tuple",
            "show_flower_sink_window", "format_scene_elapsed",
            initial_globals={"ESPACIO_MIDI_FLOWER_DURATION_MS": 15000},
        )

    def simulate(self, script):
        now = 0
        jobs = []
        order = count()
        frames = {lamp: {} for lamp in LAMPS}
        finished = []

        def schedule(delay, callback):
            heapq.heappush(jobs, (now + delay, next(order), callback))

        def record(ip, mode, hue, sat, temp, brightness):
            frames[ip][now] = (mode, hue, sat, temp, brightness)

        def nothing(*args):
            pass

        self.runtime.update(
            math=math, fade_token=["test"], panels={}, lamp_status={},
            SCENE_LAMP_IPS=LAMPS, get_lamp_id=lambda ip: ip,
            selected_devices={ip: FakeVar() for ip in LAMPS},
            get_scene_timeline=lambda: (lambda: now / 1000, schedule),
            claim_lamps_for_manual_control=nothing, send_off=nothing,
            send_lamp_color_safe=nothing, sync_espacio_laberintos_current_state=nothing,
            update_lamp_state=record, start_scene_progress=nothing,
            finalizar_escena=lambda *_: finished.append(now),
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_barca_muerte_vicente_scene"](
                {"scripted_scene": script}, "test", NAME,
            )
        while jobs:
            now, _, callback = heapq.heappop(jobs)
            callback()
        self.assertEqual(finished, [355000])
        return frames

    def sequence_at(self, script, name, ms=0, *, finish=False, pad=None, until_ms=None):
        states = {}
        off_commands = set()
        now = 0
        jobs = []
        order = count()

        def schedule(delay, callback):
            if finish or until_ms is not None:
                heapq.heappush(jobs, (now + delay, next(order), callback))

        def record(ip, mode, hue, sat, temp, brightness):
            states[ip] = (mode, hue, sat, brightness)

        def nothing(*args):
            pass

        def apply_pad(ip, step, brightness):
            record(ip, step["mode"], step["h"], step["s"], step["temp"], brightness)

        moment_config = self.lilas["manual_midi_window"]["moments"]
        flower_defaults = (320, 0.96, 255), (224, 0.98, 255)
        self.runtime.update(
            colorsys=colorsys, math=math, uuid=uuid, fade_token=["test"], panels={},
            SCENE_LAMP_IPS=LAMPS, get_lamp_id=lambda ip: ip,
            active_scene_runtime={"name": name, "data": {"scripted_scene": script}},
            escena_en_ejecucion=True, espacio_midi_flower_states={},
            selected_devices={ip: FakeVar() for ip in LAMPS},
            get_scene_timeline=lambda: (lambda: now / 1000, schedule),
            claim_lamps_for_manual_control=nothing, send_off=off_commands.add,
            send_lamp_color_safe=nothing, send_lamp_white_scene=nothing,
            sync_espacio_laberintos_current_state=nothing,
            update_lamp_state=record, complete_scripted_stage=nothing,
            ESPACIO_MIDI_FLOWER_MOMENTS=tuple(
                dict(moment, from_color=flower_defaults[0], to_color=flower_defaults[1])
                for moment in moment_config
            ),
            ESPACIO_MIDI_FLOWER_VIOLET=flower_defaults[0], ESPACIO_MIDI_FLOWER_BLUE=flower_defaults[1],
            get_sequence_ordered_lamp_ips=sorted, is_espacio_lamp_connected=lambda ip: True,
            apply_espacio_midi_flower_state=apply_pad, espacio_status_var=FakeVar(),
            get_midi_note=nothing, root=SimpleNamespace(after=nothing),
            time=SimpleNamespace(monotonic=lambda: now / 1000),
        )
        with redirect_stdout(StringIO()):
            self.runtime["run_scripted_sunset_sequence_scene"](
                {"scripted_scene": script}, "test", name, start_at_ms=ms, manage_progress=False,
            )
            if pad is not None:
                self.runtime["panels"] = dict.fromkeys(LAMPS)
                self.assertTrue(self.runtime["trigger_all_espacio_midi_flower_sink"](pad))
                self.runtime["panels"] = {}
            while jobs and (until_ms is None or ms + jobs[0][0] <= until_ms):
                now, _, callback = heapq.heappop(jobs)
                callback()
        if finish:
            self.assertEqual(now + ms, script["duration_ms"])
        return states, off_commands

    def test_only_brightness_changes_in_the_reinforced_segments(self):
        reinforced = deepcopy(self.scene)
        del reinforced["machine_build"]["fixed_colours"]
        prior = deepcopy(reinforced)
        prior["machine_build"].update(base_brightness_start=72, base_brightness_end=150)
        del prior["navigation_wave"]["fixed_lamps"]
        del prior["medium_navigation"]["fixed_lamps"]
        prior["low_navigation"].update(brillo_min=45, brillo_max=125)
        before = self.simulate(prior)
        after = self.simulate(reinforced)

        for lamp in sorted(LAMPS):
            with self.subTest(lamp=lamp):
                self.assertEqual(before[lamp].keys(), after[lamp].keys())
                for ms, old_frame in before[lamp].items():
                    new_frame = after[lamp][ms]
                    self.assertEqual(new_frame[:-1], old_frame[:-1], (lamp, ms))
                    if 56000 <= ms < 135000 and lamp != "L8":
                        self.assertGreaterEqual(new_frame[-1], max(115, old_frame[-1]))
                    elif lamp in SUPPORT and (218000 <= ms < 231000 or 254000 <= ms < 309000):
                        self.assertEqual(new_frame[-1], 255)
                    elif 309000 <= ms < 354000:
                        self.assertGreaterEqual(new_frame[-1], old_frame[-1])
                    else:
                        self.assertEqual(new_frame, old_frame, (lamp, ms))

    def test_machine_support_keeps_the_other_beats_and_hands_off_to_the_shore(self):
        self.assertEqual(self.scene, self.bank_scene)
        prior = deepcopy(self.scene)
        del prior["machine_build"]["fixed_colours"]
        before = self.simulate(prior)
        after = self.simulate(self.scene)
        support_lamps = {"L12", "L17"}
        warm = ("colour", 48, 0.2, 4000, 245)

        for lamp in LAMPS - support_lamps:
            self.assertEqual(after[lamp], before[lamp])
        for lamp in support_lamps:
            track = after[lamp]
            self.assertEqual(track.keys(), before[lamp].keys())
            for ms, frame in track.items():
                if ms < 56000 or ms > 147500:
                    self.assertEqual(frame, before[lamp][ms])
                elif 57250 <= ms <= 135000:
                    self.assertEqual(frame, warm)
            self.assertEqual(track[56000][-1], 255)
            self.assertGreater(track[56500][-1], warm[-1])
            self.assertLess(track[56500][2], track[56000][2])
            self.assertAlmostEqual(track[135200][1], warm[1], delta=0.1)

    def test_navigation_hands_off_l9_and_l18_to_lilas_without_turning_them_off(self):
        frames = self.simulate(self.scene)
        for lamp in SUPPORT:
            self.assertEqual(frames[lamp][309000][-1], 255)
        low = [
            frame[-1] for track in frames.values() for ms, frame in track.items()
            if 312500 <= ms < 342000
        ]
        self.assertEqual(min(low), 75)
        self.assertLessEqual(max(low), 145)
        self.assertGreaterEqual(max(low), 144)
        for lamp in ("L9", "L18"):
            self.assertTrue(all(frame[-1] > 0 for ms, frame in frames[lamp].items() if ms >= 342000))
        last = {lamp: track[max(track)] for lamp, track in frames.items()}
        self.assertEqual({lamp for lamp, frame in last.items() if frame[-1] > 0}, {"L9", "L18"})
        self.assertEqual(last["L9"], ("colour", 42, 0.45, 4000, 205))
        self.assertEqual(last["L18"], ("colour", 42, 0.45, 4000, 230))
        opening, off_commands = self.sequence_at(self.lilas, LILAS)
        self.assertEqual({lamp for lamp, state in opening.items() if state[-1] > 0}, {"L9", "L18"})
        for lamp in ("L9", "L18"):
            self.assertEqual(opening[lamp], (*last[lamp][:3], last[lamp][-1]))
            self.assertNotIn(lamp, off_commands)

    def test_lilas_build_and_party_have_more_light_without_shifting_the_cues(self):
        self.assertEqual(self.lilas, self.bank_lilas)

        def state(ms):
            return self.sequence_at(self.lilas, LILAS, ms)[0]

        for ms in (0, 7000, 35000, 59099):
            with self.subTest(ms=ms):
                current = state(ms)
                self.assertEqual(current["L9"], ("colour", 42, 0.45, 205))
                self.assertEqual(current["L18"], ("colour", 42, 0.45, 230))
        self.assertEqual(state(59100)["L9"], ("colour", 224, 0.98, 255))
        self.assertEqual(state(59100)["L18"], ("colour", 42, 0.45, 255))
        for ms, lamp, peak in (
            (14000, "L10", 145), (21000, "L11", 145), (28000, "L12", 145),
            (35000, "L13", 145), (42000, "L15", 165), (49000, "L16", 165),
            (56000, "L14", 165), (56000, "L17", 165),
        ):
            with self.subTest(lamp=lamp):
                self.assertEqual(state(ms - 1)[lamp][-1], 0)
                self.assertTrue(0 < state(ms + 500)[lamp][-1] < peak)
                self.assertEqual(state(ms + 1250)[lamp][-1], peak)
        self.assertEqual({state(59100)[lamp][-1] for lamp in LAMPS - {"L8"}}, {255})
        party = [state(ms) for ms in range(60500, 62000, 80)]
        for lamp in ("L14", "L17"):
            brightness = {frame[lamp][-1] for frame in party}
            self.assertGreaterEqual(min(brightness), 145)
            self.assertGreater(max(brightness) - min(brightness), 50)
        self.assertTrue(all(frame["L15"][-1] == frame["L16"][-1] == 255 for frame in party))
        self.assertEqual(state(98700)["L17"][1], 313)
        self.assertEqual(state(148200)["L18"][1], 313)

    def test_lilas_preserves_the_manual_window_and_the_handoff_to_scene_ten(self):
        window = self.lilas["manual_midi_window"]
        self.assertEqual((window["start_ms"], window["end_ms"]), (210000, 350000))
        self.assertEqual(window["return_to_scene_from_ms"], 312000)
        self.assertEqual(window["exclude_lamps"], ["L8"])
        self.assertEqual(
            [(moment["duration_ms"], moment["to_color"]["brillo"]) for moment in window["moments"]],
            [(15000, 255), (15000, 205), (15000, 145), (15000, 90)],
        )
        end, _ = self.sequence_at(self.lilas, LILAS, 353000, finish=True)
        opening, _ = self.sequence_at(self.final, FINALE)
        for frame in (end, opening):
            self.assertEqual({lamp for lamp, state in frame.items() if state[-1] > 0}, {"L11"})
        self.assertEqual(end["L11"], opening["L11"])

    def test_late_lilas_pads_light_the_rectangle_and_do_not_overrun_the_scene(self):
        self.sequence_at(self.lilas, LILAS, 294000, pad=1)
        self.assertNotIn("scene_start_ms", self.runtime["espacio_midi_flower_states"]["L11"])
        self.sequence_at(self.lilas, LILAS, 311000, pad=1)
        self.assertEqual(self.runtime["espacio_midi_flower_states"]["L9"]["scene_start_ms"], 311000)

        for stage, hue in enumerate((320, 334, 347, 0), start=1):
            with self.subTest(stage=stage):
                state, _ = self.sequence_at(self.lilas, LILAS, 349000, pad=stage)
                self.assertEqual(state["L8"][-1], 0)
                self.assertEqual({(state[ip][1], state[ip][-1]) for ip in LAMPS - {"L8"}}, {(hue, 255)})
                overlays = self.runtime["espacio_midi_flower_states"]
                self.assertEqual(set(overlays), LAMPS - {"L8"})
                self.assertEqual({state["duration_ms"] for state in overlays.values()}, {4103})

        elapsed = self.runtime["active_scene_runtime"]
        elapsed["elapsed_ms"] = 352400
        _, brightness = self.runtime["get_espacio_midi_flower_overlay_state"](
            "L9", 0, ({"mode": "off", "h": 240, "s": 1.0}, 0),
        )
        self.assertTrue(0 < brightness < 50)
        elapsed["elapsed_ms"] = 350000
        self.assertFalse(self.runtime["trigger_all_espacio_midi_flower_sink"](1))
        self.assertIn("05:50", self.runtime["espacio_status_var"].get())

        end, _ = self.sequence_at(self.lilas, LILAS, 349000, finish=True, pad=1)
        self.assertEqual({ip for ip, state in end.items() if state[-1] > 0}, {"L11"})
        self.assertEqual(end["L11"], ("colour", 224, 0.98, 255))
        self.assertFalse(self.runtime["espacio_midi_flower_states"])

    def test_lilas_white_support_starts_at_three_minutes_and_joins_the_blue_close(self):
        expected = {ip: ("white", 40, 0.2, brightness) for ip, brightness in LILAS_WHITE.items()}
        for ms in (179999, 180000, 210000, 311999):
            with self.subTest(ms=ms):
                frame, _ = self.sequence_at(self.lilas, LILAS, ms)
                white = {ip: look for ip, look in frame.items() if look[0] == "white"}
                self.assertEqual(white, {} if ms < 180000 else expected)
        frame, _ = self.sequence_at(self.lilas, LILAS, 312000)
        self.assertEqual({frame[ip] for ip in LAMPS - {"L8"}}, {("colour", 240, 1.0, 90)})

    def test_all_four_lilas_pads_return_the_three_support_lamps_to_white(self):
        expected = {ip: ("white", 40, 0.2, brightness) for ip, brightness in LILAS_WHITE.items()}
        for stage, moment in enumerate(self.lilas["manual_midi_window"]["moments"], start=1):
            with self.subTest(stage=stage):
                frame, _ = self.sequence_at(self.lilas, LILAS, 211000, pad=stage)
                self.assertEqual({frame[ip][1] for ip in LAMPS - {"L8"}}, {moment["from_color"]["h"]})
                mid, _ = self.sequence_at(self.lilas, LILAS, 211000, pad=stage, until_ms=225700)
                self.assertTrue(all(mid[ip][0] == "colour" and mid[ip][2] < 0.3 for ip in LILAS_WHITE))
                frame, _ = self.sequence_at(self.lilas, LILAS, 211000, pad=stage, until_ms=226200)
                self.assertEqual({ip: frame[ip] for ip in LILAS_WHITE}, expected)
                target = moment["to_color"]
                remaining = LAMPS - LILAS_WHITE.keys() - {"L8"}
                self.assertEqual({frame[ip] for ip in remaining}, {("colour", target["h"], target["s"], target["brillo"])})

    def test_finale_exchanges_l17_and_l14_at_the_end_of_the_pause(self):
        self.assertEqual(self.final, self.bank_final)

        def state(ms):
            return self.sequence_at(self.final, FINALE, ms)[0]

        for ms in (200000, 218050, 245999):
            with self.subTest(ms=ms):
                frame = state(ms)
                self.assertEqual(frame["L17"][-1], 0)
                self.assertEqual(frame["L14"], frame["L16"])
                self.assertEqual(frame["L14"][:3], ("colour", 191, 0.99))
                self.assertGreater(frame["L14"][-1], 0)
                self.assertEqual(frame["L18"][:3], ("white", 35, 0.32))

        warm = ("white", 35, 0.32, 255)
        for ms in (246000, 246849):
            self.assertEqual(state(ms)["L14"][-1], 0)
            self.assertEqual(state(ms)["L17"], warm)
        for ms in (246850, 250000, 273999):
            frame = state(ms)
            self.assertEqual(frame["L14"], warm)
            self.assertEqual(frame["L17"], warm)
            self.assertEqual(frame["L18"][:3], warm[:3])
            self.assertEqual(frame["L16"][0], "colour")

    def test_finale_fades_the_warm_pair_then_l18_then_l8(self):
        def state(ms):
            return self.sequence_at(self.final, FINALE, ms)[0]

        for ms in (274000, 275420, 279000, 282000):
            with self.subTest(ms=ms):
                frame = state(ms)
                self.assertEqual({ip for ip, lamp in frame.items() if lamp[-1] > 0}, {"L8", "L14", "L17", "L18"})
                self.assertEqual(frame["L14"], frame["L17"])
                self.assertEqual(frame["L14"][:3], ("white", 35, 0.32))
        self.assertLess(state(282000)["L17"][-1], state(279000)["L17"][-1])
        self.assertEqual({ip for ip, lamp in state(284000).items() if lamp[-1] > 0}, {"L8", "L18"})
        self.assertTrue(0 < state(289000)["L18"][-1] < 255)
        self.assertEqual(state(289000)["L8"][-1], 255)
        self.assertEqual({ip for ip, lamp in state(294000).items() if lamp[-1] > 0}, {"L8"})
        self.assertTrue(0 < state(299000)["L8"][-1] < 255)
        end, _ = self.sequence_at(self.final, FINALE, 303000, finish=True)
        self.assertFalse(any(lamp[-1] for lamp in end.values()))

    def test_saludo_fades_all_show_lamps_to_white_and_leaves_them_on(self):
        self.assertEqual(self.show_order[-2:], [FINALE, SALUDO])
        self.assertEqual(self.scene_order[-2:], [FINALE, SALUDO])
        self.assertEqual(self.saludo, self.bank_saludo)
        self.assertEqual(set(self.saludo["target_lamps"]), LAMPS)
        self.assertEqual(self.saludo["steps"][0]["color"]["temp"], 107)
        self.assertEqual(self.saludo["duration_ms"], 7000)

        previous = -1
        for ms in (0, 1750, 3500, 5250, 6800):
            with self.subTest(ms=ms):
                state, _ = self.sequence_at(self.saludo, SALUDO, ms)
                self.assertEqual(set(state), LAMPS)
                self.assertEqual({lamp[0] for lamp in state.values()}, {"white"})
                brightness, = {lamp[-1] for lamp in state.values()}
                self.assertGreater(brightness, previous)
                self.assertLess(brightness, 255)
                if ms == 0:
                    self.assertEqual(brightness, 0)
                previous = brightness

        end, _ = self.sequence_at(self.saludo, SALUDO, 5250, finish=True)
        self.assertEqual({(lamp[0], lamp[-1]) for lamp in end.values()}, {("white", 255)})
