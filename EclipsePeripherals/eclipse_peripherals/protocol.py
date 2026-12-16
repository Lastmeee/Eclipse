"""Pure Python Compx 2.4G / USB HID protocol codec and EEPROM mapper for Redragon Storm Pro.

Zero OS or UI dependencies so this module can be unit-tested in complete isolation.
"""

from __future__ import annotations

from dataclasses import replace
from typing import NamedTuple

from .models import DpiStage, MouseLighting, MouseState

VENDOR_ID_ARESON = 0x25A7

REPORT_ID_OUT = 0x08
REPORT_ID_IN = 0x09
PACKET_SIZE = 17

CMD_HANDSHAKE = 0x01
CMD_ONLINE = 0x03
CMD_BATTERY = 0x04
CMD_WRITE_FLASH = 0x07
CMD_READ_FLASH = 0x08

STATUS_OK = 0x00

EEPROM_READ_SIZE = 0x0100  # 256 bytes (0x0000..0x00FF)
EEPROM_CONFIG_END = 0x0060  # 0x0060..0x00FF are button bindings & footer (never touch)
MAX_FLASH_CHUNK = 10

# Polling rate encoding at 0x0000..0x0001
POLLING_CODE_TO_HZ: dict[int, int] = {
    0x01: 1000,
    0x02: 500,
    0x04: 250,
    0x08: 125,
}
POLLING_HZ_TO_CODE: dict[int, int] = {hz: code for code, hz in POLLING_CODE_TO_HZ.items()}
POLLING_RATES_HZ: tuple[int, ...] = (125, 250, 500, 1000)


class RgbModeInfo(NamedTuple):
    mode_id: int
    code: str
    label_ru: str
    supports_color: bool
    supports_speed: bool
    supports_brightness: bool


# Calibrated in Phase 2 against live Redragon M808-KS Storm Pro EEPROM.
RGB_MODES: tuple[RgbModeInfo, ...] = (
    RgbModeInfo(0, "off", "Выкл", False, False, False),
    RgbModeInfo(1, "static", "Статика", True, False, True),
    RgbModeInfo(2, "breathe", "Дыхание", True, True, True),
    RgbModeInfo(3, "neon", "Неон", False, True, True),
    RgbModeInfo(4, "wave", "Волна", False, True, True),
    RgbModeInfo(5, "reactive", "Реактивный", True, True, True),
    RgbModeInfo(6, "rainbow", "Радуга", False, True, True),
)
RGB_MODE_MAP: dict[int, RgbModeInfo] = {m.mode_id: m for m in RGB_MODES}
RGB_CODE_TO_ID: dict[str, int] = {m.code: m.mode_id for m in RGB_MODES}

# Brightness & speed presets
BRIGHTNESS_LEVELS: tuple[tuple[str, int], ...] = (
    ("Низк.", 0x40),
    ("Средн.", 0x80),
    ("Макс", 0xFF),
)
SPEED_LEVELS: tuple[tuple[str, int], ...] = (
    ("Медл.", 0x05),
    ("Средн.", 0x03),
    ("Быстро", 0x01),
)


def checksum_55(data: bytes | bytearray) -> int:
    """Compx 0x55 additive checksum: (0x55 - sum(data)) & 0xFF."""
    return (0x55 - sum(data)) & 0xFF


def encode_field(data: bytes | bytearray) -> bytes:
    """Append 1-byte Compx 0x55 checksum to a field."""
    return bytes(data) + bytes((checksum_55(data),))


def verify_field(field: bytes | bytearray) -> bool:
    """Return True if sum(field) & 0xFF == 0x55."""
    return len(field) >= 2 and (sum(field) & 0xFF) == 0x55


def build_packet(cmd: int, addr: int = 0, length: int = 0, payload: bytes = b"") -> bytes:
    """Build a 17-byte Feature Report 0x08 packet."""
    if len(payload) > MAX_FLASH_CHUNK:
        raise ValueError(f"Payload length {len(payload)} exceeds max {MAX_FLASH_CHUNK}")
    buf = bytearray(PACKET_SIZE)
    buf[0] = REPORT_ID_OUT
    buf[1] = cmd & 0xFF
    buf[2] = 0x00
    buf[3] = (addr >> 8) & 0xFF
    buf[4] = addr & 0xFF
    buf[5] = length & 0xFF
    if payload:
        buf[6 : 6 + len(payload)] = payload
    buf[16] = checksum_55(buf[:16])
    return bytes(buf)


