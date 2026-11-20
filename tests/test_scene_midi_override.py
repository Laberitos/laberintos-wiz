import ast
from pathlib import Path
import unittest


MAIN_PATH = Path(__file__).resolve().parents[1] / "tablero" / "main.py"


def load_functions(*names):
    source = MAIN_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    selected = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in names
    ]
    namespace = {}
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
                "LAMP_IPS": [self.ip],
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


if __name__ == "__main__":
    unittest.main()
