"""In-process WiZ output for rehearsals. No sockets or Tk dependencies."""

from dataclasses import dataclass
import sys
from threading import Lock


SIMULATION_FLAG = "--simulacion"
SIMULATION_MODE = SIMULATION_FLAG in sys.argv[1:]


@dataclass(frozen=True)
class VirtualPilot:
    pilotResult: dict


class VirtualLamp:
    def __init__(self, stage, ip):
        self.stage = stage
        self.ip = ip

    async def turn_on(self, pilot_builder):
        self.stage.send(self.ip, pilot_builder.set_pilot_message(state=True))

    async def turn_off(self):
        self.stage.send(self.ip, {"method": "setPilot", "params": {"state": False}})

    async def updateState(self):
        return VirtualPilot(self.stage.read(self.ip))


class VirtualStage:
    def __init__(self):
        self._pilots = {}
        self._lock = Lock()

    def lamp(self, ip):
        return VirtualLamp(self, ip)

    def send(self, ip, message):
        if message.get("method") not in {"setPilot", "setState"}:
            return
        params = message.get("params", {})
        with self._lock:
            pilot = self._pilots.setdefault(ip, {"state": False, "dimming": 100, "temp": 4000})
            if all(key in params for key in ("r", "g", "b")):
                pilot.pop("temp", None)
            elif "temp" in params:
                for key in ("r", "g", "b"):
                    pilot.pop(key, None)
            pilot.update(params)

    def read(self, ip):
        with self._lock:
            return self._pilots.get(ip, {"state": False, "dimming": 100, "temp": 4000}).copy()

    def snapshot(self):
        with self._lock:
            return {ip: pilot.copy() for ip, pilot in self._pilots.items()}


virtual_stage = VirtualStage()
