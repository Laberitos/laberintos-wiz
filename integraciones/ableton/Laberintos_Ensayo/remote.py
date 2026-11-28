from time import monotonic

from _Framework.ButtonElement import ButtonElement
from _Framework.ControlSurface import ControlSurface
from _Framework.InputControlElement import MIDI_CC_TYPE

from .protocol import (
    CC_STATUS_BYTE, CHANNEL, CONTINUE, CONTINUE_ACK, PAUSE, PAUSE_ACK,
    PLAYING, QUERY, REJECTED, STATE, STOPPED, VERSION,
)


class LaberintosEnsayo(ControlSurface):
    def __init__(self, c_instance):
        super().__init__(c_instance)
        self._pending = None
        self._paired = False
        self._commands = []
        with self.component_guard():
            for cc, listener in (
                (QUERY, self._on_query),
                (PAUSE, self._on_pause),
                (CONTINUE, self._on_continue),
            ):
                control = ButtonElement(True, MIDI_CC_TYPE, CHANNEL, cc)
                control.add_value_listener(listener)
                self._commands.append(control)
        self.song().add_is_playing_listener(self._on_playing_changed)

    def disconnect(self):
        self.song().remove_is_playing_listener(self._on_playing_changed)
        super().disconnect()

    def update_display(self):
        super().update_display()
        self._check_pending()

    def _reply(self, cc, value):
        self._send_midi((CC_STATUS_BYTE, cc, value), optimized=False)

    def _on_query(self, version):
        if version == VERSION:
            self._paired = True
            self._publish_state()

    def _publish_state(self):
        if self._paired:
            self._reply(STATE, PLAYING if self.song().is_playing else STOPPED)

    def _on_playing_changed(self):
        self._publish_state()
        self._check_pending()

    def _on_pause(self, request_id):
        self._request(request_id, playing=False)

    def _on_continue(self, request_id):
        self._request(request_id, playing=True)

    def _request(self, request_id, playing):
        if not self._paired or not request_id:
            return
        song = self.song()
        if self._pending or (playing and song.is_playing):
            self._reply(REJECTED, request_id)
            return
        self._pending = (request_id, playing, monotonic() + 1.8)
        try:
            if playing:
                song.continue_playing()
            elif song.is_playing:
                song.stop_playing()
        except Exception as exc:
            self._pending = None
            self.log_message(f"Laberintos: {exc}")
            self._reply(REJECTED, request_id)
            return
        self._check_pending()

    def _check_pending(self):
        if self._pending is None:
            return
        request_id, expected, deadline = self._pending
        if bool(self.song().is_playing) == expected:
            self._pending = None
            self._reply(CONTINUE_ACK if expected else PAUSE_ACK, request_id)
        elif monotonic() >= deadline:
            self._pending = None
            self._reply(REJECTED, request_id)
