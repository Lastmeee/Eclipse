"""Fault-isolated bridge from EclipseLinux to the standalone EclipsePeripherals package.

If EclipsePeripherals is missing, broken, or raises at runtime, Eclipse continues
working normally without crashing.
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional


def _ensure_peripherals_on_path() -> None:
    repo_periph = Path(__file__).resolve().parents[2] / "EclipsePeripherals"
    if repo_periph.is_dir():
        s = str(repo_periph)
        if s not in sys.path:
            sys.path.insert(0, s)


class PeripheralsBridge:
    """Safe wrapper around EclipsePeripherals; never propagates exceptions into EclipseWindow."""

    def __init__(self) -> None:
        self.available: bool = False
        self.last_error: str = ""
        self._service: Any = None
        self._keyboard_service: Any = None
        self._page: Any = None

        try:
            _ensure_peripherals_on_path()
            from eclipse_peripherals import ArdorKeyboardService, MouseService  # type: ignore[import-not-found]
            from eclipse_peripherals.gtk_ui import PeripheralsPage  # type: ignore[import-not-found]

            self._MouseService = MouseService
            self._ArdorKeyboardService = ArdorKeyboardService
            self._PeripheralsPage = PeripheralsPage
            self._service = MouseService()
            self._keyboard_service = ArdorKeyboardService()
            self.available = True
        except Exception as exc:
            self.last_error = str(exc)
            self.available = False
            print(f"[Eclipse] Peripherals module disabled: {exc}", file=sys.stderr)

    def build_page(
        self,
        executor: ThreadPoolExecutor,
        on_status: Callable[[str], None],
        on_battery_updated: Callable[[Optional[object]], None],
        get_aura_state: Callable[[], dict[str, str]],
        initial_sync_aura: bool,
        on_sync_aura_changed: Callable[[bool], None],
        initial_kbd_sync_aura: bool = False,
        on_kbd_sync_aura_changed: Optional[Callable[[bool], None]] = None,
    ) -> Optional[Any]:
        if not self.available or self._service is None:
            return None
        try:
            self._page = self._PeripheralsPage(
                service=self._service,
                executor=executor,
                on_status=on_status,
                on_battery_updated=on_battery_updated,
                get_aura_state=get_aura_state,
                initial_sync_aura=initial_sync_aura,
                on_sync_aura_changed=on_sync_aura_changed,
                keyboard_service=self._keyboard_service,
                initial_kbd_sync_aura=initial_kbd_sync_aura,
                on_kbd_sync_aura_changed=on_kbd_sync_aura_changed,
            )
            return self._page
        except Exception as exc:
            self.last_error = str(exc)
            self.available = False
            print(f"[Eclipse] Failed to build PeripheralsPage: {exc}", file=sys.stderr)
            return None

    def apply_palette(self, tokens: dict[str, str]) -> None:
        if not self.available or self._page is None:
            return
        try:
            self._page.set_palette(tokens)
        except Exception as exc:
            print(f"[Eclipse] Peripherals set_palette error: {exc}", file=sys.stderr)

    def refresh(self) -> None:
        if not self.available or self._page is None:
            return
        try:
            self._page.refresh()
        except Exception as exc:
            print(f"[Eclipse] Peripherals refresh error: {exc}", file=sys.stderr)

    def poll_mouse_battery(self, min_interval_sec: float = 30.0) -> Optional[object]:
        if not self.available or self._service is None:
            return None
        try:
            return self._service.read_battery(min_interval_sec=min_interval_sec)
        except Exception:
            return None

    def sync_from_aura(self, aura_mode: str, color_hex: str, speed: str, brightness: str) -> None:
        if not self.available or self._page is None:
            return
        try:
            self._page.sync_from_aura(aura_mode, color_hex, speed, brightness)
        except Exception as exc:
            print(f"[Eclipse] Peripherals sync_from_aura error: {exc}", file=sys.stderr)
