from app.protocol import (
    decode_status,
    pack_wave_pattern,
    unpack_wave_pattern,
    match_preset,
    PATTERN_STRAIGHT,
    PATTERN_ZIGZAG,
    rssi_dbm,
    temp_c,
)


def test_status_bits_off_but_bound():
    # Live reading we saw: 0x1C00 = bits 10, 11, 12
    flags = decode_status(0x1C00)
    assert flags["fault"] is False
    assert flags["main_on"] is False
    assert flags["flame_locked"] is True
    assert flags["remote_bound"] is True
    assert flags["gateway_bound"] is True
    assert flags["ignition_blocked"] is False


def test_status_fault_and_main():
    raw = (1 << 0) | (1 << 2) | (1 << 6)
    flags = decode_status(raw)
    assert flags["fault"] is True
    assert flags["main_on"] is True
    assert flags["reset_allowed"] is True
    assert flags["burning"] is True


def test_wave_roundtrip():
    packed = pack_wave_pattern(PATTERN_ZIGZAG)
    assert len(packed) == 10
    assert unpack_wave_pattern(packed) == PATTERN_ZIGZAG
    assert match_preset(PATTERN_STRAIGHT) == "straight"
    assert match_preset(PATTERN_ZIGZAG) == "zigzag"
    assert match_preset([3] * 20) == "custom"


def test_wave_oem_layout():
    # LSB = even index, MSB = odd index
    packed = pack_wave_pattern([5, 7] + [1] * 18)
    assert packed[0] == (7 << 8) | 5


def test_conversions():
    assert rssi_dbm(126) == -63.0
    assert temp_c(245) == 24.5