def parse_response(resp: bytes, expected_cmd: int) -> tuple[bool, int, bytes]:
    """Validate a 17-byte Input Report 0x09 response.

    Returns (ok, status_byte, payload_bytes).
    """
    if len(resp) != PACKET_SIZE:
        return False, 0xFF, b""
    if resp[0] != REPORT_ID_IN or resp[1] != (expected_cmd & 0xFF):
        return False, 0xFF, b""
    if (sum(resp) & 0xFF) != 0x55:
        return False, 0xFE, b""
    status = resp[2]
    ln = min(MAX_FLASH_CHUNK, resp[5])
    return status == STATUS_OK, status, bytes(resp[6 : 6 + ln])


def dpi_to_reg(dpi: int) -> int:
    """Convert DPI (100..16000) to PAW3335 Compx EEPROM register byte (0x00..0xBD).

    Matches factory values: 1000->0x0B, 2000->0x17, 4000->0x2F, 8000->0x5F, 16000->0xBD.
    """
    clamped = max(100, min(16000, int(dpi)))
    if clamped >= 16000:
        return 0xBD
    reg = round(clamped * 12 / 1000.0) - 1
    return max(0x00, min(0xBD, reg))


def reg_to_dpi(reg: int) -> int:
    """Convert PAW3335 Compx EEPROM register byte (0x00..0xBD) to DPI (100..16000)."""
    r = max(0x00, min(0xBD, int(reg)))
    if r >= 0xBD:
        return 16000
    dpi = round(((r + 1) * 1000.0 / 12.0) / 100.0) * 100
    return max(100, min(16000, dpi))


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.strip().lstrip("#")
    if len(h) != 6:
        return (255, 0, 255)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (255, 0, 255)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"{r & 0xFF:02X}{g & 0xFF:02X}{b & 0xFF:02X}"


def parse_eeprom(raw: bytes) -> MouseState:
    """Decode Redragon Storm Pro EEPROM bytes (at least 0x60 bytes) into MouseState."""
    if len(raw) < EEPROM_CONFIG_END:
        raise ValueError(f"EEPROM buffer too short: {len(raw)} bytes")

    poll_code = raw[0x00]
    polling_hz = POLLING_CODE_TO_HZ.get(poll_code, 250)

    stage_count = max(1, min(5, raw[0x02] if raw[0x02] > 0 else 5))
    active_idx = max(0, min(stage_count - 1, raw[0x04]))

    stages: list[DpiStage] = []
    for i in range(8):
        dpi_off = 0x0C + i * 4
        col_off = 0x2C + i * 4
        dx = reg_to_dpi(raw[dpi_off])
        dy = reg_to_dpi(raw[dpi_off + 1])
        color_hex = _rgb_to_hex(raw[col_off], raw[col_off + 1], raw[col_off + 2])
        stages.append(DpiStage(index=i, dpi_x=dx, dpi_y=dy, color_hex=color_hex))

    lighting = MouseLighting(
        dpi_led_mode=raw[0x4C],
        dpi_led_brightness=raw[0x4E],
        dpi_led_speed=raw[0x50],
        color_hex=_rgb_to_hex(raw[0x54], raw[0x55], raw[0x56]),
        mode_id=raw[0x58],
        brightness=raw[0x5A],
        speed=raw[0x5C],
    )

    return MouseState(
        connected=True,
        online=True,
        polling_hz=polling_hz,
        active_dpi_index=active_idx,
        dpi_stage_count=stage_count,
        dpi_stages=stages,
        lighting=lighting,
        raw_eeprom=bytes(raw),
    )


