"""Shared MIDI protocol; this file also ships inside Ableton's Remote Script."""

CONTROL_PORT = "Laberintos Control"
STATUS_PORT = "Laberintos Estado"
CHANNEL = 15  # MIDI channel 16 (zero-based)
CC_STATUS_BYTE = 0xB0 | CHANNEL
QUERY = 110
PAUSE = 111
CONTINUE = 112
STATE = 113
PAUSE_ACK = 114
CONTINUE_ACK = 115
REJECTED = 116
VERSION = 1
STOPPED, PLAYING = 64, 65
