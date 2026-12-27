"""Smoke tests for Eclipse Linux hardware backend, theme CSS, widgets, tray, and config."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, Gtk  # noqa: E402

from eclipse_linux import config as cfg_mod  # noqa: E402
from eclipse_linux.hardware import MEM_NVML_SCALE, HardwareBackend  # noqa: E402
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
                    gpu_max_clock_mhz=2550,
                    gpu_clock_offset_mhz=150,
                    gpu_mem_offset_mhz=1000,
                    start_minimized=True,
                    mouse_sync_aura=True,
                )
                cfg_mod.save_config(c)
                loaded = cfg_mod.load_config()
                self.assertEqual(loaded.theme_id, "carbon-cyan")
                self.assertTrue(loaded.gpu_optimized)
                self.assertEqual(loaded.tdp_spl, 55)
                self.assertEqual(loaded.gpu_power_limit, 95)
                self.assertEqual(loaded.gpu_max_clock_mhz, 2550)
                self.assertEqual(loaded.gpu_clock_offset_mhz, 150)
                self.assertEqual(loaded.gpu_mem_offset_mhz, 1000)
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
        self.assertEqual(HardwareBackend.MOUSE_UDEV_RULE.name, "70-eclipse-mouse.rules")
        self.assertIn("eac_locked_kernel", priv)
        self.assertIn("nvml_available", priv)
        self.assertIn("gpu_helper_installed", priv)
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

    def test_gpu_tuning_live_read(self) -> None:
        hw = HardwareBackend()
        tune = hw.get_gpu_tuning_info(allow_wake=True)
        self.assertTrue(tune.available)
        self.assertLess(tune.core_min_mhz, 0)
        self.assertGreater(tune.core_max_mhz, 0)
        self.assertLess(tune.mem_min_nvml, 0)
        self.assertGreater(tune.mem_max_nvml, 0)

    def test_gpu_tuning_helper_validation_and_apply(self) -> None:
        helper = HardwareBackend.LOCAL_GPU_TUNE_HELPER
        self.assertTrue(helper.exists())

        res_status = subprocess.run([str(helper), "--status"], capture_output=True, text=True, check=False)
        self.assertEqual(res_status.returncode, 0, res_status.stderr)
        data = json.loads(res_status.stdout)
        self.assertTrue(data["available"])

        for bad_args in (["--core-offset", "999"], ["--mem-offset-nvml", "9999"], ["--max-clock", "300"]):
            bad = subprocess.run([str(helper), *bad_args], capture_output=True, text=True, check=False)
            self.assertNotEqual(bad.returncode, 0, f"Expected failure for {bad_args}")

        hw = HardwareBackend()
        with (
            patch.object(hw, "get_gpu_clock_info") as mock_clk,
            patch.object(hw, "get_gpu_tuning_info") as mock_tune,
            patch("eclipse_linux.hardware._run", return_value=(True, "")) as mock_run,
        ):
            mock_clk.return_value.available = True
            mock_clk.return_value.max_mhz = 3090
            mock_tune.return_value.available = True
            mock_tune.return_value.core_offset_mhz = 150
            mock_tune.return_value.mem_offset_nvml = 1000 * MEM_NVML_SCALE

            ok, msg = hw.apply_gpu_tuning(150, 1000, 2550)
            self.assertTrue(ok, msg)
            self.assertIn("+150 МГц", msg)
            cmd = mock_run.call_args[0][0]
            self.assertEqual(cmd[0], "pkexec")
            self.assertIn("--core-offset", cmd)
            self.assertEqual(cmd[cmd.index("--core-offset") + 1], "150")
            self.assertEqual(cmd[cmd.index("--mem-offset-nvml") + 1], str(1000 * MEM_NVML_SCALE))
            self.assertEqual(cmd[cmd.index("--max-clock") + 1], "2550")

            ok_rst, msg_rst = hw.reset_gpu_tuning()
            self.assertTrue(ok_rst, msg_rst)
            rst_cmd = mock_run.call_args[0][0]
            self.assertEqual(rst_cmd[-1], "--reset")

    def test_gpu_wmi_config_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            tmp_file = tmp_dir / "config.json"
            with patch.object(cfg_mod, "CONFIG_DIR", tmp_dir), patch.object(cfg_mod, "CONFIG_FILE", tmp_file):
                c = cfg_mod.EclipseConfig(
                    gpu_dynamic_boost_w=25,
                    gpu_temp_target_c=87,
                    gpu_wmi_persist_boot=True,
                    gpu_wmi_auto_turbo=True,
                )
                cfg_mod.save_config(c)
                loaded = cfg_mod.load_config()
                self.assertEqual(loaded.gpu_dynamic_boost_w, 25)
                self.assertEqual(loaded.gpu_temp_target_c, 87)
                self.assertTrue(loaded.gpu_wmi_persist_boot)
                self.assertTrue(loaded.gpu_wmi_auto_turbo)

    def test_gpu_wmi_helper_validation_and_status(self) -> None:
        helper = HardwareBackend.LOCAL_GPU_TUNE_HELPER
        res_status = subprocess.run([str(helper), "--wmi-status"], capture_output=True, text=True, check=False)
        self.assertEqual(res_status.returncode, 0, res_status.stderr)
        data = json.loads(res_status.stdout)
        self.assertIn("available", data)
        self.assertIn("dynamic_boost_w", data)
        self.assertIn("temp_target_c", data)
        self.assertIn("base_tgp_w", data)
        self.assertIn("persist_boot", data)

        for bad_args in (["--dynamic-boost", "99"], ["--dynamic-boost", "2"], ["--temp-target", "95"], ["--temp-target", "50"]):
            bad = subprocess.run([str(helper), *bad_args], capture_output=True, text=True, check=False)
            self.assertNotEqual(bad.returncode, 0, f"Expected failure for {bad_args}")

    def test_gpu_wmi_backend_methods(self) -> None:
        hw = HardwareBackend()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            boost_file = tmp_dir / "nv_dynamic_boost"
            temp_file = tmp_dir / "nv_temp_target"
            base_file = tmp_dir / "nv_base_tgp"
            conf_file = tmp_dir / "eclipse-gpu-limits.conf"
            boost_file.write_text("25\n", encoding="ascii")
            temp_file.write_text("87\n", encoding="ascii")
            base_file.write_text("55\n", encoding="ascii")
            conf_file.write_text('{"dynamic_boost_w": 25, "temp_target_c": 87}\n', encoding="utf-8")

            with (
                patch.object(HardwareBackend, "ASUS_WMI_NV_BOOST", boost_file),
                patch.object(HardwareBackend, "ASUS_WMI_NV_TEMP", temp_file),
                patch.object(HardwareBackend, "ASUS_ARMOURY_BASE_TGP", base_file),
                patch.object(HardwareBackend, "GPU_LIMITS_CONF", conf_file),
                patch("eclipse_linux.hardware._run", return_value=(True, "active")) as mock_run,
            ):
                wmi = hw.get_gpu_wmi_limits()
                self.assertTrue(wmi.available)
                self.assertEqual(wmi.dynamic_boost_w, 25)
                self.assertEqual(wmi.temp_target_c, 87)
                self.assertEqual(wmi.base_tgp_w, 55)
                self.assertTrue(wmi.persist_boot)
                self.assertTrue(wmi.nvidia_powerd_active)

                with (
                    patch.object(hw, "get_profile", return_value="Balanced"),
                    patch.object(hw, "set_profile", return_value=(True, "OK")) as mock_prof,
                    patch.object(hw, "get_gpu_power_limits") as mock_pl,
                ):
                    mock_pl.return_value.available = True
                    mock_pl.return_value.current_w = 100
                    ok, msg = hw.apply_gpu_wmi_limits(25, 87, persist_boot=True, ensure_turbo=True)
                    self.assertTrue(ok, msg)
                    mock_prof.assert_called_once_with("Turbo")
                    self.assertIn("TGP 100 Вт", msg)
                    self.assertIn("+25 Вт", msg)
                    self.assertIn("87 °C", msg)
                    pkexec_calls = [c[0][0] for c in mock_run.call_args_list if c[0][0][0] == "pkexec"]
                    self.assertEqual(len(pkexec_calls), 1)
                    cmd = pkexec_calls[0]
                    self.assertEqual(cmd[0], "pkexec")
                    self.assertEqual(cmd[cmd.index("--dynamic-boost") + 1], "25")
                    self.assertEqual(cmd[cmd.index("--temp-target") + 1], "87")
                    self.assertEqual(cmd[cmd.index("--persist") + 1], "1")

                ok_rst, msg_rst = hw.reset_gpu_wmi_limits()
                self.assertTrue(ok_rst, msg_rst)
                rst_cmd = mock_run.call_args[0][0]
                self.assertEqual(rst_cmd[-3:], ["--wmi-reset", "--persist", "0"])

    def test_window_layout_compact_after_telemetry(self) -> None:
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, GLib
        from eclipse_linux.app import EclipseApp, EclipseWindow

        if Gdk.Display.get_default() is None:
            try:
                Adw.init()
            except Exception as exc:
                self.skipTest(f"No display available: {exc}")
        if Gdk.Display.get_default() is None:
            self.skipTest("No GDK display available")

        app = EclipseApp()
        with (
            patch.object(EclipseWindow, "_load_initial_state", lambda _self: None),
            patch.object(GLib, "timeout_add", lambda *_a, **_k: 0),
        ):
            win = EclipseWindow(app)

        win._sys_lbl.set_text("ASUS TUF Gaming A18 FA808UP · AMD Ryzen 7 260 w/ Radeon 780M Graphics")
        win._metric_ram.set_text("8.1 / 31 ГБ (27%)")
        win._metric_nvme.set_text("33°C")
        win._metric_fan_cpu.set_text("4400 об/мин")
        win._metric_fan_gpu.set_text("3400 об/мин")
        win._metric_battery.set_text("80% (Не заряжается · лимит 80%)")
        win._status_lbl.set_text(
            "Лимиты GPU применены: TGP 100 Вт, Dynamic Boost +25 Вт, T.Target 87 °C (сохранено для автозагрузки)"
        )
        win._gpu_mem_val_lbl.set_text("+1250 МГц (+2500 MT/s)")

        self.assertFalse(win._stack.get_hhomogeneous())
        win_min_w = win.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        self.assertLessEqual(win_min_w, 1140, f"Window min width too wide: {win_min_w}")

        for page_id in ("overview", "performance", "aura", "peripherals", "settings"):
            sc = win._stack.get_child_by_name(page_id)
            if sc is None:
                continue
            page_min_w = sc.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            self.assertLessEqual(page_min_w, 1140, f"Page {page_id} min width too wide: {page_min_w}")

    def test_game_profiles_defaults_and_round_trip(self) -> None:
        from eclipse_linux import profiles as prof_mod

        defaults = prof_mod.default_profiles()
        by_id = {p.id: p for p in defaults}
        self.assertEqual(set(by_id.keys()), {"everyday", "dota2", "fortnite", "aaa-gpu"})
        self.assertFalse(by_id["fortnite"].apply_cpu_tdp)
        self.assertEqual(by_id["aaa-gpu"].gpu_dynamic_boost_w, 25)
        self.assertEqual(by_id["aaa-gpu"].gpu_temp_target_c, 87)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            tmp_file = tmp_dir / "profiles.json"
            with patch.object(prof_mod, "CONFIG_DIR", tmp_dir), patch.object(prof_mod, "PROFILES_FILE", tmp_file):
                modified = list(defaults)
                modified[2].gpu_temp_target_c = 83
                custom_id = prof_mod.make_custom_profile_id("Тест Игра", {p.id for p in modified})
                modified.append(
                    prof_mod.GameProfile(
                        id=custom_id,
                        name="Тест Игра",
                        description="Свой профиль",
                        builtin=False,
                        asus_profile="Turbo",
                        apply_cpu_tdp=False,
                    )
                )
                prof_mod.save_profiles(modified)
                loaded = prof_mod.load_profiles()
                loaded_by_id = {p.id: p for p in loaded}
                self.assertIn(custom_id, loaded_by_id)
                self.assertEqual(loaded_by_id["fortnite"].gpu_temp_target_c, 83)

                fresh_fn = prof_mod.reset_builtin_profile("fortnite")
                self.assertIsNotNone(fresh_fn)
                assert fresh_fn is not None
                self.assertEqual(fresh_fn.gpu_temp_target_c, 85)
                self.assertFalse(fresh_fn.apply_cpu_tdp)

                tmp_file.write_text(
                    json.dumps([{"id": "only-custom", "name": "Custom", "builtin": False}]),
                    encoding="utf-8",
                )
                merged = prof_mod.load_profiles()
                merged_ids = {p.id for p in merged}
                self.assertIn("only-custom", merged_ids)
                self.assertTrue({"everyday", "dota2", "fortnite", "aaa-gpu"}.issubset(merged_ids))

    def test_apply_game_profile_full_and_eac_skip(self) -> None:
        from eclipse_linux.profiles import default_profiles

        by_id = {p.id: p for p in default_profiles()}
        hw = HardwareBackend()
        hw._last_dgpu_disabled = False

        with tempfile.TemporaryDirectory() as tmp:
            boost_file = Path(tmp) / "nv_dynamic_boost"
            temp_file = Path(tmp) / "nv_temp_target"
            boost_file.write_text("5\n", encoding="ascii")
            temp_file.write_text("75\n", encoding="ascii")

            # 1. aaa-gpu on normal kernel: full order + combined pkexec without --persist
            call_order: list[str] = []
            with (
                patch.object(HardwareBackend, "ASUS_WMI_NV_BOOST", boost_file),
                patch.object(HardwareBackend, "ASUS_WMI_NV_TEMP", temp_file),
                patch.object(hw, "set_profile", side_effect=lambda p: (call_order.append(f"profile:{p}"), (True, "OK"))[1]),
                patch.object(hw, "set_fan_curve", side_effect=lambda p, f, pts, en: (call_order.append(f"fan:{p}:{f}"), (True, "OK"))[1]),
                patch.object(hw, "get_gpu_clock_info") as mock_clk,
                patch.object(hw, "is_eac_locked_kernel", return_value=False),
                patch.object(hw, "is_ryzen_smu_loaded", return_value=True),
                patch.object(hw, "apply_ryzen_tdp", side_effect=lambda s, p, f: (call_order.append(f"cpu:{s}/{p}/{f}"), (True, "OK"))[1]) as mock_cpu,
                patch.object(hw, "get_display_modes", return_value=("eDP-1", [])),
                patch.object(hw, "set_armoury", side_effect=lambda a, v: (call_order.append(f"armoury:{a}={v}"), (True, "OK"))[1]),
                patch("eclipse_linux.hardware._run", side_effect=lambda cmd, timeout=5.0: (call_order.append("pkexec"), (True, ""))[1]) as mock_run,
            ):
                mock_clk.return_value.available = True
                mock_clk.return_value.max_mhz = 3090
                res = hw.apply_game_profile(by_id["aaa-gpu"])
                self.assertTrue(res.ok, res.summary)
                self.assertEqual(
                    call_order,
                    ["profile:Turbo", "fan:Turbo:CPU", "fan:Turbo:GPU", "pkexec", "cpu:35/45/55", "armoury:panel_overdrive=1"],
                )
                gpu_cmd = mock_run.call_args[0][0]
                self.assertEqual(gpu_cmd[0], "pkexec")
                self.assertNotIn("--persist", gpu_cmd)
                self.assertEqual(gpu_cmd[gpu_cmd.index("--dynamic-boost") + 1], "25")
                self.assertEqual(gpu_cmd[gpu_cmd.index("--temp-target") + 1], "87")
                self.assertEqual(gpu_cmd[gpu_cmd.index("--core-offset") + 1], "180")
                self.assertEqual(gpu_cmd[gpu_cmd.index("--mem-offset-nvml") + 1], str(1250 * MEM_NVML_SCALE))
                self.assertEqual(gpu_cmd[gpu_cmd.index("--max-clock") + 1], "0")
                mock_cpu.assert_called_once_with(35, 45, 55)

            # 2. fortnite profile: apply_cpu_tdp is False -> ryzenadj skipped
            with (
                patch.object(HardwareBackend, "ASUS_WMI_NV_BOOST", boost_file),
                patch.object(HardwareBackend, "ASUS_WMI_NV_TEMP", temp_file),
                patch.object(hw, "set_profile", return_value=(True, "OK")),
                patch.object(hw, "set_fan_curve", return_value=(True, "OK")),
                patch.object(hw, "get_gpu_clock_info") as mock_clk,
                patch.object(hw, "apply_ryzen_tdp") as mock_cpu,
                patch.object(hw, "get_display_modes", return_value=("eDP-1", [])),
                patch.object(hw, "set_armoury", return_value=(True, "OK")),
                patch("eclipse_linux.hardware._run", return_value=(True, "")),
            ):
                mock_clk.return_value.available = True
                mock_clk.return_value.max_mhz = 3090
                res = hw.apply_game_profile(by_id["fortnite"])
                self.assertTrue(res.ok, res.summary)
                mock_cpu.assert_not_called()
                self.assertIn("CPU TDP (выкл. в профиле)", res.skipped_steps)

            # 3. dota2 on EAC-locked kernel without ryzen_smu -> CPU TDP safely skipped
            with (
                patch.object(HardwareBackend, "ASUS_WMI_NV_BOOST", boost_file),
                patch.object(HardwareBackend, "ASUS_WMI_NV_TEMP", temp_file),
                patch.object(hw, "set_profile", return_value=(True, "OK")),
                patch.object(hw, "set_fan_curve", return_value=(True, "OK")),
                patch.object(hw, "get_gpu_clock_info") as mock_clk,
                patch.object(hw, "is_eac_locked_kernel", return_value=True),
                patch.object(hw, "is_ryzen_smu_loaded", return_value=False),
                patch.object(hw, "apply_ryzen_tdp") as mock_cpu,
                patch.object(hw, "get_display_modes", return_value=("eDP-1", [])),
                patch.object(hw, "set_armoury", return_value=(True, "OK")),
                patch("eclipse_linux.hardware._run", return_value=(True, "")),
            ):
                mock_clk.return_value.available = True
                mock_clk.return_value.max_mhz = 3090
                res = hw.apply_game_profile(by_id["dota2"])
                self.assertTrue(res.ok, res.summary)
                mock_cpu.assert_not_called()
                self.assertIn("CPU TDP (ядро EAC)", res.skipped_steps)

    def test_profiles_page_layout_compact(self) -> None:
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, GLib
        from eclipse_linux.app import EclipseApp, EclipseWindow

        if Gdk.Display.get_default() is None:
            try:
                Adw.init()
            except Exception as exc:
                self.skipTest(f"No display available: {exc}")
        if Gdk.Display.get_default() is None:
            self.skipTest("No GDK display available")

        app = EclipseApp()
        with (
            patch.object(EclipseWindow, "_load_initial_state", lambda _self: None),
            patch.object(GLib, "timeout_add", lambda *_a, **_k: 0),
        ):
            win = EclipseWindow(app)

        sc = win._stack.get_child_by_name("profiles")
        self.assertIsNotNone(sc)
        assert sc is not None
        page_min_w = sc.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        self.assertLessEqual(page_min_w, 1140, f"Profiles page min width too wide: {page_min_w}")


if __name__ == "__main__":
    unittest.main()
