"""Smoke tests for Eclipse Linux hardware backend, theme CSS, widgets, tray, and config."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, Gtk  # noqa: E402

from eclipse_linux import config as cfg_mod  # noqa: E402
from eclipse_linux.hardware import HardwareBackend  # noqa: E402
from eclipse_linux.theme import PRESETS, build_css  # noqa: E402
from eclipse_linux.tray import DBUSMENU_XML, SNI_XML, EclipseTray  # noqa: E402
from eclipse_linux.widgets import KeyboardPreview, TelemetryRing  # noqa: E402


class TestEclipseLinuxSmoke(unittest.TestCase):
    def test_all_themes_parse_cleanly_in_gtk4(self) -> None:
        for preset in PRESETS:
            css = build_css(preset)
            provider = Gtk.CssProvider()
            errors: list[str] = []
            provider.connect("parsing-error", lambda _p, _sec, err: errors.append(err.message))
            provider.load_from_string(css)
            self.assertEqual(errors, [], f"CSS parsing errors in {preset.id}: {errors}")

    def test_config_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            tmp_file = tmp_dir / "config.json"
            with patch.object(cfg_mod, "CONFIG_DIR", tmp_dir), patch.object(cfg_mod, "CONFIG_FILE", tmp_file):
                c = cfg_mod.EclipseConfig(
                    theme_id="carbon-cyan",
                    gpu_optimized=True,
                    tdp_spl=55,
                    gpu_power_limit=95,
                    start_minimized=True,
                    mouse_sync_aura=True,
                )
                cfg_mod.save_config(c)
                loaded = cfg_mod.load_config()
                self.assertEqual(loaded.theme_id, "carbon-cyan")
                self.assertTrue(loaded.gpu_optimized)
                self.assertEqual(loaded.tdp_spl, 55)
                self.assertEqual(loaded.gpu_power_limit, 95)
                self.assertTrue(loaded.start_minimized)
                self.assertTrue(loaded.mouse_sync_aura)

    def test_peripherals_bridge_fault_isolation(self) -> None:
        from eclipse_linux.peripherals_bridge import PeripheralsBridge

        with patch("builtins.__import__", side_effect=ImportError("missing peripherals")):
            bridge = PeripheralsBridge()
            self.assertFalse(bridge.available)
            self.assertIsNone(bridge.poll_mouse_battery())
            bridge.apply_palette({})
            bridge.refresh()
            bridge.sync_from_aura("static", "38BDF8", "med", "med")

    def test_tray_xml_and_instantiation(self) -> None:
        sni = Gio.DBusNodeInfo.new_for_xml(SNI_XML)
        menu = Gio.DBusNodeInfo.new_for_xml(DBUSMENU_XML)
        self.assertEqual(sni.interfaces[0].name, "org.kde.StatusNotifierItem")
        self.assertEqual(menu.interfaces[0].name, "com.canonical.dbusmenu")
        tray = EclipseTray(on_toggle=lambda: None, on_quit=lambda: None)
        self.assertTrue(tray.is_registered)
        tray.destroy()

    def test_autostart_and_privilege_status(self) -> None:
        hw = HardwareBackend()
        priv = hw.get_privilege_status()
        self.assertIn("asusd_active", priv)
        self.assertIn("polkit_rule_installed", priv)
        self.assertIn("kbd_rgb_writable", priv)
        self.assertIn("ryzen_smu_loaded", priv)
        self.assertIn("ryzen_smu_autoload", priv)
        self.assertIn("eac_locked_kernel", priv)
        self.assertTrue(priv["polkit_rule_installed"])

        with tempfile.TemporaryDirectory() as tmp:
            fake_desktop = Path(tmp) / "io.github.lastmeee.Eclipse.desktop"
            with patch.object(HardwareBackend, "AUTOSTART_FILE", fake_desktop):
                self.assertFalse(hw.is_autostart_enabled())
                ok, _ = hw.set_autostart(True, minimized=True)
                self.assertTrue(ok)
                self.assertTrue(hw.is_autostart_enabled())
                self.assertIn("--minimized", fake_desktop.read_text(encoding="utf-8"))
                ok2, _ = hw.set_autostart(False)
                self.assertTrue(ok2)
                self.assertFalse(hw.is_autostart_enabled())

    def test_widgets_and_telemetry_ring(self) -> None:
        ring = TelemetryRing("CPU")
        ring.set_theme(PRESETS[0])
        ring.update_data(55.0, "12%", "2.95 ГГц")
        self.assertEqual(ring.usage_text, "12%")

        kbd = KeyboardPreview()
        kbd.set_theme(PRESETS[0])
        for mode in ("static", "breathe", "color-cycle", "strobe"):
            kbd.update_aura("F20D2F", "high", mode=mode, speed="med")
            r, g, b, glow = kbd._effective_color_and_glow()
            self.assertGreaterEqual(glow, 0.0)
            self.assertLessEqual(glow, 1.0)
            self.assertTrue(0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0)

    def test_live_hardware_reads_and_gpu_limits(self) -> None:
        hw = HardwareBackend()
        info = hw.get_system_info()
        self.assertTrue(len(info.product_name) > 0)

        prof = hw.get_profile()
        self.assertIn(prof, ("Silent", "Balanced", "Turbo"))

        armoury = hw.get_armoury()
        self.assertIn("gpu_mux_mode", armoury)

        gpu_pl = hw.get_gpu_power_limits()
        self.assertTrue(gpu_pl.available)
        self.assertLess(gpu_pl.min_w, gpu_pl.max_w)
        self.assertGreaterEqual(gpu_pl.current_w, gpu_pl.min_w)
        self.assertLessEqual(gpu_pl.current_w, gpu_pl.max_w)

        gpu_clk = hw.get_gpu_clock_info()
        self.assertTrue(gpu_clk.available)
        self.assertGreaterEqual(gpu_clk.max_mhz, 1200)

        bat_limit = hw.get_battery_limit()
        self.assertGreaterEqual(bat_limit, 20)
        self.assertLessEqual(bat_limit, 100)

        curves = hw.get_fan_curves("Balanced")
        self.assertIn("CPU", curves)
        self.assertIn("GPU", curves)
        self.assertEqual(len(curves["CPU"].points), 8)

        orig_cpu = curves["CPU"]
        try:
            ok, msg = hw.set_fan_curve("Balanced", "CPU", orig_cpu.points, True)
            self.assertTrue(ok, msg)
            after = hw.get_fan_curves("Balanced")["CPU"]
            self.assertTrue(after.enabled)
        finally:
            hw.set_fan_curve("Balanced", "CPU", orig_cpu.points, orig_cpu.enabled)

        out_name, modes = hw.get_display_modes()
        self.assertTrue(len(out_name) > 0)
        self.assertGreaterEqual(len(modes), 1)

        snap = hw.read_telemetry()
        self.assertIsNotNone(snap.cpu_temp)
        self.assertGreater(snap.ram_total_gb, 0.0)
        self.assertIsNotNone(snap.cpu_fan_rpm)
        self.assertIsNotNone(snap.battery_limit_pct)
        self.assertIsNotNone(snap.battery_power_w)


    def test_apply_ryzen_tdp_smu_and_eac_handling(self) -> None:
        hw = HardwareBackend()
        with (
            patch.object(hw, "is_ryzen_smu_loaded", return_value=True),
            patch.object(hw, "is_eac_locked_kernel", return_value=False),
            patch("eclipse_linux.hardware._run", return_value=(True, "Sucessfully set stapm_limit")) as mock_run,
        ):
            ok, msg = hw.apply_ryzen_tdp(45, 55, 65)
            self.assertTrue(ok)
            self.assertIn("через ryzen_smu", msg)
            self.assertEqual(mock_run.call_count, 1)

        with (
            patch.object(hw, "is_ryzen_smu_loaded", return_value=False),
            patch.object(hw, "is_eac_locked_kernel", return_value=True),
            patch(
                "eclipse_linux.hardware._run",
                return_value=(False, "PCI Bus is not writeable, check secure boot\nno compatible ryzen_smu kernel module found"),
            ),
        ):
            ok, msg = hw.apply_ryzen_tdp(45, 55, 65)
            self.assertFalse(ok)
            self.assertIn("linux-cachyos-eac", msg)
            self.assertIn("linux-cachyos", msg)


if __name__ == "__main__":
    unittest.main()
