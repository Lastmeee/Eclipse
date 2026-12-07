"""Cairo-drawn GTK4 custom widgets for Eclipse Linux."""

from __future__ import annotations

import colorsys
import math
from collections import deque
from typing import Callable, Optional

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .theme import ThemePreset, hex_to_rgb_tuple, palette_tokens  # noqa: E402


class TelemetryRing(Gtk.DrawingArea):
    """Circular telemetry gauge with glowing accent arc and temperature readout."""

    def __init__(self, title: str, accent_override: Optional[str] = None) -> None:
        super().__init__()
        self.title = title
        self.accent_override = accent_override
        self.temp_c: Optional[float] = None
        self.usage_text: str = "--%"
        self.subtitle: str = "--"
        self._tokens: dict[str, str] = {}

        self.set_size_request(180, 175)
        self.set_hexpand(True)
        self.set_draw_func(self._on_draw)

    def set_theme(self, preset: ThemePreset) -> None:
        self._tokens = palette_tokens(preset)
        self.queue_draw()

    def update_data(self, temp_c: Optional[float], usage_text: str, subtitle: str) -> None:
        self.temp_c = temp_c
        self.usage_text = usage_text
        self.subtitle = subtitle
        self.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self._tokens:
            return
        accent_hex = self.accent_override or self._tokens["accent"]
        ar, ag, ab = hex_to_rgb_tuple(accent_hex)
        tr, tg, tb = hex_to_rgb_tuple(self._tokens["ring_track"])
        ir, ig, ib = hex_to_rgb_tuple(self._tokens["ring_inner"])
        tx_r, tx_g, tx_b = hex_to_rgb_tuple(self._tokens["text_primary"])
        sx_r, sx_g, sx_b = hex_to_rgb_tuple(self._tokens["text_secondary"])

        cx = width / 2.0
        cy = height / 2.0 - 6.0
        radius = min(width, height) * 0.34
        line_w = 10.0

        start_angle = math.radians(135.0)
        sweep_total = math.radians(270.0)

        # Inner circle fill
        cr.arc(cx, cy, radius - line_w / 2.0, 0, 2 * math.pi)
        cr.set_source_rgb(ir, ig, ib)
        cr.fill()

        # Background track
        cr.set_line_width(line_w)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.arc(cx, cy, radius, start_angle, start_angle + sweep_total)
        cr.set_source_rgb(tr, tg, tb)
        cr.stroke()

        # Value arc (30°C .. 100°C mapped to 0..1)
        if self.temp_c is not None:
            frac = max(0.03, min(1.0, (self.temp_c - 25.0) / 75.0))
            cr.set_line_width(line_w + 4.0)
            cr.arc(cx, cy, radius, start_angle, start_angle + sweep_total * frac)
            cr.set_source_rgba(ar, ag, ab, 0.22)
            cr.stroke()

            cr.set_line_width(line_w)
            cr.arc(cx, cy, radius, start_angle, start_angle + sweep_total * frac)
            cr.set_source_rgb(ar, ag, ab)
            cr.stroke()

        # Title (top inside ring)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.0)
        cr.set_source_rgb(sx_r, sx_g, sx_b)
        ext = cr.text_extents(self.title)
        cr.move_to(cx - ext.width / 2.0, cy - radius * 0.36)
        cr.show_text(self.title)

        # Big temperature
        temp_text = f"{round(self.temp_c)}°C" if self.temp_c is not None else "--"
        cr.set_font_size(24.0)
        cr.set_source_rgb(tx_r, tx_g, tx_b)
        ext = cr.text_extents(temp_text)
        cr.move_to(cx - ext.width / 2.0, cy + 4.0)
        cr.show_text(temp_text)

        # Large load (%) directly under temperature inside the ring
        if self.usage_text:
            cr.set_font_size(14.0)
            cr.set_source_rgb(ar, ag, ab)
            ext = cr.text_extents(self.usage_text)
            cr.move_to(cx - ext.width / 2.0, cy + 26.0)
            cr.show_text(self.usage_text)

        # Subtitle below ring
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(11.5)
        cr.set_source_rgb(sx_r, sx_g, sx_b)
        ext = cr.text_extents(self.subtitle)
        cr.move_to(cx - ext.width / 2.0, height - 9.0)
        cr.show_text(self.subtitle)


