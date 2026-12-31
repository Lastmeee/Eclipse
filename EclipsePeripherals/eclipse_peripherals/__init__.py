"""Standalone peripheral device support for Eclipse (Redragon Storm Pro & extensible registry)."""

from __future__ import annotations

from .keyboard_models import (
    KeyBind,
    KeyDef,
    KeyboardLighting,
    KeyboardMacro,
    KeyboardProfile,
    KeyboardState,
    MacroStep,
)
from .keyboard_protocol import (
    KBD_BRIGHTNESS_LABELS,
    KBD_DIRECTIONS,
    KBD_RGB_CODE_TO_ID,
    KBD_RGB_MODES,
    KBD_RGB_MODE_MAP,
    KBD_SPEED_LABELS,
)
from .keyboard_service import ArdorKeyboardService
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
    "ArdorKeyboardService",
    "BRIGHTNESS_LEVELS",
    "DpiStage",
    "KBD_BRIGHTNESS_LABELS",
    "KBD_DIRECTIONS",
    "KBD_RGB_CODE_TO_ID",
    "KBD_RGB_MODES",
    "KBD_RGB_MODE_MAP",
    "KBD_SPEED_LABELS",
    "KeyBind",
    "KeyDef",
    "KeyboardLighting",
    "KeyboardMacro",
    "KeyboardProfile",
    "KeyboardState",
    "MacroStep",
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
