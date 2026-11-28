import unittest
from unittest.mock import patch

from tablero import lamp_network
from tablero.config import load_virtual_lamps_config
from tablero.stage_preview import Fixture, StageRenderer, emitted_light, uses_rgb
from tablero.virtual_lamps import VirtualStage


class PilotBuilder:
    def __init__(self, **params):
        self.params = params

    def set_pilot_message(self, state=None):
        return {"method": "setPilot", "params": dict(self.params, state=state)}


class VirtualStageTests(unittest.TestCase):
    def test_rgb_dimming_power_and_white_follow_the_pilot(self):
        stage = VirtualStage()

        async def run_lamp():
            lamp = stage.lamp("virtual")
            await lamp.turn_on(PilotBuilder(r=10, g=100, b=255, dimming=45))
            self.assertEqual(emitted_light((await lamp.updateState()).pilotResult), ((10, 100, 255), 0.45))
            self.assertTrue(uses_rgb(stage.read("virtual")))
            await lamp.turn_off()
            self.assertEqual(emitted_light(stage.read("virtual")), ((10, 100, 255), 0))
            self.assertTrue(uses_rgb(stage.read("virtual")))
            await lamp.turn_on(PilotBuilder())
            self.assertEqual(emitted_light(stage.read("virtual")), ((10, 100, 255), 0.45))
            await lamp.turn_on(PilotBuilder(temp=2200, dimming=55))
            self.assertEqual(emitted_light(stage.read("virtual")), ((255, 176, 101), 0.55))
            self.assertFalse(uses_rgb(stage.read("virtual")))

        # Virtual coroutines finish without an event loop or a socket pair.
        with self.assertRaises(StopIteration):
            run_lamp().send(None)

    def test_simulated_probes_never_create_a_socket(self):
        stage = VirtualStage()
        stage.send("virtual", {"method": "setPilot", "params": {"state": True, "dimming": 50, "temp": 3300}})
        with (
            patch.object(lamp_network, "SIMULATION_MODE", True),
            patch.object(lamp_network, "virtual_stage", stage),
            patch.object(lamp_network.socket, "socket", side_effect=AssertionError("Network used")),
        ):
            results = lamp_network.probe_known_lamps(["virtual", "idle"])
        self.assertTrue(results["virtual"]["online"])
        self.assertEqual(results["virtual"]["info"]["brightness"], 128)
        self.assertFalse(results["idle"]["info"]["is_on"])

    def test_direct_udp_effect_is_rendered_virtually(self):
        from acciones import acciones

        stage = VirtualStage()
        with (
            patch.object(acciones, "SIMULATION_MODE", True),
            patch.object(acciones, "virtual_stage", stage),
            patch.object(acciones.socket, "socket", side_effect=AssertionError("Network used")),
        ):
            acciones._wiz_send_udp("virtual", {"method": "setPilot", "params": {"state": True}})
        self.assertTrue(stage.read("virtual")["state"])

    def test_example_config_has_layout_lamps_including_puppet(self):
        fixtures = load_virtual_lamps_config()["lamparas"]
        self.assertTrue({"L8", "L9", "L18"}.issubset(lamp["id_escenico"] for lamp in fixtures))
        self.assertEqual(len(fixtures), len({lamp["ip"] for lamp in fixtures}))


class StageRendererTests(unittest.TestCase):
    def setUp(self):
        self.stage = StageRenderer(480, 230, 1, 2, (
            Fixture("L8", "a", (0, 0)),
            Fixture("L9", "b", (0, 1)),
            Fixture("L10", "c", None),
        ))

    def test_halving_dimmer_darkens_beam_and_off_restores_floor(self):
        center = self.stage.centers["a"]
        off = self.stage.render({"a": ((255, 80, 0), 0)}).getpixel(center)
        half = self.stage.render({"a": ((255, 80, 0), 0.5)}).getpixel(center)
        full = self.stage.render({"a": ((255, 80, 0), 1)}).getpixel(center)
        self.assertLess(off[0], half[0])
        self.assertLess(half[0], full[0])
        self.assertEqual(off, self.stage.render({}).getpixel(center))

    def test_overlapping_colors_mix_and_unplaced_lamp_has_no_beam(self):
        x1, y = self.stage.centers["a"]
        x2, _ = self.stage.centers["b"]
        center = (x1 + x2) // 2, y
        lights = {"a": ((255, 0, 0), 1), "b": ((0, 0, 255), 1)}
        red = self.stage.render({"a": lights["a"]}).getpixel(center)
        mixed = self.stage.render(lights)
        self.assertEqual(red[0], mixed.getpixel(center)[0])
        self.assertLess(red[2], mixed.getpixel(center)[2])
        self.assertEqual(mixed.tobytes(), self.stage.render(dict(lights, c=((0, 255, 0), 1))).tobytes())

    def test_beam_falls_to_zero_at_its_visible_edge(self):
        box, _ = self.stage.beams["a"]
        edge = box[2] - 1, self.stage.centers["a"][1]
        self.assertEqual(
            self.stage.render({"a": ((255, 120, 20), 1)}).getpixel(edge),
            self.stage.render({}).getpixel(edge),
        )