class ThermalChart(Gtk.DrawingArea):
    """Rolling 60-sample CPU & dGPU temperature chart."""

    def __init__(self, max_points: int = 60) -> None:
        super().__init__()
        self.max_points = max_points
        self.cpu_hist: deque[float] = deque(maxlen=max_points)
        self.gpu_hist: deque[Optional[float]] = deque(maxlen=max_points)
        self._tokens: dict[str, str] = {}
        self.set_size_request(320, 185)
        self.set_hexpand(True)
        self.set_draw_func(self._on_draw)

    def set_theme(self, preset: ThemePreset) -> None:
        self._tokens = palette_tokens(preset)
        self.queue_draw()

    def push_sample(self, cpu_temp: Optional[float], dgpu_temp: Optional[float]) -> None:
        if cpu_temp is not None:
            self.cpu_hist.append(cpu_temp)
            self.gpu_hist.append(dgpu_temp)
            self.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self._tokens:
            return
        ar, ag, ab = hex_to_rgb_tuple(self._tokens["accent"])
        sr, sg, sb = hex_to_rgb_tuple(self._tokens["chart_secondary"])
        tx_r, tx_g, tx_b = hex_to_rgb_tuple(self._tokens["text_secondary"])
        tr, tg, tb = hex_to_rgb_tuple(self._tokens["ring_track"])

        pad_l, pad_r, pad_t, pad_b = 34.0, 12.0, 22.0, 18.0
        w = max(10.0, width - pad_l - pad_r)
        h = max(10.0, height - pad_t - pad_b)

        min_t, max_t = 30.0, 100.0

        # Horizontal gridlines (40, 60, 80, 100°C)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(9.5)
        for temp in (40, 60, 80, 100):
            y = pad_t + h * (1.0 - (temp - min_t) / (max_t - min_t))
            cr.set_source_rgba(tr, tg, tb, 0.7)
            cr.set_line_width(1.0)
            cr.move_to(pad_l, y)
            cr.line_to(pad_l + w, y)
            cr.stroke()

            cr.set_source_rgb(tx_r, tx_g, tx_b)
            cr.move_to(4.0, y + 3.0)
            cr.show_text(f"{temp}°")

        # Legend
        cr.set_source_rgb(ar, ag, ab)
        cr.rectangle(pad_l, 6.0, 10.0, 4.0)
        cr.fill()
        cr.set_source_rgb(tx_r, tx_g, tx_b)
        cr.move_to(pad_l + 14.0, 11.0)
        cr.show_text("CPU")

        cr.set_source_rgb(sr, sg, sb)
        cr.rectangle(pad_l + 52.0, 6.0, 10.0, 4.0)
        cr.fill()
        cr.set_source_rgb(tx_r, tx_g, tx_b)
        cr.move_to(pad_l + 66.0, 11.0)
        cr.show_text("dGPU")

        def plot_series(vals: list[Optional[float]], r: float, g: float, b: float, fill: bool) -> None:
            pts: list[tuple[float, float]] = []
            n = max(1, len(vals) - 1)
            for idx, v in enumerate(vals):
                if v is None:
                    continue
                x = pad_l + (idx / max(1, self.max_points - 1)) * w if len(vals) < self.max_points else pad_l + (idx / n) * w
                clamped = max(min_t, min(max_t, v))
                y = pad_t + h * (1.0 - (clamped - min_t) / (max_t - min_t))
                pts.append((x, y))
            if len(pts) < 2:
                return

            if fill:
                grad = cairo.LinearGradient(0, pad_t, 0, pad_t + h)
                grad.add_color_stop_rgba(0.0, r, g, b, 0.25)
                grad.add_color_stop_rgba(1.0, r, g, b, 0.0)
                cr.move_to(pts[0][0], pad_t + h)
                for x, y in pts:
                    cr.line_to(x, y)
                cr.line_to(pts[-1][0], pad_t + h)
                cr.close_path()
                cr.set_source(grad)
                cr.fill()

            cr.set_line_width(2.0)
            cr.set_source_rgb(r, g, b)
            cr.move_to(pts[0][0], pts[0][1])
            for x, y in pts[1:]:
                cr.line_to(x, y)
            cr.stroke()

        plot_series(list(self.gpu_hist), sr, sg, sb, fill=False)
        plot_series(list(self.cpu_hist), ar, ag, ab, fill=True)