def build_eeprom_image(base_eeprom: bytes, state: MouseState) -> bytes:
    """Return an updated copy of base_eeprom with MouseState encoded and checksummed.

    Preserves 0x0006..0x000B (sensor flags) and 0x0060..end (button bindings & footer).
    """
    if len(base_eeprom) < EEPROM_CONFIG_END:
        raise ValueError(f"Base EEPROM too short: {len(base_eeprom)} bytes")

    buf = bytearray(base_eeprom)

    # 0x0000: Polling rate
    poll_code = POLLING_HZ_TO_CODE.get(state.polling_hz, 0x04)
    buf[0x00:0x02] = encode_field(bytes((poll_code,)))

    # 0x0002: DPI stage count (1..5)
    stage_count = max(1, min(5, int(state.dpi_stage_count)))
    buf[0x02:0x04] = encode_field(bytes((stage_count,)))

    # 0x0004: Active DPI stage index
    active_idx = max(0, min(stage_count - 1, int(state.active_dpi_index)))
    buf[0x04:0x06] = encode_field(bytes((active_idx,)))

    # 0x000C..0x004B: 8 DPI slots & colors (only update provided slots, preserve flags byte)
    for stage in state.dpi_stages[:8]:
        i = stage.index
        if not (0 <= i < 8):
            continue
        dpi_off = 0x0C + i * 4
        rx = dpi_to_reg(stage.dpi_x)
        ry = dpi_to_reg(stage.dpi_y)
        flags = buf[dpi_off + 2]
        buf[dpi_off : dpi_off + 4] = encode_field(bytes((rx, ry, flags)))

        col_off = 0x2C + i * 4
        r, g, b = _hex_to_rgb(stage.color_hex)
        buf[col_off : col_off + 4] = encode_field(bytes((r, g, b)))

    # 0x004C..0x0053: Zone 1 / DPI LED
    lt = state.lighting
    buf[0x4C:0x4E] = encode_field(bytes((lt.dpi_led_mode & 0xFF,)))
    buf[0x4E:0x50] = encode_field(bytes((lt.dpi_led_brightness & 0xFF,)))
    buf[0x50:0x52] = encode_field(bytes((lt.dpi_led_speed & 0xFF,)))

    # 0x0054..0x005F: Main RGB
    mr, mg, mb = _hex_to_rgb(lt.color_hex)
    buf[0x54:0x58] = encode_field(bytes((mr, mg, mb)))
    buf[0x58:0x5A] = encode_field(bytes((lt.mode_id & 0xFF,)))
    buf[0x5A:0x5C] = encode_field(bytes((lt.brightness & 0xFF,)))
    buf[0x5C:0x5E] = encode_field(bytes((lt.speed & 0xFF,)))

    return bytes(buf)


def diff_eeprom_chunks(
    old_raw: bytes,
    new_raw: bytes,
    max_chunk: int = MAX_FLASH_CHUNK,
    limit: int = EEPROM_CONFIG_END,
) -> list[tuple[int, bytes]]:
    """Compute minimal contiguous write chunks (addr, data) between old_raw and new_raw."""
    end = min(len(old_raw), len(new_raw), limit)
    chunks: list[tuple[int, bytes]] = []
    i = 0
    while i < end:
        if old_raw[i] == new_raw[i]:
            i += 1
            continue
        start = i
        # Merge small gaps (<= 1 unchanged byte) inside a <= max_chunk window to minimize round-trips
        last_diff = i
        j = i + 1
        while j < end and (j - start) < max_chunk:
            if new_raw[j] != old_raw[j]:
                last_diff = j
            elif j + 1 >= end or (j + 1 - start) >= max_chunk or new_raw[j + 1] == old_raw[j + 1]:
                break
            j += 1
        chunk_end = min(end, max(last_diff + 1, start + 1))
        chunks.append((start, bytes(new_raw[start:chunk_end])))
        i = chunk_end
    return chunks


def clone_state(state: MouseState) -> MouseState:
    """Deep-copy MouseState for safe UI/service mutations."""
    return replace(
        state,
        dpi_stages=[replace(s) for s in state.dpi_stages],
        lighting=replace(state.lighting),
        battery=replace(state.battery) if state.battery is not None else None,
    )
