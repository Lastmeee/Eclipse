"""Pure Python HID protocol codec for Winbond/Nuvoton 0416:b23c gaming keyboards.

Covers ARDOR GAMING Immortality mini (65% 68-key / 60% 61-key), Pulsar PCMK,
and compatible NUC121 keyboards using Usage Page 0xFF1B / Usage 0x91 (64-byte reports).

Safety: command 0x0B (bootloader mode) is intentionally NOT defined or emitted.
Zero OS or UI dependencies so this module can be unit-tested in complete isolation.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

from .keyboard_models import KeyBind, KeyDef, KeyboardLighting, KeyboardMacro

VENDOR_ID_WINBOND = 0x0416
PRODUCT_ID_GAMING_KBD = 0xB23C

REPORT_ID = 0x01
PACKET_SIZE = 64

# Verified Winbond 0416:b23c HID command opcodes (0x0B bootloader intentionally omitted!)
CMD_QUERY_SIDE_MODES = 0x02
CMD_SET_KEY_LIGHT = 0x07
CMD_SET_SIDE_LIGHT = 0x08
CMD_SET_PER_KEY_RGB = 0x09
CMD_QUERY_KEY_MODES = 0x0A
CMD_QUERY_VERSION = 0x0D
CMD_FACTORY_RESET = 0x14
CMD_QUERY_SN = 0x15
CMD_SET_KEYMAP = 0x18
CMD_SET_MACRO = 0x19

MATRIX_ROWS = 6
MATRIX_COLS = 22
MATRIX_SLOTS = MATRIX_ROWS * MATRIX_COLS  # 132 slots
PER_KEY_MAX_CHANNEL = 0xC1                # Firmware scales 0..255 -> 0..193 (0xC1)
PER_KEY_PKT_COUNT = 8
PER_KEY_KEYS_PER_PKT = 18                 # 7 * 18 + 6 = 132

KEYMAP_BYTES_PER_SLOT = 4
KEYMAP_TOTAL_BYTES = MATRIX_SLOTS * KEYMAP_BYTES_PER_SLOT  # 528 bytes
KEYMAP_CHUNK_SIZE = 0x38                                   # 56 bytes (9 * 56 + 24 = 528)
KEYMAP_LAYER_DEFAULT = 0x00
KEYMAP_LAYER_FN1 = 0x01

MACRO_MAX_SLOTS = 9
MACRO_SLOT_BYTES = 256
MACRO_HEADER_BYTES = 8
MACRO_MAX_STEPS = 62                                       # (256 - 8) // 4 = 62
MACRO_CHUNK_SIZE = 0x3A                                    # 58 bytes (4 * 58 + 24 = 256)

# Keybind 4-byte entry types (cmd 0x18)
BIND_TYPE_NORMAL = 0x00
BIND_TYPE_FACTORY_FN = 0x01
BIND_TYPE_MEDIA = 0x07
BIND_TYPE_MACRO = 0x10
BIND_TYPE_MOUSE = 0x12
BIND_TYPE_COMBO = 0x13
BIND_TYPE_FN1 = 0x14

FN_SENTINEL = -10
LEFT_WIN_HID = 0xE3


class KeyboardRgbModeInfo(NamedTuple):
    effect_id: int
    code: str
    label_ru: str
    supports_color: bool
    supports_bg: bool
    supports_speed: bool
    supports_direction: bool
    supports_rainbow: bool


KBD_RGB_MODES: tuple[KeyboardRgbModeInfo, ...] = (
    KeyboardRgbModeInfo(0, "static", "Статика", True, False, False, False, False),
    KeyboardRgbModeInfo(1, "breathe", "Дыхание", True, True, True, False, True),
    KeyboardRgbModeInfo(2, "wave", "Волна", True, True, True, True, True),
    KeyboardRgbModeInfo(3, "neon", "Неон", True, True, True, False, True),
    KeyboardRgbModeInfo(5, "snake", "Змейка", True, True, True, True, True),
    KeyboardRgbModeInfo(6, "reactive", "Реактивный", True, True, True, False, True),
    KeyboardRgbModeInfo(7, "aurora", "Аврора", True, True, True, True, True),
    KeyboardRgbModeInfo(8, "ripple", "Рябь", True, True, True, True, True),
    KeyboardRgbModeInfo(10, "custom", "По клавишам", False, False, False, False, False),
)
KBD_RGB_MODE_MAP: dict[int, KeyboardRgbModeInfo] = {m.effect_id: m for m in KBD_RGB_MODES}
KBD_RGB_CODE_TO_ID: dict[str, int] = {m.code: m.effect_id for m in KBD_RGB_MODES}

KBD_DIRECTIONS: tuple[tuple[int, str], ...] = (
    (0, "Вправо"),
    (1, "Влево"),
    (2, "Вверх"),
    (3, "Вниз"),
    (4, "Наружу"),
    (5, "Внутрь"),
    (6, "По часовой"),
    (7, "Против часовой"),
)

KBD_BRIGHTNESS_LABELS: tuple[tuple[int, str], ...] = (
    (0, "Выкл"),
    (1, "25%"),
    (2, "50%"),
    (3, "75%"),
    (4, "100%"),
)

KBD_SPEED_LABELS: tuple[tuple[int, str], ...] = (
    (0, "Мин"),
    (1, "Медл."),
    (2, "Средн."),
    (3, "Быстро"),
    (4, "Макс"),
)

# Multimedia codes verified from table at 0x100452d08 in Fusion binary
MEDIA_ACTIONS: tuple[tuple[int, str], ...] = (
    (0x10, "Воспроизв. / Пауза"),
    (0x11, "Стоп"),
    (0x12, "Предыдущий трек"),
    (0x13, "Следующий трек"),
    (0x14, "Громкость +"),
    (0x15, "Громкость -"),
    (0x16, "Без звука (Mute)"),
    (0x17, "Медиаплеер"),
    (0x20, "Калькулятор"),
    (0x23, "Проводник"),
    (0x30, "Браузер (Домой)"),
    (0x32, "Почта"),
    (0x34, "Поиск"),
)
VALID_MEDIA_CODES: frozenset[int] = frozenset(code for code, _ in MEDIA_ACTIONS)
MEDIA_CODE_TO_LABEL: dict[int, str] = {code: label for code, label in MEDIA_ACTIONS}

# Mouse actions (is_scroll, code, label)
MOUSE_ACTIONS: tuple[tuple[bool, int, str], ...] = (
    (False, 0x01, "ЛКМ (левая кнопка)"),
    (False, 0x02, "ПКМ (правая кнопка)"),
    (False, 0x04, "СКМ (колёсико)"),
    (False, 0x08, "Мышь: Назад (MB4)"),
    (False, 0x10, "Мышь: Вперёд (MB5)"),
    (True, 0x01, "Прокрутка вверх"),
    (True, 0xFF, "Прокрутка вниз"),
)
MOUSE_ACTION_LABEL: dict[tuple[bool, int], str] = {
    (is_scr, code): label for is_scr, code, label in MOUSE_ACTIONS
}

# Standard USB HID Keyboard/Keypad Usage IDs (Page 0x07)
HID_KEYS: tuple[tuple[int, str], ...] = (
    (0x04, "A"), (0x05, "B"), (0x06, "C"), (0x07, "D"), (0x08, "E"), (0x09, "F"),
    (0x0A, "G"), (0x0B, "H"), (0x0C, "I"), (0x0D, "J"), (0x0E, "K"), (0x0F, "L"),
    (0x10, "M"), (0x11, "N"), (0x12, "O"), (0x13, "P"), (0x14, "Q"), (0x15, "R"),
    (0x16, "S"), (0x17, "T"), (0x18, "U"), (0x19, "V"), (0x1A, "W"), (0x1B, "X"),
    (0x1C, "Y"), (0x1D, "Z"),
    (0x1E, "1"), (0x1F, "2"), (0x20, "3"), (0x21, "4"), (0x22, "5"),
    (0x23, "6"), (0x24, "7"), (0x25, "8"), (0x26, "9"), (0x27, "0"),
    (0x28, "Enter"), (0x29, "Esc"), (0x2A, "Backspace"), (0x2B, "Tab"), (0x2C, "Space"),
    (0x2D, "-"), (0x2E, "="), (0x2F, "["), (0x30, "]"), (0x31, "\\"),
    (0x33, ";"), (0x34, "'"), (0x35, "`"), (0x36, ","), (0x37, "."), (0x38, "/"),
    (0x39, "Caps Lock"),
    (0x3A, "F1"), (0x3B, "F2"), (0x3C, "F3"), (0x3D, "F4"), (0x3E, "F5"), (0x3F, "F6"),
    (0x40, "F7"), (0x41, "F8"), (0x42, "F9"), (0x43, "F10"), (0x44, "F11"), (0x45, "F12"),
    (0x46, "PrtSc"), (0x47, "ScrollLock"), (0x48, "Pause"),
    (0x49, "Insert"), (0x4A, "Home"), (0x4B, "PgUp"),
    (0x4C, "Delete"), (0x4D, "End"), (0x4E, "PgDn"),
    (0x4F, "→"), (0x50, "←"), (0x51, "↓"), (0x52, "↑"),
    (0x53, "NumLock"), (0x54, "Num /"), (0x55, "Num *"), (0x56, "Num -"), (0x57, "Num +"),
    (0x58, "Num Enter"),
    (0x59, "Num 1"), (0x5A, "Num 2"), (0x5B, "Num 3"), (0x5C, "Num 4"), (0x5D, "Num 5"),
    (0x5E, "Num 6"), (0x5F, "Num 7"), (0x60, "Num 8"), (0x61, "Num 9"), (0x62, "Num 0"),
    (0x63, "Num ."), (0x65, "Menu"),
    (0xE0, "L-Ctrl"), (0xE1, "L-Shift"), (0xE2, "L-Alt"), (0xE3, "L-Win"),
    (0xE4, "R-Ctrl"), (0xE5, "R-Shift"), (0xE6, "R-Alt"), (0xE7, "R-Win"),
)
HID_CODE_TO_NAME: dict[int, str] = {code: name for code, name in HID_KEYS}

# GDK keyval names (case-insensitive fallback via keyval_name) -> USB HID Usage ID
_GDK_NAME_TO_HID: dict[str, int] = {
    "escape": 0x29, "return": 0x28, "kp_enter": 0x58, "backspace": 0x2A,
    "tab": 0x2B, "iso_left_tab": 0x2B, "space": 0x2C,
    "minus": 0x2D, "underscore": 0x2D, "equal": 0x2E, "plus": 0x2E,
    "bracketleft": 0x2F, "braceleft": 0x2F, "bracketright": 0x30, "braceright": 0x30,
    "backslash": 0x31, "bar": 0x31, "semicolon": 0x33, "colon": 0x33,
    "apostrophe": 0x34, "quotedbl": 0x34, "grave": 0x35, "asciitilde": 0x35,
    "comma": 0x36, "less": 0x36, "period": 0x37, "greater": 0x37,
    "slash": 0x38, "question": 0x38, "caps_lock": 0x39,
    "print": 0x46, "scroll_lock": 0x47, "pause": 0x48,
    "insert": 0x49, "home": 0x4A, "page_up": 0x4B, "prior": 0x4B,
    "delete": 0x4C, "end": 0x4D, "page_down": 0x4E, "next": 0x4E,
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
    "num_lock": 0x53, "kp_divide": 0x54, "kp_multiply": 0x55,
    "kp_subtract": 0x56, "kp_add": 0x57, "kp_decimal": 0x63,
    "kp_0": 0x62, "kp_1": 0x59, "kp_2": 0x5A, "kp_3": 0x5B, "kp_4": 0x5C,
    "kp_5": 0x5D, "kp_6": 0x5E, "kp_7": 0x5F, "kp_8": 0x60, "kp_9": 0x61,
    "menu": 0x65,
    "control_l": 0xE0, "shift_l": 0xE1, "alt_l": 0xE2, "meta_l": 0xE2,
    "super_l": 0xE3, "control_r": 0xE4, "shift_r": 0xE5,
    "alt_r": 0xE6, "iso_level3_shift": 0xE6, "super_r": 0xE7,
}
# Add letters, digits, F1..F12
for _i in range(26):
    _GDK_NAME_TO_HID[chr(ord("a") + _i)] = 0x04 + _i
for _d, _hid in [("1", 0x1E), ("2", 0x1F), ("3", 0x20), ("4", 0x21), ("5", 0x22),
                 ("6", 0x23), ("7", 0x24), ("8", 0x25), ("9", 0x26), ("0", 0x27)]:
    _GDK_NAME_TO_HID[_d] = _hid
for _f in range(1, 13):
    _GDK_NAME_TO_HID[f"f{_f}"] = 0x3A + (_f - 1)
# Common shifted symbol aliases
_GDK_NAME_TO_HID.update({
    "exclam": 0x1E, "at": 0x1F, "numbersign": 0x20, "dollar": 0x21, "percent": 0x22,
    "asciicircum": 0x23, "ampersand": 0x24, "asterisk": 0x25, "parenleft": 0x26, "parenright": 0x27,
})
# Cyrillic physical QWERTY fallback so recording works on Russian layout too
_CYRILLIC_TO_HID: dict[str, int] = {
    "cyrillic_shorti": 0x14, "cyrillic_tse": 0x1A, "cyrillic_u": 0x08, "cyrillic_ka": 0x15,
    "cyrillic_ie": 0x17, "cyrillic_en": 0x1C, "cyrillic_ghe": 0x18, "cyrillic_sha": 0x0C,
    "cyrillic_shcha": 0x12, "cyrillic_ze": 0x13, "cyrillic_ha": 0x2F, "cyrillic_hardsign": 0x30,
    "cyrillic_ef": 0x04, "cyrillic_yeru": 0x16, "cyrillic_ve": 0x07, "cyrillic_a": 0x09,
    "cyrillic_pe": 0x0A, "cyrillic_er": 0x0B, "cyrillic_o": 0x0D, "cyrillic_el": 0x0E,
    "cyrillic_de": 0x0F, "cyrillic_zhe": 0x33, "cyrillic_e": 0x34, "cyrillic_io": 0x35,
    "cyrillic_ya": 0x1D, "cyrillic_che": 0x1B, "cyrillic_es": 0x06, "cyrillic_em": 0x19,
    "cyrillic_i": 0x05, "cyrillic_te": 0x11, "cyrillic_softsign": 0x10, "cyrillic_be": 0x36,
    "cyrillic_yu": 0x37,
}
_GDK_NAME_TO_HID.update(_CYRILLIC_TO_HID)

# Also keep a numeric GDK keyval lookup table for unit testing & fast mapping
GDK_KEYVAL_TO_HID: dict[int, int] = {
    0xFF1B: 0x29, 0xFF0D: 0x28, 0xFF08: 0x2A, 0xFF09: 0x2B, 0x0020: 0x2C,
    0xFFE5: 0x39, 0xFFE3: 0xE0, 0xFFE4: 0xE4, 0xFFE1: 0xE1, 0xFFE2: 0xE5,
    0xFFE9: 0xE2, 0xFFEA: 0xE6, 0xFFEB: 0xE3, 0xFFEC: 0xE7,
    0xFF51: 0x50, 0xFF52: 0x52, 0xFF53: 0x4F, 0xFF54: 0x51,
    0xFF55: 0x4B, 0xFF56: 0x4E, 0xFF50: 0x4A, 0xFF57: 0x4D,
    0xFF63: 0x49, 0xFFFF: 0x4C, 0xFF67: 0x65,
}
for _i in range(26):
    GDK_KEYVAL_TO_HID[ord("a") + _i] = 0x04 + _i
    GDK_KEYVAL_TO_HID[ord("A") + _i] = 0x04 + _i
for _d, _hid in [("1", 0x1E), ("2", 0x1F), ("3", 0x20), ("4", 0x21), ("5", 0x22),
                 ("6", 0x23), ("7", 0x24), ("8", 0x25), ("9", 0x26), ("0", 0x27)]:
    GDK_KEYVAL_TO_HID[ord(_d)] = _hid
for _f in range(1, 13):
    GDK_KEYVAL_TO_HID[0xFFBE + (_f - 1)] = 0x3A + (_f - 1)


def gdk_key_to_hid(keyval: int, keyval_name: Optional[str] = None, hardware_keycode: int = 0) -> Optional[int]:
    """Map a GTK4/GDK key event to a USB HID Keyboard Usage ID (Page 0x07)."""
    if hardware_keycode >= 8:
        # On Linux evdev (XKB), hardware_keycode == evdev_code + 8
        ev = hardware_keycode - 8
        hid = _EVDEV_TO_HID.get(ev)
        if hid is not None:
            return hid
    if keyval_name:
        hid = _GDK_NAME_TO_HID.get(keyval_name.lower())
        if hid is not None:
            return hid
    return GDK_KEYVAL_TO_HID.get(keyval)


# Exact Linux evdev -> USB HID Usage ID map (layout-independent on X11/Wayland)
_EVDEV_TO_HID: dict[int, int] = {
    1: 0x29, 2: 0x1E, 3: 0x1F, 4: 0x20, 5: 0x21, 6: 0x22, 7: 0x23, 8: 0x24, 9: 0x25, 10: 0x26, 11: 0x27,
    12: 0x2D, 13: 0x2E, 14: 0x2A, 15: 0x2B,
    16: 0x14, 17: 0x1A, 18: 0x08, 19: 0x15, 20: 0x17, 21: 0x1C, 22: 0x18, 23: 0x0C, 24: 0x12, 25: 0x13,
    26: 0x2F, 27: 0x30, 28: 0x28, 29: 0xE0,
    30: 0x04, 31: 0x16, 32: 0x07, 33: 0x09, 34: 0x0A, 35: 0x0B, 36: 0x0D, 37: 0x0E, 38: 0x0F,
    39: 0x33, 40: 0x34, 41: 0x35, 42: 0xE1, 43: 0x31,
    44: 0x1D, 45: 0x1B, 46: 0x06, 47: 0x19, 48: 0x05, 49: 0x11, 50: 0x10,
    51: 0x36, 52: 0x37, 53: 0x38, 54: 0xE5, 55: 0x55, 56: 0xE2, 57: 0x2C, 58: 0x39,
    59: 0x3A, 60: 0x3B, 61: 0x3C, 62: 0x3D, 63: 0x3E, 64: 0x3F, 65: 0x40, 66: 0x41, 67: 0x42, 68: 0x43,
    69: 0x53, 70: 0x47,
    71: 0x5F, 72: 0x60, 73: 0x61, 74: 0x56, 75: 0x5C, 76: 0x5D, 77: 0x5E, 78: 0x57,
    79: 0x59, 80: 0x5A, 81: 0x5B, 82: 0x62, 83: 0x63,
    87: 0x44, 88: 0x45,
    96: 0x58, 97: 0xE4, 98: 0x54, 99: 0x46, 100: 0xE6,
    102: 0x4A, 103: 0x52, 104: 0x4B, 105: 0x50, 106: 0x4F,
    107: 0x4D, 108: 0x51, 109: 0x4E, 110: 0x49, 111: 0x4C,
    119: 0x48, 125: 0xE3, 126: 0xE7, 127: 0x65,
}


# ---------------------------------------------------------------------------
# Exact 6x22 (132-slot) physical layouts verified from 68Key.json & 61Key_onboard.json
# Row 0 (slots 0..21) is empty F-row on 65%/60% keyboards; Row 1 starts at slot 22.
# ---------------------------------------------------------------------------

def _mk_key(slot: int, label: str, hid_code: int, x: float, y: float, w: float, h: float = 0.92, is_fn: bool = False) -> KeyDef:
    return KeyDef(slot=slot, row=slot // MATRIX_COLS, col=slot % MATRIX_COLS, label=label, hid_code=hid_code, x=x, y=y, w=w, h=h, is_fn=is_fn)


# 68-key (65% — ARDOR GAMING Immortality mini, 16u wide x 5u tall)
LAYOUT_68_KEYS: tuple[KeyDef, ...] = (
    # Row 1 (slots 22..37)
    _mk_key(22, "Esc", 0x29, 0.0, 0.0, 0.92),
    _mk_key(23, "1", 0x1E, 1.0, 0.0, 0.92),
    _mk_key(24, "2", 0x1F, 2.0, 0.0, 0.92),
    _mk_key(25, "3", 0x20, 3.0, 0.0, 0.92),
    _mk_key(26, "4", 0x21, 4.0, 0.0, 0.92),
    _mk_key(27, "5", 0x22, 5.0, 0.0, 0.92),
    _mk_key(28, "6", 0x23, 6.0, 0.0, 0.92),
    _mk_key(29, "7", 0x24, 7.0, 0.0, 0.92),
    _mk_key(30, "8", 0x25, 8.0, 0.0, 0.92),
    _mk_key(31, "9", 0x26, 9.0, 0.0, 0.92),
    _mk_key(32, "0", 0x27, 10.0, 0.0, 0.92),
    _mk_key(33, "-", 0x2D, 11.0, 0.0, 0.92),
    _mk_key(34, "=", 0x2E, 12.0, 0.0, 0.92),
    _mk_key(36, "Bksp", 0x2A, 13.0, 0.0, 1.92),
    _mk_key(37, "`~", 0x35, 15.0, 0.0, 0.92),
    # Row 2 (slots 44..59)
    _mk_key(44, "Tab", 0x2B, 0.0, 1.0, 1.42),
    _mk_key(45, "Q", 0x14, 1.5, 1.0, 0.92),
    _mk_key(46, "W", 0x1A, 2.5, 1.0, 0.92),
    _mk_key(47, "E", 0x08, 3.5, 1.0, 0.92),
    _mk_key(48, "R", 0x15, 4.5, 1.0, 0.92),
    _mk_key(49, "T", 0x17, 5.5, 1.0, 0.92),
    _mk_key(50, "Y", 0x1C, 6.5, 1.0, 0.92),
    _mk_key(51, "U", 0x18, 7.5, 1.0, 0.92),
    _mk_key(52, "I", 0x0C, 8.5, 1.0, 0.92),
    _mk_key(53, "O", 0x12, 9.5, 1.0, 0.92),
    _mk_key(54, "P", 0x13, 10.5, 1.0, 0.92),
    _mk_key(55, "[", 0x2F, 11.5, 1.0, 0.92),
    _mk_key(56, "]", 0x30, 12.5, 1.0, 0.92),
    _mk_key(58, "\\", 0x31, 13.5, 1.0, 1.42),
    _mk_key(59, "Del", 0x4C, 15.0, 1.0, 0.92),
    # Row 3 (slots 66..81)
    _mk_key(66, "Caps", 0x39, 0.0, 2.0, 1.67),
    _mk_key(68, "A", 0x04, 1.75, 2.0, 0.92),
    _mk_key(69, "S", 0x16, 2.75, 2.0, 0.92),
    _mk_key(70, "D", 0x07, 3.75, 2.0, 0.92),
    _mk_key(71, "F", 0x09, 4.75, 2.0, 0.92),
    _mk_key(72, "G", 0x0A, 5.75, 2.0, 0.92),
    _mk_key(73, "H", 0x0B, 6.75, 2.0, 0.92),
    _mk_key(74, "J", 0x0D, 7.75, 2.0, 0.92),
    _mk_key(75, "K", 0x0E, 8.75, 2.0, 0.92),
    _mk_key(76, "L", 0x0F, 9.75, 2.0, 0.92),
    _mk_key(77, ";", 0x33, 10.75, 2.0, 0.92),
    _mk_key(78, "'", 0x34, 11.75, 2.0, 0.92),
    _mk_key(80, "Enter", 0x28, 12.75, 2.0, 2.17),
    _mk_key(81, "PgUp", 0x4B, 15.0, 2.0, 0.92),
    # Row 4 (slots 88..103)
    _mk_key(88, "Shift", 0xE1, 0.0, 3.0, 2.17),
    _mk_key(90, "Z", 0x1D, 2.25, 3.0, 0.92),
    _mk_key(91, "X", 0x1B, 3.25, 3.0, 0.92),
    _mk_key(92, "C", 0x06, 4.25, 3.0, 0.92),
    _mk_key(93, "V", 0x19, 5.25, 3.0, 0.92),
    _mk_key(94, "B", 0x05, 6.25, 3.0, 0.92),
    _mk_key(95, "N", 0x11, 7.25, 3.0, 0.92),
    _mk_key(96, "M", 0x10, 8.25, 3.0, 0.92),
    _mk_key(97, ",", 0x36, 9.25, 3.0, 0.92),
    _mk_key(98, ".", 0x37, 10.25, 3.0, 0.92),
    _mk_key(99, "/", 0x38, 11.25, 3.0, 0.92),
    _mk_key(101, "Shift", 0xE5, 12.25, 3.0, 1.67),
    _mk_key(102, "↑", 0x52, 14.0, 3.0, 0.92),
    _mk_key(103, "PgDn", 0x4E, 15.0, 3.0, 0.92),
    # Row 5 (slots 110..125)
    _mk_key(110, "Ctrl", 0xE0, 0.0, 4.0, 1.17),
    _mk_key(111, "Win", 0xE3, 1.25, 4.0, 1.17),
    _mk_key(112, "Alt", 0xE2, 2.5, 4.0, 1.17),
    _mk_key(116, "Space", 0x2C, 3.75, 4.0, 6.17),
    _mk_key(120, "Alt", 0xE6, 10.0, 4.0, 0.92),
    _mk_key(121, "Fn", FN_SENTINEL, 11.0, 4.0, 0.92, is_fn=True),
    _mk_key(122, "Ctrl", 0xE4, 12.0, 4.0, 0.92),
    _mk_key(123, "←", 0x50, 13.0, 4.0, 0.92),
    _mk_key(124, "↓", 0x51, 14.0, 4.0, 0.92),
    _mk_key(125, "→", 0x4F, 15.0, 4.0, 0.92),
)

# 61-key (60% — 15u wide x 5u tall)
LAYOUT_61_KEYS: tuple[KeyDef, ...] = (
    # Row 1 (slots 22..36)
    _mk_key(22, "Esc", 0x29, 0.0, 0.0, 0.92),
    _mk_key(23, "1", 0x1E, 1.0, 0.0, 0.92),
    _mk_key(24, "2", 0x1F, 2.0, 0.0, 0.92),
    _mk_key(25, "3", 0x20, 3.0, 0.0, 0.92),
    _mk_key(26, "4", 0x21, 4.0, 0.0, 0.92),
    _mk_key(27, "5", 0x22, 5.0, 0.0, 0.92),
    _mk_key(28, "6", 0x23, 6.0, 0.0, 0.92),
    _mk_key(29, "7", 0x24, 7.0, 0.0, 0.92),
    _mk_key(30, "8", 0x25, 8.0, 0.0, 0.92),
    _mk_key(31, "9", 0x26, 9.0, 0.0, 0.92),
    _mk_key(32, "0", 0x27, 10.0, 0.0, 0.92),
    _mk_key(33, "-", 0x2D, 11.0, 0.0, 0.92),
    _mk_key(34, "=", 0x2E, 12.0, 0.0, 0.92),
    _mk_key(36, "Bksp", 0x2A, 13.0, 0.0, 1.92),
    # Row 2 (slots 44..58)
    _mk_key(44, "Tab", 0x2B, 0.0, 1.0, 1.42),
    _mk_key(45, "Q", 0x14, 1.5, 1.0, 0.92),
    _mk_key(46, "W", 0x1A, 2.5, 1.0, 0.92),
    _mk_key(47, "E", 0x08, 3.5, 1.0, 0.92),
    _mk_key(48, "R", 0x15, 4.5, 1.0, 0.92),
    _mk_key(49, "T", 0x17, 5.5, 1.0, 0.92),
    _mk_key(50, "Y", 0x1C, 6.5, 1.0, 0.92),
    _mk_key(51, "U", 0x18, 7.5, 1.0, 0.92),
    _mk_key(52, "I", 0x0C, 8.5, 1.0, 0.92),
    _mk_key(53, "O", 0x12, 9.5, 1.0, 0.92),
    _mk_key(54, "P", 0x13, 10.5, 1.0, 0.92),
    _mk_key(55, "[", 0x2F, 11.5, 1.0, 0.92),
    _mk_key(56, "]", 0x30, 12.5, 1.0, 0.92),
    _mk_key(58, "\\", 0x31, 13.5, 1.0, 1.42),
    # Row 3 (slots 66..80)
    _mk_key(66, "Caps", 0x39, 0.0, 2.0, 1.67),
    _mk_key(68, "A", 0x04, 1.75, 2.0, 0.92),
    _mk_key(69, "S", 0x16, 2.75, 2.0, 0.92),
    _mk_key(70, "D", 0x07, 3.75, 2.0, 0.92),
    _mk_key(71, "F", 0x09, 4.75, 2.0, 0.92),
    _mk_key(72, "G", 0x0A, 5.75, 2.0, 0.92),
    _mk_key(73, "H", 0x0B, 6.75, 2.0, 0.92),
    _mk_key(74, "J", 0x0D, 7.75, 2.0, 0.92),
    _mk_key(75, "K", 0x0E, 8.75, 2.0, 0.92),
    _mk_key(76, "L", 0x0F, 9.75, 2.0, 0.92),
    _mk_key(77, ";", 0x33, 10.75, 2.0, 0.92),
    _mk_key(78, "'", 0x34, 11.75, 2.0, 0.92),
    _mk_key(80, "Enter", 0x28, 12.75, 2.0, 2.17),
    # Row 4 (slots 88..102)
    _mk_key(88, "Shift", 0xE1, 0.0, 3.0, 2.17),
    _mk_key(90, "Z", 0x1D, 2.25, 3.0, 0.92),
    _mk_key(91, "X", 0x1B, 3.25, 3.0, 0.92),
    _mk_key(92, "C", 0x06, 4.25, 3.0, 0.92),
    _mk_key(93, "V", 0x19, 5.25, 3.0, 0.92),
    _mk_key(94, "B", 0x05, 6.25, 3.0, 0.92),
    _mk_key(95, "N", 0x11, 7.25, 3.0, 0.92),
    _mk_key(96, "M", 0x10, 8.25, 3.0, 0.92),
    _mk_key(97, ",", 0x36, 9.25, 3.0, 0.92),
    _mk_key(98, ".", 0x37, 10.25, 3.0, 0.92),
    _mk_key(99, "/", 0x38, 11.25, 3.0, 0.92),
    _mk_key(102, "Shift", 0xE5, 12.25, 3.0, 2.67),
    # Row 5 (slots 110..123)
    _mk_key(110, "Ctrl", 0xE0, 0.0, 4.0, 1.17),
    _mk_key(111, "Win", 0xE3, 1.25, 4.0, 1.17),
    _mk_key(112, "Alt", 0xE2, 2.5, 4.0, 1.17),
    _mk_key(116, "Space", 0x2C, 3.75, 4.0, 6.17),
    _mk_key(120, "Alt", 0xE6, 10.0, 4.0, 1.17),
    _mk_key(121, "Fn", FN_SENTINEL, 11.25, 4.0, 1.17, is_fn=True),
    _mk_key(122, "Menu", 0x65, 12.5, 4.0, 1.17),
    _mk_key(123, "Ctrl", 0xE4, 13.75, 4.0, 1.17),
)


def get_layout_keys(layout: str = "68") -> tuple[KeyDef, ...]:
    return LAYOUT_61_KEYS if layout == "61" else LAYOUT_68_KEYS


def get_layout_slot_map(layout: str = "68") -> dict[int, KeyDef]:
    return {k.slot: k for k in get_layout_keys(layout)}


def get_layout_dimensions(layout: str = "68") -> tuple[float, float]:
    return (15.0, 5.0) if layout == "61" else (16.0, 5.0)


def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.strip().lstrip("#")
    if len(h) != 6:
        return (0x38, 0xBD, 0xF8)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (0x38, 0xBD, 0xF8)


def scale_per_key_channel(value: int) -> int:
    """Scale 0..255 RGB channel to hardware 0..0xC1 (193) range."""
    clamped = max(0, min(255, int(value)))
    return (clamped * PER_KEY_MAX_CHANNEL) // 255


def _pad64(prefix: bytes | bytearray) -> bytes:
    if len(prefix) > PACKET_SIZE:
        raise ValueError(f"Packet exceeds {PACKET_SIZE} bytes: {len(prefix)}")
    buf = bytearray(PACKET_SIZE)
    buf[: len(prefix)] = prefix
    return bytes(buf)


# ---------------------------------------------------------------------------
# Query builders & parsers
# ---------------------------------------------------------------------------

def build_query_version() -> bytes:
    return _pad64(bytes((REPORT_ID, CMD_QUERY_VERSION)))


def parse_version_response(resp: bytes) -> Optional[str]:
    if len(resp) < 6 or resp[0] != REPORT_ID or resp[1] != CMD_QUERY_VERSION or resp[4] != 0x00:
        return None
    raw = resp[2:]
    idx = 0
    while idx < len(raw) and raw[idx] <= 0x20:
        idx += 1
    end = raw.find(b"\x00", idx)
    chunk = raw[idx:] if end == -1 else raw[idx:end]
    text = chunk.decode("ascii", errors="ignore").strip()
    return text or None


def build_query_sn() -> bytes:
    return _pad64(bytes((REPORT_ID, CMD_QUERY_SN)))


def parse_sn_response(resp: bytes) -> Optional[str]:
    if len(resp) < 6 or resp[0] != REPORT_ID or resp[1] != CMD_QUERY_SN:
        return None
    raw = resp[6:]
    end = raw.find(b"\x00")
    chunk = raw if end == -1 else raw[:end]
    text = "".join(chr(b) for b in chunk if 0x20 <= b < 0x7F).strip()
    return text or None


def build_query_key_modes() -> bytes:
    return _pad64(bytes((REPORT_ID, CMD_QUERY_KEY_MODES)))


def build_query_side_modes() -> bytes:
    return _pad64(bytes((REPORT_ID, CMD_QUERY_SIDE_MODES)))


def parse_modes_response(resp: bytes, expected_cmd: int) -> Optional[list[int]]:
    if len(resp) < 7 or resp[0] != REPORT_ID or resp[1] != (expected_cmd & 0xFF):
        return None
    modes: list[int] = []
    for b in resp[6:]:
        if b in (0xA5, 0x5A):
            break
        modes.append(int(b))
    return modes


# ---------------------------------------------------------------------------
# Lighting builders (0x07, 0x08, 0x09)
# ---------------------------------------------------------------------------

def build_set_light_mode(
    effect_id: int,
    brightness: int,
    speed: int,
    fg_hex: str,
    bg_hex: str = "000000",
    direction: int = 0,
    full_color: bool = False,
    is_side: bool = False,
) -> bytes:
    """Build 64-byte command 0x07 (key LEDs) or 0x08 (side/logo LEDs)."""
    fr, fg, fb = hex_to_rgb(fg_hex)
    br, bg, bb = hex_to_rgb(bg_hex)
    cmd = CMD_SET_SIDE_LIGHT if is_side else CMD_SET_KEY_LIGHT
    tag = 0x0D if is_side else 0x0E
    return _pad64(
        bytes((
            REPORT_ID,
            cmd,
            0x00, 0x00, 0x00,
            tag,
            effect_id & 0xFF,
            max(0, min(4, int(brightness))),
            max(0, min(4, int(speed))),
            fr, fg, fb,
            br, bg, bb,
            max(0, min(7, int(direction))),
            1 if full_color else 0,
        ))
    )


def build_lighting_packets(lighting: KeyboardLighting, has_side_light: bool = False) -> list[bytes]:
    """Build packets to apply a KeyboardLighting state (switches to Custom if effect_id==10)."""
    if not lighting.enabled or lighting.brightness == 0:
        pkts = [build_set_light_mode(0, 0, 2, "000000", "000000", 0, False, is_side=False)]
        if has_side_light:
            pkts.append(build_set_light_mode(0, 0, 2, "000000", "000000", 0, False, is_side=True))
        return pkts

    if lighting.effect_id == 10:
        pkts = build_per_key_packets(lighting.per_key_colors, brightness=lighting.brightness)
        if has_side_light:
            s_br = lighting.brightness if lighting.side_enabled else 0
            pkts.append(
                build_set_light_mode(
                    0, s_br, lighting.speed, lighting.fg_hex, "000000", 0, False, is_side=True
                )
            )
        return pkts

    pkts = [
        build_set_light_mode(
            lighting.effect_id,
            lighting.brightness,
            lighting.speed,
            lighting.fg_hex,
            lighting.bg_hex,
            lighting.direction,
            lighting.full_color,
            is_side=False,
        )
    ]
    if has_side_light:
        # Side light supports static(0), breathe(1), wave(2), logo_neon(4)
        s_eff = lighting.side_effect_id
        if lighting.effect_id == 3:
            s_eff = 4
        elif lighting.effect_id in (0, 1, 2):
            s_eff = lighting.effect_id
        elif lighting.effect_id == 5:
            s_eff = 2
        else:
            s_eff = 0
        s_br = lighting.brightness if lighting.side_enabled else 0
        s_dir = 0 if lighting.direction not in (0, 1) else lighting.direction
        pkts.append(
            build_set_light_mode(
                s_eff, s_br, lighting.speed, lighting.fg_hex, lighting.bg_hex, s_dir, lighting.full_color, is_side=True
            )
        )
    return pkts


def build_per_key_packets(per_key_colors: dict[int, str], brightness: int = 3) -> list[bytes]:
    """Build 8x 0x09 per-key RGB packets + final 0x07 (effect=0x0A) commit packet."""
    pkts: list[bytes] = []
    for pkt_idx in range(PER_KEY_PKT_COUNT):
        keys_in_pkt = 6 if pkt_idx == 7 else PER_KEY_KEYS_PER_PKT
        data_len = keys_in_pkt * 3  # 0x36 (54) for pkt 0..6, 0x12 (18) for pkt 7
        buf = bytearray(PACKET_SIZE)
        buf[0] = REPORT_ID
        buf[1] = CMD_SET_PER_KEY_RGB
        buf[2] = 0x00
        buf[3] = 0x00
        buf[4] = pkt_idx
        buf[5] = data_len
        base_slot = pkt_idx * PER_KEY_KEYS_PER_PKT
        for k in range(keys_in_pkt):
            slot = base_slot + k
            hx = per_key_colors.get(slot)
            if not hx:
                continue
            r, g, b = hex_to_rgb(hx)
            off = 6 + k * 3
            buf[off] = scale_per_key_channel(r)
            buf[off + 1] = scale_per_key_channel(g)
            buf[off + 2] = scale_per_key_channel(b)
        pkts.append(bytes(buf))

    # Commit custom mode (effect=0x0A, full_color=1)
    pkts.append(build_set_light_mode(0x0A, brightness, 3, "8000FF", "000000", 0, True, is_side=False))
    return pkts


# ---------------------------------------------------------------------------
# Factory reset (0x14) — NEVER 0x0B!
# ---------------------------------------------------------------------------

def build_factory_reset() -> bytes:
    """Build 64-byte factory reset command 0x14."""
    return _pad64(bytes((REPORT_ID, CMD_FACTORY_RESET, 0x00, 0x00, 0x00, 0x00, 0x01)))


# ---------------------------------------------------------------------------
# Onboard keymap encoding (0x18)
# ---------------------------------------------------------------------------

def encode_key_bind(
    bind: Optional[KeyBind],
    default_hid: int,
    is_fn1_layer: bool,
    macro_id_to_slot: dict[str, int],
    win_lock: bool = False,
) -> bytes:
    """Encode a single matrix slot into its exact 4-byte Winbond 0x18 representation."""
    if win_lock and not is_fn1_layer and default_hid == LEFT_WIN_HID and (bind is None or bind.kind == "default"):
        return bytes((0x00, 0x00, 0x00, 0x00))

    if bind is None or bind.kind == "default":
        if is_fn1_layer:
            return bytes((0x00, 0x00, 0x00, 0x00))
        if default_hid == FN_SENTINEL:
            return bytes((BIND_TYPE_FACTORY_FN, 0x00, 0x00, 0x00))
        if default_hid <= 0:
            return bytes((0x00, 0x00, 0x00, 0x00))
        return bytes((BIND_TYPE_NORMAL, default_hid & 0xFF, 0x00, 0x00))

    kind = bind.kind
    if kind == "disabled":
        return bytes((0x00, 0x00, 0x00, 0x00))
    if kind == "fn":
        return bytes((BIND_TYPE_FACTORY_FN, 0x00, 0x00, 0x00))
    if kind == "fn1":
        return bytes((BIND_TYPE_FN1, 0x00, 0x00, 0x00))
    if kind == "key":
        code = bind.codes[0] if bind.codes else 0
        return bytes((BIND_TYPE_NORMAL, code & 0xFF, 0x00, 0x00))
    if kind == "combo":
        c1 = bind.codes[0] if len(bind.codes) > 0 else 0
        c2 = bind.codes[1] if len(bind.codes) > 1 else 0
        c3 = bind.codes[2] if len(bind.codes) > 2 else 0
        return bytes((BIND_TYPE_COMBO, c1 & 0xFF, c2 & 0xFF, c3 & 0xFF))
    if kind == "media":
        mc = bind.media_code if bind.media_code in VALID_MEDIA_CODES else 0
        if mc == 0:
            return bytes((0x00, 0x00, 0x00, 0x00))
        return bytes((BIND_TYPE_MEDIA, mc & 0xFF, 0x00, 0x00))
    if kind == "mouse":
        return bytes((BIND_TYPE_MOUSE, 1 if bind.mouse_is_scroll else 0, bind.mouse_code & 0xFF, 0x00))
    if kind == "macro":
        slot_num = macro_id_to_slot.get(bind.macro_id, 0)
        if not (1 <= slot_num <= MACRO_MAX_SLOTS):
            return bytes((0x00, 0x00, 0x00, 0x00))
        return bytes((BIND_TYPE_MACRO, bind.macro_repeat_flag & 0xFF, slot_num & 0xFF, 0x00))
    return bytes((0x00, 0x00, 0x00, 0x00))


def build_keymap_bytes(
    layout: str,
    layer_binds: dict[int, KeyBind],
    layer_id: int,
    macro_id_to_slot: dict[str, int],
    win_lock: bool = False,
) -> bytes:
    """Build the 528-byte onboard keymap image for layer 0 (Default) or layer 1 (FN1)."""
    slot_map = get_layout_slot_map(layout)
    is_fn1 = layer_id == KEYMAP_LAYER_FN1
    out = bytearray(KEYMAP_TOTAL_BYTES)
    for slot in range(MATRIX_SLOTS):
        kdef = slot_map.get(slot)
        default_hid = kdef.hid_code if kdef is not None else 0
        bind = layer_binds.get(slot)
        entry = encode_key_bind(
            bind=bind,
            default_hid=default_hid,
            is_fn1_layer=is_fn1,
            macro_id_to_slot=macro_id_to_slot,
            win_lock=win_lock,
        )
        off = slot * KEYMAP_BYTES_PER_SLOT
        out[off : off + 4] = entry
    return bytes(out)


def build_keymap_packets(
    layout: str,
    layer_binds: dict[int, KeyBind],
    layer_id: int,
    macro_id_to_slot: dict[str, int],
    win_lock: bool = False,
) -> list[bytes]:
    """Split a 528-byte keymap into 10x 64-byte HID 0x18 packets."""
    raw = build_keymap_bytes(layout, layer_binds, layer_id, macro_id_to_slot, win_lock=win_lock)
    pkts: list[bytes] = []
    pkg_idx = 0
    for off in range(0, len(raw), KEYMAP_CHUNK_SIZE):
        chunk = raw[off : off + KEYMAP_CHUNK_SIZE]
        buf = bytearray(PACKET_SIZE)
        buf[0] = REPORT_ID
        buf[1] = CMD_SET_KEYMAP
        buf[2] = layer_id & 0xFF
        buf[3] = 0x00
        buf[4] = pkg_idx
        buf[5] = len(chunk)
        buf[6 : 6 + len(chunk)] = chunk
        pkts.append(bytes(buf))
        pkg_idx += 1
    return pkts


# ---------------------------------------------------------------------------
# Onboard macro encoding (0x19)
# ---------------------------------------------------------------------------

def build_macro_slot_bytes(macro: Optional[KeyboardMacro]) -> bytes:
    """Serialize one macro into its exact 256-byte onboard slot image."""
    buf = bytearray(MACRO_SLOT_BYTES)
    if macro is None or not macro.steps:
        return bytes(buf)

    steps = macro.steps[:MACRO_MAX_STEPS]
    buf[0] = 0x00
    buf[1] = max(0, min(2, int(macro.repeat_mode)))
    buf[2] = 0x00
    buf[3] = (len(steps) * 4) & 0xFF
    buf[4] = 0x00
    buf[5] = max(1, min(255, int(macro.repeat_count)))
    buf[6] = 0x00
    buf[7] = 0x00

    for i, st in enumerate(steps):
        off = MACRO_HEADER_BYTES + i * 4
        delay = max(0, min(65535, int(st.delay_ms)))
        is_down = 1 if st.is_down else 0
        dev_type = 1 if st.dev_type else 0
        buf[off] = st.hid_code & 0xFF
        buf[off + 1] = ((is_down << 4) | dev_type) & 0xFF
        buf[off + 2] = (delay >> 8) & 0xFF
        buf[off + 3] = delay & 0xFF
    return bytes(buf)


def build_macro_slot_packets(slot_num: int, macro: Optional[KeyboardMacro]) -> list[bytes]:
    """Split a 256-byte macro slot (1..9) into 5x 64-byte HID 0x19 packets."""
    if not (1 <= slot_num <= MACRO_MAX_SLOTS):
        raise ValueError(f"Macro slot must be 1..{MACRO_MAX_SLOTS}, got {slot_num}")
    raw = build_macro_slot_bytes(macro)
    pkts: list[bytes] = []
    pkg_idx = 0
    for off in range(0, len(raw), MACRO_CHUNK_SIZE):
        chunk = raw[off : off + MACRO_CHUNK_SIZE]
        buf = bytearray(PACKET_SIZE)
        buf[0] = REPORT_ID
        buf[1] = CMD_SET_MACRO
        buf[2] = slot_num & 0xFF
        buf[3] = 0x00
        buf[4] = pkg_idx
        buf[5] = len(chunk)
        buf[6 : 6 + len(chunk)] = chunk
        pkts.append(bytes(buf))
        pkg_idx += 1
    return pkts


def describe_key_bind(bind: Optional[KeyBind], macros_by_id: Optional[dict[str, KeyboardMacro]] = None) -> str:
    """Return a concise Russian description for UI badges and lists."""
    if bind is None or bind.kind == "default":
        return "По умолчанию"
    if bind.kind == "disabled":
        return "Выкл"
    if bind.kind == "fn":
        return "Fn"
    if bind.kind == "fn1":
        return "FN1"
    if bind.kind == "key":
        code = bind.codes[0] if bind.codes else 0
        return HID_CODE_TO_NAME.get(code, f"0x{code:02X}")
    if bind.kind == "combo":
        parts = [HID_CODE_TO_NAME.get(c, f"0x{c:02X}") for c in bind.codes if c]
        return "+".join(parts) if parts else "Комбо"
    if bind.kind == "media":
        return MEDIA_CODE_TO_LABEL.get(bind.media_code, f"Медиа 0x{bind.media_code:02X}")
    if bind.kind == "mouse":
        return MOUSE_ACTION_LABEL.get((bind.mouse_is_scroll, bind.mouse_code), f"Мышь 0x{bind.mouse_code:02X}")
    if bind.kind == "macro":
        if macros_by_id and bind.macro_id in macros_by_id:
            return f"M:{macros_by_id[bind.macro_id].name}"
        return bind.label or "Макрос"
    return bind.label or bind.kind
