"""Short-lived Modbus TCP sessions. The gateway allows only one client."""

from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException

from app.protocol import (
    FIREPLACE_UNIT,
    GATEWAY_UNIT,
    REG_ACTION,
    REG_FAULT,
    REG_FLAME,
    REG_ROOM_TEMP,
    REG_RSSI_DFGT,
    REG_RSSI_GW,
    REG_STATUS,
    REG_WAVE_INTERVAL,
    REG_WAVE_PATTERN_COUNT,
    REG_WAVE_PATTERN_START,
    Action,
    FireplaceStatus,
    decode_status,
    match_preset,
    pack_wave_pattern,
    rssi_dbm,
    temp_c,
    unpack_wave_pattern,
)

log = logging.getLogger("dru.modbus")

MIN_ACTION_INTERVAL_S = 2.0
MIN_FLAME_INTERVAL_S = 10.0
ACKNOWLEDGE = 5
SLAVE_BUSY = 6
GATEWAY_NO_RESPONSE = 0x0B
RETRYABLE = {ACKNOWLEDGE, SLAVE_BUSY}

EXC_TEXT = {
    1: "illegal function",
    2: "illegal address",
    3: "illegal value",
    4: "slave failure",
    5: "not ready",
    6: "busy",
    10: "gateway path unavailable",
    11: "no RF response from fireplace",
}


def _exc_code(result) -> int | None:
    if not hasattr(result, "isError") or not result.isError():
        return None
    return getattr(result, "exception_code", None)


def _fmt_err(op: str, address: int, result) -> str:
    code = _exc_code(result)
    if code is None:
        return f"{op} {address}: {result}"
    meaning = EXC_TEXT.get(code, f"exception {code}")
    return f"{op} {address}: {meaning}"


class FireplaceError(Exception):
    pass