class FanCurveEditor(Gtk.DrawingArea):
    """Interactive 8-point drag-and-drop fan curve editor."""

    MIN_TEMP = 30
    MAX_TEMP = 100

    def __init__(self, on_change: Optional[Callable[[list[tuple[int, int]]], None]] = None) -> None:
        super().__init__()
        self.points: list[tuple[int, int]] = [
            (35, 0), (45, 10), (55, 22), (65, 36), (72, 52), (80, 70), (88, 86), (95, 100)
        ]
        self._on_change = on_change
        self._tokens: dict[str, str] = {}
        self._drag_idx: Optional[int] = None
        self._drag_start_pt: tuple[float, float] = (0.0, 0.0)

        self.set_size_request(420, 280)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self._on_draw)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

    def set_theme(self, preset: ThemePreset) -> None:
        self._tokens = palette_tokens(preset)
        self.queue_draw()

    def set_points(self, points: list[tuple[int, int]]) -> None:
        if len(points) == 8:
            self.points = list(points)
            self.queue_draw()

    def _plot_rect(self) -> tuple[float, float, float, float]:
        w = max(100.0, float(self.get_width()))
        h = max(100.0, float(self.get_height()))
        return 42.0, 18.0, w - 60.0, h - 46.0

    def _pt_to_xy(self, temp: int, pct: int) -> tuple[float, float]:
        pl, pt, pw, ph = self._plot_rect()
        x = pl + ((temp - self.MIN_TEMP) / (self.MAX_TEMP - self.MIN_TEMP)) * pw
        y = pt + (1.0 - pct / 100.0) * ph
        return x, y

    def _xy_to_pt(self, x: float, y: float) -> tuple[int, int]:
        pl, pt, pw, ph = self._plot_rect()
        t_frac = max(0.0, min(1.0, (x - pl) / pw))
        p_frac = max(0.0, min(1.0, 1.0 - (y - pt) / ph))
        temp = round(self.MIN_TEMP + t_frac * (self.MAX_TEMP - self.MIN_TEMP))
        pct = round(p_frac * 100.0)
        return temp, pct

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        best_idx = None
        best_dist = 24.0
        for i, (t, p) in enumerate(self.points):
            px, py = self._pt_to_xy(t, p)
            dist = math.hypot(x - px, y - py)
            if dist < best_dist:
                best_dist = dist
                best_idx = i
        self._drag_idx = best_idx
        self._drag_start_pt = (x, y)

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, dx: float, dy: float) -> None:
        if self._drag_idx is None:
            return
        idx = self._drag_idx
        x = self._drag_start_pt[0] + dx
        y = self._drag_start_pt[1] + dy
        t, p = self._xy_to_pt(x, y)

        min_t = self.MIN_TEMP if idx == 0 else self.points[idx - 1][0]
        max_t = self.MAX_TEMP if idx == len(self.points) - 1 else self.points[idx + 1][0]
        min_p = 0 if idx == 0 else self.points[idx - 1][1]
        max_p = 100 if idx == len(self.points) - 1 else self.points[idx + 1][1]

        t = max(min_t, min(max_t, t))
        p = max(min_p, min(max_p, p))
        self.points[idx] = (t, p)
        self.queue_draw()
        if self._on_change:
            self._on_change(list(self.points))

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, _dx: float, _dy: float) -> None:
        self._drag_idx = None

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, _width: int, _height: int) -> None:
        if not self._tokens:
            return
        ar, ag, ab = hex_to_rgb_tuple(self._tokens["accent"])
        tr, tg, tb = hex_to_rgb_tuple(self._tokens["ring_track"])
        sx_r, sx_g, sx_b = hex_to_rgb_tuple(self._tokens["text_secondary"])
        tx_r, tx_g, tx_b = hex_to_rgb_tuple(self._tokens["text_primary"])

        pl, pt, pw, ph = self._plot_rect()
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10.0)

        # Horizontal grid (0..100%)
        for pct in (0, 25, 50, 75, 100):
            _, y = self._pt_to_xy(self.MIN_TEMP, pct)
            cr.set_source_rgba(tr, tg, tb, 0.8)
            cr.set_line_width(1.0)
            cr.move_to(pl, y)
            cr.line_to(pl + pw, y)
            cr.stroke()
            cr.set_source_rgb(sx_r, sx_g, sx_b)
            cr.move_to(6.0, y + 3.5)
            cr.show_text(f"{pct}%")

        # Vertical grid (30..100°C)
        for temp in range(30, 101, 10):
            x, _ = self._pt_to_xy(temp, 0)
            cr.set_source_rgba(tr, tg, tb, 0.5)
            cr.set_line_width(1.0)
            cr.move_to(x, pt)
            cr.line_to(x, pt + ph)
            cr.stroke()
            cr.set_source_rgb(sx_r, sx_g, sx_b)
            cr.move_to(x - 10.0, pt + ph + 16.0)
            cr.show_text(f"{temp}°")

        coords = [self._pt_to_xy(t, p) for t, p in self.points]

        # Area fill
        grad = cairo.LinearGradient(0, pt, 0, pt + ph)
        grad.add_color_stop_rgba(0.0, ar, ag, ab, 0.30)
        grad.add_color_stop_rgba(1.0, ar, ag, ab, 0.02)
        cr.move_to(coords[0][0], pt + ph)
        for x, y in coords:
            cr.line_to(x, y)
        cr.line_to(coords[-1][0], pt + ph)
        cr.close_path()
        cr.set_source(grad)
        cr.fill()

        # Curve line
        cr.set_line_width(2.5)
        cr.set_source_rgb(ar, ag, ab)
        cr.move_to(coords[0][0], coords[0][1])
        for x, y in coords[1:]:
            cr.line_to(x, y)
        cr.stroke()

        # Control points
        cr.set_font_size(9.0)
        for (t, p), (x, y) in zip(self.points, coords):
            cr.arc(x, y, 6.0, 0, 2 * math.pi)
            cr.set_source_rgb(tx_r, tx_g, tx_b)
            cr.fill()
            cr.arc(x, y, 4.0, 0, 2 * math.pi)
            cr.set_source_rgb(ar, ag, ab)
            cr.fill()

            cr.set_source_rgb(sx_r, sx_g, sx_b)
            cr.move_to(x - 14.0, max(pt + 10.0, y - 9.0))
            cr.show_text(f"{t}°/{p}%")


