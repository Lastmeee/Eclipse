"""Data models and serialization helpers for ARDOR GAMING Immortality mini (0416:b23c)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Optional


@dataclass(frozen=True)
class KeyDef:
    """Physical and matrix metadata for a single keyboard key."""

    slot: int           # 0..131 matrix index (row * 22 + col)
    row: int            # 1..5 on 60%/65% boards (row 0 is unused F-row)
    col: int            # 0..21
    label: str          # Short keycap label shown in UI
    hid_code: int       # Default USB HID Usage ID (Page 0x07), or -10 for factory Fn
    x: float            # Layout X coordinate in normalized units
    y: float            # Layout Y coordinate in normalized units
    w: float            # Width in normalized units
    h: float            # Height in normalized units
    is_fn: bool = False


@dataclass
class KeyboardLighting:
    """Keyboard RGB lighting configuration."""

    enabled: bool = True
    effect_id: int = 0          # 0=Static, 1=Breathe, 2=Wave, 3=Neon, 5=Snake, 6=Reactive, 7=Aurora, 8=Ripple, 10=Custom
    brightness: int = 3         # 0..4
    speed: int = 2              # 0..4
    direction: int = 0          # 0..7
    full_color: bool = False    # Rainbow/multicolor flag
    fg_hex: str = "38BDF8"      # Primary / foreground color (blue/cyan default)
    bg_hex: str = "000000"      # Secondary / background color
    side_enabled: bool = True
    side_effect_id: int = 0
    per_key_colors: dict[int, str] = field(default_factory=dict)  # slot (0..131) -> "RRGGBB"

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "effect_id": int(self.effect_id),
            "brightness": int(self.brightness),
            "speed": int(self.speed),
            "direction": int(self.direction),
            "full_color": bool(self.full_color),
            "fg_hex": self.fg_hex.strip().lstrip("#").upper(),
            "bg_hex": self.bg_hex.strip().lstrip("#").upper(),
            "side_enabled": bool(self.side_enabled),
            "side_effect_id": int(self.side_effect_id),
            "per_key_colors": {str(int(k)): v.strip().lstrip("#").upper() for k, v in self.per_key_colors.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KeyboardLighting":
        raw_pk = data.get("per_key_colors") or {}
        per_key: dict[int, str] = {}
        if isinstance(raw_pk, dict):
            for k, v in raw_pk.items():
                try:
                    slot = int(k)
                except (TypeError, ValueError):
                    continue
                if 0 <= slot < 132 and isinstance(v, str):
                    per_key[slot] = v.strip().lstrip("#").upper()
        return cls(
            enabled=bool(data.get("enabled", True)),
            effect_id=int(data.get("effect_id", 0)),
            brightness=max(0, min(4, int(data.get("brightness", 3)))),
            speed=max(0, min(4, int(data.get("speed", 2)))),
            direction=max(0, min(7, int(data.get("direction", 0)))),
            full_color=bool(data.get("full_color", False)),
            fg_hex=str(data.get("fg_hex", "38BDF8")).strip().lstrip("#").upper() or "38BDF8",
            bg_hex=str(data.get("bg_hex", "000000")).strip().lstrip("#").upper() or "000000",
            side_enabled=bool(data.get("side_enabled", True)),
            side_effect_id=int(data.get("side_effect_id", 0)),
            per_key_colors=per_key,
        )


@dataclass
class KeyBind:
    """Remapped action assigned to a single key slot in a layer.

    Supported kinds:
      - "default": restore factory key code
      - "disabled": dead key (0x00,0x00,0x00,0x00)
      - "key": single USB HID key (codes=[hid_code])
      - "combo": up to 3 USB HID keys (codes=[k1, k2, k3])
      - "media": multimedia code (media_code)
      - "mouse": mouse button or scroll (mouse_code, mouse_is_scroll)
      - "macro": onboard macro slot 1..9 (macro_id, macro_repeat_mode)
      - "fn": factory Fn key (0x01,0x00,0x00,0x00)
      - "fn1": custom FN1 layer trigger (0x14,0x00,0x00,0x00)
    """

    kind: str = "default"
    codes: list[int] = field(default_factory=list)
    media_code: int = 0
    mouse_code: int = 0
    mouse_is_scroll: bool = False
    macro_id: str = ""
    macro_repeat_flag: int = 0  # 0=once/count, 1=toggle/hold (passed in byte[1] of 0x10 bind)
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "codes": [int(c) for c in self.codes[:3]],
            "media_code": int(self.media_code),
            "mouse_code": int(self.mouse_code),
            "mouse_is_scroll": bool(self.mouse_is_scroll),
            "macro_id": self.macro_id,
            "macro_repeat_flag": int(self.macro_repeat_flag),
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KeyBind":
        return cls(
            kind=str(data.get("kind", "default")),
            codes=[int(c) for c in (data.get("codes") or [])[:3]],
            media_code=int(data.get("media_code", 0)),
            mouse_code=int(data.get("mouse_code", 0)),
            mouse_is_scroll=bool(data.get("mouse_is_scroll", False)),
            macro_id=str(data.get("macro_id", "")),
            macro_repeat_flag=int(data.get("macro_repeat_flag", 0)),
            label=str(data.get("label", "")),
        )


@dataclass
class MacroStep:
    """Single press/release event inside an onboard keyboard macro."""

    hid_code: int
    is_down: bool = True
    delay_ms: int = 20
    dev_type: int = 0   # 0=keyboard, 1=mouse
    key_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "hid_code": int(self.hid_code),
            "is_down": bool(self.is_down),
            "delay_ms": max(0, min(65535, int(self.delay_ms))),
            "dev_type": 1 if self.dev_type else 0,
            "key_name": self.key_name,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MacroStep":
        return cls(
            hid_code=max(0, min(255, int(data.get("hid_code", 0)))),
            is_down=bool(data.get("is_down", True)),
            delay_ms=max(0, min(65535, int(data.get("delay_ms", 20)))),
            dev_type=1 if int(data.get("dev_type", 0)) else 0,
            key_name=str(data.get("key_name", "")),
        )


@dataclass
class KeyboardMacro:
    """Onboard macro sequence (max 62 events, stored in hardware slots 1..9)."""

    macro_id: str
    name: str
    repeat_mode: int = 0    # 0=repeat N times, 1=hold while pressed, 2=toggle on/off
    repeat_count: int = 1   # 1..255 (used when repeat_mode == 0)
    steps: list[MacroStep] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "macro_id": self.macro_id,
            "name": self.name,
            "repeat_mode": max(0, min(2, int(self.repeat_mode))),
            "repeat_count": max(1, min(255, int(self.repeat_count))),
            "steps": [s.to_dict() for s in self.steps[:62]],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KeyboardMacro":
        return cls(
            macro_id=str(data.get("macro_id", "")),
            name=str(data.get("name", "Макрос")),
            repeat_mode=max(0, min(2, int(data.get("repeat_mode", 0)))),
            repeat_count=max(1, min(255, int(data.get("repeat_count", 1)))),
            steps=[MacroStep.from_dict(s) for s in (data.get("steps") or [])[:62] if isinstance(s, dict)],
        )


@dataclass
class KeyboardProfile:
    """User profile storing layout preference, Win-lock, lighting, and both keybind layers."""

    profile_id: str
    name: str
    layout: str = "68"      # "68" (65% Immortality mini) | "61" (60%)
    win_lock: bool = False
    lighting: KeyboardLighting = field(default_factory=KeyboardLighting)
    default_layer: dict[int, KeyBind] = field(default_factory=dict)
    fn1_layer: dict[int, KeyBind] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "name": self.name,
            "layout": self.layout if self.layout in ("68", "61") else "68",
            "win_lock": bool(self.win_lock),
            "lighting": self.lighting.to_dict(),
            "default_layer": {str(int(k)): v.to_dict() for k, v in self.default_layer.items() if v.kind != "default"},
            "fn1_layer": {str(int(k)): v.to_dict() for k, v in self.fn1_layer.items() if v.kind != "default"},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KeyboardProfile":
        def _parse_layer(raw: Any) -> dict[int, KeyBind]:
            out: dict[int, KeyBind] = {}
            if isinstance(raw, dict):
                for k, v in raw.items():
                    try:
                        slot = int(k)
                    except (TypeError, ValueError):
                        continue
                    if 0 <= slot < 132 and isinstance(v, dict):
                        b = KeyBind.from_dict(v)
                        if b.kind != "default":
                            out[slot] = b
            return out

        layout = str(data.get("layout", "68"))
        if layout not in ("68", "61"):
            layout = "68"
        lt_raw = data.get("lighting")
        return cls(
            profile_id=str(data.get("profile_id", "default")),
            name=str(data.get("name", "Профиль 1")),
            layout=layout,
            win_lock=bool(data.get("win_lock", False)),
            lighting=KeyboardLighting.from_dict(lt_raw) if isinstance(lt_raw, dict) else KeyboardLighting(),
            default_layer=_parse_layer(data.get("default_layer")),
            fn1_layer=_parse_layer(data.get("fn1_layer")),
        )


@dataclass
class KeyboardState:
    """Runtime connection state and firmware capabilities for the keyboard."""

    connected: bool = False
    online: bool = False
    permission_denied: bool = False
    device_path: str = ""
    device_name: str = "ARDOR GAMING Immortality mini"
    vid_pid: str = "0416:b23c"
    firmware_version: str = ""
    serial_number: str = ""
    supported_effects: list[int] = field(default_factory=list)
    supported_side_effects: list[int] = field(default_factory=list)
    has_side_light: bool = False
    active_profile_id: str = "default"
    profiles: list[KeyboardProfile] = field(default_factory=list)
    macros: list[KeyboardMacro] = field(default_factory=list)

    @property
    def active_profile(self) -> Optional[KeyboardProfile]:
        for p in self.profiles:
            if p.profile_id == self.active_profile_id:
                return p
        return self.profiles[0] if self.profiles else None


def clone_key_bind(bind: KeyBind) -> KeyBind:
    return replace(bind, codes=list(bind.codes))


def clone_lighting(lighting: KeyboardLighting) -> KeyboardLighting:
    return replace(lighting, per_key_colors=dict(lighting.per_key_colors))


def clone_macro(macro: KeyboardMacro) -> KeyboardMacro:
    return replace(macro, steps=[replace(s) for s in macro.steps])


def clone_profile(profile: KeyboardProfile) -> KeyboardProfile:
    return replace(
        profile,
        lighting=clone_lighting(profile.lighting),
        default_layer={k: clone_key_bind(v) for k, v in profile.default_layer.items()},
        fn1_layer={k: clone_key_bind(v) for k, v in profile.fn1_layer.items()},
    )


def clone_keyboard_state(state: KeyboardState) -> KeyboardState:
    """Deep-copy KeyboardState for safe UI/service mutations."""
    return replace(
        state,
        supported_effects=list(state.supported_effects),
        supported_side_effects=list(state.supported_side_effects),
        profiles=[clone_profile(p) for p in state.profiles],
        macros=[clone_macro(m) for m in state.macros],
    )
