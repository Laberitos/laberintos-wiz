"""Dedicated MIDI transport ports for the optional rehearsal link."""

import re
import time

import rtmidi

from integraciones.ableton.Laberintos_Ensayo.protocol import (
    CC_STATUS_BYTE, CONTINUE, CONTINUE_ACK, CONTROL_PORT, PAUSE, PAUSE_ACK,
    PLAYING, QUERY, REJECTED, STATE, STATUS_PORT, STOPPED, VERSION,
)


def find_transport_port(ports, name):
    def stable(label):
        return re.sub(r"\s+\d+$", "", str(label).strip()).casefold()

    matches = [index for index, label in enumerate(ports) if stable(label) == stable(name)]
    return matches[0] if len(matches) == 1 else None


class AbletonTransport:
    def __init__(self, notify, midi=rtmidi, now=time.monotonic):
        self.notify = notify
        self._midi = midi
        self._now = now
        self.enabled = False
        self.playing = None
        self.pending = None
        self.message = ""
        self._midi_in = None
        self._midi_out = None
        self._next_scan = 0.0
        self._next_query = 0.0
        self._last_reply = None
        self._request_id = 0
        self._ignore_cue_until = 0.0

    @property
    def suppress_repeated_cue(self):
        return (
            self.pending is not None and self.pending[1]
        ) or self._now() < self._ignore_cue_until

    def set_enabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            self._close_ports()
            self.message = ""
        else:
            self._next_scan = 0.0
            self.message = "Buscando puertos"

    def _close_ports(self):
        for port in (self._midi_in, self._midi_out):
            if port is not None:
                try:
                    port.close_port()
                except Exception:
                    pass
        self._midi_in = self._midi_out = None
        self.playing = self._last_reply = None
        self.cancel_request()

    def _lose_connection(self, message):
        was_connected = self.playing is not None
        self._close_ports()
        self.message = message
        if was_connected:
            self.notify("lost", None)

    def _open_ports(self):
        midi_in, midi_out = self._midi.MidiIn(), self._midi.MidiOut()
        self._midi_in, self._midi_out = midi_in, midi_out
        self._input_name = find_transport_port(midi_in.get_ports(), STATUS_PORT)
        self._output_name = find_transport_port(midi_out.get_ports(), CONTROL_PORT)
        if self._input_name is None or self._output_name is None:
            self._close_ports()
            self.message = "Faltan los puertos Control / Estado"
            return
        midi_in.open_port(self._input_name)
        midi_out.open_port(self._output_name)
        self._next_query = 0.0
        self.message = "Esperando el Remote Script"

    def _send(self, cc, value):
        self._midi_out.send_message([CC_STATUS_BYTE, cc, value])

    def cancel_request(self):
        self.pending = None
        self._ignore_cue_until = 0.0

    def request(self, playing):
        if self.pending is not None:
            return False
        if self.playing is None:
            self.message = "Live no responde"
            return False
        if playing and self.playing:
            self.message = "Live ya esta en marcha; frenalo antes de seguir"
            return False
        self._request_id = self._request_id % 127 + 1
        self.pending = (self._request_id, playing, self._now() + 2.5)
        self.message = "Confirmando reanudacion" if playing else "Confirmando pausa"
        try:
            self._send(CONTINUE if playing else PAUSE, self._request_id)
        except Exception:
            self._lose_connection("No se pudo enviar a Live")
            return False
        return True

    def _read_message(self, raw):
        if len(raw) != 3 or raw[0] != CC_STATUS_BYTE:
            return
        _, cc, value = raw
        if cc == STATE and value in (PLAYING, STOPPED):
            was_playing = self.playing
            self.playing = value == PLAYING
            self._last_reply = self._now()
            if was_playing is None:
                self.message = ""
            if was_playing != self.playing:
                self.notify("state", self.playing)
            return
        if self.pending is None or value != self.pending[0]:
            return
        _, expected, _ = self.pending
        if cc not in (REJECTED, CONTINUE_ACK if expected else PAUSE_ACK):
            return
        self.pending = None
        if cc == REJECTED:
            self.message = "Live no acepto el comando"
            return
        self._last_reply = self._now()
        self.playing = expected
        self.message = ""
        if expected:
            self._ignore_cue_until = self._now() + 0.5
        self.notify("confirmed", expected)

    def poll(self):
        if not self.enabled:
            return
        now = self._now()
        try:
            if now >= self._next_scan:
                self._next_scan = now + 1.0
                if self._midi_in is None:
                    self._open_ports()
                elif (
                    find_transport_port(self._midi_in.get_ports(), STATUS_PORT) is None
                    or find_transport_port(self._midi_out.get_ports(), CONTROL_PORT) is None
                ):
                    self._lose_connection("Se desconectaron los puertos")
            if self._midi_in is None:
                return
            for _ in range(64):
                event = self._midi_in.get_message()
                if event is None:
                    break
                self._read_message(event[0])
            if self.pending is not None and now >= self.pending[2]:
                self.cancel_request()
                self.message = "Live no confirmo el comando"
            if self._last_reply is not None and now - self._last_reply >= 3.0:
                self._lose_connection("Live no responde")
            elif now >= self._next_query:
                self._send(QUERY, VERSION)
                self._next_query = now + 0.7
        except Exception:
            self._lose_connection("No se pudieron abrir o leer los puertos")