class FireplaceClient:
    def __init__(
        self,
        host: str,
        port: int = 502,
        fireplace_unit: int = FIREPLACE_UNIT,
        gateway_unit: int = GATEWAY_UNIT,
        timeout: float = 3.0,
    ) -> None:
        self.host = host
        self.port = port
        self.fireplace_unit = fireplace_unit
        self.gateway_unit = gateway_unit
        self.timeout = timeout
        self._lock = threading.Lock()
        self._last_action = 0.0
        self._last_flame = 0.0

    @contextmanager
    def _session(self):
        client = ModbusTcpClient(self.host, port=self.port, timeout=self.timeout)
        if not client.connect():
            raise FireplaceError(f"cannot connect to {self.host}:{self.port}")
        try:
            yield client
        finally:
            client.close()

    def _read(
        self,
        client: ModbusTcpClient,
        address: int,
        count: int = 1,
        unit: int | None = None,
        retries: int = 1,
    ):
        unit = self.fireplace_unit if unit is None else unit
        last_exc = None
        attempts = max(1, retries + 1)
        for attempt in range(attempts):
            result = client.read_holding_registers(address, count=count, slave=unit)
            if not result.isError():
                return list(result.registers)
            code = _exc_code(result)
            last_exc = FireplaceError(_fmt_err("read", address, result))
            if code in RETRYABLE and attempt + 1 < attempts:
                time.sleep(0.25)
                continue
            raise last_exc
        raise last_exc or FireplaceError(f"read {address} failed")

    def _write(self, client: ModbusTcpClient, address: int, value: int, unit: int | None = None) -> None:
        unit = self.fireplace_unit if unit is None else unit
        result = client.write_register(address, value, slave=unit)
        if result.isError():
            raise FireplaceError(_fmt_err("write", address, result))

    def _write_multi(self, client: ModbusTcpClient, address: int, values: list[int], unit: int | None = None) -> None:
        unit = self.fireplace_unit if unit is None else unit
        result = client.write_registers(address, values, slave=unit)
        if result.isError():
            raise FireplaceError(f"write {address}+{len(values)}: {result}")

    def _throttle_action(self) -> None:
        wait = MIN_ACTION_INTERVAL_S - (time.monotonic() - self._last_action)
        if wait > 0:
            raise FireplaceError(f"wait {wait:.0f}s before the next command")

    def _throttle_flame(self) -> None:
        wait = MIN_FLAME_INTERVAL_S - (time.monotonic() - self._last_flame)
        if wait > 0:
            raise FireplaceError(
                f"wait {wait:.0f}s before changing flame again (868 MHz limit)"
            )

    def ping(self) -> bool:
        """Reachability of the Ethernet gateway, not the RF fireplace."""
        try:
            with self._lock, self._session() as client:
                self._read(client, 40001, 1, unit=self.gateway_unit, retries=0)
            return True
        except (FireplaceError, ModbusException, OSError):
            return False

    def read_status(self) -> FireplaceStatus:
        with self._lock:
            try:
                with self._session() as client:
                    try:
                        status_raw, fault = self._read(client, REG_STATUS, 2, retries=0)
                    except FireplaceError as exc:
                        return FireplaceStatus(
                            connected=True,
                            error=str(exc),
                            status={"rf_lost": True, "burning": None},
                        )

                    def optional(address: int, count: int = 1) -> list[int] | None:
                        try:
                            return self._read(client, address, count, retries=0)
                        except FireplaceError:
                            return None

                    rssi_gw = optional(REG_RSSI_GW)
                    rssi_dfgt = optional(REG_RSSI_DFGT)
                    temp_raw = optional(REG_ROOM_TEMP)
                    interval = optional(REG_WAVE_INTERVAL)
                    packed = optional(REG_WAVE_PATTERN_START, REG_WAVE_PATTERN_COUNT)
                    pattern = unpack_wave_pattern(packed) if packed else None
                    decoded = decode_status(status_raw)
                    decoded["rf_lost"] = False
                return FireplaceStatus(
                    connected=True,
                    status=decoded,
                    fault_code=fault,
                    room_temp_c=temp_c(temp_raw[0]) if temp_raw else None,
                    rssi_gateway_dbm=rssi_dbm(rssi_gw[0]) if rssi_gw else None,
                    rssi_dfgt_dbm=rssi_dbm(rssi_dfgt[0]) if rssi_dfgt else None,
                    wave_interval_s=interval[0] if interval else None,
                    wave_pattern=pattern,
                    wave_preset=match_preset(pattern) if pattern else None,
                )
            except (FireplaceError, ModbusException, OSError) as exc:
                log.warning("status read failed: %s", exc)
                return FireplaceStatus(connected=False, error=str(exc))

    def action(self, action: Action, *, confirm_ignite: bool = False, confirm_reset: bool = False) -> None:
        ignite = action in (Action.PILOT_ON, Action.MAIN_ON, Action.SECOND_ON)
        if ignite and not confirm_ignite:
            raise FireplaceError("confirm you are at the fireplace before ignition")
        if action == Action.RESET and not confirm_reset:
            raise FireplaceError("reset must be confirmed")

        needs_status = ignite or action == Action.RESET
        with self._lock:
            self._throttle_action()
            with self._session() as client:
                if needs_status:
                    flags = decode_status(self._read(client, REG_STATUS, 1)[0])
                    if ignite and flags["fault"]:
                        raise FireplaceError("fireplace is in fault — reset first if allowed")
                    if ignite and flags["ignition_blocked"]:
                        raise FireplaceError("ignition is not allowed right now")
                    if action == Action.RESET and not flags["reset_allowed"]:
                        raise FireplaceError("reset is not allowed (24h limit or no lockout)")
                self._write(client, REG_ACTION, int(action))
                self._last_action = time.monotonic()
                if action == Action.MAIN_ON:
                    try:
                        flags = decode_status(self._read(client, REG_STATUS, 1, retries=0)[0])
                    except FireplaceError:
                        flags = {}
                    if not flags.get("wave_on"):
                        self._write(client, REG_FLAME, 100)
                        self._last_flame = time.monotonic()

    def set_flame(self, percent: int) -> None:
        percent = max(0, min(100, int(percent)))
        with self._lock:
            self._throttle_flame()
            with self._session() as client:
                flags = decode_status(self._read(client, REG_STATUS, 1)[0])
                if flags["flame_locked"]:
                    raise FireplaceError("flame height cannot be changed right now")
                if not flags["main_on"]:
                    raise FireplaceError("turn the main burner on before setting flame height")
                self._write(client, REG_FLAME, percent)
                self._last_flame = time.monotonic()

    def set_wave(self, enabled: bool) -> None:
        self.action(Action.WAVE_ON if enabled else Action.WAVE_OFF)

    def set_pattern(self, steps: list[int], interval_s: int | None = None) -> None:
        packed = pack_wave_pattern(steps)
        constant = len(set(steps)) == 1
        with self._lock:
            self._throttle_action()
            with self._session() as client:
                self._write_multi(client, REG_WAVE_PATTERN_START, packed)
                if interval_s is not None:
                    interval_s = max(1, min(120, int(interval_s)))
                    self._write(client, REG_WAVE_INTERVAL, interval_s)
                # Straight = hold a level. Eco / zig-zag = run the wave.
                self._write(client, REG_ACTION, int(Action.WAVE_OFF if constant else Action.WAVE_ON))
                self._last_action = time.monotonic()
