"""Cairo-drawn top-down gaming mouse preview with live RGB & DPI indicator animation."""

from __future__ import annotations

import colorsys
import math
from typing import Optional

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.22, 0.74, 0.97)
    try:
        return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
    except ValueError:
        return (0.22, 0.74, 0.97)


class MousePreview(Gtk.DrawingArea):
    """Animated Cairo preview of the Redragon M808-KS Storm Pro."""

    def __init__(self) -> None:
        super().__init__()
        self._tokens: dict[str, str] = {
            "bg_inset": "#080A0F",
            "bg_card_alt": "#161B26",
            "border_strong": "rgba(255, 255, 255, 0.18)",
            "text_primary": "#F1F5F9",
            "text_secondary": "#94A3B8",
            "accent": "#38BDF8",
        }
        self._rgb_mode_id: int = 3
        self._rgb_hex: str = "FF00FF"
        self._brightness: int = 0x80
        self._speed: int = 3
        self._dpi_hex: str = "FF0000"
        self._dpi_value: int = 1000
        self._online: bool = True
        self._phase: float = 0.0
        self._anim_id: Optional[int] = None

        self.set_size_request(230, 270)
        self.set_draw_func(self._on_draw)
        self.connect("map", lambda _w: self._sync_timer())
        self.connect("unmap", lambda _w: self._stop_timer())

    def set_palette(self, tokens: dict[str, str]) -> None:
        self._tokens.update(tokens)
        self.queue_draw()

    def update_state(
        self,
        rgb_mode_id: int,
        rgb_hex: str,
        brightness: int,
        speed: int,
        dpi_hex: str,
        dpi_value: int,
        online: bool = True,
    ) -> None:
        self._rgb_mode_id = rgb_mode_id
        self._rgb_hex = rgb_hex.strip().lstrip("#").upper() or "38BDF8"
        self._brightness = max(0, min(255, brightness))
        self._speed = max(1, min(5, speed))
        self._dpi_hex = dpi_hex.strip().lstrip("#").upper() or "FF0000"
        self._dpi_value = dpi_value
        self._online = online
        self._sync_timer()
        self.queue_draw()

    def _is_animated(self) -> bool:
        return self._online and self._rgb_mode_id in (2, 3, 4, 5, 6)

    def _sync_timer(self) -> None:
        if self._is_animated() and self.get_mapped():
            if self._anim_id is None:
                self._anim_id = GLib.timeout_add(33, self._on_tick)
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
        speed_mult = {1: 0.14, 2: 0.10, 3: 0.07, 4: 0.045, 5: 0.03}.get(self._speed, 0.07)
        self._phase = (self._phase + speed_mult) % (2.0 * math.pi)
        self.queue_draw()
        return True

    def _effective_rgb(self) -> tuple[float, float, float, float]:
        if not self._online or self._rgb_mode_id == 0 or self._brightness == 0:
            return (0.2, 0.25, 0.32, 0.0)
        br_scale = 0.25 + 0.75 * (self._brightness / 255.0)
        if self._rgb_mode_id in (3, 4, 6):  # Neon / Wave / Rainbow cycle
            hue = (self._phase / (2.0 * math.pi)) % 1.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.88, 1.0)
            return (r, g, b, 0.9 * br_scale)
        r, g, b = _hex_to_rgb(self._rgb_hex)
        if self._rgb_mode_id == 2:  # Breathing
            wave = 0.22 + 0.78 * (0.5 + 0.5 * math.sin(self._phase))
            return (r, g, b, wave * br_scale)
        if self._rgb_mode_id == 5:  # Reactive pulse
            wave = 0.45 + 0.55 * abs(math.sin(self._phase * 1.4))
            return (r, g, b, wave * br_scale)
        return (r, g, b, 0.95 * br_scale)

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        bg_r, bg_g, bg_b = _hex_to_rgb(self._tokens.get("bg_inset", "#080A0F"))
        body_r, body_g, body_b = _hex_to_rgb(self._tokens.get("bg_card_alt", "#161B26"))
        tx_r, tx_g, tx_b = _hex_to_rgb(self._tokens.get("text_primary", "#F1F5F9"))
        sx_r, sx_g, sx_b = _hex_to_rgb(self._tokens.get("text_secondary", "#94A3B8"))

        # Container backdrop
        rad = 12.0
        cr.new_sub_path()
        cr.arc(width - rad, rad, rad, -math.pi / 2, 0)
        cr.arc(width - rad, height - rad, rad, 0, math.pi / 2)
        cr.arc(rad, height - rad, rad, math.pi / 2, math.pi)
        cr.arc(rad, rad, rad, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgb(bg_r, bg_g, bg_b)
        cr.fill()

        lr, lg, lb, glow = self._effective_rgb()
        dr, dg, db = _hex_to_rgb(self._dpi_hex)

        cx = width / 2.0
        cy = height / 2.0 - 8.0
        mw = min(width * 0.54, 118.0)
        mh = min(height * 0.72, 186.0)
        top_y = cy - mh / 2.0
        bot_y = cy + mh / 2.0

        # Outer RGB underglow halo
        if glow > 0.02:
            for step, alpha_mul in ((12.0, 0.10), (6.0, 0.20)):
                cr.save()
                cr.translate(cx, cy)
                cr.scale((mw + step) / 2.0, (mh + step) / 2.0)
                cr.arc(0, 0, 1.0, 0, 2 * math.pi)
                cr.restore()
                cr.set_source_rgba(lr, lg, lb, glow * alpha_mul)
                cr.fill()

        # Ergonomic mouse body path
        def _mouse_body() -> None:
            cr.move_to(cx, top_y)
            cr.curve_to(cx + mw * 0.44, top_y, cx + mw * 0.52, top_y + mh * 0.26, cx + mw * 0.48, cy + mh * 0.08)
            cr.curve_to(cx + mw * 0.50, bot_y - mh * 0.18, cx + mw * 0.36, bot_y, cx, bot_y)
            cr.curve_to(cx - mw * 0.36, bot_y, cx - mw * 0.50, bot_y - mh * 0.18, cx - mw * 0.48, cy + mh * 0.08)
            cr.curve_to(cx - mw * 0.52, top_y + mh * 0.26, cx - mw * 0.44, top_y, cx, top_y)
            cr.close_path()

        _mouse_body()
        cr.set_source_rgb(body_r, body_g, body_b)
        cr.fill_preserve()
        cr.set_line_width(1.6)
        cr.set_source_rgba(lr if glow > 0 else 0.45, lg if glow > 0 else 0.50, lb if glow > 0 else 0.60, 0.55 if glow > 0 else 0.35)
        cr.stroke()

        # Button split line & palm seam
        cr.set_line_width(1.2)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.45)
        cr.move_to(cx, top_y + 2.0)
        cr.line_to(cx, top_y + mh * 0.34)
        cr.move_to(cx - mw * 0.45, top_y + mh * 0.36)
        cr.quad_to_curve_to if False else None
        cr.curve_to(cx - mw * 0.2, top_y + mh * 0.39, cx + mw * 0.2, top_y + mh * 0.39, cx + mw * 0.45, top_y + mh * 0.36)
        cr.stroke()

        # Honeycomb dots (Storm Pro signature shell)
        cr.save()
        _mouse_body()
        cr.clip()
        for row in range(6):
            py = cy + mh * 0.04 + row * 11.5
            cols = 5 if row % 2 == 0 else 4
            for col in range(cols):
                px = cx + (col - (cols - 1) / 2.0) * 14.0
                if abs(px - cx) < mw * 0.36 and py < bot_y - 14.0:
                    cr.arc(px, py, 3.2, 0, 2 * math.pi)
                    cr.set_source_rgba(lr, lg, lb, max(0.08, glow * 0.35))
                    cr.fill()
        cr.restore()

        # Bottom RGB lightbar arc
        cr.set_line_width(3.4)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx - mw * 0.32, bot_y - 8.0)
        cr.curve_to(cx - mw * 0.16, bot_y - 1.5, cx + mw * 0.16, bot_y - 1.5, cx + mw * 0.32, bot_y - 8.0)
        if glow > 0.02:
            cr.set_source_rgba(lr, lg, lb, min(1.0, glow + 0.15))
        else:
            cr.set_source_rgba(0.35, 0.40, 0.48, 0.4)
        cr.stroke()

        # Scroll wheel (DPI indicator color)
        wx, wy, ww, wh = cx - 6.0, top_y + mh * 0.11, 12.0, 24.0
        cr.rectangle(wx, wy, ww, wh)
        cr.set_source_rgba(dr, dg, db, 0.92 if self._online else 0.35)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.35)
        cr.stroke()

        # Caption below mouse
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.0)
        cr.set_source_rgb(tx_r, tx_g, tx_b)
        dpi_txt = f"{self._dpi_value} DPI" if self._online else "Мышь спит"
        ext = cr.text_extents(dpi_txt)
        cr.move_to(cx - ext.width / 2.0, height - 10.0)
        cr.show_text(dpi_txt)

        cr.set_font_size(9.5)
        cr.set_source_rgb(sx_r, sx_g, sx_b)
        sub_txt = "Storm Pro RGB"
        ext2 = cr.text_extents(sub_txt)
        cr.move_to(cx - ext2.width / 2.0, 16.0)
        cr.show_text(sub_txt)
