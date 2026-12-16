"""Standalone peripheral device support for Eclipse (Redragon Storm Pro & extensible registry)."""

from __future__ import annotations

from .models import DpiStage, MouseBattery, MouseLighting, MouseState, PeripheralDescriptor
from .protocol import (
    BRIGHTNESS_LEVELS,
    POLLING_RATES_HZ,
    RGB_CODE_TO_ID,
    RGB_MODE_MAP,
    RGB_MODES,
    SPEED_LEVELS,
)
from .service import MouseService

__all__ = [
    "BRIGHTNESS_LEVELS",
    "DpiStage",
    "MouseBattery",
    "MouseLighting",
    "MouseService",
    "MouseState",
    "POLLING_RATES_HZ",
    "PeripheralDescriptor",
    "RGB_CODE_TO_ID",
    "RGB_MODES",
    "RGB_MODE_MAP",
    "SPEED_LEVELS",
]
