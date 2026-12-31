"""Interactive Cairo-drawn 68-key (65%) / 61-key (60%) keyboard preview & editor."""

from __future__ import annotations

import colorsys
import math
from typing import Callable, Optional

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..keyboard_models import KeyBind, KeyDef, KeyboardLighting, KeyboardMacro
from ..keyboard_protocol import (
    describe_key_bind,
    get_layout_dimensions,
    get_layout_keys,
    hex_to_rgb,
)


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    r, g, b = hex_to_rgb(hex_color)
    return (r / 255.0, g / 255.0, b / 255.0)


def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    rad = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - rad, y + rad, rad, -math.pi / 2, 0)
    cr.arc(x + w - rad, y + h - rad, rad, 0, math.pi / 2)
    cr.arc(x + rad, y + h - rad, rad, math.pi / 2, math.pi)
    cr.arc(x + rad, y + rad, rad, math.pi, 3 * math.pi / 2)
    cr.close_path()


class ArdorKeyboardWidget(Gtk.DrawingArea):
    """Interactive visual keyboard supporting RGB animation, selection, and per-key painting."""

    def __init__(
        self,
        on_key_selected: Optional[Callable[[KeyDef], None]] = None,
        on_key_painted: Optional[Callable[[KeyDef], None]] = None,
    ) -> None:
        super().__init__()
        self._on_key_selected = on_key_selected
        self._on_key_painted = on_key_painted

        self._tokens: dict[str, str] = {
            "bg_inset": "#080A0F",
            "bg_card_alt": "#161B26",
            "border_strong": "#2A3447",
            "text_primary": "#F1F5F9",
            "text_secondary": "#94A3B8",
            "accent": "#38BDF8",
        }
        self._layout: str = "68"
        self._lighting: KeyboardLighting = KeyboardLighting()
        self._layer_binds: dict[int, KeyBind] = {}
        self._macros_by_id: dict[str, KeyboardMacro] = {}
        self._win_lock: bool = False
        self._is_fn1_layer: bool = False
        self._selected_slot: Optional[int] = 68  # Default focus on 'A'
        self._show_selection: bool = False
        self._hovered_slot: Optional[int] = None
        self._paint_mode: bool = False
        self._online: bool = True
        self._phase: float = 0.0
        self._anim_id: Optional[int] = None
        self._drag_origin: tuple[float, float] = (0.0, 0.0)
        self._last_painted_slot: Optional[int] = None

        self.set_hexpand(True)
        self.set_size_request(560, 230)
        self.set_draw_func(self._on_draw)

        self.connect("map", lambda _w: self._sync_timer())
        self.connect("unmap", lambda _w: self._stop_timer())

        # Mouse click (selection & single-key paint)
        click = Gtk.GestureClick()
        click.connect("pressed", self._on_click_pressed)
        self.add_controller(click)

        # Mouse drag (smooth per-key painting across keys)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

        # Hover highlight
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def set_palette(self, tokens: dict[str, str]) -> None:
        self._tokens.update(tokens)
        self.queue_draw()

    def set_paint_mode(self, enabled: bool) -> None:
        self._paint_mode = bool(enabled)
        self.queue_draw()

    def set_show_selection(self, show: bool) -> None:
        self._show_selection = bool(show)
        self.queue_draw()

    def set_selected_slot(self, slot: Optional[int]) -> None:
        self._selected_slot = slot
        self.queue_draw()

    def get_selected_slot(self) -> Optional[int]:
        return self._selected_slot

    def update_state(
        self,
        layout: str,
        lighting: KeyboardLighting,
        layer_binds: dict[int, KeyBind],
        macros: list[KeyboardMacro],
        win_lock: bool = False,
        is_fn1_layer: bool = False,
        online: bool = True,
    ) -> None:
        self._layout = "61" if layout == "61" else "68"
        self._lighting = lighting
        self._layer_binds = layer_binds
        self._macros_by_id = {m.macro_id: m for m in macros}
        self._win_lock = bool(win_lock)
        self._is_fn1_layer = bool(is_fn1_layer)
        self._online = bool(online)
        self._sync_timer()
        self.queue_draw()

    def _is_animated(self) -> bool:
        return (
            self._lighting.enabled
            and self._lighting.brightness > 0
            and self._lighting.effect_id in (1, 2, 3, 5, 6, 7, 8)
        )

    def _sync_timer(self) -> None:
        if self._is_animated() and self.get_mapped():
            if self._anim_id is None:
                self._anim_id = GLib.timeout_add(40, self._on_tick)
        else:
            self._stop_timer()

    def _stop_timer(self) -> None:
        if self._anim_id is not None:
            GLib.source_remove(self._anim_id)
            self._anim_id = None

    def _on_tick(self) -> bool:
        if not self._is_animated() or not self.get_mapped():
            self._anim_id = None
            return False
        spd_mult = {0: 0.03, 1: 0.055, 2: 0.085, 3: 0.13, 4: 0.19}.get(self._lighting.speed, 0.085)
        self._phase = (self._phase + spd_mult) % (2.0 * math.pi)
        self.queue_draw()
        return True

    def _geometry(self, width: int, height: int) -> tuple[float, float, float]:
        cols, rows = get_layout_dimensions(self._layout)
        pad_x = 18.0
        pad_y = 18.0
        avail_w = max(100.0, width - pad_x * 2)
        avail_h = max(80.0, height - pad_y * 2)
        unit = min(avail_w / cols, avail_h / rows)
        ox = (width - unit * cols) / 2.0
        oy = (height - unit * rows) / 2.0
        return ox, oy, unit

    def _hit_test(self, px: float, py: float) -> Optional[KeyDef]:
        w = self.get_width()
        h = self.get_height()
        if w <= 0 or h <= 0:
            return None
        ox, oy, unit = self._geometry(w, h)
        for k in get_layout_keys(self._layout):
            kx = ox + k.x * unit
            ky = oy + k.y * unit
            kw = k.w * unit
            kh = k.h * unit
            if kx <= px <= kx + kw and ky <= py <= ky + kh:
                return k
        return None

    def _on_click_pressed(self, _gesture: Gtk.GestureClick, _n_press: int, x: float, y: float) -> None:
        key = self._hit_test(x, y)
        if key is None:
            return
        self._selected_slot = key.slot
        if self._paint_mode and self._on_key_painted is not None:
            self._last_painted_slot = key.slot
            self._on_key_painted(key)
        if self._on_key_selected is not None:
            self._on_key_selected(key)
        self.queue_draw()

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, start_x: float, start_y: float) -> None:
        self._drag_origin = (start_x, start_y)
        if self._paint_mode:
            key = self._hit_test(start_x, start_y)
            if key is not None and self._on_key_painted is not None:
                self._last_painted_slot = key.slot
                self._on_key_painted(key)

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if not self._paint_mode or self._on_key_painted is None:
            return
        x = self._drag_origin[0] + offset_x
        y = self._drag_origin[1] + offset_y
        key = self._hit_test(x, y)
        if key is not None and key.slot != self._last_painted_slot:
            self._last_painted_slot = key.slot
            self._selected_slot = key.slot
            self._on_key_painted(key)
            self.queue_draw()

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, _offset_x: float, _offset_y: float) -> None:
        self._last_painted_slot = None

    def _on_motion(self, _ctrl: Gtk.EventControllerMotion, x: float, y: float) -> None:
        key = self._hit_test(x, y)
        new_slot = key.slot if key is not None else None
        if new_slot != self._hovered_slot:
            self._hovered_slot = new_slot
            self.queue_draw()

    def _on_leave(self, _ctrl: Gtk.EventControllerMotion) -> None:
        if self._hovered_slot is not None:
            self._hovered_slot = None
            self.queue_draw()

    def _key_led_color(self, key: KeyDef, cols: float, rows: float) -> tuple[float, float, float, float]:
        lt = self._lighting
        if not lt.enabled or lt.brightness == 0:
            return (0.2, 0.25, 0.32, 0.0)
        br_scale = 0.22 + 0.78 * (lt.brightness / 4.0)

        if lt.effect_id == 10:  # Custom per-key
            hx = lt.per_key_colors.get(key.slot)
            if not hx:
                return (0.2, 0.25, 0.32, 0.0)
            r, g, b = _hex_to_rgb01(hx)
            return (r, g, b, 0.95 * br_scale)

        fr, fg, fb = _hex_to_rgb01(lt.fg_hex)
        if lt.effect_id == 0:  # Static
            return (fr, fg, fb, 0.92 * br_scale)
        if lt.effect_id == 1:  # Breathe
            wave = 0.18 + 0.82 * (0.5 + 0.5 * math.sin(self._phase))
            if lt.full_color:
                hue = (self._phase / (2.0 * math.pi)) % 1.0
                r, g, b = colorsys.hsv_to_rgb(hue, 0.85, 1.0)
                return (r, g, b, wave * br_scale)
            return (fr, fg, fb, wave * br_scale)
        if lt.effect_id == 2:  # Wave
            nx = (key.x + key.w / 2.0) / max(1.0, cols)
            ny = (key.y + key.h / 2.0) / max(1.0, rows)
            if lt.direction == 1:
                pos = 1.0 - nx
            elif lt.direction == 2:
                pos = 1.0 - ny
            elif lt.direction == 3:
                pos = ny
            elif lt.direction in (4, 5):
                dist = math.hypot(nx - 0.5, ny - 0.5)
                pos = dist if lt.direction == 4 else (1.0 - dist)
            else:
                pos = nx
            if lt.full_color:
                hue = (pos - self._phase / (2.0 * math.pi)) % 1.0
                r, g, b = colorsys.hsv_to_rgb(hue, 0.88, 1.0)
                return (r, g, b, 0.92 * br_scale)
            wave = 0.22 + 0.78 * (0.5 + 0.5 * math.sin(pos * 5.0 - self._phase * 2.0))
            return (fr, fg, fb, wave * br_scale)
        if lt.effect_id == 3:  # Neon cycle
            hue = (self._phase / (2.0 * math.pi)) % 1.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.88, 1.0)
            return (r, g, b, 0.9 * br_scale)
        if lt.effect_id == 5:  # Snake
            order = key.slot / 132.0
            t = (self._phase / (2.0 * math.pi)) % 1.0
            if lt.direction == 7:
                t = 1.0 - t
            d = min(abs(order - t), 1.0 - abs(order - t))
            glow = max(0.08, 1.0 - d * 6.0)
            if lt.full_color:
                r, g, b = colorsys.hsv_to_rgb(order, 0.9, 1.0)
                return (r, g, b, glow * br_scale)
            return (fr, fg, fb, glow * br_scale)
        if lt.effect_id in (6, 7, 8):  # Reactive / Aurora / Ripple preview pulse
            cx, cy = cols / 2.0, rows / 2.0
            dist = math.hypot((key.x + key.w / 2.0) - cx, (key.y + key.h / 2.0) - cy)
            wave = 0.2 + 0.8 * (0.5 + 0.5 * math.sin(dist * 0.9 - self._phase * 2.2))
            if lt.full_color:
                hue = (dist / 10.0 + self._phase / (2.0 * math.pi)) % 1.0
                r, g, b = colorsys.hsv_to_rgb(hue, 0.88, 1.0)
                return (r, g, b, wave * br_scale)
            return (fr, fg, fb, wave * br_scale)
        return (fr, fg, fb, 0.75 * br_scale)

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        bg_r, bg_g, bg_b = _hex_to_rgb01(self._tokens.get("bg_inset", "#080A0F"))
        cap_r, cap_g, cap_b = _hex_to_rgb01(self._tokens.get("bg_card_alt", "#161B26"))
        tx_r, tx_g, tx_b = _hex_to_rgb01(self._tokens.get("text_primary", "#F1F5F9"))
        sx_r, sx_g, sx_b = _hex_to_rgb01(self._tokens.get("text_secondary", "#94A3B8"))
        ac_r, ac_g, ac_b = _hex_to_rgb01(self._tokens.get("accent", "#38BDF8"))

        # Keyboard chassis
        _rounded_rect(cr, 0, 0, width, height, 12.0)
        cr.set_source_rgb(bg_r, bg_g, bg_b)
        cr.fill()

        ox, oy, unit = self._geometry(width, height)
        cols, rows = get_layout_dimensions(self._layout)

        # Subtle plate border
        _rounded_rect(cr, ox - 8, oy - 8, cols * unit + 16, rows * unit + 16, 10.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.03)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(ac_r, ac_g, ac_b, 0.25 if self._paint_mode else 0.14)
        cr.stroke()

        for key in get_layout_keys(self._layout):
            kx = ox + key.x * unit
            ky = oy + key.y * unit
            kw = key.w * unit
            kh = key.h * unit
            lr, lg, lb, glow = self._key_led_color(key, cols, rows)

            is_sel = self._show_selection and key.slot == self._selected_slot
            is_hov = key.slot == self._hovered_slot
            bind = self._layer_binds.get(key.slot)
            is_win_locked = self._win_lock and not self._is_fn1_layer and key.hid_code == 0xE3 and (bind is None or bind.kind == "default")
            has_custom_bind = bind is not None and bind.kind != "default"

            # Outer LED halo
            if glow > 0.05:
                _rounded_rect(cr, kx - 1.5, ky - 1.5, kw + 3.0, kh + 3.0, 6.0)
                cr.set_source_rgba(lr, lg, lb, glow * 0.24)
                cr.fill()

            # Keycap body
            _rounded_rect(cr, kx, ky, kw, kh, 5.0)
            if self._lighting.effect_id == 10 and glow > 0.05:
                cr.set_source_rgb(
                    cap_r * 0.65 + lr * 0.35 * glow,
                    cap_g * 0.65 + lg * 0.35 * glow,
                    cap_b * 0.65 + lb * 0.35 * glow,
                )
            elif is_hov:
                cr.set_source_rgb(min(1.0, cap_r + 0.07), min(1.0, cap_g + 0.07), min(1.0, cap_b + 0.08))
            else:
                cr.set_source_rgb(cap_r, cap_g, cap_b)
            cr.fill_preserve()

            # Border
            if is_sel:
                cr.set_line_width(2.0)
                cr.set_source_rgba(ac_r, ac_g, ac_b, 0.98)
            elif is_win_locked or (bind is not None and bind.kind == "disabled"):
                cr.set_line_width(1.3)
                cr.set_source_rgba(0.95, 0.28, 0.32, 0.85)
            elif has_custom_bind:
                cr.set_line_width(1.4)
                cr.set_source_rgba(ac_r, ac_g, ac_b, 0.80)
            elif glow > 0.05:
                cr.set_line_width(1.2)
                cr.set_source_rgba(lr, lg, lb, 0.45 + 0.45 * glow)
            else:
                cr.set_line_width(1.0)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.14)
            cr.stroke()

            # Primary label
            font_sz = max(8.0, min(11.5, unit * 0.25))
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(font_sz)
            if is_win_locked:
                cr.set_source_rgba(0.95, 0.38, 0.40, 0.95)
            elif glow > 0.35:
                cr.set_source_rgba(lr * 0.45 + tx_r * 0.55, lg * 0.45 + tx_g * 0.55, lb * 0.45 + tx_b * 0.55, 0.98)
            else:
                cr.set_source_rgb(tx_r, tx_g, tx_b)

            cy_lbl = ky + kh * (0.40 if (has_custom_bind or is_win_locked) else 0.50)
            if key.label in ("↑", "↓", "←", "→"):
                cx_lbl = kx + kw / 2.0
                arm = max(3.5, min(6.5, unit * 0.16))
                head = arm * 0.55
                cr.set_line_width(1.6)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                if key.label == "↑":
                    cr.move_to(cx_lbl, cy_lbl + arm)
                    cr.line_to(cx_lbl, cy_lbl - arm)
                    cr.move_to(cx_lbl - head, cy_lbl - arm + head)
                    cr.line_to(cx_lbl, cy_lbl - arm)
                    cr.line_to(cx_lbl + head, cy_lbl - arm + head)
                elif key.label == "↓":
                    cr.move_to(cx_lbl, cy_lbl - arm)
                    cr.line_to(cx_lbl, cy_lbl + arm)
                    cr.move_to(cx_lbl - head, cy_lbl + arm - head)
                    cr.line_to(cx_lbl, cy_lbl + arm)
                    cr.line_to(cx_lbl + head, cy_lbl + arm - head)
                elif key.label == "←":
                    cr.move_to(cx_lbl + arm, cy_lbl)
                    cr.line_to(cx_lbl - arm, cy_lbl)
                    cr.move_to(cx_lbl - arm + head, cy_lbl - head)
                    cr.line_to(cx_lbl - arm, cy_lbl)
                    cr.line_to(cx_lbl - arm + head, cy_lbl + head)
                else:  # "→"
                    cr.move_to(cx_lbl - arm, cy_lbl)
                    cr.line_to(cx_lbl + arm, cy_lbl)
                    cr.move_to(cx_lbl + arm - head, cy_lbl - head)
                    cr.line_to(cx_lbl + arm, cy_lbl)
                    cr.line_to(cx_lbl + arm - head, cy_lbl + head)
                cr.stroke()
            else:
                ext = cr.text_extents(key.label)
                ty = ky + kh * (0.44 if (has_custom_bind or is_win_locked) else 0.54) + ext.height / 2.0 - 1.0
                cr.move_to(kx + (kw - ext.width) / 2.0, ty)
                cr.show_text(key.label)

            # Secondary custom bind / lock badge
            badge = ""
            if is_win_locked:
                badge = "LOCK"
            elif has_custom_bind and bind is not None:
                if bind.kind == "macro":
                    badge = "MACRO"
                elif bind.kind == "fn1":
                    badge = "FN1"
                elif bind.kind == "disabled":
                    badge = "OFF"
                elif bind.kind == "media":
                    badge = "MED"
                elif bind.kind == "mouse":
                    badge = "MSE"
                else:
                    desc = describe_key_bind(bind, self._macros_by_id)
                    badge = desc[:6]

            if badge:
                cr.set_font_size(max(6.5, min(8.5, unit * 0.17)))
                if is_win_locked or (bind is not None and bind.kind == "disabled"):
                    cr.set_source_rgba(0.97, 0.42, 0.44, 0.95)
                else:
                    cr.set_source_rgba(ac_r, ac_g, ac_b, 0.95)
                bext = cr.text_extents(badge)
                cr.move_to(kx + (kw - bext.width) / 2.0, ky + kh - 4.0)
                cr.show_text(badge)

        # Tiny mode hint corner label
        cr.set_font_size(9.0)
        cr.set_source_rgb(sx_r, sx_g, sx_b)
        mode_hint = (
            "Режим рисования: кликните или проведите по клавишам"
            if self._paint_mode
            else f"{'FN1 слой' if self._is_fn1_layer else 'Основной слой'} · {'61 кл. (60%)' if self._layout == '61' else '68 кл. (65%)'}"
        )
        cr.move_to(ox, height - 4.0)
        cr.show_text(mode_hint)
