"""Full GTK4 settings panel for ARDOR GAMING Immortality mini (0416:b23c).

Provides lighting effects + per-key RGB painting, onboard key remaps & layers (Default/FN1),
Game Mode (Win-lock), live macro recording & editor, and profile import/export.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from ..keyboard_models import (
    KeyBind,
    KeyDef,
    KeyboardLighting,
    KeyboardMacro,
    KeyboardProfile,
    KeyboardState,
    MacroStep,
    clone_keyboard_state,
    clone_macro,
)
from ..keyboard_protocol import (
    HID_CODE_TO_NAME,
    HID_KEYS,
    KBD_BRIGHTNESS_LABELS,
    KBD_DIRECTIONS,
    KBD_RGB_MODES,
    KBD_RGB_MODE_MAP,
    KBD_SPEED_LABELS,
    KEYMAP_LAYER_DEFAULT,
    KEYMAP_LAYER_FN1,
    MACRO_MAX_SLOTS,
    MACRO_MAX_STEPS,
    MEDIA_ACTIONS,
    MOUSE_ACTIONS,
    describe_key_bind,
    gdk_key_to_hid,
    get_layout_keys,
    get_layout_slot_map,
)
from ..keyboard_service import ArdorKeyboardService
from .keyboard_widget import ArdorKeyboardWidget

_SWATCH_COLORS: tuple[str, ...] = (
    "38BDF8", "0EA5E9", "1D4ED8", "06B6D4", "8B5CF6", "10B981", "F20D2F", "FFFFFF",
)

_BIND_KINDS: tuple[tuple[str, str], ...] = (
    ("default", "По умолчанию"),
    ("key", "Клавиша"),
    ("combo", "Комбинация (Ctrl/Shift/Alt/Win + Кл.)"),
    ("macro", "Макрос"),
    ("media", "Мультимедиа"),
    ("mouse", "Кнопка мыши"),
    ("fn", "Заводской Fn"),
    ("fn1", "Триггер слоя FN1"),
    ("disabled", "Отключить"),
)

_REPEAT_MODES: tuple[tuple[int, str], ...] = (
    (0, "Повторить N раз"),
    (1, "Пока удерживается"),
    (2, "Переключатель (Вкл/Выкл)"),
)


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


def _draw_dot(_area: Gtk.DrawingArea, cr, width: int, height: int, hex_color: str) -> None:
    h = hex_color.strip().lstrip("#")
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    cr.arc(width / 2.0, height / 2.0, min(width, height) / 2.0 - 1.0, 0, 6.283185)
    cr.set_source_rgb(r, g, b)
    cr.fill()


class ArdorKeyboardPanel(Gtk.Box):
    """Complete control panel for ARDOR GAMING Immortality mini."""

    def __init__(
        self,
        service: ArdorKeyboardService,
        executor: ThreadPoolExecutor,
        on_status: Callable[[str], None],
        get_aura_state: Callable[[], dict[str, str]],
        initial_sync_aura: bool,
        on_sync_aura_changed: Callable[[bool], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._service = service
        self._executor = executor
        self._on_status = on_status
        self._get_aura_state = get_aura_state
        self._on_sync_aura_changed = on_sync_aura_changed

        self._state: KeyboardState = self._service.get_state()
        self._updating_ui = False
        self._sync_aura_enabled = bool(initial_sync_aura)
        self._active_layer: int = KEYMAP_LAYER_DEFAULT
        self._selected_slot: int = 68  # 'A'
        self._selected_macro_id: Optional[str] = self._state.macros[0].macro_id if self._state.macros else None
        self._paint_mode: bool = False
        self._paint_hex: str = "38BDF8"
        self._active_section: str = "lighting"

        # Live key capture & macro recording state
        self._capturing_bind_key = False
        self._recording_macro = False
        self._last_record_ts = 0.0
        self._record_fixed_delay = False
        self._record_fixed_ms = 25

        self._build_ui()
        self._install_key_controller()
        self._apply_state_to_ui(self._state)

    def _run_async(self, fn: Callable[[], object], on_done: Optional[Callable[[object], None]] = None) -> None:
        def _worker() -> None:
            try:
                res = fn()
            except Exception as exc:
                res = exc
            if on_done is not None:
                GLib.idle_add(lambda: (on_done(res), False)[1])

        self._executor.submit(_worker)

    def _active_profile(self) -> KeyboardProfile:
        prof = self._state.active_profile
        if prof is None:
            prof = KeyboardProfile(profile_id="default", name="Основной")
            self._state.profiles.append(prof)
        return prof

    def _selected_macro(self) -> Optional[KeyboardMacro]:
        if not self._selected_macro_id:
            return None
        for m in self._state.macros:
            if m.macro_id == self._selected_macro_id:
                return m
        return None

    # ------------------------------------------------------------------
    # Key controller for live key capture and macro recording
    # ------------------------------------------------------------------

    def _install_key_controller(self) -> None:
        ctrl = Gtk.EventControllerKey()
        ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        ctrl.connect("key-pressed", self._on_key_pressed)
        ctrl.connect("key-released", self._on_key_released)
        self.add_controller(ctrl)

    def _on_key_pressed(self, _ctrl: Gtk.EventControllerKey, keyval: int, keycode: int, _state: Gdk.ModifierType) -> bool:
        name = Gdk.keyval_name(keyval)
        hid = gdk_key_to_hid(keyval, name, keycode)

        if self._capturing_bind_key:
            self._capturing_bind_key = False
            self._capture_btn.set_label("Захватить клавишу")
            self._capture_btn.remove_css_class("active")
            if hid is not None:
                self._select_hid_in_dropdown(self._bind_key_dd, hid)
                self._on_status(f"Захвачена клавиша: {HID_CODE_TO_NAME.get(hid, f'0x{hid:02X}')}")
            else:
                self._on_status("Не удалось распознать код клавиши")
            return True

        if self._recording_macro:
            macro = self._selected_macro()
            if macro is not None and hid is not None and len(macro.steps) < MACRO_MAX_STEPS:
                now = time.monotonic()
                delay = self._record_fixed_ms if self._record_fixed_delay else max(
                    1, min(65535, round((now - self._last_record_ts) * 1000))
                )
                self._last_record_ts = now
                if not macro.steps:
                    delay = self._record_fixed_ms if self._record_fixed_delay else 10
                macro.steps.append(
                    MacroStep(
                        hid_code=hid,
                        is_down=True,
                        delay_ms=delay,
                        dev_type=0,
                        key_name=HID_CODE_TO_NAME.get(hid, f"0x{hid:02X}"),
                    )
                )
                self._rebuild_macro_steps_ui()
                self._on_status(f"Запись макроса: {len(macro.steps)}/{MACRO_MAX_STEPS}")
            return True
        return False

    def _on_key_released(self, _ctrl: Gtk.EventControllerKey, keyval: int, keycode: int, _state: Gdk.ModifierType) -> None:
        if not self._recording_macro:
            return
        macro = self._selected_macro()
        if macro is None or len(macro.steps) >= MACRO_MAX_STEPS:
            return
        name = Gdk.keyval_name(keyval)
        hid = gdk_key_to_hid(keyval, name, keycode)
        if hid is None:
            return
        now = time.monotonic()
        delay = self._record_fixed_ms if self._record_fixed_delay else max(
            1, min(65535, round((now - self._last_record_ts) * 1000))
        )
        self._last_record_ts = now
        macro.steps.append(
            MacroStep(
                hid_code=hid,
                is_down=False,
                delay_ms=delay,
                dev_type=0,
                key_name=HID_CODE_TO_NAME.get(hid, f"0x{hid:02X}"),
            )
        )
        self._rebuild_macro_steps_ui()
        self._on_status(f"Запись макроса: {len(macro.steps)}/{MACRO_MAX_STEPS}")

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Status & Hardware Header Card
        status_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        status_card.add_css_class("eclipse-card")

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info.set_hexpand(True)
        self._title_lbl = Gtk.Label(label="ARDOR GAMING Immortality mini", xalign=0)
        self._title_lbl.add_css_class("eclipse-card-title")
        self._sub_lbl = Gtk.Label(label="Поиск клавиатуры 0416:b23c...", xalign=0, wrap=True)
        self._sub_lbl.add_css_class("eclipse-subtitle")
        info.append(self._title_lbl)
        info.append(self._sub_lbl)
        status_card.append(info)

        self._conn_badge = Gtk.Label(label="Поиск...")
        self._conn_badge.add_css_class("eclipse-badge")
        self._conn_badge.set_valign(Gtk.Align.CENTER)
        status_card.append(self._conn_badge)

        self._fw_badge = Gtk.Label(label="FW: --")
        self._fw_badge.add_css_class("eclipse-badge")
        self._fw_badge.set_valign(Gtk.Align.CENTER)
        status_card.append(self._fw_badge)

        # Layout toggle: 68 (65%) vs 61 (60%)
        self._layout_btns: dict[str, Gtk.Button] = {}
        for lid, ltxt in (("68", "68 кл. (65%)"), ("61", "61 кл. (60%)")):
            lb = Gtk.Button(label=ltxt)
            lb.add_css_class("eclipse-pill-btn")
            lb.set_valign(Gtk.Align.CENTER)
            lb.connect("clicked", lambda _b, v=lid: self._on_set_layout(v))
            status_card.append(lb)
            self._layout_btns[lid] = lb

        read_btn = Gtk.Button(label="Считать")
        read_btn.add_css_class("eclipse-pill-btn")
        read_btn.set_valign(Gtk.Align.CENTER)
        read_btn.connect("clicked", lambda _b: self.refresh())
        status_card.append(read_btn)

        reset_hw_btn = Gtk.Button(label="Сброс клавиатуры")
        reset_hw_btn.add_css_class("eclipse-pill-btn")
        reset_hw_btn.set_valign(Gtk.Align.CENTER)
        reset_hw_btn.connect("clicked", lambda _b: self._confirm_factory_reset())
        status_card.append(reset_hw_btn)
        self.append(status_card)

        # 2. Profile Bar Card
        prof_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prof_card.add_css_class("eclipse-card")

        p_lbl = Gtk.Label(label="ПРОФИЛЬ", xalign=0)
        p_lbl.add_css_class("eclipse-section-label")
        p_lbl.set_valign(Gtk.Align.CENTER)
        prof_card.append(p_lbl)

        self._profile_dd = Gtk.DropDown.new_from_strings(["Основной"])
        self._profile_dd.set_size_request(180, -1)
        self._profile_dd.connect("notify::selected", self._on_profile_selected)
        prof_card.append(self._profile_dd)

        for lbl, handler in (
            ("+", self._on_create_profile),
            ("Переимен.", self._on_rename_profile),
            ("Копия", self._on_duplicate_profile),
            ("Удалить", self._on_delete_profile),
            ("Экспорт", self._on_export_profile),
            ("Импорт", self._on_import_profile),
        ):
            b = Gtk.Button(label=lbl)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", handler)
            prof_card.append(b)

        sp = Gtk.Box()
        sp.set_hexpand(True)
        prof_card.append(sp)

        upload_btn = Gtk.Button(label="Записать в клавиатуру")
        upload_btn.add_css_class("eclipse-primary-btn")
        upload_btn.connect("clicked", lambda _b: self._on_upload_profile())
        prof_card.append(upload_btn)
        self.append(prof_card)

        # 3. Interactive Visual Keyboard Card (always visible)
        kbd_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        kbd_card.add_css_class("eclipse-card")
        self._kbd_widget = ArdorKeyboardWidget(
            on_key_selected=self._on_widget_key_selected,
            on_key_painted=self._on_widget_key_painted,
        )
        kbd_card.append(self._kbd_widget)
        self.append(kbd_card)

        # 4. Section Switcher
        sec_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sec_bar.set_halign(Gtk.Align.START)
        self._sec_btns: dict[str, Gtk.Button] = {}
        for sid, slbl in (
            ("lighting", "Подсветка"),
            ("binds", "Бинды и слои"),
            ("macros", "Макросы"),
        ):
            sb = Gtk.Button(label=slbl)
            sb.add_css_class("eclipse-pill-btn")
            sb.connect("clicked", lambda _b, s=sid: self._switch_section(s))
            sec_bar.append(sb)
            self._sec_btns[sid] = sb
        self.append(sec_bar)

        # 5. Sub-tab Stack
        self._sec_stack = Gtk.Stack()
        self._sec_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._sec_stack.set_transition_duration(120)
        self._sec_stack.set_vhomogeneous(False)
        self._sec_stack.add_named(self._build_lighting_tab(), "lighting")
        self._sec_stack.add_named(self._build_binds_tab(), "binds")
        self._sec_stack.add_named(self._build_macros_tab(), "macros")
        self.append(self._sec_stack)
        self._switch_section("lighting")

    def _build_lighting_tab(self) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("eclipse-card")

        # Enable toggle + effect mode buttons
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        t = Gtk.Label(label="РЕЖИМЫ RGB-ПОДСВЕТКИ", xalign=0)
        t.add_css_class("eclipse-card-title")
        t.set_hexpand(True)
        hdr.append(t)

        en_lbl = Gtk.Label(label="Подсветка:")
        en_lbl.add_css_class("eclipse-metric-label")
        self._lt_enable_sw = Gtk.Switch()
        self._lt_enable_sw.set_active(True)
        self._lt_enable_sw.connect("notify::active", self._on_lt_enable_toggled)
        hdr.append(en_lbl)
        hdr.append(self._lt_enable_sw)

        self._side_lbl = Gtk.Label(label="Боковая:")
        self._side_lbl.add_css_class("eclipse-metric-label")
        self._side_sw = Gtk.Switch()
        self._side_sw.set_active(True)
        self._side_sw.connect("notify::active", self._on_side_toggled)
        self._side_lbl.set_visible(False)
        self._side_sw.set_visible(False)
        hdr.append(self._side_lbl)
        hdr.append(self._side_sw)
        card.append(hdr)

        modes_flow = Gtk.FlowBox()
        modes_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        modes_flow.set_max_children_per_line(9)
        modes_flow.set_min_children_per_line(3)
        modes_flow.set_column_spacing(6)
        modes_flow.set_row_spacing(6)
        self._effect_btns: dict[int, Gtk.Button] = {}
        for m in KBD_RGB_MODES:
            mb = Gtk.Button(label=m.label_ru)
            mb.add_css_class("eclipse-pill-btn")
            mb.connect("clicked", lambda _b, eid=m.effect_id: self._on_select_effect(eid))
            modes_flow.append(mb)
            self._effect_btns[m.effect_id] = mb
        card.append(modes_flow)

        # Colors row (FG + BG + rainbow + swatches)
        col_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        fg_lbl = Gtk.Label(label="Основной:")
        fg_lbl.add_css_class("eclipse-metric-label")
        self._fg_color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self._fg_color_btn.set_rgba(_rgba_from_hex("38BDF8"))
        self._fg_color_btn.connect("notify::rgba", self._on_fg_color_changed)

        bg_lbl = Gtk.Label(label="Фон:")
        bg_lbl.add_css_class("eclipse-metric-label")
        self._bg_color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self._bg_color_btn.set_rgba(_rgba_from_hex("000000"))
        self._bg_color_btn.connect("notify::rgba", self._on_bg_color_changed)

        self._rainbow_chk = Gtk.CheckButton(label="Радуга (мультиколор)")
        self._rainbow_chk.connect("toggled", self._on_rainbow_toggled)

        col_row.append(fg_lbl)
        col_row.append(self._fg_color_btn)
        col_row.append(bg_lbl)
        col_row.append(self._bg_color_btn)
        for sw_hex in _SWATCH_COLORS:
            sb = Gtk.Button()
            sb.add_css_class("eclipse-pill-btn")
            sb.set_tooltip_text(f"#{sw_hex}")
            dot = Gtk.DrawingArea()
            dot.set_size_request(14, 14)
            dot.set_draw_func(lambda _a, cr, w, h, hx=sw_hex: _draw_dot(_a, cr, w, h, hx))
            sb.set_child(dot)
            sb.connect("clicked", lambda _b, hx=sw_hex: self._on_pick_swatch(hx))
            col_row.append(sb)
        col_row.append(self._rainbow_chk)
        card.append(col_row)

        # Brightness, Speed, Direction
        params_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        br_lbl = Gtk.Label(label="Яркость:")
        br_lbl.add_css_class("eclipse-metric-label")
        params_row.append(br_lbl)
        self._br_btns: dict[int, Gtk.Button] = {}
        for bval, blbl in KBD_BRIGHTNESS_LABELS:
            bb = Gtk.Button(label=blbl)
            bb.add_css_class("eclipse-pill-btn")
            bb.connect("clicked", lambda _b, v=bval: self._on_select_brightness(v))
            params_row.append(bb)
            self._br_btns[bval] = bb

        sp_lbl = Gtk.Label(label="Скорость:")
        sp_lbl.add_css_class("eclipse-metric-label")
        params_row.append(sp_lbl)
        self._sp_btns: dict[int, Gtk.Button] = {}
        for sval, slbl in KBD_SPEED_LABELS:
            sb = Gtk.Button(label=slbl)
            sb.add_css_class("eclipse-pill-btn")
            sb.connect("clicked", lambda _b, v=sval: self._on_select_speed(v))
            params_row.append(sb)
            self._sp_btns[sval] = sb

        dir_lbl = Gtk.Label(label="Направление:")
        dir_lbl.add_css_class("eclipse-metric-label")
        self._dir_dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in KBD_DIRECTIONS])
        self._dir_dd.connect("notify::selected", self._on_direction_changed)
        params_row.append(dir_lbl)
        params_row.append(self._dir_dd)
        card.append(params_row)

        # Per-key RGB painting toolbar
        self._paint_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        paint_lbl = Gtk.Label(label="ПОКЛАВИШНАЯ ОКРАСКА:", xalign=0)
        paint_lbl.add_css_class("eclipse-section-label")
        self._paint_bar.append(paint_lbl)

        self._brush_color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self._brush_color_btn.set_rgba(_rgba_from_hex(self._paint_hex))
        self._brush_color_btn.connect("notify::rgba", self._on_brush_color_changed)
        self._paint_bar.append(self._brush_color_btn)

        for label, cb in (
            ("WASD + Стрелки", self._on_preset_wasd),
            ("Синий неон", self._on_preset_blue_neon),
            ("Залить всё", self._on_preset_fill_all),
            ("Очистить", self._on_preset_clear_keys),
        ):
            pb = Gtk.Button(label=label)
            pb.add_css_class("eclipse-pill-btn")
            pb.connect("clicked", cb)
            self._paint_bar.append(pb)
        card.append(self._paint_bar)

        # Aura Sync Row
        sync_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sync_lbl = Gtk.Label(
            label="Синхронизировать с подсветкой ноутбука Aura (кроме режима «По температуре»)",
            xalign=0,
            wrap=True,
        )
        sync_lbl.add_css_class("eclipse-subtitle")
        sync_lbl.set_hexpand(True)
        pull_btn = Gtk.Button(label="Подтянуть Aura")
        pull_btn.add_css_class("eclipse-pill-btn")
        pull_btn.connect("clicked", lambda _b: self._on_pull_aura_now())
        self._sync_sw = Gtk.Switch()
        self._sync_sw.set_valign(Gtk.Align.CENTER)
        self._sync_sw.set_active(self._sync_aura_enabled)
        self._sync_sw.connect("notify::active", self._on_sync_toggled)
        sync_row.append(sync_lbl)
        sync_row.append(pull_btn)
        sync_row.append(self._sync_sw)
        card.append(sync_row)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        fsp = Gtk.Box()
        fsp.set_hexpand(True)
        footer.append(fsp)
        apply_btn = Gtk.Button(label="Применить подсветку")
        apply_btn.add_css_class("eclipse-primary-btn")
        apply_btn.connect("clicked", lambda _b: self._on_apply_lighting())
        footer.append(apply_btn)
        card.append(footer)
        return card

    def _build_binds_tab(self) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("eclipse-card")

        # Layer & Game Mode bar
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._layer_btns: dict[int, Gtk.Button] = {}
        for lid, ltxt in ((KEYMAP_LAYER_DEFAULT, "Основной слой (Default)"), (KEYMAP_LAYER_FN1, "Слой FN1")):
            lb = Gtk.Button(label=ltxt)
            lb.add_css_class("eclipse-pill-btn")
            lb.connect("clicked", lambda _b, v=lid: self._on_select_layer(v))
            top.append(lb)
            self._layer_btns[lid] = lb

        win_lbl = Gtk.Label(label="Игровой режим (блок. Win):")
        win_lbl.add_css_class("eclipse-metric-label")
        self._win_lock_sw = Gtk.Switch()
        self._win_lock_sw.set_valign(Gtk.Align.CENTER)
        self._win_lock_sw.connect("notify::active", self._on_win_lock_toggled)

        sp = Gtk.Box()
        sp.set_hexpand(True)
        top.append(sp)
        top.append(win_lbl)
        top.append(self._win_lock_sw)

        clr_btn = Gtk.Button(label="Очистить слой")
        clr_btn.add_css_class("eclipse-pill-btn")
        clr_btn.connect("clicked", lambda _b: self._on_clear_layer())
        top.append(clr_btn)
        card.append(top)

        # Selected key editor
        ed = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ed_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._sel_key_lbl = Gtk.Label(label="Выбранная клавиша: A (слот 68)", xalign=0)
        self._sel_key_lbl.add_css_class("eclipse-card-title")
        self._sel_key_lbl.set_hexpand(True)
        ed_hdr.append(self._sel_key_lbl)
        ed.append(ed_hdr)

        kind_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        k_lbl = Gtk.Label(label="Действие:")
        k_lbl.add_css_class("eclipse-metric-label")
        self._bind_kind_dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in _BIND_KINDS])
        self._bind_kind_dd.connect("notify::selected", lambda _d, _p: self._update_bind_editor_visibility())
        kind_row.append(k_lbl)
        kind_row.append(self._bind_kind_dd)
        ed.append(kind_row)

        # Key / Combo controls
        self._bind_key_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._combo_mods_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._mod_chks: dict[int, Gtk.CheckButton] = {}
        for hid_m, m_lbl in ((0xE0, "Ctrl"), (0xE1, "Shift"), (0xE2, "Alt"), (0xE3, "Win")):
            chk = Gtk.CheckButton(label=m_lbl)
            self._combo_mods_box.append(chk)
            self._mod_chks[hid_m] = chk
        self._bind_key_row.append(self._combo_mods_box)

        self._bind_key_dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in HID_KEYS])
        self._bind_key_row.append(self._bind_key_dd)

        self._capture_btn = Gtk.Button(label="Захватить клавишу")
        self._capture_btn.add_css_class("eclipse-pill-btn")
        self._capture_btn.connect("clicked", self._on_toggle_capture)
        self._bind_key_row.append(self._capture_btn)
        ed.append(self._bind_key_row)

        # Macro bind controls
        self._bind_macro_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        m_lbl = Gtk.Label(label="Макрос:")
        m_lbl.add_css_class("eclipse-metric-label")
        self._bind_macro_dd = Gtk.DropDown.new_from_strings(["(нет макросов)"])
        self._bind_macro_rep_chk = Gtk.CheckButton(label="Циклический флаг")
        self._bind_macro_row.append(m_lbl)
        self._bind_macro_row.append(self._bind_macro_dd)
        self._bind_macro_row.append(self._bind_macro_rep_chk)
        ed.append(self._bind_macro_row)

        # Media bind controls
        self._bind_media_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        md_lbl = Gtk.Label(label="Функция:")
        md_lbl.add_css_class("eclipse-metric-label")
        self._bind_media_dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in MEDIA_ACTIONS])
        self._bind_media_row.append(md_lbl)
        self._bind_media_row.append(self._bind_media_dd)
        ed.append(self._bind_media_row)

        # Mouse bind controls
        self._bind_mouse_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ms_lbl = Gtk.Label(label="Действие мыши:")
        ms_lbl.add_css_class("eclipse-metric-label")
        self._bind_mouse_dd = Gtk.DropDown.new_from_strings([lbl for _, _, lbl in MOUSE_ACTIONS])
        self._bind_mouse_row.append(ms_lbl)
        self._bind_mouse_row.append(self._bind_mouse_dd)
        ed.append(self._bind_mouse_row)

        ed_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save_bind_btn = Gtk.Button(label="Назначить на клавишу")
        save_bind_btn.add_css_class("eclipse-primary-btn")
        save_bind_btn.connect("clicked", lambda _b: self._on_assign_bind())
        reset_key_btn = Gtk.Button(label="Сбросить клавишу")
        reset_key_btn.add_css_class("eclipse-pill-btn")
        reset_key_btn.connect("clicked", lambda _b: self._on_reset_selected_key())
        upload_binds_btn = Gtk.Button(label="Записать бинды в клавиатуру")
        upload_binds_btn.add_css_class("eclipse-pill-btn")
        upload_binds_btn.connect("clicked", lambda _b: self._on_upload_profile(include_lighting=False))
        ed_btns.append(save_bind_btn)
        ed_btns.append(reset_key_btn)
        ed_btns.append(upload_binds_btn)
        ed.append(ed_btns)
        card.append(ed)

        # Modified binds overview list
        list_hdr = Gtk.Label(label="ПЕРЕНАЗНАЧЕННЫЕ КЛАВИШИ В ТЕКУЩЕМ СЛОЕ", xalign=0)
        list_hdr.add_css_class("eclipse-section-label")
        card.append(list_hdr)
        self._binds_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.append(self._binds_list_box)
        return card

    def _build_macros_tab(self) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("eclipse-card")

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)

        # Left column: Macro list
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(230, -1)
        lt = Gtk.Label(label=f"МАКРОСЫ (до {MACRO_MAX_SLOTS} в памяти)", xalign=0)
        lt.add_css_class("eclipse-section-label")
        left.append(lt)

        self._macro_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        left.append(self._macro_list_box)

        m_btns = Gtk.FlowBox()
        m_btns.set_selection_mode(Gtk.SelectionMode.NONE)
        m_btns.set_max_children_per_line(3)
        m_btns.set_column_spacing(4)
        m_btns.set_row_spacing(4)
        for lbl, handler in (
            ("+", self._on_create_macro),
            ("Копия", self._on_duplicate_macro),
            ("Удалить", self._on_delete_macro),
            ("Импорт", self._on_import_macro),
            ("Экспорт", self._on_export_macro),
        ):
            b = Gtk.Button(label=lbl)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", handler)
            m_btns.append(b)
        left.append(m_btns)
        split.append(left)

        # Right column: Macro editor
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_hexpand(True)

        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        n_lbl = Gtk.Label(label="Название:")
        n_lbl.add_css_class("eclipse-metric-label")
        self._macro_name_entry = Gtk.Entry()
        self._macro_name_entry.set_hexpand(True)
        save_name_btn = Gtk.Button(label="Сохранить")
        save_name_btn.add_css_class("eclipse-pill-btn")
        save_name_btn.connect("clicked", lambda _b: self._on_save_macro_meta())
        name_row.append(n_lbl)
        name_row.append(self._macro_name_entry)
        name_row.append(save_name_btn)
        right.append(name_row)

        rep_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rm_lbl = Gtk.Label(label="Режим:")
        rm_lbl.add_css_class("eclipse-metric-label")
        self._macro_mode_dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in _REPEAT_MODES])
        self._macro_mode_dd.connect("notify::selected", lambda _d, _p: self._on_macro_mode_changed())
        rc_lbl = Gtk.Label(label="Повторы:")
        rc_lbl.add_css_class("eclipse-metric-label")
        self._macro_count_spin = Gtk.SpinButton.new_with_range(1, 255, 1)
        self._macro_count_spin.connect("value-changed", lambda _s: self._on_macro_count_changed())
        rep_row.append(rm_lbl)
        rep_row.append(self._macro_mode_dd)
        rep_row.append(rc_lbl)
        rep_row.append(self._macro_count_spin)
        right.append(rep_row)

        # Recorder toolbar
        rec_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._rec_btn = Gtk.Button(label="● Записать")
        self._rec_btn.add_css_class("eclipse-primary-btn")
        self._rec_btn.connect("clicked", self._on_toggle_record)
        self._fixed_delay_chk = Gtk.CheckButton(label="Фикс. задержка (мс):")
        self._fixed_delay_chk.connect("toggled", self._on_fixed_delay_toggled)
        self._fixed_delay_spin = Gtk.SpinButton.new_with_range(1, 5000, 5)
        self._fixed_delay_spin.set_value(25)
        self._fixed_delay_spin.connect("value-changed", self._on_fixed_ms_changed)
        clr_steps_btn = Gtk.Button(label="Очистить шаги")
        clr_steps_btn.add_css_class("eclipse-pill-btn")
        clr_steps_btn.connect("clicked", lambda _b: self._on_clear_macro_steps())
        rec_row.append(self._rec_btn)
        rec_row.append(self._fixed_delay_chk)
        rec_row.append(self._fixed_delay_spin)
        rec_row.append(clr_steps_btn)
        right.append(rec_row)

        # Manual step insert row
        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._add_step_key_dd = Gtk.DropDown.new_from_strings([lbl for _, lbl in HID_KEYS])
        self._add_step_dir_dd = Gtk.DropDown.new_from_strings(["Нажатие (↓)", "Отпускание (↑)", "Клик (↓+↑)"])
        self._add_step_delay_spin = Gtk.SpinButton.new_with_range(0, 65535, 5)
        self._add_step_delay_spin.set_value(25)
        add_step_btn = Gtk.Button(label="+ Шаг")
        add_step_btn.add_css_class("eclipse-pill-btn")
        add_step_btn.connect("clicked", lambda _b: self._on_add_macro_step())
        add_row.append(self._add_step_key_dd)
        add_row.append(self._add_step_dir_dd)
        add_row.append(self._add_step_delay_spin)
        add_row.append(add_step_btn)
        right.append(add_row)

        # Steps list inside scrollable box
        sc = Gtk.ScrolledWindow()
        sc.set_min_content_height(150)
        sc.set_max_content_height(260)
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._macro_steps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sc.set_child(self._macro_steps_box)
        right.append(sc)

        # Footer buttons
        m_foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        assign_m_btn = Gtk.Button(label="Назначить на выбранную клавишу")
        assign_m_btn.add_css_class("eclipse-pill-btn")
        assign_m_btn.connect("clicked", lambda _b: self._on_assign_macro_to_selected())
        upload_m_btn = Gtk.Button(label="Записать в клавиатуру")
        upload_m_btn.add_css_class("eclipse-primary-btn")
        upload_m_btn.connect("clicked", lambda _b: self._on_upload_profile())
        m_foot.append(assign_m_btn)
        m_foot.append(upload_m_btn)
        right.append(m_foot)

        split.append(right)
        card.append(split)
        return card

    # ------------------------------------------------------------------
    # Public hooks called by PeripheralsPage
    # ------------------------------------------------------------------

    def set_palette(self, tokens: dict[str, str]) -> None:
        self._kbd_widget.set_palette(tokens)

    def refresh(self) -> None:
        self._on_status("Чтение состояния клавиатуры ARDOR...")

        def _work():
            return self._service.read_state()

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка чтения клавиатуры: {res}")
                return
            self._apply_state_to_ui(res)
            if res.connected and res.online:
                fw = res.firmware_version or "неизвестна"
                self._on_status(f"Клавиатура готова (FW: {fw})")
            elif res.permission_denied:
                self._on_status(
                    f"Нет прав доступа к {res.device_path} — нажмите «Включить помощник без пароля (Polkit + udev)» в «Настройках»"
                )
            else:
                self._on_status("Клавиатура ARDOR (0416:b23c) не обнаружена")

        self._run_async(_work, _done)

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
            if st is not None:
                self._apply_state_to_ui(st)
            if ok:
                self._on_status(msg)

        self._run_async(_work, _done)

    # ------------------------------------------------------------------
    # State -> UI Sync
    # ------------------------------------------------------------------

    def _switch_section(self, section: str) -> None:
        self._active_section = section
        self._sec_stack.set_visible_child_name(section)
        for sid, btn in self._sec_btns.items():
            btn.add_css_class("active") if sid == section else btn.remove_css_class("active")
        self._kbd_widget.set_show_selection(section != "lighting")
        self._sync_paint_mode()

    def _sync_paint_mode(self) -> None:
        prof = self._active_profile()
        self._paint_mode = (self._active_section == "lighting" and prof.lighting.effect_id == 10)
        self._kbd_widget.set_paint_mode(self._paint_mode)
        self._paint_bar.set_visible(prof.lighting.effect_id == 10)

    def _apply_state_to_ui(self, state: KeyboardState) -> None:
        self._state = clone_keyboard_state(state)
        prof = self._active_profile()
        self._updating_ui = True
        try:
            # Connection & FW badges
            self._title_lbl.set_text(state.device_name)
            if not state.connected:
                self._conn_badge.set_text("Не подключена")
                self._conn_badge.remove_css_class("eclipse-badge-accent")
                self._fw_badge.set_text("FW: --")
                self._sub_lbl.set_text("Подключите клавиатуру ARDOR Immortality mini по USB")
            elif state.permission_denied:
                self._conn_badge.set_text("Нет прав hidraw")
                self._conn_badge.remove_css_class("eclipse-badge-accent")
                self._fw_badge.set_text("FW: --")
                self._sub_lbl.set_text(
                    f"Найдена ({state.vid_pid} · {state.device_path}), но нет прав R/W. "
                    "Нажмите «Включить помощник без пароля (Polkit + udev)» во вкладке «Настройки»."
                )
            else:
                self._conn_badge.set_text("USB · Онлайн")
                self._conn_badge.add_css_class("eclipse-badge-accent")
                fw_txt = state.firmware_version or "--"
                self._fw_badge.set_text(f"FW: {fw_txt}")
                extra = f" · SN: {state.serial_number}" if state.serial_number else ""
                modes_info = f" · Эффектов: {len(state.supported_effects)}" if state.supported_effects else ""
                self._sub_lbl.set_text(f"VID:PID {state.vid_pid} · {state.device_path}{extra}{modes_info}")

            for lid, btn in self._layout_btns.items():
                btn.add_css_class("active") if lid == prof.layout else btn.remove_css_class("active")

            # Profile dropdown
            names = [p.name for p in state.profiles] or ["Основной"]
            self._profile_dd.set_model(Gtk.StringList.new(names))
            sel_idx = next((i for i, p in enumerate(state.profiles) if p.profile_id == prof.profile_id), 0)
            self._profile_dd.set_selected(sel_idx)

            # Lighting controls
            lt = prof.lighting
            self._lt_enable_sw.set_active(lt.enabled)
            self._side_lbl.set_visible(state.has_side_light)
            self._side_sw.set_visible(state.has_side_light)
            self._side_sw.set_active(lt.side_enabled)
            supported = set(state.supported_effects) if state.supported_effects else None
            for eid, btn in self._effect_btns.items():
                btn.add_css_class("active") if eid == lt.effect_id else btn.remove_css_class("active")
                if supported is not None and eid != 10 and eid not in supported:
                    btn.set_tooltip_text("Прошивка не вернула этот режим в 0x0A (можно попробовать)")
                else:
                    btn.set_tooltip_text("")
            self._fg_color_btn.set_rgba(_rgba_from_hex(lt.fg_hex))
            self._bg_color_btn.set_rgba(_rgba_from_hex(lt.bg_hex))
            self._rainbow_chk.set_active(lt.full_color)
            for bval, btn in self._br_btns.items():
                btn.add_css_class("active") if bval == lt.brightness else btn.remove_css_class("active")
            for sval, btn in self._sp_btns.items():
                btn.add_css_class("active") if sval == lt.speed else btn.remove_css_class("active")
            self._dir_dd.set_selected(max(0, min(len(KBD_DIRECTIONS) - 1, lt.direction)))

            mode_info = KBD_RGB_MODE_MAP.get(lt.effect_id)
            if mode_info is not None:
                self._fg_color_btn.set_sensitive(mode_info.supports_color)
                self._bg_color_btn.set_sensitive(mode_info.supports_bg)
                self._dir_dd.set_sensitive(mode_info.supports_direction)
                self._rainbow_chk.set_sensitive(mode_info.supports_rainbow)

            self._sync_paint_mode()

            # Layers & Win-lock
            for lid, btn in self._layer_btns.items():
                btn.add_css_class("active") if lid == self._active_layer else btn.remove_css_class("active")
            self._win_lock_sw.set_active(prof.win_lock)

            # Macro dropdown inside binds tab
            m_names = [m.name for m in state.macros] if state.macros else ["(нет макросов)"]
            self._bind_macro_dd.set_model(Gtk.StringList.new(m_names))
            self._bind_macro_dd.set_sensitive(bool(state.macros))

            # Ensure selected slot exists in current layout
            slot_map = get_layout_slot_map(prof.layout)
            if self._selected_slot not in slot_map:
                self._selected_slot = next(iter(slot_map.keys()), 22)
            self._kbd_widget.set_selected_slot(self._selected_slot)

            # Refresh keyboard canvas + bind editor + macros
            self._refresh_keyboard_canvas()
            self._load_selected_key_into_editor()
            self._rebuild_binds_list()
            self._rebuild_macro_list()
            self._load_selected_macro_into_editor()
        finally:
            self._updating_ui = False

    def _refresh_keyboard_canvas(self) -> None:
        prof = self._active_profile()
        layer = prof.fn1_layer if self._active_layer == KEYMAP_LAYER_FN1 else prof.default_layer
        self._kbd_widget.update_state(
            layout=prof.layout,
            lighting=prof.lighting,
            layer_binds=layer,
            macros=self._state.macros,
            win_lock=prof.win_lock,
            is_fn1_layer=(self._active_layer == KEYMAP_LAYER_FN1),
            online=self._state.connected and self._state.online,
        )

    def _load_selected_key_into_editor(self) -> None:
        prof = self._active_profile()
        slot_map = get_layout_slot_map(prof.layout)
        kdef = slot_map.get(self._selected_slot)
        klabel = kdef.label if kdef else f"#{self._selected_slot}"
        self._sel_key_lbl.set_text(f"Выбранная клавиша: {klabel} (слот {self._selected_slot})")

        layer = prof.fn1_layer if self._active_layer == KEYMAP_LAYER_FN1 else prof.default_layer
        bind = layer.get(self._selected_slot)
        kind = bind.kind if bind is not None else "default"
        k_idx = next((i for i, (k, _) in enumerate(_BIND_KINDS) if k == kind), 0)
        self._bind_kind_dd.set_selected(k_idx)

        for chk in self._mod_chks.values():
            chk.set_active(False)
        if bind is not None and bind.kind == "key" and bind.codes:
            self._select_hid_in_dropdown(self._bind_key_dd, bind.codes[0])
        elif bind is not None and bind.kind == "combo":
            for c in bind.codes:
                if c in self._mod_chks:
                    self._mod_chks[c].set_active(True)
                elif c:
                    self._select_hid_in_dropdown(self._bind_key_dd, c)
        elif kdef is not None and kdef.hid_code > 0:
            self._select_hid_in_dropdown(self._bind_key_dd, kdef.hid_code)

        if bind is not None and bind.kind == "media":
            midx = next((i for i, (mc, _) in enumerate(MEDIA_ACTIONS) if mc == bind.media_code), 0)
            self._bind_media_dd.set_selected(midx)
        if bind is not None and bind.kind == "mouse":
            msidx = next(
                (i for i, (scr, mc, _) in enumerate(MOUSE_ACTIONS) if scr == bind.mouse_is_scroll and mc == bind.mouse_code),
                0,
            )
            self._bind_mouse_dd.set_selected(msidx)
        if bind is not None and bind.kind == "macro":
            mac_idx = next((i for i, m in enumerate(self._state.macros) if m.macro_id == bind.macro_id), 0)
            self._bind_macro_dd.set_selected(mac_idx)
            self._bind_macro_rep_chk.set_active(bind.macro_repeat_flag != 0)

        self._update_bind_editor_visibility()

    def _update_bind_editor_visibility(self) -> None:
        idx = self._bind_kind_dd.get_selected()
        kind = _BIND_KINDS[idx][0] if 0 <= idx < len(_BIND_KINDS) else "default"
        self._bind_key_row.set_visible(kind in ("key", "combo"))
        self._combo_mods_box.set_visible(kind == "combo")
        self._bind_macro_row.set_visible(kind == "macro")
        self._bind_media_row.set_visible(kind == "media")
        self._bind_mouse_row.set_visible(kind == "mouse")

    @staticmethod
    def _select_hid_in_dropdown(dd: Gtk.DropDown, hid_code: int) -> None:
        idx = next((i for i, (code, _) in enumerate(HID_KEYS) if code == hid_code), 0)
        dd.set_selected(idx)

    def _rebuild_binds_list(self) -> None:
        while (child := self._binds_list_box.get_first_child()) is not None:
            self._binds_list_box.remove(child)
        prof = self._active_profile()
        slot_map = get_layout_slot_map(prof.layout)
        layer = prof.fn1_layer if self._active_layer == KEYMAP_LAYER_FN1 else prof.default_layer
        macros_by_id = {m.macro_id: m for m in self._state.macros}
        if not layer:
            empty = Gtk.Label(label="В этом слое нет пользовательских переназначений", xalign=0)
            empty.add_css_class("eclipse-subtitle")
            self._binds_list_box.append(empty)
            return
        for slot in sorted(layer.keys()):
            bind = layer[slot]
            kdef = slot_map.get(slot)
            klabel = kdef.label if kdef else f"#{slot}"
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=f"{klabel} (слот {slot}) → {describe_key_bind(bind, macros_by_id)}", xalign=0)
            lbl.add_css_class("eclipse-metric-label")
            lbl.set_hexpand(True)
            sel_btn = Gtk.Button(label="Выбрать")
            sel_btn.add_css_class("eclipse-pill-btn")
            sel_btn.connect("clicked", lambda _b, s=slot: self._focus_slot(s))
            del_btn = Gtk.Button(label="✕")
            del_btn.add_css_class("eclipse-pill-btn")
            del_btn.connect("clicked", lambda _b, s=slot: self._on_reset_slot(s))
            row.append(lbl)
            row.append(sel_btn)
            row.append(del_btn)
            self._binds_list_box.append(row)

    def _rebuild_macro_list(self) -> None:
        while (child := self._macro_list_box.get_first_child()) is not None:
            self._macro_list_box.remove(child)
        if not self._state.macros:
            lbl = Gtk.Label(label="Нет макросов — нажмите «+»", xalign=0)
            lbl.add_css_class("eclipse-subtitle")
            self._macro_list_box.append(lbl)
            return
        if not any(m.macro_id == self._selected_macro_id for m in self._state.macros):
            self._selected_macro_id = self._state.macros[0].macro_id
        for m in self._state.macros:
            btn = Gtk.Button(label=f"{m.name} ({len(m.steps)})")
            btn.add_css_class("eclipse-pill-btn")
            if m.macro_id == self._selected_macro_id:
                btn.add_css_class("active")
            btn.connect("clicked", lambda _b, mid=m.macro_id: self._on_select_macro(mid))
            self._macro_list_box.append(btn)

    def _load_selected_macro_into_editor(self) -> None:
        macro = self._selected_macro()
        has_m = macro is not None
        self._macro_name_entry.set_sensitive(has_m)
        self._macro_mode_dd.set_sensitive(has_m)
        self._macro_count_spin.set_sensitive(has_m and (macro.repeat_mode == 0 if macro else False))
        self._rec_btn.set_sensitive(has_m)
        if macro is None:
            self._macro_name_entry.set_text("")
        else:
            self._macro_name_entry.set_text(macro.name)
            self._macro_mode_dd.set_selected(max(0, min(2, macro.repeat_mode)))
            self._macro_count_spin.set_value(max(1, min(255, macro.repeat_count)))
        self._rebuild_macro_steps_ui()

    def _rebuild_macro_steps_ui(self) -> None:
        while (child := self._macro_steps_box.get_first_child()) is not None:
            self._macro_steps_box.remove(child)
        macro = self._selected_macro()
        if macro is None or not macro.steps:
            lbl = Gtk.Label(label="Шаги не добавлены — нажмите «● Записать» или «+ Шаг»", xalign=0)
            lbl.add_css_class("eclipse-subtitle")
            self._macro_steps_box.append(lbl)
            return
        for idx, step in enumerate(macro.steps):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            arrow = "↓" if step.is_down else "↑"
            kname = step.key_name or HID_CODE_TO_NAME.get(step.hid_code, f"0x{step.hid_code:02X}")
            lbl = Gtk.Label(label=f"#{idx + 1}  {arrow} {kname}", xalign=0)
            lbl.add_css_class("eclipse-metric-label")
            lbl.set_hexpand(True)

            delay_spin = Gtk.SpinButton.new_with_range(0, 65535, 5)
            delay_spin.set_value(step.delay_ms)
            delay_spin.set_tooltip_text("Задержка (мс)")
            delay_spin.connect("value-changed", lambda s, i=idx: self._on_step_delay_changed(i, int(s.get_value())))

            up_b = Gtk.Button(label="▲")
            up_b.add_css_class("eclipse-pill-btn")
            up_b.set_sensitive(idx > 0)
            up_b.connect("clicked", lambda _b, i=idx: self._on_move_step(i, -1))

            dn_b = Gtk.Button(label="▼")
            dn_b.add_css_class("eclipse-pill-btn")
            dn_b.set_sensitive(idx < len(macro.steps) - 1)
            dn_b.connect("clicked", lambda _b, i=idx: self._on_move_step(i, 1))

            del_b = Gtk.Button(label="✕")
            del_b.add_css_class("eclipse-pill-btn")
            del_b.connect("clicked", lambda _b, i=idx: self._on_delete_step(i))

            row.append(lbl)
            row.append(delay_spin)
            row.append(up_b)
            row.append(dn_b)
            row.append(del_b)
            self._macro_steps_box.append(row)

    # ------------------------------------------------------------------
    # Handlers: Status, Layout, Profiles
    # ------------------------------------------------------------------

    def _on_set_layout(self, layout: str) -> None:
        st = self._service.set_layout(layout)
        self._apply_state_to_ui(st)
        self._on_status(f"Раскладка переключена: {'61 кл. (60%)' if layout == '61' else '68 кл. (65%)'}")

    def _on_profile_selected(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._updating_ui:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._state.profiles):
            st = self._service.select_profile(self._state.profiles[idx].profile_id)
            self._apply_state_to_ui(st)
            self._on_status(f"Активный профиль: {self._active_profile().name}")

    def _prompt_text(self, title: str, initial: str, on_accept: Callable[[str], None]) -> None:
        win = Gtk.Window(title=title, transient_for=self.get_root() if isinstance(self.get_root(), Gtk.Window) else None, modal=True)
        win.set_default_size(340, 120)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(14)
        box.set_margin_bottom(14)
        box.set_margin_start(14)
        box.set_margin_end(14)
        entry = Gtk.Entry()
        entry.set_text(initial)
        box.append(entry)
        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)
        cancel = Gtk.Button(label="Отмена")
        cancel.connect("clicked", lambda _b: win.destroy())
        ok_b = Gtk.Button(label="ОК")
        ok_b.add_css_class("eclipse-primary-btn")

        def _submit(_w=None) -> None:
            txt = entry.get_text().strip()
            win.destroy()
            if txt:
                on_accept(txt)

        ok_b.connect("clicked", _submit)
        entry.connect("activate", _submit)
        btns.append(cancel)
        btns.append(ok_b)
        box.append(btns)
        win.set_child(box)
        win.present()

    def _on_create_profile(self, _btn: Gtk.Button) -> None:
        self._prompt_text("Новый профиль", f"Профиль {len(self._state.profiles) + 1}", self._do_create_profile)

    def _do_create_profile(self, name: str) -> None:
        self._service.create_profile(name)
        self._apply_state_to_ui(self._service.get_state())
        self._on_status(f"Создан профиль «{name}»")

    def _on_rename_profile(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        self._prompt_text("Переименовать профиль", prof.name, lambda n: self._do_rename_profile(prof.profile_id, n))

    def _do_rename_profile(self, pid: str, name: str) -> None:
        st = self._service.rename_profile(pid, name)
        self._apply_state_to_ui(st)
        self._on_status(f"Профиль переименован в «{name}»")

    def _on_duplicate_profile(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        self._service.duplicate_profile(prof.profile_id)
        self._apply_state_to_ui(self._service.get_state())
        self._on_status(f"Создана копия профиля «{prof.name}»")

    def _on_delete_profile(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        ok, msg, st = self._service.delete_profile(prof.profile_id)
        self._apply_state_to_ui(st)
        self._on_status(msg if ok else f"Внимание: {msg}")

    def _on_export_profile(self, _btn: Gtk.Button) -> None:
        txt = self._service.export_profile_json()
        self._save_json_dialog("Экспорт профиля ARDOR", f"{self._active_profile().name}.json", txt)

    def _on_import_profile(self, _btn: Gtk.Button) -> None:
        def _loaded(txt: str) -> None:
            ok, msg, st = self._service.import_profile_json(txt)
            self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._open_json_dialog("Импорт профиля ARDOR", _loaded)

    def _on_upload_profile(self, include_lighting: bool = True) -> None:
        self._on_status("Запись профиля (0x18 + 0x19) в память клавиатуры...")

        def _work():
            return self._service.download_onboard_profile(include_lighting=include_lighting, include_macros=True)

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка записи: {res}")
                return
            ok, msg, st = res
            self._apply_state_to_ui(st)
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _confirm_factory_reset(self) -> None:
        dlg = Gtk.AlertDialog()
        dlg.set_message("Сбросить клавиатуру к заводским настройкам?")
        dlg.set_detail("Команда 0x14 очистит встроенные профили, макросы и подсветку в памяти клавиатуры.")
        dlg.set_buttons(["Отмена", "Сбросить"])
        dlg.set_default_button(0)
        dlg.set_cancel_button(0)
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None

        def _cb(dialog: Gtk.AlertDialog, res: Gio.AsyncResult) -> None:
            try:
                choice = dialog.choose_finish(res)
            except Exception:
                return
            if choice == 1:
                self._on_status("Отправка заводского сброса (0x14)...")
                self._run_async(
                    self._service.factory_reset,
                    lambda r: self._on_status(r[1] if not isinstance(r, Exception) and r[0] else f"Ошибка: {r}"),
                )

        dlg.choose(parent, None, _cb)

    def _save_json_dialog(self, title: str, default_name: str, content: str) -> None:
        dlg = Gtk.FileDialog(title=title)
        dlg.set_initial_name(default_name)
        parent = self.get_root() if isinstance(self.get_root(), Gtk.Window) else None

        def _cb(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                f = dialog.save_finish(res)
            except Exception:
                return
            path = f.get_path()
            if path:
                try:
                    Path(path).write_text(content, encoding="utf-8")
                    self._on_status(f"Сохранено: {path}")
                except OSError as exc:
                    self._on_status(f"Ошибка сохранения: {exc}")

        dlg.save(parent, None, _cb)

    def _open_json_dialog(self, title: str, on_text: Callable[[str], None]) -> None:
        dlg = Gtk.FileDialog(title=title)
        parent = self.get_root() if isinstance(self.get_root(), Gtk.Window) else None

        def _cb(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                f = dialog.open_finish(res)
            except Exception:
                return
            path = f.get_path()
            if path:
                try:
                    on_text(Path(path).read_text(encoding="utf-8"))
                except OSError as exc:
                    self._on_status(f"Ошибка чтения: {exc}")

        dlg.open(parent, None, _cb)

    # ------------------------------------------------------------------
    # Handlers: Lighting & Per-key painting
    # ------------------------------------------------------------------

    def _save_local_lighting(self) -> None:
        prof = self._active_profile()
        self._service.update_lighting_local(prof.lighting)
        self._refresh_keyboard_canvas()

    def _on_lt_enable_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        self._active_profile().lighting.enabled = sw.get_active()
        self._save_local_lighting()

    def _on_side_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        self._active_profile().lighting.side_enabled = sw.get_active()
        self._save_local_lighting()

    def _on_select_effect(self, effect_id: int) -> None:
        prof = self._active_profile()
        prof.lighting.effect_id = effect_id
        self._save_local_lighting()
        self._apply_state_to_ui(self._service.get_state())

    def _on_fg_color_changed(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._updating_ui:
            return
        self._active_profile().lighting.fg_hex = _hex_from_rgba(btn.get_rgba())
        self._save_local_lighting()

    def _on_bg_color_changed(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._updating_ui:
            return
        self._active_profile().lighting.bg_hex = _hex_from_rgba(btn.get_rgba())
        self._save_local_lighting()

    def _on_pick_swatch(self, hx: str) -> None:
        prof = self._active_profile()
        if prof.lighting.effect_id == 10:
            self._paint_hex = hx
            self._brush_color_btn.set_rgba(_rgba_from_hex(hx))
        else:
            prof.lighting.fg_hex = hx
            self._fg_color_btn.set_rgba(_rgba_from_hex(hx))
            self._save_local_lighting()

    def _on_rainbow_toggled(self, chk: Gtk.CheckButton) -> None:
        if self._updating_ui:
            return
        self._active_profile().lighting.full_color = chk.get_active()
        self._save_local_lighting()

    def _on_select_brightness(self, val: int) -> None:
        self._active_profile().lighting.brightness = val
        for bval, btn in self._br_btns.items():
            btn.add_css_class("active") if bval == val else btn.remove_css_class("active")
        self._save_local_lighting()

    def _on_select_speed(self, val: int) -> None:
        self._active_profile().lighting.speed = val
        for sval, btn in self._sp_btns.items():
            btn.add_css_class("active") if sval == val else btn.remove_css_class("active")
        self._save_local_lighting()

    def _on_direction_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._updating_ui:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(KBD_DIRECTIONS):
            self._active_profile().lighting.direction = KBD_DIRECTIONS[idx][0]
            self._save_local_lighting()

    def _on_brush_color_changed(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        self._paint_hex = _hex_from_rgba(btn.get_rgba())

    def _on_widget_key_painted(self, key: KeyDef) -> None:
        prof = self._active_profile()
        prof.lighting.per_key_colors[key.slot] = self._paint_hex
        self._service.update_lighting_local(prof.lighting)
        self._refresh_keyboard_canvas()

    def _on_preset_wasd(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        colors = {k.slot: "0D223A" for k in get_layout_keys(prof.layout)}
        for slot in (46, 68, 69, 70, 102, 123, 124, 125):  # W A S D + Arrows
            if slot in colors:
                colors[slot] = "38BDF8"
        prof.lighting.per_key_colors = colors
        self._save_local_lighting()

    def _on_preset_blue_neon(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        colors: dict[int, str] = {}
        for k in get_layout_keys(prof.layout):
            if k.x < 4.5:
                colors[k.slot] = "0EA5E9"
            elif k.x < 10.5:
                colors[k.slot] = "38BDF8"
            else:
                colors[k.slot] = "1D4ED8"
        prof.lighting.per_key_colors = colors
        self._save_local_lighting()

    def _on_preset_fill_all(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        hx = _hex_from_rgba(self._brush_color_btn.get_rgba())
        prof.lighting.per_key_colors = {k.slot: hx for k in get_layout_keys(prof.layout)}
        self._save_local_lighting()

    def _on_preset_clear_keys(self, _btn: Gtk.Button) -> None:
        prof = self._active_profile()
        prof.lighting.per_key_colors = {}
        self._save_local_lighting()

    def _on_apply_lighting(self) -> None:
        prof = self._active_profile()
        lt = KeyboardLighting.from_dict(prof.lighting.to_dict())
        self._on_status("Применение подсветки клавиатуры...")

        def _work():
            return self._service.apply_lighting(lt)

        def _done(res) -> None:
            if isinstance(res, Exception):
                self._on_status(f"Ошибка: {res}")
                return
            ok, msg, st = res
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

    # ------------------------------------------------------------------
    # Handlers: Binds & Layers
    # ------------------------------------------------------------------

    def _on_widget_key_selected(self, key: KeyDef) -> None:
        self._selected_slot = key.slot
        self._load_selected_key_into_editor()

    def _focus_slot(self, slot: int) -> None:
        self._selected_slot = slot
        self._kbd_widget.set_selected_slot(slot)
        self._load_selected_key_into_editor()

    def _on_select_layer(self, layer_id: int) -> None:
        self._active_layer = layer_id
        for lid, btn in self._layer_btns.items():
            btn.add_css_class("active") if lid == layer_id else btn.remove_css_class("active")
        self._refresh_keyboard_canvas()
        self._load_selected_key_into_editor()
        self._rebuild_binds_list()

    def _on_win_lock_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        locked = sw.get_active()
        self._active_profile().win_lock = locked
        self._refresh_keyboard_canvas()
        self._run_async(
            lambda: self._service.set_win_lock(locked, apply_now=self._state.connected and self._state.online),
            lambda r: self._on_status(r[1] if not isinstance(r, Exception) else f"Ошибка: {r}"),
        )

    def _on_toggle_capture(self, btn: Gtk.Button) -> None:
        self._capturing_bind_key = not self._capturing_bind_key
        if self._capturing_bind_key:
            btn.set_label("Нажмите клавишу...")
            btn.add_css_class("active")
            self._on_status("Нажмите любую клавишу на клавиатуре для захвата...")
        else:
            btn.set_label("Захватить клавишу")
            btn.remove_css_class("active")

    def _on_assign_bind(self) -> None:
        idx = self._bind_kind_dd.get_selected()
        kind = _BIND_KINDS[idx][0] if 0 <= idx < len(_BIND_KINDS) else "default"
        bind = KeyBind(kind=kind)

        if kind == "key":
            ki = self._bind_key_dd.get_selected()
            code = HID_KEYS[ki][0] if 0 <= ki < len(HID_KEYS) else 0x04
            bind.codes = [code]
        elif kind == "combo":
            mods = [m for m, chk in self._mod_chks.items() if chk.get_active()]
            ki = self._bind_key_dd.get_selected()
            code = HID_KEYS[ki][0] if 0 <= ki < len(HID_KEYS) else 0
            codes = mods[:2] + ([code] if code and code not in mods else [])
            if not codes:
                self._on_status("Выберите хотя бы один модификатор или клавишу для комбинации")
                return
            bind.codes = codes[:3]
        elif kind == "macro":
            if not self._state.macros:
                self._on_status("Сначала создайте макрос во вкладке «Макросы»")
                return
            mi = self._bind_macro_dd.get_selected()
            if 0 <= mi < len(self._state.macros):
                mac = self._state.macros[mi]
                bind.macro_id = mac.macro_id
                bind.macro_repeat_flag = 1 if self._bind_macro_rep_chk.get_active() else 0
                bind.label = mac.name
        elif kind == "media":
            mi = self._bind_media_dd.get_selected()
            bind.media_code = MEDIA_ACTIONS[mi][0] if 0 <= mi < len(MEDIA_ACTIONS) else 0x10
        elif kind == "mouse":
            msi = self._bind_mouse_dd.get_selected()
            scr, mc, _ = MOUSE_ACTIONS[msi] if 0 <= msi < len(MOUSE_ACTIONS) else (False, 0x01, "")
            bind.mouse_is_scroll = scr
            bind.mouse_code = mc

        st = self._service.set_key_bind(self._active_layer, self._selected_slot, bind)
        self._apply_state_to_ui(st)
        self._on_status("Бинд сохранён в профиль — нажмите «Записать в клавиатуру» для применения")

    def _on_reset_selected_key(self) -> None:
        self._on_reset_slot(self._selected_slot)

    def _on_reset_slot(self, slot: int) -> None:
        st = self._service.set_key_bind(self._active_layer, slot, KeyBind(kind="default"))
        self._apply_state_to_ui(st)
        self._on_status("Клавиша сброшена к заводскому значению")

    def _on_clear_layer(self) -> None:
        st = self._service.clear_layer(self._active_layer, keep_fn_keys=True)
        self._apply_state_to_ui(st)
        self._on_status("Слой очищен (клавиши Fn/FN1 сохранены)")

    # ------------------------------------------------------------------
    # Handlers: Macros
    # ------------------------------------------------------------------

    def _on_select_macro(self, macro_id: str) -> None:
        if self._recording_macro:
            self._stop_recording()
        self._selected_macro_id = macro_id
        self._rebuild_macro_list()
        self._load_selected_macro_into_editor()

    def _on_create_macro(self, _btn: Gtk.Button) -> None:
        mac = self._service.create_macro(f"Макрос {len(self._state.macros) + 1}")
        self._selected_macro_id = mac.macro_id
        self._apply_state_to_ui(self._service.get_state())
        self._on_status(f"Создан макрос «{mac.name}»")

    def _on_duplicate_macro(self, _btn: Gtk.Button) -> None:
        if not self._selected_macro_id:
            return
        copy = self._service.duplicate_macro(self._selected_macro_id)
        if copy is not None:
            self._selected_macro_id = copy.macro_id
            self._apply_state_to_ui(self._service.get_state())
            self._on_status(f"Создана копия «{copy.name}»")

    def _on_delete_macro(self, _btn: Gtk.Button) -> None:
        if not self._selected_macro_id:
            return
        if self._recording_macro:
            self._stop_recording()
        st = self._service.delete_macro(self._selected_macro_id)
        self._selected_macro_id = st.macros[0].macro_id if st.macros else None
        self._apply_state_to_ui(st)
        self._on_status("Макрос удалён")

    def _on_export_macro(self, _btn: Gtk.Button) -> None:
        mac = self._selected_macro()
        if mac is None:
            return
        txt = self._service.export_macro_json(mac.macro_id)
        if txt:
            self._save_json_dialog("Экспорт макроса ARDOR", f"{mac.name}.json", txt)

    def _on_import_macro(self, _btn: Gtk.Button) -> None:
        def _loaded(txt: str) -> None:
            ok, msg, mac = self._service.import_macro_json(txt)
            if ok and mac is not None:
                self._selected_macro_id = mac.macro_id
            self._apply_state_to_ui(self._service.get_state())
            self._on_status(msg if ok else f"Ошибка: {msg}")

        self._open_json_dialog("Импорт макроса ARDOR", _loaded)

    def _persist_selected_macro(self) -> None:
        mac = self._selected_macro()
        if mac is not None:
            self._service.save_macro(clone_macro(mac))
            self._rebuild_macro_list()

    def _on_save_macro_meta(self) -> None:
        mac = self._selected_macro()
        if mac is None:
            return
        name = self._macro_name_entry.get_text().strip()
        if not name:
            self._on_status("Название макроса не может быть пустым")
            return
        mac.name = name
        self._persist_selected_macro()
        self._apply_state_to_ui(self._service.get_state())
        self._on_status(f"Макрос «{name}» сохранён")

    def _on_macro_mode_changed(self) -> None:
        if self._updating_ui:
            return
        mac = self._selected_macro()
        if mac is None:
            return
        idx = self._macro_mode_dd.get_selected()
        mac.repeat_mode = idx if 0 <= idx <= 2 else 0
        self._macro_count_spin.set_sensitive(mac.repeat_mode == 0)
        self._persist_selected_macro()

    def _on_macro_count_changed(self) -> None:
        if self._updating_ui:
            return
        mac = self._selected_macro()
        if mac is None:
            return
        mac.repeat_count = int(self._macro_count_spin.get_value())
        self._persist_selected_macro()

    def _on_toggle_record(self, _btn: Gtk.Button) -> None:
        if self._recording_macro:
            self._stop_recording()
        else:
            if self._selected_macro() is None:
                self._on_status("Сначала создайте макрос")
                return
            self._recording_macro = True
            self._last_record_ts = time.monotonic()
            self._rec_btn.set_label("■ Стоп")
            self._on_status("Идёт запись макроса — нажимайте клавиши, затем «■ Стоп»")

    def _stop_recording(self) -> None:
        self._recording_macro = False
        self._rec_btn.set_label("● Записать")
        self._persist_selected_macro()
        self._on_status("Запись макроса остановлена и сохранена")

    def _on_fixed_delay_toggled(self, chk: Gtk.CheckButton) -> None:
        self._record_fixed_delay = chk.get_active()

    def _on_fixed_ms_changed(self, spin: Gtk.SpinButton) -> None:
        self._record_fixed_ms = int(spin.get_value())

    def _on_clear_macro_steps(self) -> None:
        mac = self._selected_macro()
        if mac is None:
            return
        mac.steps = []
        self._persist_selected_macro()
        self._rebuild_macro_steps_ui()

    def _on_add_macro_step(self) -> None:
        mac = self._selected_macro()
        if mac is None:
            self._on_status("Сначала создайте макрос")
            return
        ki = self._add_step_key_dd.get_selected()
        code, kname = HID_KEYS[ki] if 0 <= ki < len(HID_KEYS) else (0x04, "A")
        dir_idx = self._add_step_dir_dd.get_selected()
        delay = int(self._add_step_delay_spin.get_value())

        if dir_idx == 2 and len(mac.steps) + 2 <= MACRO_MAX_STEPS:
            mac.steps.append(MacroStep(hid_code=code, is_down=True, delay_ms=delay, key_name=kname))
            mac.steps.append(MacroStep(hid_code=code, is_down=False, delay_ms=delay, key_name=kname))
        elif len(mac.steps) < MACRO_MAX_STEPS:
            mac.steps.append(MacroStep(hid_code=code, is_down=(dir_idx == 0), delay_ms=delay, key_name=kname))
        self._persist_selected_macro()
        self._rebuild_macro_steps_ui()

    def _on_step_delay_changed(self, idx: int, ms: int) -> None:
        mac = self._selected_macro()
        if mac is not None and 0 <= idx < len(mac.steps):
            mac.steps[idx].delay_ms = max(0, min(65535, ms))
            self._service.save_macro(clone_macro(mac))

    def _on_move_step(self, idx: int, delta: int) -> None:
        mac = self._selected_macro()
        if mac is None:
            return
        new_idx = idx + delta
        if 0 <= new_idx < len(mac.steps):
            mac.steps[idx], mac.steps[new_idx] = mac.steps[new_idx], mac.steps[idx]
            self._persist_selected_macro()
            self._rebuild_macro_steps_ui()

    def _on_delete_step(self, idx: int) -> None:
        mac = self._selected_macro()
        if mac is not None and 0 <= idx < len(mac.steps):
            mac.steps.pop(idx)
            self._persist_selected_macro()
            self._rebuild_macro_steps_ui()

    def _on_assign_macro_to_selected(self) -> None:
        mac = self._selected_macro()
        if mac is None:
            self._on_status("Сначала выберите или создайте макрос")
            return
        bind = KeyBind(
            kind="macro",
            macro_id=mac.macro_id,
            macro_repeat_flag=(1 if mac.repeat_mode != 0 else 0),
            label=mac.name,
        )
        st = self._service.set_key_bind(self._active_layer, self._selected_slot, bind)
        self._apply_state_to_ui(st)
        self._on_status(f"Макрос «{mac.name}» назначен на слот {self._selected_slot}")
