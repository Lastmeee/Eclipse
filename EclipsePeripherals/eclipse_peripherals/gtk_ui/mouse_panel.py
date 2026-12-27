"""Full GTK4 settings panel for Redragon M808-KS Storm Pro."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..models import DpiStage, MouseBattery, MouseLighting, MouseState
from ..protocol import (
    BRIGHTNESS_LEVELS,
    POLLING_RATES_HZ,
    RGB_MODES,
    SPEED_LEVELS,
    clone_state,
)
from ..service import MouseService
from .mouse_preview import MousePreview


def _rgba_from_hex(hex_str: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    h = hex_str.strip().lstrip("#")
    if len(h) != 6:
        h = "38BDF8"
    rgba.parse(f"#{h}")
    return rgba


def _hex_from_rgba(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, round(rgba.red * 255)))
    g = max(0, min(255, round(rgba.green * 255)))
    b = max(0, min(255, round(rgba.blue * 255)))
    return f"{r:02X}{g:02X}{b:02X}"


class RedragonMousePanel(Gtk.Box):
    """Complete control panel for Redragon M808-KS Storm Pro."""

    def __init__(
        self,
        service: MouseService,
        executor: ThreadPoolExecutor,
        on_status: Callable[[str], None],
        on_battery_updated: Callable[[Optional[MouseBattery]], None],
        get_aura_state: Callable[[], dict[str, str]],
        initial_sync_aura: bool,
        on_sync_aura_changed: Callable[[bool], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._service = service
        self._executor = executor
        self._on_status = on_status
        self._on_battery_updated = on_battery_updated
        self._get_aura_state = get_aura_state
        self._on_sync_aura_changed = on_sync_aura_changed

        self._state: MouseState = MouseState()
        self._updating_ui = False
        self._sync_aura_enabled = initial_sync_aura

        self._build_ui()

    def _run_async(self, fn: Callable[[], object], on_done: Optional[Callable[[object], None]] = None) -> None:
        def _worker() -> None:
            try:
                res = fn()
            except Exception as exc:
                res = exc
            if on_done is not None:
                GLib.idle_add(lambda: (on_done(res), False)[1])

        self._executor.submit(_worker)

    def _build_ui(self) -> None:
        # 1. Status Card
        status_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        status_card.add_css_class("eclipse-card")

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        info_box.set_hexpand(True)
        self._dev_title_lbl = Gtk.Label(label="Redragon M808-KS Storm Pro", xalign=0)
        self._dev_title_lbl.add_css_class("eclipse-card-title")
        self._dev_sub_lbl = Gtk.Label(label="Проверка подключения (2.4 GHz / USB)...", xalign=0, wrap=True)
        self._dev_sub_lbl.add_css_class("eclipse-subtitle")
        info_box.append(self._dev_title_lbl)
        info_box.append(self._dev_sub_lbl)
        status_card.append(info_box)

        self._conn_badge = Gtk.Label(label="Поиск...")
        self._conn_badge.add_css_class("eclipse-badge")
        self._conn_badge.set_valign(Gtk.Align.CENTER)
        status_card.append(self._conn_badge)

        self._bat_badge = Gtk.Label(label="--%")
        self._bat_badge.add_css_class("eclipse-badge")
        self._bat_badge.set_valign(Gtk.Align.CENTER)
        status_card.append(self._bat_badge)

        read_btn = Gtk.Button(label="Считать с мыши")
        read_btn.add_css_class("eclipse-pill-btn")
        read_btn.set_valign(Gtk.Align.CENTER)
        read_btn.connect("clicked", lambda _b: self.refresh())
        status_card.append(read_btn)

        self._restore_btn = Gtk.Button(label="Восстановить бэкап")
        self._restore_btn.add_css_class("eclipse-pill-btn")
        self._restore_btn.set_valign(Gtk.Align.CENTER)
        self._restore_btn.connect("clicked", lambda _b: self._on_restore_backup())
        status_card.append(self._restore_btn)
        self.append(status_card)

        # 2. Polling Rate Card
        poll_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        poll_card.add_css_class("eclipse-card")

        poll_lbl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        poll_lbl_box.set_hexpand(True)
        pt = Gtk.Label(label="ЧАСТОТА ОПРОСА (POLLING RATE)", xalign=0)
        pt.add_css_class("eclipse-section-label")
        ps = Gtk.Label(label="Выше частота — меньше задержка отклика, но чуть выше расход батареи", xalign=0, wrap=True)
        ps.add_css_class("eclipse-subtitle")
        poll_lbl_box.append(pt)
        poll_lbl_box.append(ps)
        poll_card.append(poll_lbl_box)

        poll_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._poll_btns: dict[int, Gtk.Button] = {}
        for hz in POLLING_RATES_HZ:
            b = Gtk.Button(label=f"{hz} Гц")
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, v=hz: self._on_set_polling(v))
            poll_row.append(b)
            self._poll_btns[hz] = b
        poll_card.append(poll_row)
        self.append(poll_card)

        # 3. DPI Card
        dpi_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        dpi_card.add_css_class("eclipse-card")

        dpi_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        dpi_title = Gtk.Label(label="РЕЖИМЫ DPI (PAW3335 · 100–16000 DPI)", xalign=0)
        dpi_title.add_css_class("eclipse-card-title")
        dpi_title.set_hexpand(True)
        dpi_hdr.append(dpi_title)

        cnt_lbl = Gtk.Label(label="Ступеней:")
        cnt_lbl.add_css_class("eclipse-metric-label")
        dpi_hdr.append(cnt_lbl)

        self._stage_count_btns: dict[int, Gtk.Button] = {}
        for cnt in range(1, 6):
            cb = Gtk.Button(label=str(cnt))
            cb.add_css_class("eclipse-pill-btn")
            cb.connect("clicked", lambda _w, c=cnt: self._on_change_stage_count(c))
            dpi_hdr.append(cb)
            self._stage_count_btns[cnt] = cb
        dpi_card.append(dpi_hdr)

        # Quick active stage selector
        active_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_lbl = Gtk.Label(label="Активный профиль:")
        act_lbl.add_css_class("eclipse-metric-label")
        active_row.append(act_lbl)

        self._active_dpi_btns: list[Gtk.Button] = []
        for idx in range(5):
            ab = Gtk.Button(label=f"DPI {idx + 1}")
            ab.add_css_class("eclipse-pill-btn")
            ab.connect("clicked", lambda _w, i=idx: self._on_select_active_dpi(i))
            active_row.append(ab)
            self._active_dpi_btns.append(ab)
        dpi_card.append(active_row)

        # 5 editable stage rows
        self._dpi_rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._dpi_row_widgets: list[dict[str, object]] = []
        for idx in range(5):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            idx_lbl = Gtk.Label(label=f"#{idx + 1}", xalign=0)
            idx_lbl.add_css_class("eclipse-metric-value")
            idx_lbl.set_size_request(28, -1)

            c_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
            c_btn.set_rgba(_rgba_from_hex("FF0000"))
            c_btn.connect("notify::rgba", lambda _b, _p, i=idx: self._on_dpi_ui_changed(i))

            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 100, 16000, 100)
            scale.set_value(1000)
            scale.set_hexpand(True)
            val_lbl = Gtk.Label(label="1000 DPI", xalign=1)
            val_lbl.add_css_class("eclipse-metric-value")
            val_lbl.set_size_request(84, -1)
            scale.connect("value-changed", lambda s, l=val_lbl, i=idx: self._on_dpi_slider(s, l, i))

            row.append(idx_lbl)
            row.append(c_btn)
            row.append(scale)
            row.append(val_lbl)

            for preset_dpi in (800, 1000, 1600, 3200):
                pb = Gtk.Button(label=str(preset_dpi))
                pb.add_css_class("eclipse-pill-btn")
                pb.connect("clicked", lambda _w, sc=scale, v=preset_dpi: sc.set_value(v))
                row.append(pb)

            self._dpi_rows_box.append(row)
            self._dpi_row_widgets.append({"row": row, "color": c_btn, "scale": scale, "label": val_lbl})
        dpi_card.append(self._dpi_rows_box)

        dpi_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        dpi_hint = Gtk.Label(
            label="Настройки записываются в память мыши одной транзакцией при нажатии «Применить DPI»",
            xalign=0,
            wrap=True,
        )
        dpi_hint.add_css_class("eclipse-subtitle")
        dpi_hint.set_hexpand(True)
        apply_dpi_btn = Gtk.Button(label="Применить DPI")
        apply_dpi_btn.add_css_class("eclipse-primary-btn")
        apply_dpi_btn.connect("clicked", lambda _b: self._on_apply_dpi())
        dpi_footer.append(dpi_hint)
        dpi_footer.append(apply_dpi_btn)
        dpi_card.append(dpi_footer)
        self.append(dpi_card)

        # 4. RGB Lighting + Preview Card
        rgb_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rgb_card.add_css_class("eclipse-card")

        rgb_title = Gtk.Label(label="ПОДСВЕТКА МЫШИ (RGB)", xalign=0)
        rgb_title.add_css_class("eclipse-card-title")
        rgb_card.append(rgb_title)

        rgb_split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)

        rgb_controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rgb_controls.set_hexpand(True)

        # Modes row
        modes_box = Gtk.FlowBox()
        modes_box.set_selection_mode(Gtk.SelectionMode.NONE)
        modes_box.set_max_children_per_line(7)
        modes_box.set_min_children_per_line(3)
        modes_box.set_column_spacing(6)
        modes_box.set_row_spacing(6)
        self._rgb_mode_btns: dict[int, Gtk.Button] = {}
        for m in RGB_MODES:
            mb = Gtk.Button(label=m.label_ru)
            mb.add_css_class("eclipse-pill-btn")
            mb.connect("clicked", lambda _w, mid=m.mode_id: self._on_select_rgb_mode(mid))
            modes_box.append(mb)
            self._rgb_mode_btns[m.mode_id] = mb
        rgb_controls.append(modes_box)

        # Color & quick swatches
        col_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        col_lbl = Gtk.Label(label="Цвет:")
        col_lbl.add_css_class("eclipse-metric-label")
        self._rgb_color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self._rgb_color_btn.set_rgba(_rgba_from_hex("38BDF8"))
        self._rgb_color_btn.connect("notify::rgba", self._on_rgb_color_changed)
        col_row.append(col_lbl)
        col_row.append(self._rgb_color_btn)

        for sw_hex in ("38BDF8", "0EA5E9", "1D4ED8", "F20D2F", "8B5CF6", "10B981", "FFFFFF"):
            sw_btn = Gtk.Button()
            sw_btn.add_css_class("eclipse-pill-btn")
            sw_btn.set_tooltip_text(f"#{sw_hex}")
            dot = Gtk.DrawingArea()
            dot.set_size_request(14, 14)
            dot.set_draw_func(lambda _a, cr, w, h, hx=sw_hex: self._draw_dot(cr, w, h, hx))
            sw_btn.set_child(dot)
            sw_btn.connect("clicked", lambda _w, hx=sw_hex: self._on_pick_rgb_swatch(hx))
            col_row.append(sw_btn)
        rgb_controls.append(col_row)

        # Brightness & Speed
        bs_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        br_lbl = Gtk.Label(label="Яркость:")
        br_lbl.add_css_class("eclipse-metric-label")
        bs_row.append(br_lbl)
        self._br_btns: dict[int, Gtk.Button] = {}
        for blabel, bval in BRIGHTNESS_LEVELS:
            bb = Gtk.Button(label=blabel)
            bb.add_css_class("eclipse-pill-btn")
            bb.connect("clicked", lambda _w, v=bval: self._on_select_brightness(v))
            bs_row.append(bb)
            self._br_btns[bval] = bb

        sp_lbl = Gtk.Label(label="Скорость:")
        sp_lbl.add_css_class("eclipse-metric-label")
        bs_row.append(sp_lbl)
        self._sp_btns: dict[int, Gtk.Button] = {}
        for slabel, sval in SPEED_LEVELS:
            sb = Gtk.Button(label=slabel)
            sb.add_css_class("eclipse-pill-btn")
            sb.connect("clicked", lambda _w, v=sval: self._on_select_speed(v))
            bs_row.append(sb)
            self._sp_btns[sval] = sb
        rgb_controls.append(bs_row)

        # Aura Sync row
        sync_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sync_lbl = Gtk.Label(label="Синхронизировать с подсветкой клавиатуры Aura (без режима «По температуре»)", xalign=0, wrap=True)
        sync_lbl.add_css_class("eclipse-subtitle")
        sync_lbl.set_hexpand(True)
        self._sync_switch = Gtk.Switch()
        self._sync_switch.set_valign(Gtk.Align.CENTER)
        self._sync_switch.set_active(self._sync_aura_enabled)
        self._sync_switch.connect("notify::active", self._on_sync_toggled)

        pull_aura_btn = Gtk.Button(label="Подтянуть Aura")
        pull_aura_btn.add_css_class("eclipse-pill-btn")
        pull_aura_btn.connect("clicked", lambda _b: self._on_pull_aura_now())

        sync_row.append(sync_lbl)
        sync_row.append(pull_aura_btn)
        sync_row.append(self._sync_switch)
        rgb_controls.append(sync_row)

        # Apply button
        rgb_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sp_box = Gtk.Box()
        sp_box.set_hexpand(True)
        rgb_footer.append(sp_box)
        apply_rgb_btn = Gtk.Button(label="Применить подсветку")
        apply_rgb_btn.add_css_class("eclipse-primary-btn")
        apply_rgb_btn.connect("clicked", lambda _b: self._on_apply_lighting())
        rgb_footer.append(apply_rgb_btn)
        rgb_controls.append(rgb_footer)

        rgb_split.append(rgb_controls)

        self._preview = MousePreview()
        rgb_split.append(self._preview)
        rgb_card.append(rgb_split)
        self.append(rgb_card)

    @staticmethod
    def _draw_dot(cr, width: int, height: int, hex_color: str) -> None:
        h = hex_color.strip().lstrip("#")
        r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
        cr.arc(width / 2.0, height / 2.0, min(width, height) / 2.0 - 1.0, 0, 6.283185)
        cr.set_source_rgb(r, g, b)
        cr.fill()

    def set_palette(self, tokens: dict[str, str]) -> None:
        self._preview.set_palette(tokens)

    def refresh(self) -> None:
        self._on_status("Чтение настроек мыши...")

        def _work():
            return self._service.read_state()

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка чтения мыши: {res}")
                return
            self._apply_state_to_ui(res)
            if res.connected and res.online:
                self._on_status(f"Мышь считана: {res.polling_hz} Гц, DPI #{res.active_dpi_index + 1}")
            elif res.permission_denied:
                self._on_status(f"Нет прав доступа к {res.device_path} — обновите правила udev во вкладке «Настройки»")
            elif res.connected:
                self._on_status("Мышь подключена, но спит — пошевелите ей и нажмите «Считать с мыши»")
            else:
                self._on_status("Мышь не обнаружена")

        self._run_async(_work, _done)

    def _apply_state_to_ui(self, state: MouseState) -> None:
        self._state = clone_state(state)
        self._updating_ui = True
        try:
            self._restore_btn.set_sensitive(self._service.has_backup())
            self._on_battery_updated(state.battery)

            if not state.connected:
                self._conn_badge.set_text("Не подключена")
                self._conn_badge.remove_css_class("eclipse-badge-accent")
                self._bat_badge.set_text("--%")
                self._dev_sub_lbl.set_text("Подключите 2.4 GHz ресивер или кабель USB-C")
            elif state.permission_denied:
                self._conn_badge.set_text("Нет прав hidraw")
                self._conn_badge.remove_css_class("eclipse-badge-accent")
                self._bat_badge.set_text("--%")
                self._dev_sub_lbl.set_text(
                    f"Найдена ({state.vid_pid} · {state.device_path}), но нет прав R/W. "
                    "Нажмите «Включить помощник без пароля (Polkit + udev)» во вкладке «Настройки»."
                )
            elif not state.online:
                self._conn_badge.set_text(f"{state.connection_type} · Сон")
                self._conn_badge.remove_css_class("eclipse-badge-accent")
                self._bat_badge.set_text("--%")
                self._dev_sub_lbl.set_text(f"{state.vid_pid} · Мышь в спящем режиме")
            else:
                self._conn_badge.set_text(f"{state.connection_type} · Онлайн")
                self._conn_badge.add_css_class("eclipse-badge-accent")
                if state.battery is not None:
                    chg = " ⚡" if state.battery.charging else ""
                    self._bat_badge.set_text(f"{state.battery.percent}%{chg}")
                    self._bat_badge.add_css_class("eclipse-badge-accent")
                else:
                    self._bat_badge.set_text("--%")
                self._dev_sub_lbl.set_text(f"VID:PID {state.vid_pid} · Память EEPROM синхронизирована")

            for hz, btn in self._poll_btns.items():
                btn.add_css_class("active") if hz == state.polling_hz else btn.remove_css_class("active")

            for cnt, btn in self._stage_count_btns.items():
                btn.add_css_class("active") if cnt == state.dpi_stage_count else btn.remove_css_class("active")

            for idx, btn in enumerate(self._active_dpi_btns):
                btn.set_visible(idx < state.dpi_stage_count)
                if idx < len(state.dpi_stages):
                    btn.set_label(f"#{idx + 1}: {state.dpi_stages[idx].dpi_x}")
                btn.add_css_class("active") if idx == state.active_dpi_index else btn.remove_css_class("active")

            for idx, rw in enumerate(self._dpi_row_widgets):
                row_box: Gtk.Box = rw["row"]  # type: ignore[assignment]
                row_box.set_visible(idx < state.dpi_stage_count)
                if idx < len(state.dpi_stages):
                    st = state.dpi_stages[idx]
                    c_btn: Gtk.ColorDialogButton = rw["color"]  # type: ignore[assignment]
                    scale: Gtk.Scale = rw["scale"]  # type: ignore[assignment]
                    lbl: Gtk.Label = rw["label"]  # type: ignore[assignment]
                    c_btn.set_rgba(_rgba_from_hex(st.color_hex))
                    scale.set_value(st.dpi_x)
                    lbl.set_text(f"{st.dpi_x} DPI")

            lt = state.lighting
            for mid, btn in self._rgb_mode_btns.items():
                btn.add_css_class("active") if mid == lt.mode_id else btn.remove_css_class("active")
            self._rgb_color_btn.set_rgba(_rgba_from_hex(lt.color_hex))
            for bval, btn in self._br_btns.items():
                btn.add_css_class("active") if bval == lt.brightness else btn.remove_css_class("active")
            for sval, btn in self._sp_btns.items():
                btn.add_css_class("active") if sval == lt.speed else btn.remove_css_class("active")

            self._update_preview()
        finally:
            self._updating_ui = False

    def _update_preview(self) -> None:
        dpi_hex = "FF0000"
        dpi_val = 1000
        if 0 <= self._state.active_dpi_index < len(self._state.dpi_stages):
            cur = self._state.dpi_stages[self._state.active_dpi_index]
            dpi_hex = cur.color_hex
            dpi_val = cur.dpi_x
        lt = self._state.lighting
        self._preview.update_state(
            lt.mode_id,
            lt.color_hex,
            lt.brightness,
            lt.speed,
            dpi_hex,
            dpi_val,
            online=self._state.connected and self._state.online,
        )

    # --- Handlers ---

    def _on_set_polling(self, hz: int) -> None:
        self._on_status(f"Установка частоты опроса {hz} Гц...")

        def _work():
            return self._service.set_polling_rate(hz)

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка: {res}")
                return
            ok, msg, st = res
            if ok and st is not None:
                self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_change_stage_count(self, cnt: int) -> None:
        self._state.dpi_stage_count = cnt
        if self._state.active_dpi_index >= cnt:
            self._state.active_dpi_index = cnt - 1
        self._apply_state_to_ui(self._state)

    def _on_select_active_dpi(self, idx: int) -> None:
        self._on_status(f"Переключение на профиль DPI #{idx + 1}...")

        def _work():
            return self._service.set_active_dpi_index(idx)

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка: {res}")
                return
            ok, msg, st = res
            if ok and st is not None:
                self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_dpi_slider(self, scale: Gtk.Scale, lbl: Gtk.Label, idx: int) -> None:
        val = max(100, min(16000, round(scale.get_value() / 100) * 100))
        lbl.set_text(f"{val} DPI")
        if self._updating_ui or idx >= len(self._state.dpi_stages):
            return
        self._state.dpi_stages[idx].dpi_x = val
        self._state.dpi_stages[idx].dpi_y = val
        self._update_preview()

    def _on_dpi_ui_changed(self, idx: int) -> None:
        if self._updating_ui or idx >= len(self._state.dpi_stages):
            return
        c_btn: Gtk.ColorDialogButton = self._dpi_row_widgets[idx]["color"]  # type: ignore[assignment]
        self._state.dpi_stages[idx].color_hex = _hex_from_rgba(c_btn.get_rgba())
        self._update_preview()

    def _on_apply_dpi(self) -> None:
        stages = []
        for idx in range(len(self._state.dpi_stages)):
            if idx < len(self._dpi_row_widgets):
                rw = self._dpi_row_widgets[idx]
                val = max(100, min(16000, round(rw["scale"].get_value() / 100) * 100))  # type: ignore[attr-defined]
                col = _hex_from_rgba(rw["color"].get_rgba())  # type: ignore[attr-defined]
                stages.append(DpiStage(index=idx, dpi_x=val, dpi_y=val, color_hex=col))
            else:
                stages.append(self._state.dpi_stages[idx])

        cnt = self._state.dpi_stage_count
        act = min(self._state.active_dpi_index, cnt - 1)
        self._on_status("Сохранение профилей DPI в память мыши...")

        def _work():
            return self._service.set_dpi_config(cnt, act, stages)

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка: {res}")
                return
            ok, msg, st = res
            if ok and st is not None:
                self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_select_rgb_mode(self, mode_id: int) -> None:
        self._state.lighting.mode_id = mode_id
        for mid, btn in self._rgb_mode_btns.items():
            btn.add_css_class("active") if mid == mode_id else btn.remove_css_class("active")
        self._update_preview()

    def _on_pick_rgb_swatch(self, hex_c: str) -> None:
        self._state.lighting.color_hex = hex_c
        self._rgb_color_btn.set_rgba(_rgba_from_hex(hex_c))
        self._update_preview()

    def _on_rgb_color_changed(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._updating_ui:
            return
        self._state.lighting.color_hex = _hex_from_rgba(btn.get_rgba())
        self._update_preview()

    def _on_select_brightness(self, val: int) -> None:
        self._state.lighting.brightness = val
        for bval, btn in self._br_btns.items():
            btn.add_css_class("active") if bval == val else btn.remove_css_class("active")
        self._update_preview()

    def _on_select_speed(self, val: int) -> None:
        self._state.lighting.speed = val
        for sval, btn in self._sp_btns.items():
            btn.add_css_class("active") if sval == val else btn.remove_css_class("active")
        self._update_preview()

    def _on_apply_lighting(self) -> None:
        lt = MouseLighting(
            mode_id=self._state.lighting.mode_id,
            color_hex=_hex_from_rgba(self._rgb_color_btn.get_rgba()),
            brightness=self._state.lighting.brightness,
            speed=self._state.lighting.speed,
            dpi_led_mode=self._state.lighting.dpi_led_mode,
            dpi_led_brightness=self._state.lighting.dpi_led_brightness,
            dpi_led_speed=self._state.lighting.dpi_led_speed,
        )
        self._on_status("Применение подсветки мыши...")

        def _work():
            return self._service.set_lighting(lt)

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка: {res}")
                return
            ok, msg, st = res
            if ok and st is not None:
                self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_sync_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        enabled = sw.get_active()
        self._sync_aura_enabled = enabled
        self._on_sync_aura_changed(enabled)
        if enabled:
            self._on_pull_aura_now()

    def _on_pull_aura_now(self) -> None:
        aura = self._get_aura_state()
        self.sync_from_aura(
            aura.get("mode", "static"),
            aura.get("color", "38BDF8"),
            aura.get("speed", "med"),
            aura.get("brightness", "med"),
            force=True,
        )

    def sync_from_aura(
        self, aura_mode: str, color_hex: str, speed: str, brightness: str, force: bool = False
    ) -> None:
        if not force and not self._sync_aura_enabled:
            return
        if aura_mode == "thermal":
            return

        def _work():
            return self._service.sync_from_aura(aura_mode, color_hex, speed, brightness)

        def _done(res) -> None:
            if isinstance(res, Exception):
                return
            ok, msg, st = res
            if ok and st is not None:
                self._apply_state_to_ui(st)
                self._on_status(msg)

        self._run_async(_work, _done)

    def _on_restore_backup(self) -> None:
        self._on_status("Восстановление заводского бэкапа мыши...")

        def _work():
            return self._service.restore_backup()

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка восстановления: {res}")
                return
            ok, msg, st = res
            if ok and st is not None:
                self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)
