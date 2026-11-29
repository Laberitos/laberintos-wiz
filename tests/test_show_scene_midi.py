from collections import defaultdict
from contextlib import redirect_stdout
from copy import deepcopy
import colorsys
import heapq
from io import StringIO
from itertools import count
import json
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

from tablero.scene_timing import get_scene_timing
from tablero.virtual_lamps import VirtualStage
from test_scene_midi_override import FakeVar, load_functions


ROOT = Path(__file__).resolve().parents[1]
SHOW_IPS = tuple(f"192.168.0.{108 + index}" for index in range(11))


def no_op(*args, **kwargs):
    pass


class InlineThread:
    def __init__(self, target, args=(), **kwargs):
        self.start = lambda: target(*args)
        self.join = no_op


class SimulatedScene:
    def __init__(self, runtime, scenes, bank):
        self.runtime = runtime
        self.now = 0
        self.jobs = []
        self.order = count()
        self.stage = VirtualStage()
        self.frames = defaultdict(list)
        self.finished = []
        self.started = set()
        self.queue = []
        self.delay_output = False
        self.off_violations = []
        stage_send = self.stage.send

        def send(ip, message):
            if message["params"].get("state") and runtime["is_scene_lamp_temporarily_off"](ip):
                self.off_violations.append((self.now, ip))
            stage_send(ip, message)

        self.stage.send = send
        for key in (
            "claim_lamps_for_manual_control", "update_panel_visual", "set_panel_mode",
            "sync_espacio_laberintos_current_state", "refresh_espacio_midi_leds", "start_scene_progress",
            "set_estado_escena", "stop_all_active_effects", "update_midi_scene_execution_led",
            "close_rehearsal_clock", "start_scene_timer", "finish_scene_timer", "apply_scene_effects_for_execution",
            "avanzar_lista_escenas_si_corresponde",
        ):
            runtime[key] = no_op
        runtime.update(
            math=math, json=json, colorsys=colorsys, uuid=uuid,
            time=SimpleNamespace(monotonic=lambda: self.now / 1000, sleep=no_op),
            asyncio=SimpleNamespace(run_coroutine_threadsafe=self.run_send),
            threading=SimpleNamespace(Thread=InlineThread),
            root=SimpleNamespace(after=self.schedule),
            get_scene_timeline=lambda: (lambda: self.now / 1000, self.schedule),
            load_escenas=lambda: deepcopy(scenes), load_bank_scenes=lambda: bank,
            SIMULATION_MODE=False, rehearsal_clock=None, ultima_idx_escena=None,
            escena_en_ejecucion=False, fade_token=[None], active_scene_runtime={},
            scene_midi_muted_ips=set(), espacio_midi_effect_ips=set(), espacio_midi_flower_states={},
            espacio_midi_hold_states={}, effect_retired_ips={"atardecer": set()},
            espacio_midi_action_var=FakeVar("toggle"), espacio_midi_trigger_var=FakeVar(),
            espacio_status_var=FakeVar(), scene_progress_var=FakeVar(),
            SCENE_LAMP_IPS=SHOW_IPS, LAMP_IPS=SHOW_IPS,
            panels={ip: SimpleNamespace(ip=ip, last_mode="colour", last_hue=0, last_sat=1,
                                       last_temp=4000, last_brillo=0, mode_var=FakeVar(),
                                       brillo_var=FakeVar(), temp_var=FakeVar()) for ip in SHOW_IPS},
            selected_devices={ip: FakeVar() for ip in SHOW_IPS},
            lamp_status=dict.fromkeys(SHOW_IPS, True), lamp_state={}, bulb_states={}, lamp_names={},
            get_lamp_id=self.lamp_id, get_lamp_group=lambda ip: "efectos" if ip != SHOW_IPS[0] else "atmosfera",
            get_sequence_ordered_lamp_ips=lambda ips: sorted(ips),
            get_espacio_cell_for_apc_note=lambda note: divmod(note, 6),
            get_espacio_lamp_at=lambda row, col: self.lamp_id(SHOW_IPS[6 * row + col]),
            is_espacio_lamp_connected=lambda ip: runtime["lamp_status"][ip],
            get_lamp_ip_by_id=lambda lamp_id: next(ip for ip in SHOW_IPS if self.lamp_id(ip) == lamp_id),
            get_wiz=self.stage.lamp, get_or_create_event_loop=lambda: SimpleNamespace(is_running=lambda: True),
            PilotBuilder=self.pilot, FADE_MAX_SECONDS=30, FADE_SECONDS_PER_BRIGHTNESS_STEP=0.125,
            get_scene_timing=get_scene_timing, get_active_flower_sink_window=lambda: {},
            get_espacio_midi_flower_overlay_state=lambda *args, **kwargs: None,
        )
        original_update = runtime["update_lamp_state"]
        original_finish = runtime["finalizar_escena"]

        def update(ip, mode, h, s, temp, brightness):
            self.frames[ip].append((self.now, (mode, h, s, temp, brightness)))
            original_update(ip, mode, h, s, temp, brightness)

        def finish(token, name):
            self.finished.append((self.now, name))
            original_finish(token, name)

        runtime["update_lamp_state"] = update
        runtime["finalizar_escena"] = finish

    @staticmethod
    def lamp_id(ip):
        return f"L{int(ip.rsplit('.', 1)[1]) - 100}"

    @staticmethod
    def pilot(brightness, rgb=None, colortemp=None):
        params = {"dimming": brightness}
        params.update(zip(("r", "g", "b"), rgb) if rgb is not None else {"temp": colortemp})
        return SimpleNamespace(set_pilot_message=lambda state: {
            "method": "setPilot", "params": {**params, "state": state},
        })

    def run_send(self, coroutine, loop):
        if self.delay_output:
            self.queue.append(coroutine)
        else:
            self.drain_send(coroutine)

    @staticmethod
    def drain_send(coroutine):
        try:
            coroutine.send(None)
        except StopIteration:
            return
        raise AssertionError("Unexpected asynchronous virtual output")

    def schedule(self, delay, callback, *args):
        heapq.heappush(self.jobs, (self.now + delay, next(self.order), callback, args))

    def advance(self, until):
        while self.jobs and self.jobs[0][0] <= until:
            self.now, _, callback, args = heapq.heappop(self.jobs)
            callback(*args)
        self.now = until

    def start(self, name):
        self.runtime["aplicar_escena"](name)
        self.started = self.runtime["active_scene_runtime"]["target_ips"].copy()

    def press(self, ip):
        self.runtime["espacio_midi_action_var"].set("toggle")
        self.runtime["handle_espacio_midi_note"](SHOW_IPS.index(ip))


class ShowMidiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenes = json.loads((ROOT / "escenas.json").read_text(encoding="utf-8"))
        cls.bank = json.loads((ROOT / "banco_escenas.json").read_text(encoding="utf-8"))
        projects = json.loads((ROOT / "proyectos.json").read_text(encoding="utf-8"))
        cls.cues = projects["datos"]["LABERINTOS_2026"]["escenas"]
        cls.functions = load_functions(
            "aplicar_escena", "apply_scripted_scene_if_needed", "finalizar_escena", "marcar_escena_terminada",
            "run_scripted_composite_scene", "load_composite_scene_phase", "fit_composite_phase_duration",
            "run_scripted_sunset_sequence_scene", "run_scripted_blue_ocean_pulse_scene",
            "run_scripted_firefly_petals_scene", "run_scripted_flower_wither_scene",
            "run_scripted_collapse_vicente_scene", "run_scripted_separation_scene",
            "run_scripted_maria_birth_scene", "run_scripted_cenando_pez_scene", "run_scripted_barca_muerte_vicente_scene",
            "build_scripted_support_brightness", "get_scripted_scene_target_ips", "get_scripted_lamp_ip",
            "complete_scripted_stage", "normalize_fade_seconds", "useful_fade_seconds", "fade_to",
            "fade_scene_lamps_outside_effect_target", "active_scene_effect_names", "safe_brightness",
            "ease_in_out_sine", "interpolate_value", "interpolate_hue", "scripted_color_at",
            "update_lamp_state", "get_current_fade_state", "set_active_scene_runtime", "build_waiting_scene_lamp_state",
            "resolve_scene_effect_target_ips", "resolve_scripted_scene_target_ips", "is_active_scene_target",
            "is_scene_lamp_temporarily_off", "reapply_active_scene_state_to_reconnected_lamp",
            "is_ip_in_active_scene_effect", "handle_espacio_midi_note", "espacio_midi_set_lamp_power",
            "turn_on_unless_scene_muted", "send_color_to_lamps", "send_white_to_lamps", "send_off", "send_off_safe",
            "send_lamp_color_safe", "send_lamp_white_scene", "send_lamp_white", "_send_color_async",
            "normalize_scene_colortemp", "map_slider_to_wiz_temp", "map_slider_to_wiz_brightness",
        )
        cls.wrapped = {key: cls.functions[key] for key in ("update_lamp_state", "finalizar_escena")}

    def new_run(self):
        self.functions.update(self.wrapped)
        return SimulatedScene(self.functions, self.scenes, self.bank)

    def assert_current_look(self, run, ip, frame):
        mode, h, s, temp, brightness = frame
        pilot = run.stage.read(ip)
        self.assertEqual(pilot["state"], brightness > 0)
        if brightness <= 0:
            return
        if mode == "white":
            self.assertEqual(pilot["temp"], self.functions["normalize_scene_colortemp"](temp))
            self.assertEqual(pilot["dimming"], brightness)
        else:
            rgb = tuple(int(value * 255) for value in colorsys.hsv_to_rgb(h % 360 / 360, s, 1))
            self.assertEqual(tuple(pilot[channel] for channel in ("r", "g", "b")), rgb)
            self.assertEqual(pilot["dimming"], max(8, brightness))

    def test_every_timed_show_cue_resumes_its_current_frame(self):
        for name in self.cues:
            if not self.scenes["datos"][name].get("scripted_scene"):
                continue
            with self.subTest(cue=name), redirect_stdout(StringIO()):
                baseline = self.new_run()
                baseline.start(name)
                baseline.advance(1_000_000)
                self.assertEqual([cue for _, cue in baseline.finished], [name])
                end = baseline.finished[0][0]

                operations = []
                for ip, frames in baseline.frames.items():
                    on_frames = [(ms, frame) for ms, frame in frames if ms + 1 < end and frame[-1] > 0]
                    if not on_frames:
                        continue
                    self.assertIn(ip, baseline.started, SimulatedScene.lamp_id(ip))
                    start = on_frames[0][0]
                    resume = on_frames[len(on_frames) // 2][0] + 1
                    operations.extend([(start, ip, False), (resume, ip, True)])
                self.assertTrue(operations)

                run = self.new_run()
                run.start(name)
                for ms, ip, restore in sorted(operations):
                    run.advance(ms)
                    run.press(ip)
                    self.assertEqual(self.functions["active_scene_runtime"]["name"], name)
                    if restore:
                        expected = next(frame for t, frame in reversed(baseline.frames[ip]) if t <= ms)
                        self.assert_current_look(run, ip, expected)
                    else:
                        self.assertFalse(run.stage.read(ip)["state"])
                run.advance(end)
                self.assertEqual(run.finished, baseline.finished)
                self.assertFalse(run.off_violations)

    def test_rejoining_before_an_entry_keeps_the_lamp_off(self):
        with redirect_stdout(StringIO()):
            run = self.new_run()
            name = next(name for name in self.cues if name.startswith("0C-M1-"))
            run.start(name)
            ip = "192.168.0.112"
            self.assertIn(ip, run.started)
            run.advance(100)
            self.assertFalse(run.stage.read(ip)["state"])
            run.press(ip)
            run.press(ip)
            run.advance(2000)
            self.assertFalse(run.stage.read(ip)["state"])
            run.advance(40000)
            self.assertTrue(run.stage.read(ip)["state"])

    def test_mute_survives_composite_phase_changes_and_resets_on_restart(self):
        with redirect_stdout(StringIO()):
            name = next(name for name in self.cues if name.startswith("4C-M1-"))
            ip = "192.168.0.113"
            reference = self.new_run()
            reference.start(name)
            reference.advance(214000)
            expected = reference.frames[ip][-1][1]

            run = self.new_run()
            run.start(name)
            run.advance(118000)
            self.assertTrue(run.stage.read(ip)["state"])
            run.press(ip)
            run.advance(214000)
            self.assertFalse(run.off_violations)
            self.assertFalse(run.stage.read(ip)["state"])
            run.press(ip)
            self.assert_current_look(run, ip, expected)

            run.press(ip)
            run.start(name)
            self.assertNotIn(ip, self.functions["scene_midi_muted_ips"])
            run.advance(274000)
            self.assertTrue(run.stage.read(ip)["state"])

    def test_queued_color_and_white_cannot_unmute_a_lamp(self):
        with redirect_stdout(StringIO()):
            run = self.new_run()
            name = next(name for name in self.cues if name.startswith("3C-M3-"))
            run.start(name)
            run.advance(1000)
            ip = "192.168.0.110"
            run.delay_output = True
            self.functions["send_color_to_lamps"]([ip], 240, 1.0, 200)
            self.functions["send_white_to_lamps"]([ip], 200, 3800)
            run.press(ip)
            for coroutine in run.queue:
                run.drain_send(coroutine)
            self.assertFalse(run.off_violations)
            self.assertFalse(run.stage.read(ip)["state"])

    def test_fixed_cues_and_blackout(self):
        for name in self.cues:
            scene = self.scenes["datos"][name]
            if scene.get("scripted_scene"):
                continue
            with self.subTest(cue=name), redirect_stdout(StringIO()):
                run = self.new_run()
                for ip in SHOW_IPS:
                    if ip in scene:
                        self.functions["send_lamp_color_safe"](ip, 0, 1, 100)
                        self.functions["update_lamp_state"](ip, "colour", 0, 1, 4000, 100)
                run.start(name)
                run.advance(100)
                for ip in run.frames:
                    initial = run.stage.read(ip)
                    self.assertEqual(initial["state"], scene[ip]["state"] == "on")
                    if initial["state"]:
                        run.press(ip)
                        self.assertFalse(run.stage.read(ip)["state"])
                        run.press(ip)
                        self.assertEqual(run.stage.read(ip), initial)


if __name__ == "__main__":
    unittest.main()
