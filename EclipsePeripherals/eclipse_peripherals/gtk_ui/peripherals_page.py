"""Top-level Peripherals tab with device selector and stack of device panels."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..keyboard_service import ArdorKeyboardService
from ..models import MouseBattery, PeripheralDescriptor
from ..service import MouseService
from .keyboard_panel import ArdorKeyboardPanel
from .mouse_panel import RedragonMousePanel


class PeripheralsPage(Gtk.Box):
    """Peripherals hub page: device picker at top + device control panel below."""

    def __init__(
        self,
        service: MouseService,
        executor: ThreadPoolExecutor,
        on_status: Callable[[str], None],
        on_battery_updated: Callable[[Optional[MouseBattery]], None],
        get_aura_state: Callable[[], dict[str, str]],
        initial_sync_aura: bool,
        on_sync_aura_changed: Callable[[bool], None],
        keyboard_service: Optional[ArdorKeyboardService] = None,
        initial_kbd_sync_aura: bool = False,
        on_kbd_sync_aura_changed: Optional[Callable[[bool], None]] = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.set_margin_top(16)
        self.set_margin_bottom(16)
        self.set_margin_start(18)
        self.set_margin_end(18)

        self._service = service
        self._keyboard_service: ArdorKeyboardService = keyboard_service or ArdorKeyboardService()
        self._devices: tuple[PeripheralDescriptor, ...] = (
            PeripheralDescriptor(
                id="redragon-storm-pro",
                name="Redragon Storm Pro",
                category="mouse",
                subtitle="Мышь · 2.4 GHz / USB-C",
                available=True,
            ),
            PeripheralDescriptor(
                id="ardor-immortality-mini",
                name="ARDOR Immortality mini",
                category="keyboard",
                subtitle="Клавиатура · USB · RGB / Бинды / Макросы",
                available=True,
            ),
        )

        # Device Selector Card
        sel_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        sel_card.add_css_class("eclipse-card")

        sel_lbl = Gtk.Label(label="УСТРОЙСТВО", xalign=0)
        sel_lbl.add_css_class("eclipse-section-label")
        sel_lbl.set_valign(Gtk.Align.CENTER)
        sel_card.append(sel_lbl)

        self._dev_btns: dict[str, Gtk.Button] = {}
        for dev in self._devices:
            btn = Gtk.Button()
            btn.add_css_class("eclipse-pill-btn")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            t = Gtk.Label(label=dev.name, xalign=0)
            t.add_css_class("eclipse-metric-label")
            s = Gtk.Label(label=dev.subtitle, xalign=0)
            s.add_css_class("eclipse-subtitle")
            box.append(t)
            box.append(s)
            btn.set_child(box)
            btn.set_sensitive(dev.available)
            if dev.available:
                btn.connect("clicked", lambda _b, did=dev.id: self._select_device(did))
            sel_card.append(btn)
            self._dev_btns[dev.id] = btn

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        sel_card.append(spacer)
        self.append(sel_card)

        # Stack of device panels
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(140)

        self._mouse_panel = RedragonMousePanel(
            service=service,
            executor=executor,
            on_status=on_status,
            on_battery_updated=on_battery_updated,
            get_aura_state=get_aura_state,
            initial_sync_aura=initial_sync_aura,
            on_sync_aura_changed=on_sync_aura_changed,
        )
        self._stack.add_named(self._mouse_panel, "redragon-storm-pro")

        self._keyboard_panel = ArdorKeyboardPanel(
            service=self._keyboard_service,
            executor=executor,
            on_status=on_status,
            get_aura_state=get_aura_state,
            initial_sync_aura=initial_kbd_sync_aura,
            on_sync_aura_changed=on_kbd_sync_aura_changed or (lambda _v: None),
        )
        self._stack.add_named(self._keyboard_panel, "ardor-immortality-mini")
        self.append(self._stack)

        self._select_device("redragon-storm-pro")

    def _select_device(self, dev_id: str) -> None:
        self._stack.set_visible_child_name(dev_id)
        for did, btn in self._dev_btns.items():
            btn.add_css_class("active") if did == dev_id else btn.remove_css_class("active")

    def set_palette(self, tokens: dict[str, str]) -> None:
        self._mouse_panel.set_palette(tokens)
        self._keyboard_panel.set_palette(tokens)

    def refresh(self) -> None:
        self._mouse_panel.refresh()
        self._keyboard_panel.refresh()

    def sync_from_aura(self, aura_mode: str, color_hex: str, speed: str, brightness: str) -> None:
        self._mouse_panel.sync_from_aura(aura_mode, color_hex, speed, brightness)
        self._keyboard_panel.sync_from_aura(aura_mode, color_hex, speed, brightness)
