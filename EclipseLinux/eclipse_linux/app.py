"""GTK4 + Libadwaita main application and UI for Eclipse Linux (Russian UI + Tray)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .config import EclipseConfig, load_config, save_config  # noqa: E402
from .hardware import (  # noqa: E402
    ControlState,
    DisplayMode,
    FanCurveData,
    GpuClockInfo,
    GpuPowerLimits,
    HardwareBackend,
    SystemInfo,
    TelemetrySnapshot,
)
from .theme import PRESETS, ThemePreset, build_css, get_preset, palette_tokens  # noqa: E402
from .peripherals_bridge import PeripheralsBridge  # noqa: E402
from .tray import EclipseTray  # noqa: E402
from .widgets import FanCurveEditor, KeyboardPreview, TelemetryRing, ThermalChart  # noqa: E402


def _rgba_from_hex(hex_str: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    h = hex_str.strip().lstrip("#")
    if len(h) != 6:
        h = "F20D2F"
    rgba.parse(f"#{h}")
    return rgba


def _hex_from_rgba(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, round(rgba.red * 255)))
    g = max(0, min(255, round(rgba.green * 255)))
    b = max(0, min(255, round(rgba.blue * 255)))
    return f"{r:02X}{g:02X}{b:02X}"


def _thermal_color_for_temp(temp_c: float) -> str:
    if temp_c <= 50:
        return "10B981"  # emerald
    if temp_c <= 68:
        return "38BDF8"  # ice cyan
    if temp_c <= 80:
        return "F59E0B"  # amber
    return "F20D2F"      # crimson


class EclipseWindow(Adw.ApplicationWindow):
    """Main Eclipse control center window."""

    def __init__(self, app: "EclipseApp") -> None:
        super().__init__(application=app, title="Eclipse")
        Gtk.Window.set_default_icon_name("io.github.lastmeee.Eclipse")
        self.set_default_size(1140, 760)
        self.add_css_class("eclipse-window")

        self._app_ref = app
        self.cfg: EclipseConfig = load_config()
        self.preset: ThemePreset = get_preset(self.cfg.theme_id)
        self.hw = HardwareBackend()
        self._peripherals = PeripheralsBridge()
        self.executor = ThreadPoolExecutor(max_workers=3)

        self._css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            self._css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self._ctrl_state = ControlState()
        self._gpu_limits = GpuPowerLimits()
        self._gpu_clock = GpuClockInfo()
        self._fan_curves_cache: dict[str, FanCurveData] = {}
        self._selected_fan_profile = "Balanced"
        self._selected_fan = "CPU"
        self._last_on_ac: Optional[bool] = None
        self._last_thermal_sent_ts: float = 0.0
        self._last_thermal_sent_temp: Optional[float] = None
        self._last_mouse_bat_ts: float = 0.0
        self._metric_mouse: Optional[Gtk.Label] = None
        self._busy_poll = False
        self._updating_ui = False
        self._force_quit = False

        self.connect("close-request", self._on_close_request)

        self._build_ui()
        self._apply_theme(self.preset, save=False)
        self._load_initial_state()

        GLib.timeout_add(1500, self._on_telemetry_tick)

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        if self._force_quit:
            return False
        self.set_visible(False)
        return True

    def force_quit(self) -> None:
        self._force_quit = True
        self.close()

    def _build_ui(self) -> None:
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_content(root)

        # --- Header ---
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.add_css_class("eclipse-header")

        brand_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        title_lbl = Gtk.Label(label="ECLIPSE", xalign=0)
        title_lbl.add_css_class("eclipse-title")
        self._sys_lbl = Gtk.Label(label="Центр управления ASUS TUF / ROG", xalign=0)
        self._sys_lbl.add_css_class("eclipse-subtitle")
        brand_box.append(title_lbl)
        brand_box.append(self._sys_lbl)
        header.append(brand_box)

        nav_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        nav_box.add_css_class("eclipse-nav")
        nav_box.set_hexpand(True)
        nav_box.set_halign(Gtk.Align.CENTER)

        periph_page = self._peripherals.build_page(
            executor=self.executor,
            on_status=self._set_status,
            on_battery_updated=self._on_mouse_battery_updated,
            get_aura_state=lambda: {
                "mode": "thermal" if self.cfg.thermal_reactive else self.cfg.aura_mode,
                "color": self.cfg.aura_color,
                "speed": self.cfg.aura_speed,
                "brightness": self.cfg.aura_brightness,
            },
            initial_sync_aura=self.cfg.mouse_sync_aura,
            on_sync_aura_changed=self._on_mouse_sync_aura_changed,
        )

        nav_items: list[tuple[str, str]] = [
            ("overview", "Обзор"),
            ("performance", "Производительность и вентиляторы"),
            ("aura", "Подсветка и темы"),
        ]
        if periph_page is not None:
            nav_items.append(("peripherals", "Периферия"))
        nav_items.append(("settings", "Настройки"))

        self._nav_buttons: dict[str, Gtk.Button] = {}
        for page_id, label in nav_items:
            btn = Gtk.Button(label=label)
            btn.add_css_class("eclipse-nav-btn")
            btn.connect("clicked", lambda _b, pid=page_id: self._switch_page(pid))
            nav_box.append(btn)
            self._nav_buttons[page_id] = btn
        header.append(nav_box)

        self._ac_badge = Gtk.Label(label="От сети")
        self._ac_badge.add_css_class("eclipse-badge")
        self._ac_badge.add_css_class("eclipse-badge-accent")
        header.append(self._ac_badge)

        win_ctrl = Gtk.WindowControls(side=Gtk.PackType.END)
        header.append(win_ctrl)

        handle = Gtk.WindowHandle()
        handle.set_child(header)
        root.append(handle)

        # --- Stack ---
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(150)
        self._stack.set_vexpand(True)

        self._stack.add_named(self._wrap_scroll(self._build_overview_page()), "overview")
        self._stack.add_named(self._wrap_scroll(self._build_performance_page()), "performance")
        self._stack.add_named(self._wrap_scroll(self._build_aura_page()), "aura")
        if periph_page is not None:
            self._stack.add_named(self._wrap_scroll(periph_page), "peripherals")
        self._stack.add_named(self._wrap_scroll(self._build_settings_page()), "settings")
        root.append(self._stack)

        self._switch_page("overview")

        # --- Status Bar ---
        status_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        status_box.add_css_class("eclipse-statusbar")
        self._status_lbl = Gtk.Label(label="Готово", xalign=0)
        self._status_lbl.set_hexpand(True)
        status_box.append(self._status_lbl)

        ver_lbl = Gtk.Label(label="Нативный Linux (asusd + hwmon + nvidia-smi)")
        status_box.append(ver_lbl)
        root.append(status_box)

    @staticmethod
    def _wrap_scroll(child: Gtk.Widget) -> Gtk.ScrolledWindow:
        clamp = Adw.Clamp()
        clamp.set_maximum_size(1220)
        clamp.set_tightening_threshold(960)
        clamp.set_child(child)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_child(clamp)
        return sc

    def _switch_page(self, page_id: str) -> None:
        self._stack.set_visible_child_name(page_id)
        for pid, btn in self._nav_buttons.items():
            if pid == page_id:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")

    # =========================================================================
    # Страница 1: Обзор
    # =========================================================================

    def _build_overview_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        # Top Row: 3 Telemetry Rings + Thermal Chart
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)

        rings_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rings_card.add_css_class("eclipse-card")
        rings_card.set_hexpand(True)

        self._cpu_ring = TelemetryRing("CPU")
        self._dgpu_ring = TelemetryRing("dGPU", accent_override="#38BDF8")
        self._igpu_ring = TelemetryRing("iGPU", accent_override="#10B981")
        rings_card.append(self._cpu_ring)
        rings_card.append(self._dgpu_ring)
        rings_card.append(self._igpu_ring)
        top_row.append(rings_card)

        chart_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        chart_card.add_css_class("eclipse-card")
        chart_card.set_hexpand(True)
        ch_title = Gtk.Label(label="ИСТОРИЯ ТЕМПЕРАТУР", xalign=0)
        ch_title.add_css_class("eclipse-section-label")
        self._thermal_chart = ThermalChart()
        chart_card.append(ch_title)
        chart_card.append(self._thermal_chart)
        top_row.append(chart_card)

        page.append(top_row)

        # Compact Metrics Bar
        metrics_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        metrics_card.add_css_class("eclipse-card")
        metrics_card.set_homogeneous(True)

        self._metric_ram = self._make_metric_item(metrics_card, "ПАМЯТЬ (ОЗУ)")
        self._metric_nvme = self._make_metric_item(metrics_card, "SSD (NVMe)")
        self._metric_fan_cpu = self._make_metric_item(metrics_card, "ВЕНТИЛЯТОР CPU")
        self._metric_fan_gpu = self._make_metric_item(metrics_card, "ВЕНТИЛЯТОР GPU")
        self._metric_battery = self._make_metric_item(metrics_card, "БАТАРЕЯ")
        if self._peripherals.available:
            mouse_btn = Gtk.Button()
            mouse_btn.add_css_class("flat")
            mouse_btn.set_tooltip_text("Открыть настройки мыши во вкладке «Периферия»")
            mouse_btn.connect("clicked", lambda _b: self._switch_page("peripherals"))
            m_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            m_lbl = Gtk.Label(label="МЫШЬ", xalign=0)
            m_lbl.add_css_class("eclipse-section-label")
            self._metric_mouse = Gtk.Label(label="--", xalign=0)
            self._metric_mouse.add_css_class("eclipse-metric-value")
            m_box.append(m_lbl)
            m_box.append(self._metric_mouse)
            mouse_btn.set_child(m_box)
            metrics_card.append(mouse_btn)
        page.append(metrics_card)

        # Controls Grid
        ctrl_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        ctrl_grid.set_homogeneous(True)

        # Left Card: Performance + GPU Modes
        left_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        left_card.add_css_class("eclipse-card")

        prof_title = Gtk.Label(label="РЕЖИМ ПРОИЗВОДИТЕЛЬНОСТИ", xalign=0)
        prof_title.add_css_class("eclipse-section-label")
        left_card.append(prof_title)

        prof_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prof_row.set_homogeneous(True)
        self._profile_btns: dict[str, Gtk.Button] = {}
        for pname, plabel in (("Silent", "Тихий"), ("Balanced", "Баланс"), ("Turbo", "Турбо")):
            b = Gtk.Button(label=plabel)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, p=pname: self._on_set_profile(p))
            prof_row.append(b)
            self._profile_btns[pname] = b
        left_card.append(prof_row)

        gpu_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        gpu_title = Gtk.Label(label="РЕЖИМ ВИДЕОКАРТЫ", xalign=0)
        gpu_title.add_css_class("eclipse-section-label")
        gpu_title.set_hexpand(True)
        self._gpu_pending_badge = Gtk.Label(label="")
        self._gpu_pending_badge.add_css_class("eclipse-badge")
        self._gpu_pending_badge.add_css_class("eclipse-badge-accent")
        self._gpu_pending_badge.set_visible(False)
        gpu_hdr.append(gpu_title)
        gpu_hdr.append(self._gpu_pending_badge)
        left_card.append(gpu_hdr)

        gpu_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        gpu_row.set_homogeneous(True)
        self._gpu_btns: dict[str, Gtk.Button] = {}
        for gmode, glabel in (
            ("Eco", "Эко"),
            ("Standard", "Стандарт"),
            ("Optimized", "Оптимальный"),
            ("Ultimate", "Ultimate"),
        ):
            b = Gtk.Button(label=glabel)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, m=gmode: self._on_set_gpu_mode(m))
            gpu_row.append(b)
            self._gpu_btns[gmode] = b
        left_card.append(gpu_row)

        self._gpu_note_lbl = Gtk.Label(
            label="В Linux режимы Эко (отключение dGPU) и Ultimate (MUX) ставятся в очередь asusd и применяются после перезагрузки",
            xalign=0,
            wrap=True,
        )
        self._gpu_note_lbl.add_css_class("eclipse-subtitle")
        left_card.append(self._gpu_note_lbl)

        ctrl_grid.append(left_card)

        # Right Card: Display & Battery
        right_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        right_card.add_css_class("eclipse-card")

        disp_title = Gtk.Label(label="ЭКРАН И ЧАСТОТА ОБНОВЛЕНИЯ", xalign=0)
        disp_title.add_css_class("eclipse-section-label")
        right_card.append(disp_title)

        disp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._disp_modes_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._disp_modes_box.set_hexpand(True)
        disp_row.append(self._disp_modes_box)

        od_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        od_lbl = Gtk.Label(label="Разгон матрицы (Overdrive)")
        od_lbl.add_css_class("eclipse-metric-label")
        self._od_switch = Gtk.Switch()
        self._od_switch.set_valign(Gtk.Align.CENTER)
        self._od_switch.connect("notify::active", self._on_overdrive_toggled)
        od_box.append(od_lbl)
        od_box.append(self._od_switch)
        disp_row.append(od_box)
        right_card.append(disp_row)

        bat_title = Gtk.Label(label="ЛИМИТ ЗАРЯДА БАТАРЕИ", xalign=0)
        bat_title.add_css_class("eclipse-section-label")
        right_card.append(bat_title)

        bat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._bat_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 40, 100, 5)
        self._bat_scale.set_value(80)
        self._bat_scale.set_hexpand(True)
        self._bat_scale.connect("value-changed", self._on_bat_slider_changed)
        self._bat_val_lbl = Gtk.Label(label="80%")
        self._bat_val_lbl.add_css_class("eclipse-metric-value")

        bat_apply = Gtk.Button(label="Применить")
        bat_apply.add_css_class("eclipse-primary-btn")
        bat_apply.connect("clicked", self._on_apply_battery_limit)

        bat_oneshot = Gtk.Button(label="До 100% (1 раз)")
        bat_oneshot.add_css_class("eclipse-pill-btn")
        bat_oneshot.connect("clicked", self._on_battery_oneshot)

        bat_row.append(self._bat_scale)
        bat_row.append(self._bat_val_lbl)
        bat_row.append(bat_apply)
        bat_row.append(bat_oneshot)
        right_card.append(bat_row)

        ctrl_grid.append(right_card)
        page.append(ctrl_grid)
        return page

    @staticmethod
    def _make_metric_item(parent: Gtk.Box, title: str) -> Gtk.Label:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.add_css_class("eclipse-section-label")
        val = Gtk.Label(label="--", xalign=0)
        val.add_css_class("eclipse-metric-value")
        box.append(lbl)
        box.append(val)
        parent.append(box)
        return val

    # =========================================================================
    # Страница 2: Производительность и вентиляторы
    # =========================================================================

    def _build_performance_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        # CPU TDP Card
        tdp_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        tdp_card.add_css_class("eclipse-card")

        tdp_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tdp_title = Gtk.Label(label="ЛИМИТЫ МОЩНОСТИ ПРОЦЕССОРА (AMD RYZEN · ryzenadj)", xalign=0)
        tdp_title.add_css_class("eclipse-card-title")
        tdp_title.set_hexpand(True)
        tdp_hdr.append(tdp_title)

        for preset_name, (spl, sppt, fppt) in (
            ("Тихий (25 Вт)", (25, 30, 35)),
            ("Баланс (45 Вт)", (45, 60, 75)),
            ("Турбо (65 Вт)", (65, 80, 90)),
            ("Макс (80 Вт)", (80, 90, 100)),
        ):
            pb = Gtk.Button(label=preset_name)
            pb.add_css_class("eclipse-pill-btn")
            pb.connect("clicked", lambda _w, s=spl, p=sppt, f=fppt: self._set_tdp_sliders(s, p, f))
            tdp_hdr.append(pb)

        tdp_card.append(tdp_hdr)

        sliders_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        sliders_grid.set_homogeneous(True)

        self._spl_scale, self._spl_lbl = self._make_tdp_slider(sliders_grid, "SPL (Длительный)", 15, 80, self.cfg.tdp_spl)
        self._sppt_scale, self._sppt_lbl = self._make_tdp_slider(sliders_grid, "sPPT (Буст 2 мин)", 15, 90, self.cfg.tdp_sppt)
        self._fppt_scale, self._fppt_lbl = self._make_tdp_slider(sliders_grid, "fPPT (Пиковый буст)", 15, 100, self.cfg.tdp_fppt)
        tdp_card.append(sliders_grid)

        tdp_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tdp_note = Gtk.Label(
            label="Требуются права администратора (можно разрешить без пароля во вкладке «Настройки»)",
            xalign=0,
        )
        tdp_note.add_css_class("eclipse-subtitle")
        tdp_note.set_hexpand(True)
        apply_tdp_btn = Gtk.Button(label="Применить лимиты CPU")
        apply_tdp_btn.add_css_class("eclipse-primary-btn")
        apply_tdp_btn.connect("clicked", self._on_apply_tdp)
        tdp_footer.append(tdp_note)
        tdp_footer.append(apply_tdp_btn)
        tdp_card.append(tdp_footer)
        page.append(tdp_card)

        # GPU Clock Cap + Read-only TGP Card (NVIDIA RTX)
        gpu_pl_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        gpu_pl_card.add_css_class("eclipse-card")

        gpu_pl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        gpu_pl_title = Gtk.Label(label="УПРАВЛЕНИЕ ЧАСТОТОЙ И МОЩНОСТЬЮ GPU (NVIDIA RTX · nvidia-smi)", xalign=0)
        gpu_pl_title.add_css_class("eclipse-card-title")
        gpu_pl_title.set_hexpand(True)
        gpu_pl_hdr.append(gpu_pl_title)

        for label, mhz in (
            ("Тихий (1350 МГц)", 1350),
            ("Баланс (1950 МГц)", 1950),
            ("Игры (2550 МГц)", 2550),
            ("Авто / Макс", 3090),
        ):
            gb = Gtk.Button(label=label)
            gb.add_css_class("eclipse-pill-btn")
            gb.connect("clicked", lambda _w, m=mhz: self._set_gpu_clk_slider(m))
            gpu_pl_hdr.append(gb)
        gpu_pl_card.append(gpu_pl_hdr)

        gpu_pl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        init_clk = self.cfg.gpu_max_clock_mhz if self.cfg.gpu_max_clock_mhz > 0 else 3090
        self._gpu_clk_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 600, 3090, 50)
        self._gpu_clk_scale.set_value(init_clk)
        self._gpu_clk_scale.set_hexpand(True)
        self._gpu_clk_scale.connect("value-changed", self._on_gpu_clk_slider_changed)
        self._gpu_clk_val_lbl = Gtk.Label(
            label="Авто (Макс)" if init_clk >= 3090 else f"до {init_clk} МГц"
        )
        self._gpu_clk_val_lbl.add_css_class("eclipse-metric-value")

        apply_gpu_clk_btn = Gtk.Button(label="Применить лимит GPU")
        apply_gpu_clk_btn.add_css_class("eclipse-primary-btn")
        apply_gpu_clk_btn.connect("clicked", self._on_apply_gpu_clock_limit)

        reset_gpu_clk_btn = Gtk.Button(label="Сбросить (Авто)")
        reset_gpu_clk_btn.add_css_class("eclipse-pill-btn")
        reset_gpu_clk_btn.connect("clicked", self._on_reset_gpu_clock_limit)

        gpu_pl_row.append(self._gpu_clk_scale)
        gpu_pl_row.append(self._gpu_clk_val_lbl)
        gpu_pl_row.append(apply_gpu_clk_btn)
        gpu_pl_row.append(reset_gpu_clk_btn)
        gpu_pl_card.append(gpu_pl_row)

        self._gpu_pl_info_lbl = Gtk.Label(label="Определение параметров GPU...", xalign=0, wrap=True)
        self._gpu_pl_info_lbl.add_css_class("eclipse-subtitle")
        gpu_pl_card.append(self._gpu_pl_info_lbl)
        page.append(gpu_pl_card)

        # Fan Curve Card
        fan_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        fan_card.add_css_class("eclipse-card")
        fan_card.set_vexpand(True)

        fan_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        fan_title = Gtk.Label(label="РЕДАКТОР КРИВЫХ ВЕНТИЛЯТОРОВ (8 ТОЧЕК)", xalign=0)
        fan_title.add_css_class("eclipse-card-title")
        fan_title.set_hexpand(True)
        fan_hdr.append(fan_title)

        self._fan_prof_btns: dict[str, Gtk.Button] = {}
        for p, plabel in (("Silent", "Тихий"), ("Balanced", "Баланс"), ("Turbo", "Турбо")):
            b = Gtk.Button(label=plabel)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, prof=p: self._on_select_fan_profile(prof))
            fan_hdr.append(b)
            self._fan_prof_btns[p] = b

        self._fan_sel_btns: dict[str, Gtk.Button] = {}
        for fname in ("CPU", "GPU"):
            b = Gtk.Button(label=f"Вентилятор {fname}")
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, fn=fname: self._on_select_fan(fn))
            fan_hdr.append(b)
            self._fan_sel_btns[fname] = b

        fan_card.append(fan_hdr)

        fan_sub = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        en_lbl = Gtk.Label(label="Своя кривая")
        en_lbl.add_css_class("eclipse-metric-label")
        self._fan_enable_switch = Gtk.Switch()
        self._fan_enable_switch.set_valign(Gtk.Align.CENTER)
        fan_sub.append(en_lbl)
        fan_sub.append(self._fan_enable_switch)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        fan_sub.append(spacer)

        for label, pts in (
            ("Тихая", [(40, 0), (50, 8), (60, 18), (70, 28), (78, 42), (85, 58), (92, 76), (98, 92)]),
            ("Баланс", [(38, 0), (48, 12), (58, 25), (66, 38), (74, 54), (82, 70), (88, 85), (95, 100)]),
            ("Макс. охлаждение", [(35, 25), (45, 38), (55, 50), (65, 65), (72, 78), (80, 90), (86, 100), (92, 100)]),
        ):
            qb = Gtk.Button(label=label)
            qb.add_css_class("eclipse-pill-btn")
            qb.connect("clicked", lambda _w, p=pts: self._apply_fan_preset(p))
            fan_sub.append(qb)

        reset_btn = Gtk.Button(label="Сбросить")
        reset_btn.add_css_class("eclipse-pill-btn")
        reset_btn.connect("clicked", self._on_reset_fan_curves)
        fan_sub.append(reset_btn)

        apply_fan_btn = Gtk.Button(label="Применить кривую")
        apply_fan_btn.add_css_class("eclipse-primary-btn")
        apply_fan_btn.connect("clicked", self._on_apply_fan_curve)
        fan_sub.append(apply_fan_btn)

        fan_card.append(fan_sub)

        self._fan_editor = FanCurveEditor()
        fan_card.append(self._fan_editor)
        page.append(fan_card)

        self._refresh_fan_selector_styles()
        return page

    @staticmethod
    def _make_tdp_slider(
        parent: Gtk.Box, title: str, lo: int, hi: int, initial: int
    ) -> tuple[Gtk.Scale, Gtk.Label]:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.add_css_class("eclipse-metric-label")
        lbl.set_hexpand(True)
        val_lbl = Gtk.Label(label=f"{initial} Вт", xalign=1)
        val_lbl.add_css_class("eclipse-metric-value")
        hdr.append(lbl)
        hdr.append(val_lbl)

        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 1)
        scale.set_value(max(lo, min(hi, initial)))
        scale.connect("value-changed", lambda s: val_lbl.set_text(f"{round(s.get_value())} Вт"))

        box.append(hdr)
        box.append(scale)
        parent.append(box)
        return scale, val_lbl

    def _set_tdp_sliders(self, spl: int, sppt: int, fppt: int) -> None:
        self._spl_scale.set_value(spl)
        self._sppt_scale.set_value(sppt)
        self._fppt_scale.set_value(fppt)

    def _on_gpu_clk_slider_changed(self, scale: Gtk.Scale) -> None:
        val = round(scale.get_value())
        hi = self._gpu_clock.max_mhz if self._gpu_clock.available else 3090
        self._gpu_clk_val_lbl.set_text("Авто (Макс)" if val >= hi else f"до {val} МГц")

    def _set_gpu_clk_slider(self, mhz: int) -> None:
        hi = self._gpu_clock.max_mhz if self._gpu_clock.available else 3090
        self._gpu_clk_scale.set_value(max(600, min(hi, mhz)))

    # =========================================================================
    # Страница 3: Подсветка и темы
    # =========================================================================

    def _build_aura_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        aura_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        aura_card.add_css_class("eclipse-card")

        aura_title = Gtk.Label(label="ПОДСВЕТКА КЛАВИАТУРЫ AURA", xalign=0)
        aura_title.add_css_class("eclipse-card-title")
        aura_card.append(aura_title)

        eff_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        eff_row.set_homogeneous(True)
        self._aura_mode_btns: dict[str, Gtk.Button] = {}
        for mode_id, label in (
            ("static", "Статика"),
            ("breathe", "Дыхание"),
            ("color-cycle", "Цикл цветов"),
            ("strobe", "Стробоскоп"),
            ("thermal", "По температуре"),
        ):
            b = Gtk.Button(label=label)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, m=mode_id: self._on_select_aura_mode(m))
            eff_row.append(b)
            self._aura_mode_btns[mode_id] = b
        aura_card.append(eff_row)

        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        c1_lbl = Gtk.Label(label="Цвет:")
        c1_lbl.add_css_class("eclipse-metric-label")
        self._color1_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self._color1_btn.set_rgba(_rgba_from_hex(self.cfg.aura_color))
        self._color1_btn.connect("notify::rgba", self._on_aura_color_changed)
        ctrl_row.append(c1_lbl)
        ctrl_row.append(self._color1_btn)

        for sw_hex in ("F20D2F", "38BDF8", "8B5CF6", "10B981", "F59E0B", "FFFFFF"):
            sw_btn = Gtk.Button()
            sw_btn.add_css_class("eclipse-pill-btn")
            sw_btn.set_tooltip_text(f"#{sw_hex}")
            dot = Gtk.DrawingArea()
            dot.set_size_request(14, 14)
            dot.set_draw_func(lambda _a, cr, w, h, hx=sw_hex: self._draw_color_dot(cr, w, h, hx))
            sw_btn.set_child(dot)
            sw_btn.connect("clicked", lambda _w, hx=sw_hex: self._on_pick_quick_color(hx))
            ctrl_row.append(sw_btn)

        sp_lbl = Gtk.Label(label="Скорость:")
        sp_lbl.add_css_class("eclipse-metric-label")
        ctrl_row.append(sp_lbl)

        self._aura_speed_btns: dict[str, Gtk.Button] = {}
        for spd_id, spd_lbl in (("low", "Медл."), ("med", "Средн."), ("high", "Быстро")):
            sb = Gtk.Button(label=spd_lbl)
            sb.add_css_class("eclipse-pill-btn")
            sb.connect("clicked", lambda _w, s=spd_id: self._on_set_aura_speed(s))
            ctrl_row.append(sb)
            self._aura_speed_btns[spd_id] = sb

        br_lbl = Gtk.Label(label="Яркость:")
        br_lbl.add_css_class("eclipse-metric-label")
        ctrl_row.append(br_lbl)

        self._kbd_br_btns: dict[str, Gtk.Button] = {}
        for lvl, lvl_ru in (("off", "Выкл"), ("low", "Низк."), ("med", "Средн."), ("high", "Макс")):
            b = Gtk.Button(label=lvl_ru)
            b.add_css_class("eclipse-pill-btn")
            b.connect("clicked", lambda _w, l=lvl: self._on_set_kbd_brightness(l))
            ctrl_row.append(b)
            self._kbd_br_btns[lvl] = b

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        ctrl_row.append(spacer)

        apply_aura = Gtk.Button(label="Применить подсветку")
        apply_aura.add_css_class("eclipse-primary-btn")
        apply_aura.connect("clicked", self._on_apply_aura)
        ctrl_row.append(apply_aura)
        aura_card.append(ctrl_row)

        self._kbd_preview = KeyboardPreview()
        self._kbd_preview.update_aura(
            self.cfg.aura_color,
            self.cfg.aura_brightness,
            "static" if self.cfg.thermal_reactive else self.cfg.aura_mode,
            self.cfg.aura_speed,
        )
        aura_card.append(self._kbd_preview)
        page.append(aura_card)

        # Theme Selector Card
        theme_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        theme_card.add_css_class("eclipse-card")

        theme_title = Gtk.Label(label="ТЕМА ОФОРМЛЕНИЯ ECLIPSE", xalign=0)
        theme_title.add_css_class("eclipse-card-title")
        theme_card.append(theme_title)

        theme_grid = Gtk.FlowBox()
        theme_grid.set_selection_mode(Gtk.SelectionMode.NONE)
        theme_grid.set_max_children_per_line(3)
        theme_grid.set_min_children_per_line(2)
        theme_grid.set_column_spacing(10)
        theme_grid.set_row_spacing(10)

        self._theme_cards: dict[str, Gtk.Button] = {}
        for preset in PRESETS:
            btn = Gtk.Button()
            btn.add_css_class("theme-swatch-card")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

            swatch = Gtk.DrawingArea()
            swatch.set_size_request(34, 34)
            swatch.set_draw_func(lambda _a, cr, w, h, p=preset: self._draw_swatch(cr, w, h, p))
            inner.append(swatch)

            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            t1 = Gtk.Label(label=preset.title, xalign=0)
            t1.add_css_class("eclipse-card-title")
            t2 = Gtk.Label(label=preset.subtitle, xalign=0)
            t2.add_css_class("eclipse-subtitle")
            txt.append(t1)
            txt.append(t2)
            inner.append(txt)

            btn.set_child(inner)
            btn.connect("clicked", lambda _w, pr=preset: self._apply_theme(pr, save=True))
            theme_grid.append(btn)
            self._theme_cards[preset.id] = btn

        theme_card.append(theme_grid)
        page.append(theme_card)

        self._refresh_aura_mode_styles()
        self._refresh_aura_speed_styles()
        return page

    @staticmethod
    def _draw_color_dot(cr, width: int, height: int, hex_color: str) -> None:
        from .theme import hex_to_rgb_tuple

        r, g, b = hex_to_rgb_tuple(hex_color)
        cr.arc(width / 2.0, height / 2.0, min(width, height) / 2.0 - 1.0, 0, 6.283185)
        cr.set_source_rgb(r, g, b)
        cr.fill()

    @staticmethod
    def _draw_swatch(cr, width: int, height: int, preset: ThemePreset) -> None:
        from .theme import hex_to_rgb_tuple

        pr, pg, pb = hex_to_rgb_tuple(preset.primary_hex)
        ar, ag, ab = hex_to_rgb_tuple(preset.accent_hex)
        cr.set_source_rgb(pr, pg, pb)
        cr.rectangle(0, 0, width / 2.0, height)
        cr.fill()
        cr.set_source_rgb(ar, ag, ab)
        cr.rectangle(width / 2.0, 0, width / 2.0, height)
        cr.fill()

    # =========================================================================
    # Страница 4: Настройки
    # =========================================================================

    def _build_settings_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        # Autostart & Tray Card
        auto_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        auto_card.add_css_class("eclipse-card")

        auto_title = Gtk.Label(label="АВТОЗАПУСК И ТРЕЙ", xalign=0)
        auto_title.add_css_class("eclipse-card-title")
        auto_card.append(auto_title)

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        l1 = Gtk.Label(label="Запускать Eclipse автоматически при входе в систему", xalign=0)
        l1.add_css_class("eclipse-metric-label")
        l1.set_hexpand(True)
        self._autostart_switch = Gtk.Switch()
        self._autostart_switch.set_valign(Gtk.Align.CENTER)
        self._autostart_switch.set_active(self.hw.is_autostart_enabled())
        self._autostart_switch.connect("notify::active", self._on_autostart_toggled)
        row1.append(l1)
        row1.append(self._autostart_switch)
        auto_card.append(row1)

        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        l2 = Gtk.Label(label="Запускать свёрнутым в системный трей при автозапуске", xalign=0)
        l2.add_css_class("eclipse-metric-label")
        l2.set_hexpand(True)
        self._start_min_switch = Gtk.Switch()
        self._start_min_switch.set_valign(Gtk.Align.CENTER)
        self._start_min_switch.set_active(self.cfg.start_minimized)
        self._start_min_switch.connect("notify::active", self._on_start_min_toggled)
        row2.append(l2)
        row2.append(self._start_min_switch)
        auto_card.append(row2)

        tray_hint = Gtk.Label(
            label="Кнопка закрытия (✕) сворачивает Eclipse в системный трей. Нажатие на аппаратную клавишу Armoury Crate на клавиатуре открывает и скрывает окно.",
            xalign=0,
            wrap=True,
        )
        tray_hint.add_css_class("eclipse-subtitle")
        auto_card.append(tray_hint)

        hotkey_btn = Gtk.Button(label="Привязать клавишу Armoury Crate (KDE)")
        hotkey_btn.add_css_class("eclipse-pill-btn")
        hotkey_btn.set_halign(Gtk.Align.START)
        hotkey_btn.connect("clicked", self._on_bind_hotkey)
        auto_card.append(hotkey_btn)
        page.append(auto_card)

        # Administrator Privileges Card
        priv_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        priv_card.add_css_class("eclipse-card")

        priv_title = Gtk.Label(label="ПРАВА АДМИНИСТРАТОРА И РАБОТА БЕЗ ПАРОЛЯ", xalign=0)
        priv_title.add_css_class("eclipse-card-title")
        priv_card.append(priv_title)

        priv_desc = Gtk.Label(
            label=(
                "Профили питания, режимы GPU, кривые вентиляторов, лимит батареи, герцовка и статичная подсветка работают "
                "без прав root через службу asusd. Повышение прав (pkexec) требуется только для лимитов мощности CPU (ryzenadj), "
                "лимита мощности GPU (nvidia-smi) и анимированных режимов подсветки TUF (kbd_rgb_mode). Включите помощник ниже, "
                "чтобы применять эти настройки без постоянного ввода пароля."
            ),
            xalign=0,
            wrap=True,
        )
        priv_desc.add_css_class("eclipse-subtitle")
        priv_card.append(priv_desc)

        self._priv_badges_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._badge_asusd = Gtk.Label(label="asusd: проверка...")
        self._badge_asusd.add_css_class("eclipse-badge")
        self._badge_polkit = Gtk.Label(label="Polkit (CPU/GPU): проверка...")
        self._badge_polkit.add_css_class("eclipse-badge")
        self._badge_kbd = Gtk.Label(label="Подсветка TUF sysfs: проверка...")
        self._badge_kbd.add_css_class("eclipse-badge")
        self._priv_badges_box.append(self._badge_asusd)
        self._priv_badges_box.append(self._badge_polkit)
        self._priv_badges_box.append(self._badge_kbd)
        priv_card.append(self._priv_badges_box)

        priv_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        install_rules_btn = Gtk.Button(label="Включить помощник без пароля (Polkit + udev)")
        install_rules_btn.add_css_class("eclipse-primary-btn")
        install_rules_btn.connect("clicked", self._on_install_rules)

        remove_rules_btn = Gtk.Button(label="Удалить правила")
        remove_rules_btn.add_css_class("eclipse-pill-btn")
        remove_rules_btn.connect("clicked", self._on_remove_rules)

        priv_btns.append(install_rules_btn)
        priv_btns.append(remove_rules_btn)
        priv_card.append(priv_btns)
        page.append(priv_card)

        # Diagnostics Card
        diag_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        diag_card.add_css_class("eclipse-card")

        diag_title = Gtk.Label(label="СИСТЕМА И ДИАГНОСТИКА", xalign=0)
        diag_title.add_css_class("eclipse-card-title")
        diag_card.append(diag_title)

        self._diag_lbl = Gtk.Label(label="Загрузка данных о системе...", xalign=0, wrap=True)
        self._diag_lbl.add_css_class("eclipse-subtitle")
        diag_card.append(self._diag_lbl)

        diag_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        refresh_btn = Gtk.Button(label="Обновить состояние железа")
        refresh_btn.add_css_class("eclipse-pill-btn")
        refresh_btn.connect("clicked", lambda _b: self._load_initial_state())

        quit_btn = Gtk.Button(label="Выйти из Eclipse")
        quit_btn.add_css_class("eclipse-pill-btn")
        quit_btn.connect("clicked", lambda _b: self.force_quit())

        diag_btns.append(refresh_btn)
        diag_btns.append(quit_btn)
        diag_card.append(diag_btns)
        page.append(diag_card)

        return page

    # =========================================================================
    # Theme & State Sync
    # =========================================================================

    def _apply_theme(self, preset: ThemePreset, save: bool = True) -> None:
        self.preset = preset
        css = build_css(preset)
        self._css_provider.load_from_string(css)

        self._cpu_ring.set_theme(preset)
        self._dgpu_ring.set_theme(preset)
        self._igpu_ring.set_theme(preset)
        self._thermal_chart.set_theme(preset)
        self._fan_editor.set_theme(preset)
        self._kbd_preview.set_theme(preset)
        self._peripherals.apply_palette(palette_tokens(preset))

        for tid, card in self._theme_cards.items():
            if tid == preset.id:
                card.add_css_class("active")
            else:
                card.remove_css_class("active")

        if save:
            self.cfg.theme_id = preset.id
            save_config(self.cfg)
            self._set_status(f"Тема переключена: {preset.title}")

    def _set_status(self, msg: str) -> None:
        self._status_lbl.set_text(msg)

    def _run_async(self, fn: Callable[[], object], on_done: Optional[Callable[[object], None]] = None) -> None:
        def _worker() -> None:
            res = fn()
            if on_done is not None:
                GLib.idle_add(lambda: (on_done(res), False)[1])

        self.executor.submit(_worker)

    def _load_initial_state(self) -> None:
        def _fetch():
            sys_info = self.hw.get_system_info()
            ctrl = self.hw.read_control_state(self.cfg.gpu_optimized)
            curves = self.hw.get_fan_curves(ctrl.profile_ui)
            priv = self.hw.get_privilege_status()
            gpu_pl = self.hw.get_gpu_power_limits()
            gpu_clk = self.hw.get_gpu_clock_info()
            return sys_info, ctrl, curves, priv, gpu_pl, gpu_clk

        def _apply(res) -> None:
            sys_info: SystemInfo
            ctrl: ControlState
            curves: dict[str, FanCurveData]
            priv: dict[str, bool]
            gpu_pl: GpuPowerLimits
            gpu_clk: GpuClockInfo
            sys_info, ctrl, curves, priv, gpu_pl, gpu_clk = res

            self._sys_lbl.set_text(f"{sys_info.product_name} · {sys_info.cpu_model}")
            self._apply_control_state(ctrl)
            self._selected_fan_profile = ctrl.profile_ui
            self._fan_curves_cache = curves
            self._refresh_fan_selector_styles()
            self._load_fan_editor_from_cache()
            self._update_privilege_ui(priv, sys_info)
            self._update_gpu_power_ui(gpu_pl, gpu_clk)

        self._run_async(_fetch, _apply)
        self._peripherals.refresh()

    def _update_gpu_power_ui(self, gpu_pl: GpuPowerLimits, gpu_clk: Optional[GpuClockInfo] = None) -> None:
        self._gpu_limits = gpu_pl
        if gpu_clk is not None:
            self._gpu_clock = gpu_clk
            if gpu_clk.available:
                self._gpu_clk_scale.set_range(600, gpu_clk.max_mhz)
                target = self.cfg.gpu_max_clock_mhz if self.cfg.gpu_max_clock_mhz > 0 else gpu_clk.max_mhz
                self._gpu_clk_scale.set_value(max(600, min(gpu_clk.max_mhz, target)))
        if gpu_pl.available:
            clk_txt = f" · Макс. частота: {self._gpu_clock.max_mhz} МГц" if self._gpu_clock.available else ""
            self._gpu_pl_info_lbl.set_text(
                f"Потолок TGP: {gpu_pl.current_w} Вт (база {gpu_pl.default_w} Вт, макс. {gpu_pl.max_w} Вт — "
                f"управляется профилем и nvidia-powerd){clk_txt}"
            )
        else:
            self._gpu_pl_info_lbl.set_text("dGPU спит или недоступна — управление частотой появится при активной видеокарте")

    def _update_privilege_ui(self, priv: dict[str, bool], sys_info: Optional[SystemInfo] = None) -> None:
        def _set_badge(lbl: Gtk.Label, text: str, ok: bool) -> None:
            lbl.set_text(text)
            if ok:
                lbl.add_css_class("eclipse-badge-accent")
            else:
                lbl.remove_css_class("eclipse-badge-accent")

        _set_badge(
            self._badge_asusd,
            f"asusd: {'активен' if priv.get('asusd_active') else 'не активен'}",
            priv.get("asusd_active", False),
        )
        _set_badge(
            self._badge_polkit,
            f"Polkit (CPU/GPU): {'без пароля' if priv.get('polkit_rule_installed') else 'запрос пароля'}",
            priv.get("polkit_rule_installed", False),
        )
        _set_badge(
            self._badge_kbd,
            f"Подсветка TUF sysfs: {'доступна' if priv.get('kbd_rgb_writable') else 'нужен pkexec'}",
            priv.get("kbd_rgb_writable", False),
        )
        if sys_info is not None:
            if priv.get("ryzen_smu_loaded"):
                smu_status = "активен"
            elif priv.get("eac_locked_kernel"):
                smu_status = "заблокирован (ядро EAC)"
            elif priv.get("ryzen_smu_autoload"):
                smu_status = "автозагрузка (после перезагрузки)"
            else:
                smu_status = "не загружен"
            self._diag_lbl.set_text(
                f"Модель: {sys_info.product_name} ({sys_info.board_name}) · Процессор: {sys_info.cpu_model}\n"
                f"Служба: {sys_info.asusctl_version or 'asusctl'} · "
                f"ryzenadj: {'ОК' if priv.get('ryzenadj_present') else 'Нет'} · "
                f"ryzen_smu: {smu_status} · "
                f"nvidia-smi: {'ОК' if priv.get('nvidia_smi_present') else 'Нет'} · "
                f"kscreen-doctor: {'ОК' if priv.get('kscreen_present') else 'Нет'}"
            )

    def _apply_control_state(self, ctrl: ControlState) -> None:
        self._ctrl_state = ctrl
        self._updating_ui = True
        try:
            for pname, btn in self._profile_btns.items():
                btn.add_css_class("active") if pname == ctrl.profile_ui else btn.remove_css_class("active")

            for gmode, btn in self._gpu_btns.items():
                btn.add_css_class("active") if gmode == ctrl.gpu_mode else btn.remove_css_class("active")

            if ctrl.pending_gpu_mode:
                self._gpu_pending_badge.set_text(f"Ожидает перезагрузки: {ctrl.pending_gpu_mode}")
                self._gpu_pending_badge.set_visible(True)
            else:
                self._gpu_pending_badge.set_visible(False)

            self._od_switch.set_active(ctrl.panel_overdrive)
            self._bat_scale.set_value(ctrl.battery_limit)
            self._bat_val_lbl.set_text(f"{ctrl.battery_limit}%")

            for lvl, btn in self._kbd_br_btns.items():
                btn.add_css_class("active") if lvl == ctrl.kbd_brightness else btn.remove_css_class("active")

            while child := self._disp_modes_box.get_first_child():
                self._disp_modes_box.remove(child)
            for mode in ctrl.display_modes:
                hz_label = f"{round(mode.refresh_hz)} Гц"
                b = Gtk.Button(label=hz_label)
                b.add_css_class("eclipse-pill-btn")
                if mode.active:
                    b.add_css_class("active")
                b.connect("clicked", lambda _w, m=mode: self._on_set_display_mode(m))
                self._disp_modes_box.append(b)
        finally:
            self._updating_ui = False

    # =========================================================================
    # Телеметрия и фоновые задачи
    # =========================================================================

    def _on_telemetry_tick(self) -> bool:
        if self._busy_poll:
            return True
        self._busy_poll = True

        def _poll() -> tuple[TelemetrySnapshot, Optional[object]]:
            snap = self.hw.read_telemetry()
            mouse_bat = None
            now = time.monotonic()
            if self._peripherals.available and self.is_visible() and (now - self._last_mouse_bat_ts) >= 30.0:
                self._last_mouse_bat_ts = now
                mouse_bat = self._peripherals.poll_mouse_battery(min_interval_sec=30.0)
            return snap, mouse_bat

        def _update(res: tuple[TelemetrySnapshot, Optional[object]]) -> None:
            snap, mouse_bat = res
            self._busy_poll = False
            if mouse_bat is not None:
                self._on_mouse_battery_updated(mouse_bat)

            # CPU Ring
            cpu_usage_txt = f"{snap.cpu_usage:.0f}%"
            cpu_sub = f"{snap.cpu_freq_ghz:.2f} ГГц" if snap.cpu_freq_ghz is not None else "--"
            self._cpu_ring.update_data(snap.cpu_temp, cpu_usage_txt, cpu_sub)

            # dGPU Ring
            if snap.dgpu_state == "Active":
                dgpu_usage_txt = f"{snap.dgpu_usage:.0f}%" if snap.dgpu_usage is not None else "--%"
                sub_parts = []
                if snap.dgpu_power_w is not None:
                    sub_parts.append(f"{snap.dgpu_power_w:.0f} Вт")
                if snap.dgpu_vram_used_mb is not None and snap.dgpu_vram_total_mb is not None:
                    sub_parts.append(f"{snap.dgpu_vram_used_mb/1024:.1f}/{snap.dgpu_vram_total_mb/1024:.0f} ГБ")
                self._dgpu_ring.update_data(snap.dgpu_temp, dgpu_usage_txt, " · ".join(sub_parts) or "Активна")
            else:
                self._dgpu_ring.update_data(None, "СОН", "Отключена (Эко)")

            # iGPU Ring
            igpu_usage_txt = f"{snap.igpu_usage:.0f}%" if snap.igpu_usage is not None else "--%"
            igpu_parts = []
            if snap.igpu_power_w is not None:
                igpu_parts.append(f"{snap.igpu_power_w:.1f} Вт")
            if snap.igpu_freq_mhz is not None:
                igpu_parts.append(f"{snap.igpu_freq_mhz:.0f} МГц")
            self._igpu_ring.update_data(snap.igpu_temp, igpu_usage_txt, " · ".join(igpu_parts) or "--")

            # Chart
            self._thermal_chart.push_sample(snap.cpu_temp, snap.dgpu_temp)

            # Metrics bar
            self._metric_ram.set_text(f"{snap.ram_used_gb:.1f} / {snap.ram_total_gb:.0f} ГБ ({snap.ram_pct:.0f}%)")
            self._metric_nvme.set_text(f"{snap.nvme_temp:.0f}°C" if snap.nvme_temp is not None else "--")
            self._metric_fan_cpu.set_text(f"{snap.cpu_fan_rpm} об/мин" if snap.cpu_fan_rpm is not None else "--")
            self._metric_fan_gpu.set_text(f"{snap.gpu_fan_rpm} об/мин" if snap.gpu_fan_rpm is not None else "--")

            if snap.battery_pct is not None:
                st_map = {
                    "Charging": "Заряжается",
                    "Discharging": "Разряд",
                    "Not charging": "Не заряжается",
                    "Full": "Заряжена",
                }
                st_ru = st_map.get(snap.battery_status, snap.battery_status)
                pw = f" {snap.battery_power_w:.1f} Вт" if snap.battery_power_w is not None and snap.battery_power_w > 0.2 else ""
                lim = f" · лимит {snap.battery_limit_pct}%" if snap.battery_limit_pct is not None else ""
                self._metric_battery.set_text(f"{snap.battery_pct}% ({st_ru}{pw}{lim})")
            else:
                self._metric_battery.set_text("От сети")

            self._ac_badge.set_text("От сети" if snap.on_ac else f"Батарея {snap.battery_pct or ''}%")

            if self._last_on_ac is not None and self._last_on_ac != snap.on_ac and self.cfg.gpu_optimized:
                self._run_async(
                    lambda: self.hw.set_gpu_mode("Optimized"),
                    lambda r: self._set_status(r[1]),
                )
            self._last_on_ac = snap.on_ac

            if self.cfg.thermal_reactive and snap.cpu_temp is not None:
                now = time.monotonic()
                if now - self._last_thermal_sent_ts >= 2.0:
                    if self._last_thermal_sent_temp is None or abs(snap.cpu_temp - self._last_thermal_sent_temp) >= 3.0:
                        self._last_thermal_sent_ts = now
                        self._last_thermal_sent_temp = snap.cpu_temp
                        hex_c = _thermal_color_for_temp(snap.cpu_temp)
                        self._kbd_preview.update_aura(hex_c, self.cfg.aura_brightness)
                        self._run_async(lambda c=hex_c: self.hw.set_aura_effect("static", c))

        self._run_async(_poll, _update)
        return True

    # =========================================================================
    # Обработчики событий
    # =========================================================================

    def _on_set_profile(self, pname: str) -> None:
        self._set_status("Переключение профиля...")

        def _work():
            ok, msg = self.hw.set_profile(pname)
            ctrl = self.hw.read_control_state(self.cfg.gpu_optimized)
            curves = self.hw.get_fan_curves(ctrl.profile_ui)
            return ok, msg, ctrl, curves

        def _done(res) -> None:
            ok, msg, ctrl, curves = res
            self._apply_control_state(ctrl)
            self._selected_fan_profile = ctrl.profile_ui
            self._fan_curves_cache = curves
            self._refresh_fan_selector_styles()
            self._load_fan_editor_from_cache()
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_set_gpu_mode(self, gmode: str) -> None:
        self._set_status("Переключение режима GPU...")
        self.cfg.gpu_optimized = (gmode == "Optimized")
        save_config(self.cfg)

        def _work():
            ok, msg = self.hw.set_gpu_mode(gmode)
            ctrl = self.hw.read_control_state(self.cfg.gpu_optimized)
            return ok, msg, ctrl

        def _done(res) -> None:
            ok, msg, ctrl = res
            self._apply_control_state(ctrl)
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_set_display_mode(self, mode: DisplayMode) -> None:
        self._set_status(f"Переключение частоты на {round(mode.refresh_hz)} Гц...")

        def _work():
            ok, msg = self.hw.set_display_mode(mode.output_name, mode.mode_id)
            ctrl = self.hw.read_control_state(self.cfg.gpu_optimized)
            return ok, msg, ctrl

        def _done(res) -> None:
            ok, msg, ctrl = res
            self._apply_control_state(ctrl)
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_overdrive_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        val = 1 if sw.get_active() else 0
        self._run_async(
            lambda: self.hw.set_armoury("panel_overdrive", val),
            lambda r: self._set_status("Разгон матрицы включён" if (r[0] and val) else ("Разгон матрицы выключен" if r[0] else r[1])),
        )

    def _on_bat_slider_changed(self, scale: Gtk.Scale) -> None:
        self._bat_val_lbl.set_text(f"{round(scale.get_value())}%")

    def _on_apply_battery_limit(self, _btn: Gtk.Button) -> None:
        pct = round(self._bat_scale.get_value())
        self._set_status(f"Установка лимита заряда {pct}%...")

        def _work():
            ok, msg = self.hw.set_battery_limit(pct)
            actual = self.hw.get_battery_limit()
            return ok, msg, actual

        def _done(res) -> None:
            ok, msg, actual = res
            self._bat_scale.set_value(actual)
            self._bat_val_lbl.set_text(f"{actual}%")
            if ok:
                self._set_status(f"Лимит заряда: {actual}% (контроллер обновит статус зарядки через несколько секунд)")
            else:
                self._set_status(f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_battery_oneshot(self, _btn: Gtk.Button) -> None:
        self._set_status("Включение разовой зарядки до 100%...")
        self._run_async(
            self.hw.battery_oneshot,
            lambda r: self._set_status(r[1]),
        )

    def _on_apply_tdp(self, _btn: Gtk.Button) -> None:
        spl = round(self._spl_scale.get_value())
        sppt = round(self._sppt_scale.get_value())
        fppt = round(self._fppt_scale.get_value())
        self.cfg.tdp_spl, self.cfg.tdp_sppt, self.cfg.tdp_fppt = spl, sppt, fppt
        save_config(self.cfg)
        self._set_status("Применение лимитов CPU (ryzenadj)...")
        self._run_async(
            lambda: self.hw.apply_ryzen_tdp(spl, sppt, fppt),
            lambda r: self._set_status(r[1]),
        )

    def _on_apply_gpu_clock_limit(self, _btn: Gtk.Button) -> None:
        mhz = round(self._gpu_clk_scale.get_value())
        hi = self._gpu_clock.max_mhz if self._gpu_clock.available else 3090
        target = 0 if mhz >= hi else mhz
        self.cfg.gpu_max_clock_mhz = target
        save_config(self.cfg)
        self._set_status("Применение лимита частоты GPU...")
        self._run_async(
            lambda: self.hw.apply_gpu_clock_limit(target),
            lambda r: self._set_status(r[1] if r[0] else f"Ошибка: {r[1]}"),
        )

    def _on_reset_gpu_clock_limit(self, _btn: Gtk.Button) -> None:
        hi = self._gpu_clock.max_mhz if self._gpu_clock.available else 3090
        self.cfg.gpu_max_clock_mhz = 0
        save_config(self.cfg)
        self._gpu_clk_scale.set_value(hi)
        self._set_status("Сброс частоты GPU на Авто...")
        self._run_async(
            lambda: self.hw.apply_gpu_clock_limit(0),
            lambda r: self._set_status(r[1] if r[0] else f"Ошибка: {r[1]}"),
        )

    # --- Fan Curve Handlers ---

    def _refresh_fan_selector_styles(self) -> None:
        for p, btn in self._fan_prof_btns.items():
            btn.add_css_class("active") if p == self._selected_fan_profile else btn.remove_css_class("active")
        for f, btn in self._fan_sel_btns.items():
            btn.add_css_class("active") if f == self._selected_fan else btn.remove_css_class("active")

    def _load_fan_editor_from_cache(self) -> None:
        data = self._fan_curves_cache.get(self._selected_fan)
        if data:
            self._fan_editor.set_points(data.points)
            self._fan_enable_switch.set_active(data.enabled)

    def _on_select_fan_profile(self, prof: str) -> None:
        self._selected_fan_profile = prof
        self._refresh_fan_selector_styles()
        self._run_async(
            lambda: self.hw.get_fan_curves(prof),
            lambda curves: (
                setattr(self, "_fan_curves_cache", curves),
                self._load_fan_editor_from_cache(),
            ),
        )

    def _on_select_fan(self, fan: str) -> None:
        self._selected_fan = fan
        self._refresh_fan_selector_styles()
        self._load_fan_editor_from_cache()

    def _apply_fan_preset(self, pts: list[tuple[int, int]]) -> None:
        self._fan_editor.set_points(pts)
        self._fan_enable_switch.set_active(True)

    def _on_apply_fan_curve(self, _btn: Gtk.Button) -> None:
        prof = self._selected_fan_profile
        fan = self._selected_fan
        pts = list(self._fan_editor.points)
        enabled = self._fan_enable_switch.get_active()
        self._set_status(f"Применение кривой {fan}...")

        def _work():
            ok, msg = self.hw.set_fan_curve(prof, fan, pts, enabled)
            curves = self.hw.get_fan_curves(prof)
            return ok, msg, curves

        def _done(res) -> None:
            ok, msg, curves = res
            self._fan_curves_cache = curves
            self._load_fan_editor_from_cache()
            if ok and prof != self._ctrl_state.profile_ui:
                msg = f"{msg} (активен другой профиль)"
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_reset_fan_curves(self, _btn: Gtk.Button) -> None:
        prof = self._selected_fan_profile
        self._set_status("Сброс кривых вентиляторов...")

        def _work():
            ok, msg = self.hw.reset_fan_curves(prof)
            curves = self.hw.get_fan_curves(prof)
            return ok, msg, curves

        def _done(res) -> None:
            ok, msg, curves = res
            self._fan_curves_cache = curves
            self._load_fan_editor_from_cache()
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    # --- Aura Handlers ---

    def _refresh_aura_mode_styles(self) -> None:
        active_mode = "thermal" if self.cfg.thermal_reactive else self.cfg.aura_mode
        for mid, btn in self._aura_mode_btns.items():
            btn.add_css_class("active") if mid == active_mode else btn.remove_css_class("active")

    def _refresh_aura_speed_styles(self) -> None:
        for sid, btn in self._aura_speed_btns.items():
            btn.add_css_class("active") if sid == self.cfg.aura_speed else btn.remove_css_class("active")

    def _on_select_aura_mode(self, mode_id: str) -> None:
        if mode_id == "thermal":
            self.cfg.thermal_reactive = True
        else:
            self.cfg.thermal_reactive = False
            self.cfg.aura_mode = mode_id
        save_config(self.cfg)
        self._refresh_aura_mode_styles()
        self._kbd_preview.update_aura(
            self.cfg.aura_color,
            self.cfg.aura_brightness,
            "static" if self.cfg.thermal_reactive else self.cfg.aura_mode,
            self.cfg.aura_speed,
        )

    def _on_set_aura_speed(self, speed_id: str) -> None:
        self.cfg.aura_speed = speed_id
        save_config(self.cfg)
        self._refresh_aura_speed_styles()
        self._kbd_preview.update_aura(
            self.cfg.aura_color,
            self.cfg.aura_brightness,
            "static" if self.cfg.thermal_reactive else self.cfg.aura_mode,
            speed_id,
        )

    def _on_pick_quick_color(self, hex_c: str) -> None:
        self.cfg.aura_color = hex_c
        self._color1_btn.set_rgba(_rgba_from_hex(hex_c))
        self._kbd_preview.update_aura(hex_c, self.cfg.aura_brightness)

    def _on_aura_color_changed(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        hex_c = _hex_from_rgba(btn.get_rgba())
        self.cfg.aura_color = hex_c
        self._kbd_preview.update_aura(hex_c, self.cfg.aura_brightness)

    def _on_set_kbd_brightness(self, level: str) -> None:
        self.cfg.aura_brightness = level
        save_config(self.cfg)
        for lvl, btn in self._kbd_br_btns.items():
            btn.add_css_class("active") if lvl == level else btn.remove_css_class("active")
        self._kbd_preview.update_aura(self.cfg.aura_color, level)
        self._run_async(
            lambda: self.hw.set_kbd_brightness(level),
            lambda r: self._set_status(r[1]),
        )
        if self.cfg.mouse_sync_aura and not self.cfg.thermal_reactive:
            self._peripherals.sync_from_aura(self.cfg.aura_mode, self.cfg.aura_color, self.cfg.aura_speed, level)

    def _on_mouse_sync_aura_changed(self, enabled: bool) -> None:
        self.cfg.mouse_sync_aura = enabled
        save_config(self.cfg)

    def _on_mouse_battery_updated(self, bat: Optional[object]) -> None:
        if self._metric_mouse is None:
            return
        if bat is None:
            self._metric_mouse.set_text("Не подключена")
            return
        online = getattr(bat, "online", False)
        if not online:
            self._metric_mouse.set_text("Сон")
            return
        pct = getattr(bat, "percent", 0)
        chg = " ⚡" if getattr(bat, "charging", False) else ""
        self._metric_mouse.set_text(f"{pct}%{chg}")

    def _on_apply_aura(self, _btn: Gtk.Button) -> None:
        c1 = _hex_from_rgba(self._color1_btn.get_rgba())
        self.cfg.aura_color = c1
        save_config(self.cfg)

        if self.cfg.thermal_reactive:
            self._last_thermal_sent_temp = None
            self._set_status("Режим «По температуре» включён — цвет синхронизируется с CPU")
            return

        mode = self.cfg.aura_mode
        spd = self.cfg.aura_speed
        self._kbd_preview.update_aura(c1, self.cfg.aura_brightness, mode, spd)
        self._set_status("Применение подсветки Aura...")
        self._run_async(
            lambda: self.hw.set_aura_effect(mode, c1, self.cfg.aura_color2, spd),
            lambda r: self._set_status(r[1]),
        )
        if self.cfg.mouse_sync_aura:
            self._peripherals.sync_from_aura(mode, c1, spd, self.cfg.aura_brightness)

    # --- Settings Handlers ---

    def _on_autostart_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        ok, msg = self.hw.set_autostart(sw.get_active(), self.cfg.start_minimized)
        self._set_status(msg if ok else f"Ошибка: {msg}")

    def _on_start_min_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        self.cfg.start_minimized = sw.get_active()
        save_config(self.cfg)
        if self._autostart_switch.get_active():
            ok, msg = self.hw.set_autostart(True, self.cfg.start_minimized)
            self._set_status(msg if ok else f"Ошибка: {msg}")

    def _on_bind_hotkey(self, _btn: Gtk.Button) -> None:
        self._set_status("Привязка клавиши Armoury Crate...")
        self._run_async(
            self.hw.bind_armoury_hotkey,
            lambda r: self._set_status(r[1] if r[0] else f"Ошибка: {r[1]}"),
        )

    def _on_install_rules(self, _btn: Gtk.Button) -> None:
        self._set_status("Запрос прав для установки правил Polkit + udev...")

        def _work():
            ok, msg = self.hw.install_passwordless_rules()
            priv = self.hw.get_privilege_status()
            return ok, msg, priv

        def _done(res) -> None:
            ok, msg, priv = res
            self._update_privilege_ui(priv)
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)

    def _on_remove_rules(self, _btn: Gtk.Button) -> None:
        self._set_status("Удаление правил Polkit + udev...")

        def _work():
            ok, msg = self.hw.remove_passwordless_rules()
            priv = self.hw.get_privilege_status()
            return ok, msg, priv

        def _done(res) -> None:
            ok, msg, priv = res
            self._update_privilege_ui(priv)
            self._set_status(msg if ok else f"Ошибка: {msg}")

        self._run_async(_work, _done)


class EclipseApp(Adw.Application):
    """Libadwaita single-instance application with tray & --toggle support."""

    def __init__(self) -> None:
        super().__init__(
            application_id="io.github.lastmeee.Eclipse",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._win: Optional[EclipseWindow] = None
        self._tray: Optional[EclipseTray] = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda _a, _p: self._quit_app())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])

    def _ensure_window_and_tray(self) -> None:
        if self._win is None:
            self._win = EclipseWindow(self)
        if self._tray is None:
            self._tray = EclipseTray(on_toggle=self._toggle_window, on_quit=self._quit_app)

    def _toggle_window(self) -> None:
        if self._win is None:
            self._ensure_window_and_tray()
        assert self._win is not None
        if self._win.is_visible():
            self._win.set_visible(False)
        else:
            self._win.present()

    def _quit_app(self) -> None:
        if self._tray is not None:
            self._tray.destroy()
            self._tray = None
        if self._win is not None:
            self._win.force_quit()
        self.quit()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        args = command_line.get_arguments()
        self._ensure_window_and_tray()
        assert self._win is not None
        if "--toggle" in args:
            self._toggle_window()
        elif "--minimized" in args:
            # Stay hidden in system tray
            pass
        else:
            self._win.present()
        return 0
