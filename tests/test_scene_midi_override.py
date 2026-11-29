import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest


MAIN_PATH = Path(__file__).resolve().parents[1] / "tablero" / "main.py"


def load_functions(*names, initial_globals=None):
    source = MAIN_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    selected = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in names
    ]
    namespace = dict(initial_globals or {})
    exec(compile(ast.Module(body=selected, type_ignores=[]), MAIN_PATH, "exec"), namespace)
    return namespace


class FakeVar:
    def __init__(self, value=False):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class SceneMidiOverrideTests(unittest.TestCase):
    def setUp(self):
        self.ip = "192.0.2.10"
        self.calls = []
        self.ns = load_functions(
            "is_active_scene_target",
            "is_scene_lamp_temporarily_off",
            "espacio_midi_set_lamp_power",
            "set_active_scene_runtime",
        )
        self.ns.update(
            {
                "active_scene_runtime": {
                    "name": "Escena de prueba",
                    "data": {},
                    "target_ips": {self.ip},
                    "lamp_states": {},
                    "disconnected_ips": set(),
                    "effects": set(),
                    "midi_hold_override": None,
                    "elapsed_ms": 0,
                },
                "scene_midi_muted_ips": set(),
                "panels": {self.ip: object()},
                "selected_devices": {self.ip: FakeVar(True)},
                "lamp_state": {},
                "effect_retired_ips": {"atardecer": set()},
                "espacio_midi_effect_ips": set(),
                "espacio_midi_flower_states": {},
                "send_off": lambda ip: self.calls.append(("off", ip)),
                "reapply_active_scene_state_to_reconnected_lamp": (
                    lambda ip, force=False: self.calls.append(("restore", ip, force)) or True
                ),
                "update_panel_visual": lambda panel: None,
                "sync_espacio_laberintos_current_state": lambda ip: None,
                "refresh_espacio_midi_leds": lambda: None,
                "is_ip_in_active_scene_effect": lambda ip: False,
                "claim_lamps_for_manual_control": lambda ip: self.calls.append(("claim", ip)),
                "restore_ip_to_active_scene_effect": lambda ip: None,
                "remove_ip_from_active_scene_effect": lambda ip, turn_off=True: None,
                "resolve_scene_effect_target_ips": lambda scene: None,
                "resolve_scripted_scene_target_ips": lambda scene: set(),
                "active_scene_effect_names": lambda scene: set(),
                "safe_brightness": lambda value: max(0, min(255, int(value))),
                "SCENE_LAMP_IPS": [self.ip],
            }
        )

    def test_toggle_off_and_restore_does_not_claim_or_stop_scene(self):
        set_power = self.ns["espacio_midi_set_lamp_power"]

        set_power(self.ip, False)

        self.assertIn(self.ip, self.ns["scene_midi_muted_ips"])
        self.assertIn(("off", self.ip), self.calls)
        self.assertNotIn(("claim", self.ip), self.calls)
        self.assertEqual(self.ns["active_scene_runtime"]["name"], "Escena de prueba")

        set_power(self.ip, True)

        self.assertNotIn(self.ip, self.ns["scene_midi_muted_ips"])
        self.assertIn(("restore", self.ip, True), self.calls)
        self.assertEqual(self.ns["active_scene_runtime"]["name"], "Escena de prueba")

    def test_new_scene_clears_temporary_off_lamps(self):
        self.ns["scene_midi_muted_ips"].add(self.ip)

        self.ns["set_active_scene_runtime"]("Escena siguiente", {})

        self.assertEqual(self.ns["scene_midi_muted_ips"], set())
        self.assertEqual(self.ns["active_scene_runtime"]["name"], "Escena siguiente")


class SupportFaderTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.jobs = []
        self.ns = load_functions(
            "handle_midi_event", "queue_support_fader_level",
            "flush_support_fader_level", "set_support_lamp_brightness", "apagar_todo",
        )
        self.fixture = {
            lamp: SimpleNamespace(
                last_mode=mode, last_hue=199, last_sat=0.96, last_temp=3330,
                last_brillo=0, brillo_var=FakeVar(0),
            )
            for lamp, mode in (("L19", "colour"), ("L20", "white"))
        }
        self.ns.update(
            REINFORCEMENT_FADERS={54: "L19", 55: "L20"},
            cc_map={48: lambda value: self.sent.append(("master", value))},
            root=SimpleNamespace(after=lambda delay, fn, *args: self.jobs.append((fn, args))),
            support_fader_pending={},
            get_lamp_ip_by_id=lambda lamp: lamp,
            panels=self.fixture,
            lamp_status=dict.fromkeys(self.fixture, True),
            selected_devices={lamp: FakeVar() for lamp in self.fixture},
            lamp_state={},
            fade_token=["current cue"],
            is_scene_lamp_temporarily_off=lambda ip: False,
            send_off=lambda *args: self.sent.append(("off", *args)),
            send_lamp_white_scene=lambda *args: self.sent.append(("white", *args)),
            send_lamp_color_safe=lambda *args: self.sent.append(("colour", *args)),
            update_panel_visual=lambda panel: None,
        )

    def cc(self, cc, value, source="apc", status=0xB0):
        self.ns["handle_midi_event"]({
            "status": status, "note": cc, "velocity": value, "source_role": source,
        })

    def drain(self):
        while self.jobs:
            callback, args = self.jobs.pop(0)
            callback(*args)

    def test_faders_act_independently_and_preserve_modes(self):
        self.cc(54, 20)
        self.cc(54, 64)
        self.cc(55, 127)
        self.drain()
        self.assertEqual(self.sent, [("colour", "L19", 199, 0.96, 129), ("white", "L20", 255, 3330)])
        self.assertEqual(self.fixture["L19"].brillo_var.get(), 129)
        self.assertEqual(self.ns["fade_token"], ["current cue"])

        self.cc(55, 0)
        self.drain()
        self.assertEqual(self.sent[-1], ("off", "L20"))
        self.assertFalse(self.ns["selected_devices"]["L20"].get())
        self.assertTrue(self.ns["selected_devices"]["L19"].get())

    def test_does_not_reuse_ableton_ccs_or_change_master_mapping(self):
        self.cc(54, 127, source="ableton")
        self.cc(55, 127, status=0xB1)
        self.cc(48, 27)
        self.drain()
        self.assertEqual(self.sent, [("master", 27)])

    def test_queued_fader_value_survives_a_scene_change(self):
        self.cc(54, 100)
        callback, args = self.jobs.pop(0)
        callback(*args)
        self.ns["fade_token"][0] = "new cue"
        self.drain()
        self.assertEqual(self.sent, [("colour", "L19", 199, 0.96, 201)])

    def test_manual_off_discards_pending_fader_updates(self):
        self.ns.update(
            get_ips_by_scope=lambda: ["L19", "L20"],
            get_lamp_id=lambda ip: ip,
            claim_lamps_for_manual_control=lambda ips: None,
            sync_espacio_laberintos_current_state=lambda ips: None,
        )
        self.cc(54, 100)
        callback, args = self.jobs.pop(0)
        callback(*args)
        self.ns["apagar_todo"]()
        self.drain()
        self.assertEqual(self.sent, [("off", "L19"), ("off", "L20")])

    def test_faders_respect_a_temporary_mute_or_disconnected_lamp(self):
        self.ns["is_scene_lamp_temporarily_off"] = lambda ip: ip == "L19"
        self.ns["lamp_status"]["L20"] = False
        self.cc(54, 127)
        self.cc(55, 127)
        self.drain()
        self.assertEqual(self.sent, [])


class ReinforcementSceneTests(unittest.TestCase):
    def setUp(self):
        self.ns = load_functions(
            "apply_effect_target_selection", "apply_scene_effect_target",
            "resolve_scene_effect_target_ips", "resolve_scripted_scene_target_ips",
            "get_scripted_lamp_ip",
        )
        self.selected = {"L18": FakeVar(False), "L19": FakeVar(True), "L20": FakeVar(False)}
        self.ns.update(
            LAMP_IPS=tuple(self.selected), SCENE_LAMP_IPS=("L18",),
            get_lamp_id=lambda ip: ip, get_lamp_group=lambda ip: "atmosfera",
            selected_devices=self.selected,
        )

    def test_scene_effect_scopes_cannot_touch_reforcements(self):
        for target in (
            {"mode": "all"},
            {"mode": "group", "group": "atmosfera"},
            {"mode": "lamps", "lamps": ["L18", "L19", "L20"]},
        ):
            with self.subTest(target=target):
                self.selected["L18"].set(False)
                scene = {"effects_layers": [{"target": target}]}
                self.assertEqual(self.ns["resolve_scene_effect_target_ips"](scene), {"L18"})
                self.ns["apply_scene_effect_target"](scene)
                self.assertEqual([value.get() for value in self.selected.values()], [True, True, False])

    def test_old_script_cannot_resolve_reinforcement_lamps(self):
        scene = {"scripted_scene": {"opening_lamps": ["L18", "L19", 20]}}
        self.assertEqual(self.ns["resolve_scripted_scene_target_ips"](scene), {"L18"})
        self.assertEqual(self.ns["get_scripted_lamp_ip"]("l18"), "L18")
        self.assertIsNone(self.ns["get_scripted_lamp_ip"]("19"))
        self.assertIsNone(self.ns["get_scripted_lamp_ip"]("l20"))

    def test_saved_scenes_and_bank_contain_no_reinforcement_commands(self):
        reserved = {"L19", "L20", "192.168.0.119", "192.168.0.100"}

        def check(node, path):
            if isinstance(node, dict):
                self.assertFalse(reserved.intersection(node), path)
                for key, value in node.items():
                    check(value, f"{path}.{key}")
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    check(value, f"{path}[{index}]")
            elif isinstance(node, str):
                self.assertNotIn(node, reserved, path)

        for filename in ("escenas.json", "banco_escenas.json"):
            scenes = json.loads((MAIN_PATH.parents[1] / filename).read_text(encoding="utf-8"))
            check(scenes, filename)


if __name__ == "__main__":
    unittest.main()
