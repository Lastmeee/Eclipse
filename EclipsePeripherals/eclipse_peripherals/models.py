"""Data models for Eclipse peripheral devices (Redragon Storm Pro & future devices)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class PeripheralDescriptor:
    """Metadata describing a peripheral device entry in the Peripherals tab."""

    id: str
    name: str
    category: str  # "mouse" | "keyboard"
    subtitle: str
    available: bool = True
    coming_soon: bool = False


@dataclass
class MouseBattery:
    """Wireless mouse battery and connection state."""

    percent: int
    charging: bool = False
    online: bool = True


@dataclass
class DpiStage:
    """Single DPI profile slot."""

    index: int
    dpi_x: int
    dpi_y: int
    color_hex: str = "FF0000"


@dataclass
class MouseLighting:
    """Mouse RGB lighting configuration."""

    mode_id: int = 3
    color_hex: str = "FF00FF"
    brightness: int = 0x80
    speed: int = 3
    dpi_led_mode: int = 1
    dpi_led_brightness: int = 0x80
    dpi_led_speed: int = 3


@dataclass
class MouseState:
    """Complete decoded state of the Redragon Storm Pro mouse."""

    connected: bool = False
    online: bool = False
    permission_denied: bool = False
    device_path: str = ""
    device_name: str = "Redragon M808-KS Storm Pro"
    connection_type: str = "2.4 GHz"
    vid_pid: str = "25a7:fa07"
    polling_hz: int = 250
    active_dpi_index: int = 0
    dpi_stage_count: int = 5
    dpi_stages: list[DpiStage] = field(default_factory=list)
    lighting: MouseLighting = field(default_factory=MouseLighting)
    battery: Optional[MouseBattery] = None
    raw_eeprom: Optional[bytes] = None