def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class KeyboardPreview(Gtk.DrawingArea):
    """Realistic ASUS TUF keyboard backlight preview with live effect animation."""

    # (label, relative_width, is_wasd)
    LAYOUT: list[list[tuple[str, float, bool]]] = [
        [("ESC", 1.1, False), ("F1", 1.0, False), ("F2", 1.0, False), ("F3", 1.0, False),
         ("F4", 1.0, False), ("F5", 1.0, False), ("F6", 1.0, False), ("F7", 1.0, False),
         ("F8", 1.0, False), ("F9", 1.0, False), ("F10", 1.0, False), ("F11", 1.0, False),
         ("F12", 1.0, False), ("DEL", 1.2, False)],
        [("`", 1.0, False), ("1", 1.0, False), ("2", 1.0, False), ("3", 1.0, False),
         ("4", 1.0, False), ("5", 1.0, False), ("6", 1.0, False), ("7", 1.0, False),
         ("8", 1.0, False), ("9", 1.0, False), ("0", 1.0, False), ("-", 1.0, False),
         ("=", 1.0, False), ("BKSP", 1.8, False)],
        [("TAB", 1.45, False), ("Q", 1.0, False), ("W", 1.0, True), ("E", 1.0, False),
         ("R", 1.0, False), ("T", 1.0, False), ("Y", 1.0, False), ("U", 1.0, False),
         ("I", 1.0, False), ("O", 1.0, False), ("P", 1.0, False), ("[", 1.0, False),
         ("]", 1.0, False), ("\\", 1.35, False)],
        [("CAPS", 1.75, False), ("A", 1.0, True), ("S", 1.0, True), ("D", 1.0, True),
         ("F", 1.0, False), ("G", 1.0, False), ("H", 1.0, False), ("J", 1.0, False),
         ("K", 1.0, False), ("L", 1.0, False), (";", 1.0, False), ("'", 1.0, False),
         ("ENTER", 2.05, False)],
        [("SHIFT", 2.25, False), ("Z", 1.0, False), ("X", 1.0, False), ("C", 1.0, False),
         ("V", 1.0, False), ("B", 1.0, False), ("N", 1.0, False), ("M", 1.0, False),
         (",", 1.0, False), (".", 1.0, False), ("/", 1.0, False), ("SHIFT", 2.55, False)],
        [("CTRL", 1.3, False), ("FN", 1.1, False), ("WIN", 1.1, False), ("ALT", 1.2, False),
         ("SPACE", 5.2, False), ("ALT", 1.1, False), ("CTRL", 1.2, False),
         ("←", 0.9, False), ("↑↓", 0.9, False), ("→", 0.9, False)],
    ]

    def __init__(self) -> None:
        super().__init__()
        self.aura_hex: str = "F20D2F"
        self.brightness: str = "med"
        self.mode: str = "static"
        self.speed: str = "med"
        self._phase: float = 0.0
        self._anim_id: Optional[int] = None
        self._tokens: dict[str, str] = {}
        self.set_size_request(520, 178)
        self.set_hexpand(True)
        self.set_draw_func(self._on_draw)
        self.connect("map", lambda _w: self._sync_timer())
        self.connect("unmap", lambda _w: self._stop_timer())

    def set_theme(self, preset: ThemePreset) -> None:
        self._tokens = palette_tokens(preset)
        self.queue_draw()

    def update_aura(
        self,
        hex_color: str,
        brightness: str,
        mode: Optional[str] = None,
        speed: Optional[str] = None,
    ) -> None:
        self.aura_hex = hex_color.strip().lstrip("#")
        self.brightness = brightness
        if mode is not None:
            self.mode = mode
        if speed is not None:
            self.speed = speed
        self._sync_timer()
        self.queue_draw()

    def _sync_timer(self) -> None:
        should_animate = (
            self.get_mapped()
            and self.brightness != "off"
            and self.mode in ("breathe", "color-cycle", "strobe")
        )
        if should_animate and self._anim_id is None:
            self._anim_id = GLib.timeout_add(60, self._on_anim_tick)
        elif not should_animate and self._anim_id is not None:
            self._stop_timer()

    def _stop_timer(self) -> None:
        if self._anim_id is not None:
            GLib.source_remove(self._anim_id)
            self._anim_id = None

    def _on_anim_tick(self) -> bool:
        step_map = {"low": 0.05, "slow": 0.05, "med": 0.10, "high": 0.18, "fast": 0.18}
        self._phase = (self._phase + step_map.get(self.speed, 0.10)) % (2.0 * math.pi * 100.0)
        self.queue_draw()
        return True

    def _effective_color_and_glow(self) -> tuple[float, float, float, float]:
        alpha_map = {"off": 0.05, "low": 0.36, "med": 0.68, "high": 1.0}
        base_glow = alpha_map.get(self.brightness, 0.7)
        kr, kg, kb = hex_to_rgb_tuple(self.aura_hex)

        if self.brightness == "off":
            return kr, kg, kb, base_glow
        if self.mode == "breathe":
            pulse = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(self._phase))
            return kr, kg, kb, base_glow * pulse
        if self.mode == "color-cycle":
            hue = (self._phase / (2.0 * math.pi)) % 1.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.92, 1.0)
            return r, g, b, base_glow
        if self.mode == "strobe":
            on = math.sin(self._phase * 2.2) > 0.0
            return kr, kg, kb, base_glow * (1.0 if on else 0.15)
        return kr, kg, kb, base_glow

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if not self._tokens:
            return
        kr, kg, kb, glow = self._effective_color_and_glow()
        bg_r, bg_g, bg_b = hex_to_rgb_tuple(self._tokens["bg_inset"])

        # Keep keyboard proportions crisp even when window is maximized
        kb_w = min(float(width) - 8.0, max(520.0, float(height) * 3.8))
        ox = (float(width) - kb_w) / 2.0

        # Outer rounded chassis
        _rounded_rect(cr, ox + 2, 2, kb_w - 4, height - 4, 14)
        cr.set_source_rgb(bg_r, bg_g, bg_b)
        cr.fill()

        # Soft radial ambient glow behind keyboard
        cx, cy = ox + kb_w / 2.0, height / 2.0
        rad = cairo.RadialGradient(cx, cy, 10.0, cx, cy, max(kb_w, height) * 0.55)
        rad.add_color_stop_rgba(0.0, kr, kg, kb, glow * 0.28)
        rad.add_color_stop_rgba(1.0, kr, kg, kb, 0.0)
        _rounded_rect(cr, ox + 2, 2, kb_w - 4, height - 4, 14)
        cr.set_source(rad)
        cr.fill()

        # Subtle chassis border
        _rounded_rect(cr, ox + 2.5, 2.5, kb_w - 5, height - 5, 14)
        cr.set_line_width(1.0)
        cr.set_source_rgba(kr, kg, kb, 0.25)
        cr.stroke()

        pad_x, pad_y = 14.0, 12.0
        gap = 4.0
        usable_w = max(100.0, kb_w - 2 * pad_x)
        usable_h = max(60.0, height - 2 * pad_y)
        row_h = (usable_h - (len(self.LAYOUT) - 1) * gap) / len(self.LAYOUT)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(max(7.5, min(10.0, row_h * 0.36)))

        for r_idx, row in enumerate(self.LAYOUT):
            total_units = sum(u for _, u, _ in row)
            row_gaps = (len(row) - 1) * gap
            unit_w = (usable_w - row_gaps) / total_units
            y = pad_y + r_idx * (row_h + gap)
            x = ox + pad_x

            for label, units, is_wasd in row:
                kw = units * unit_w
                # Under-key glow
                _rounded_rect(cr, x - 1.0, y - 1.0, kw + 2.0, row_h + 2.0, 5.0)
                cr.set_source_rgba(kr, kg, kb, glow * (0.42 if is_wasd else 0.22))
                cr.fill()

                # Keycap body (WASD slightly translucent tinted)
                _rounded_rect(cr, x, y, kw, row_h, 4.5)
                if is_wasd:
                    cr.set_source_rgba(0.14 + kr * 0.16, 0.16 + kg * 0.16, 0.22 + kb * 0.16, 0.96)
                else:
                    cr.set_source_rgb(0.10, 0.12, 0.16)
                cr.fill()

                # Keycap rim
                _rounded_rect(cr, x + 0.5, y + 0.5, kw - 1.0, row_h - 1.0, 4.5)
                cr.set_line_width(1.3 if is_wasd else 0.85)
                cr.set_source_rgba(kr, kg, kb, min(1.0, glow * (1.0 if is_wasd else 0.55)))
                cr.stroke()

                # Legend
                ext = cr.text_extents(label)
                tx = x + (kw - ext.width) / 2.0 - ext.x_bearing
                ty = y + (row_h - ext.height) / 2.0 - ext.y_bearing
                cr.set_source_rgba(
                    min(1.0, 0.55 + kr * 0.45),
                    min(1.0, 0.55 + kg * 0.45),
                    min(1.0, 0.55 + kb * 0.45),
                    0.35 + glow * 0.65,
                )
                cr.move_to(tx, ty)
                cr.show_text(label)

                x += kw + gap
