"""Honeywell BRDG-03EM01 / DFGT Modbus register map.

Addresses are the 4xxxx holding-register numbers as used by this gateway
(verified on a live BRDG-03EM01: PDU address 40203, not 202).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


GATEWAY_UNIT = 1
FIREPLACE_UNIT = 2

REG_ACTION = 40200
REG_FLAME = 40201
REG_TIMEOUT_MIN = 40202
REG_STATUS = 40203
REG_FAULT = 40204
REG_RSSI_GW = 40205
REG_RSSI_DFGT = 40206
REG_ROOM_TEMP = 40207
REG_SETPOINT = 40250
REG_WAVE_INTERVAL = 40420
REG_WAVE_PATTERN_START = 40421
REG_WAVE_PATTERN_COUNT = 10
WAVE_STEPS = 20

GW_REG_BOUND_COUNT = 40200
GW_REG_BIND_STATUS = 40102


class Action(IntEnum):
    NONE = 0
    OFF = 1
    PILOT_OFF = 2
    MAIN_OFF = 3
    SECOND_OFF = 4
    LIGHT_OFF = 5
    BOOST_OFF = 6
    WAVE_OFF = 7
    TEMP_OFF = 8
    PILOT_ON = 100
    MAIN_ON = 101
    SECOND_ON = 102
    LIGHT_ON = 103
    BOOST_ON = 104
    WAVE_ON = 105
    TEMP_ON = 106
    RESET = 1000


class TempControlState(IntEnum):
    NOT_POSSIBLE = 0
    POSSIBLE = 1
    ACTIVE = 2
    ERROR = 3


# 40203 bit flags (LSB = bit 0)
BIT_FAULT = 0
BIT_PILOT = 1
BIT_MAIN = 2
BIT_SECOND = 3
BIT_LOW_BATTERY = 4
BIT_PHASE_FAULT = 5
BIT_RESET_ALLOWED = 6
BIT_BOOST = 7
BIT_LIGHT = 8
BIT_WAVE = 9
BIT_FLAME_LOCKED = 10
BIT_REMOTE_BOUND = 11
BIT_GATEWAY_BOUND = 12
# bits 13-14 = temp control state
BIT_IGNITION_BLOCKED = 15


def _bit(value: int, n: int) -> bool:
    return bool(value & (1 << n))


def decode_status(raw: int) -> dict:
    temp = (raw >> 13) & 0x03
    return {
        "raw": raw,
        "fault": _bit(raw, BIT_FAULT),
        "pilot_on": _bit(raw, BIT_PILOT),
        "main_on": _bit(raw, BIT_MAIN),
        "second_on": _bit(raw, BIT_SECOND),
        "low_battery": _bit(raw, BIT_LOW_BATTERY),
        "phase_fault": _bit(raw, BIT_PHASE_FAULT),
        "reset_allowed": _bit(raw, BIT_RESET_ALLOWED),
        "boost_on": _bit(raw, BIT_BOOST),
        "light_on": _bit(raw, BIT_LIGHT),
        "wave_on": _bit(raw, BIT_WAVE),
        "flame_locked": _bit(raw, BIT_FLAME_LOCKED),
        "remote_bound": _bit(raw, BIT_REMOTE_BOUND),
        "gateway_bound": _bit(raw, BIT_GATEWAY_BOUND),
        "temp_control": TempControlState(temp).name.lower(),
        "temp_control_code": temp,
        "ignition_blocked": _bit(raw, BIT_IGNITION_BLOCKED),
        "burning": _bit(raw, BIT_MAIN) or _bit(raw, BIT_PILOT),
    }


def rssi_dbm(raw: int) -> float:
    return raw * -0.5


def temp_c(raw: int) -> float:
    return raw / 10.0


def temp_to_raw(celsius: float) -> int:
    return int(round(celsius * 10))


def pack_wave_pattern(steps: list[int]) -> list[int]:
    """Pack 20 values 1-15 into 10 holding registers (OEM byte layout).

    Register N: MSB = steps[2N+1], LSB = steps[2N].
    """
    if len(steps) != WAVE_STEPS:
        raise ValueError(f"wave pattern must have {WAVE_STEPS} steps")
    out = []
    for i in range(REG_WAVE_PATTERN_COUNT):
        lo = _clamp_step(steps[2 * i])
        hi = _clamp_step(steps[2 * i + 1])
        out.append((hi << 8) | lo)
    return out


def unpack_wave_pattern(registers: list[int]) -> list[int]:
    if len(registers) != REG_WAVE_PATTERN_COUNT:
        raise ValueError("expected 10 wave registers")
    steps: list[int] = []
    for reg in registers:
        steps.append(reg & 0xFF)
        steps.append((reg >> 8) & 0xFF)
    return steps


def _clamp_step(value: int) -> int:
    return max(1, min(15, int(value)))


# Straight = constant mid flame. Zigzag = 1↔15 triangle.
# Eco = lower-amplitude community pattern used on this same gateway.
# Straight = constant. Zig-zag = full swing. Eco = smaller, slower-looking swing
# (same idea as the official app: less gas, less movement).
PATTERN_STRAIGHT = [10] * WAVE_STEPS
PATTERN_ZIGZAG = [2, 6, 11, 15, 15, 11, 6, 2, 2, 6, 11, 15, 15, 11, 6, 2, 2, 6, 11, 15]
PATTERN_ECO = [4, 5, 7, 8, 9, 8, 7, 5, 4, 5, 6, 8, 7, 6, 5, 4, 5, 6, 7, 5]

PRESETS: dict[str, list[int]] = {
    "straight": PATTERN_STRAIGHT,
    "zigzag": PATTERN_ZIGZAG,
    "eco": PATTERN_ECO,
}


@dataclass
class FireplaceStatus:
    connected: bool
    error: str | None = None
    status: dict = field(default_factory=dict)
    fault_code: int = 0
    room_temp_c: float | None = None
    rssi_gateway_dbm: float | None = None
    rssi_dfgt_dbm: float | None = None
    wave_interval_s: int | None = None
    wave_pattern: list[int] | None = None
    wave_preset: str | None = None

    def to_dict(self) -> dict:
        return {
            "connected": self.connected,
            "error": self.error,
            "status": self.status,
            "fault_code": self.fault_code,
            "room_temp_c": self.room_temp_c,
            "rssi_gateway_dbm": self.rssi_gateway_dbm,
            "rssi_dfgt_dbm": self.rssi_dfgt_dbm,
            "wave_interval_s": self.wave_interval_s,
            "wave_pattern": self.wave_pattern,
            "wave_preset": self.wave_preset,
        }


def match_preset(steps: list[int]) -> str | None:
    for name, preset in PRESETS.items():
        if steps == preset:
            return name
    return "custom"
