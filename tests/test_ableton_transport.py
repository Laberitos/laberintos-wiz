from collections import deque
from contextlib import nullcontext
import importlib
import sys
import types
import unittest
from unittest.mock import patch

from integraciones.ableton.Laberintos_Ensayo import protocol as midi
from tablero.ableton_transport import AbletonTransport, find_transport_port


class FakePort:
    def __init__(self, ports):
        self.ports = ports
        self.messages = deque()
        self.index = None

    def get_ports(self):
        return self.ports

    def open_port(self, index):
        self.index = index

    def close_port(self):
        self.index = None

    def send_message(self, message):
        self.messages.append(message)

    def get_message(self):
        return (self.messages.popleft(), 0) if self.messages else None


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.in_port = FakePort(["APC mini mk2 0", "Laberintos MIDI 1", midi.STATUS_PORT + " 4"])
        self.out_port = FakePort(["APC mini mk2 0", midi.CONTROL_PORT + " 7"])
        driver = types.SimpleNamespace(MidiIn=lambda: self.in_port, MidiOut=lambda: self.out_port)
        self.events = []
        self.now = 10.0
        self.link = AbletonTransport(lambda *args: self.events.append(args), driver, lambda: self.now)

    def send_reply(self, cc, value):
        self.in_port.messages.append([midi.CC_STATUS_BYTE, cc, value])
        self.link.poll()

    def test_link_opens_only_named_ports_and_requires_reply(self):
        self.link.poll()
        self.assertIsNone(self.in_port.index)
        self.link.set_enabled(True)
        self.link.poll()
        self.assertEqual((self.in_port.index, self.out_port.index), (2, 1))
        self.assertEqual(self.out_port.messages.pop(), [midi.CC_STATUS_BYTE, midi.QUERY, midi.VERSION])
        self.assertFalse(self.link.request(playing=False))
        self.send_reply(midi.STATE, midi.PLAYING)
        self.assertEqual(self.events, [("state", True)])

    def test_pause_and_continue_require_the_matching_confirmation(self):
        self.link.set_enabled(True)
        self.send_reply(midi.STATE, midi.PLAYING)
        self.assertTrue(self.link.request(playing=False))
        _, cc, request = self.out_port.messages[-1]
        self.assertEqual(cc, midi.PAUSE)
        self.send_reply(midi.PAUSE_ACK, request + 1)
        self.assertIsNotNone(self.link.pending)
        self.send_reply(midi.STATE, midi.STOPPED)
        self.send_reply(midi.PAUSE_ACK, request)
        self.assertEqual(self.events[-2:], [("state", False), ("confirmed", False)])
        self.assertTrue(self.link.request(playing=True))
        self.assertTrue(self.link.suppress_repeated_cue)
        _, cc, request = self.out_port.messages[-1]
        self.assertEqual(cc, midi.CONTINUE)
        self.send_reply(midi.STATE, midi.PLAYING)
        self.assertNotIn(("confirmed", True), self.events)
        self.send_reply(midi.CONTINUE_ACK, request)
        self.assertEqual(self.events[-1], ("confirmed", True))
        self.assertTrue(self.link.suppress_repeated_cue)
        self.now += 0.6
        self.assertFalse(self.link.suppress_repeated_cue)

    def test_timeout_disconnect_and_reconnect_never_confirm_stale_commands(self):
        self.link.set_enabled(True)
        self.send_reply(midi.STATE, midi.STOPPED)
        self.assertTrue(self.link.request(playing=True))
        request = self.link.pending[0]
        self.now += 2.6
        self.link.poll()
        self.assertIsNone(self.link.pending)
        self.send_reply(midi.CONTINUE_ACK, request)
        self.assertEqual(self.events, [("state", False)])
        self.now += 1
        self.link.poll()
        self.assertEqual(self.events[-1], ("lost", None))
        self.now += 1
        self.send_reply(midi.STATE, midi.PLAYING)
        self.assertEqual(self.events[-1], ("state", True))

    def test_does_not_match_other_ports_or_ambiguous_names(self):
        self.assertIsNone(find_transport_port(["Laberintos MIDI", "Laberintos Control extra"], midi.CONTROL_PORT))
        self.assertIsNone(find_transport_port(["Laberintos Control 1", "Laberintos Control 2"], midi.CONTROL_PORT))


class FakeSong:
    is_playing = True
    current_song_time = 37.5

    def __init__(self):
        self.playing_listener = None
        self.actions = []

    def add_is_playing_listener(self, listener):
        self.playing_listener = listener

    def remove_is_playing_listener(self, listener):
        self.playing_listener = None

    def stop_playing(self):
        self.actions.append("stop")

    def continue_playing(self):
        self.actions.append("continue")

    def change_playing(self, playing):
        self.is_playing = playing
        self.playing_listener()


class FakeSurface:
    def __init__(self, song):
        self._song = song
        self.sent = []

    def component_guard(self):
        return nullcontext()

    def song(self):
        return self._song

    def _send_midi(self, message, optimized):
        self.sent.append(message)

    def disconnect(self):
        pass


class FakeButton:
    def __init__(self, *args):
        self.cc = args[-1]

    def add_value_listener(self, listener):
        self.receive = listener


class RemoteScriptTests(unittest.TestCase):
    def test_uses_stop_and_continue_and_confirms_only_after_live_changes(self):
        song = FakeSong()
        name = "integraciones.ableton.Laberintos_Ensayo.remote"
        with patch.dict(sys.modules, {
            "_Framework": types.ModuleType("_Framework"),
            "_Framework.ButtonElement": types.SimpleNamespace(ButtonElement=FakeButton),
            "_Framework.ControlSurface": types.SimpleNamespace(ControlSurface=FakeSurface),
            "_Framework.InputControlElement": types.SimpleNamespace(MIDI_CC_TYPE=1),
        }):
            remote = importlib.import_module(name).LaberintosEnsayo(song)
        controls = {control.cc: control.receive for control in remote._commands}
        controls[midi.PAUSE](1)
        self.assertEqual(song.actions, [])
        controls[midi.QUERY](midi.VERSION)
        self.assertEqual(remote.sent[-1], (midi.CC_STATUS_BYTE, midi.STATE, midi.PLAYING))
        controls[midi.PAUSE](2)
        self.assertEqual(song.actions, ["stop"])
        self.assertNotIn((midi.CC_STATUS_BYTE, midi.PAUSE_ACK, 2), remote.sent)
        song.change_playing(False)
        self.assertEqual(remote.sent[-1], (midi.CC_STATUS_BYTE, midi.PAUSE_ACK, 2))
        controls[midi.CONTINUE](3)
        song.change_playing(True)
        self.assertEqual(song.actions, ["stop", "continue"])
        self.assertEqual(song.current_song_time, 37.5)
        self.assertEqual(remote.sent[-1], (midi.CC_STATUS_BYTE, midi.CONTINUE_ACK, 3))
        remote.disconnect()
