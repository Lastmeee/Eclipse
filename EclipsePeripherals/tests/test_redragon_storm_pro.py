"""Unit and GTK4 UI smoke tests for EclipsePeripherals (Redragon Storm Pro)."""

from __future__ import annotations

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")

from eclipse_peripherals.gtk_ui import MousePreview, PeripheralsPage  # noqa: E402
from eclipse_peripherals.models import MouseLighting  # noqa: E402
from eclipse_peripherals.protocol import (  # noqa: E402
    CMD_BATTERY,
    CMD_ONLINE,
    build_eeprom_image,
    build_packet,
    checksum_55,
    diff_eeprom_chunks,
    dpi_to_reg,
    parse_eeprom,
    reg_to_dpi,
)
from eclipse_peripherals.service import MouseService  # noqa: E402
from eclipse_peripherals.transport import MockHidTransport  # noqa: E402

# Real 256-byte EEPROM dump captured from connected Redragon M808-KS Storm Pro (25a7:fa07)
LIVE_STORM_PRO_DUMP = bytes.fromhex(
    "0451055000550055005500550b0b003f17170027"
    "2f2f00f75f5f0097bdbd00dbbdbd00dbbdbd00db"
    "bdbd00dbff0000560000ff5600ff0056ffff0057"
    "ff8000d6ff00ff57ff7d7d5c7d7dff5c015480d5"
    "03520055ff00ff57035280d50352005501010053"
    "01020052010400500108004c0110004400000055"
    "0900004c00000055000000550700004e02020051"
    "0203005000000055000000550000005500000055"
    "000000ff13ff440055ff" + ("ff" * 86)
)


class TestRedragonStormPro(unittest.TestCase):
    def test_packet_checksum_55(self) -> None:
        p_on = build_packet(CMD_ONLINE)
        self.assertEqual(len(p_on), 17)
        self.assertEqual(sum(p_on) & 0xFF, 0x55)
        self.assertEqual(p_on[-1], 0x4A)

        p_bat = build_packet(CMD_BATTERY)
        self.assertEqual(sum(p_bat) & 0xFF, 0x55)
        self.assertEqual(p_bat[-1], 0x49)

    def test_parse_live_eeprom_dump(self) -> None:
        self.assertEqual(len(LIVE_STORM_PRO_DUMP), 256)
        st = parse_eeprom(LIVE_STORM_PRO_DUMP)
        self.assertEqual(st.polling_hz, 250)
        self.assertEqual(st.dpi_stage_count, 5)
        self.assertEqual(st.active_dpi_index, 0)
        self.assertEqual([s.dpi_x for s in st.dpi_stages[:5]], [1000, 2000, 4000, 8000, 16000])
        self.assertEqual(
            [s.color_hex for s in st.dpi_stages[:5]],
            ["FF0000", "0000FF", "00FF00", "FFFF00", "FF8000"],
        )
        self.assertEqual(st.lighting.mode_id, 3)
        self.assertEqual(st.lighting.color_hex, "FF00FF")
        self.assertEqual(st.lighting.brightness, 0x80)
        self.assertEqual(st.lighting.speed, 3)

    def test_dpi_roundtrip(self) -> None:
        for dpi in (400, 800, 1000, 1200, 1600, 2000, 3200, 4000, 8000, 16000):
            reg = dpi_to_reg(dpi)
            self.assertEqual(reg_to_dpi(reg), dpi)

    def test_minimal_diff_and_button_table_protection(self) -> None:
        mock = MockHidTransport(initial_eeprom=LIVE_STORM_PRO_DUMP)
        with tempfile.TemporaryDirectory() as tmp:
            svc = MouseService(transport=mock, backup_path=Path(tmp) / "bak.bin")
            ok, _msg, st = svc.set_polling_rate(1000)
            self.assertTrue(ok)
            self.assertIsNotNone(st)
            assert st is not None
            self.assertEqual(st.polling_hz, 1000)

            # Only address 0x0000 (2 bytes: 01 54) should have been written
            self.assertEqual(len(mock.write_log), 1)
            addr, payload = mock.write_log[0]
            self.assertEqual(addr, 0x0000)
            self.assertEqual(payload, bytes((0x01, 0x54)))

            # Button bindings 0x0060..0x00FF must remain byte-for-byte identical
            self.assertEqual(bytes(mock.eeprom[0x60:]), LIVE_STORM_PRO_DUMP[0x60:])

            # Backup must exist and contain the original 250Hz dump
            self.assertTrue(svc.has_backup())
            self.assertEqual(svc.backup_path.read_bytes(), LIVE_STORM_PRO_DUMP)

            # Restore backup and verify
            ok2, _msg2, st2 = svc.restore_backup()
            self.assertTrue(ok2)
            assert st2 is not None
            self.assertEqual(st2.polling_hz, 250)
            self.assertEqual(bytes(mock.eeprom), LIVE_STORM_PRO_DUMP)

    def test_lighting_sync_skips_thermal(self) -> None:
        mock = MockHidTransport(initial_eeprom=LIVE_STORM_PRO_DUMP)
        with tempfile.TemporaryDirectory() as tmp:
            svc = MouseService(transport=mock, backup_path=Path(tmp) / "bak.bin")
            ok_th, _, _ = svc.sync_from_aura("thermal", "F20D2F", "med", "high")
            self.assertFalse(ok_th)

            ok_st, _, st = svc.sync_from_aura("static", "38BDF8", "high", "high")
            self.assertTrue(ok_st)
            assert st is not None
            self.assertEqual(st.lighting.color_hex, "38BDF8")
            self.assertEqual(st.lighting.brightness, 0xFF)
            self.assertEqual(checksum_55(mock.eeprom[0x54:0x57]), mock.eeprom[0x57])

    def test_gtk_ui_smoke(self) -> None:
        mock = MockHidTransport(initial_eeprom=LIVE_STORM_PRO_DUMP)
        with tempfile.TemporaryDirectory() as tmp:
            svc = MouseService(transport=mock, backup_path=Path(tmp) / "bak.bin")
            ex = ThreadPoolExecutor(max_workers=1)
            try:
                page = PeripheralsPage(
                    service=svc,
                    executor=ex,
                    on_status=lambda _m: None,
                    on_battery_updated=lambda _b: None,
                    get_aura_state=lambda: {"mode": "static", "color": "38BDF8", "speed": "med", "brightness": "med"},
                    initial_sync_aura=False,
                    on_sync_aura_changed=lambda _v: None,
                )
                page.set_palette({"bg_inset": "#080A0F", "bg_card_alt": "#161B26", "accent": "#38BDF8"})
                preview = MousePreview()
                preview.update_state(2, "38BDF8", 0xFF, 3, "FF0000", 1600, online=True)
                self.assertEqual(len(build_eeprom_image(LIVE_STORM_PRO_DUMP, parse_eeprom(LIVE_STORM_PRO_DUMP))), 256)
            finally:
                ex.shutdown(wait=False)

    def test_permission_denied_state(self) -> None:
        mock = MockHidTransport(initial_eeprom=LIVE_STORM_PRO_DUMP, permission_denied=True)
        with tempfile.TemporaryDirectory() as tmp:
            svc = MouseService(transport=mock, backup_path=Path(tmp) / "bak.bin")
            st = svc.read_state()
            self.assertTrue(st.connected)
            self.assertFalse(st.online)
            self.assertTrue(st.permission_denied)
            self.assertEqual(st.device_path, "/dev/hidraw-mock")


if __name__ == "__main__":
    unittest.main()
