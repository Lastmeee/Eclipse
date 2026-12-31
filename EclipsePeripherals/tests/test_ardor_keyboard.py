"""Unit and GTK4 UI smoke tests for ARDOR GAMING Immortality mini (0416:b23c)."""

from __future__ import annotations

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")

from eclipse_peripherals.gtk_ui import (  # noqa: E402
    ArdorKeyboardPanel,
    ArdorKeyboardWidget,
    PeripheralsPage,
)
from eclipse_peripherals.keyboard_models import (  # noqa: E402
    KeyBind,
    KeyboardLighting,
    KeyboardMacro,
    MacroStep,
)
from eclipse_peripherals.keyboard_protocol import (  # noqa: E402
    CMD_FACTORY_RESET,
    CMD_QUERY_KEY_MODES,
    CMD_QUERY_SIDE_MODES,
    CMD_QUERY_SN,
    CMD_QUERY_VERSION,
    CMD_SET_KEY_LIGHT,
    CMD_SET_KEYMAP,
    CMD_SET_MACRO,
    CMD_SET_PER_KEY_RGB,
    CMD_SET_SIDE_LIGHT,
    KEYMAP_LAYER_DEFAULT,
    KEYMAP_LAYER_FN1,
    LAYOUT_61_KEYS,
    LAYOUT_68_KEYS,
    MACRO_MAX_SLOTS,
    PACKET_SIZE,
    REPORT_ID,
    build_factory_reset,
    build_keymap_bytes,
    build_keymap_packets,
    build_lighting_packets,
    build_macro_slot_bytes,
    build_macro_slot_packets,
    build_per_key_packets,
    build_query_key_modes,
    build_query_side_modes,
    build_query_sn,
    build_query_version,
    build_set_light_mode,
    describe_key_bind,
    encode_key_bind,
    gdk_key_to_hid,
    parse_modes_response,
    parse_sn_response,
    parse_version_response,
    scale_per_key_channel,
)
from eclipse_peripherals.keyboard_service import ArdorKeyboardService  # noqa: E402
from eclipse_peripherals.keyboard_transport import MockKeyboardHidTransport  # noqa: E402
from eclipse_peripherals.service import MouseService  # noqa: E402
from eclipse_peripherals.transport import MockHidTransport  # noqa: E402


class TestArdorKeyboardProtocol(unittest.TestCase):
    def test_layouts_and_matrix_indices(self) -> None:
        self.assertEqual(len(LAYOUT_68_KEYS), 68)
        self.assertEqual(len(LAYOUT_61_KEYS), 61)
        slots_68 = [k.slot for k in LAYOUT_68_KEYS]
        slots_61 = [k.slot for k in LAYOUT_61_KEYS]
        self.assertEqual(len(slots_68), len(set(slots_68)))
        self.assertEqual(len(slots_61), len(set(slots_61)))
        self.assertTrue(all(22 <= s < 132 for s in slots_68))
        self.assertTrue(all(22 <= s < 132 for s in slots_61))
        for k in LAYOUT_68_KEYS:
            self.assertEqual(k.slot, k.row * 22 + k.col)
        # Esc on 65%/60% sits at Row 1 Col 0 = slot 22; Left Win = slot 111
        self.assertEqual(next(k for k in LAYOUT_68_KEYS if k.label == "Esc").slot, 22)
        self.assertEqual(next(k for k in LAYOUT_68_KEYS if k.label == "Win").slot, 111)
        self.assertEqual(next(k for k in LAYOUT_68_KEYS if k.is_fn).slot, 121)

    def test_query_builders_and_parsers(self) -> None:
        qv = build_query_version()
        self.assertEqual((len(qv), qv[0], qv[1]), (PACKET_SIZE, REPORT_ID, CMD_QUERY_VERSION))
        resp_v = bytearray(PACKET_SIZE)
        resp_v[0:2] = bytes((REPORT_ID, CMD_QUERY_VERSION))
        resp_v[5:36] = b"2NUC,01,KB,FL,K225CVRGB,V1.05.03"[:31]
        self.assertEqual(parse_version_response(bytes(resp_v)), "2NUC,01,KB,FL,K225CVRGB,V1.05.0")

        qs = build_query_sn()
        self.assertEqual((len(qs), qs[0], qs[1]), (PACKET_SIZE, REPORT_ID, CMD_QUERY_SN))
        resp_s = bytearray(PACKET_SIZE)
        resp_s[0:2] = bytes((REPORT_ID, CMD_QUERY_SN))
        resp_s[6:14] = b"SN123456"
        self.assertEqual(parse_sn_response(bytes(resp_s)), "SN123456")

        qm = build_query_key_modes()
        self.assertEqual((len(qm), qm[0], qm[1]), (PACKET_SIZE, REPORT_ID, CMD_QUERY_KEY_MODES))
        resp_m = bytearray(PACKET_SIZE)
        resp_m[0:2] = bytes((REPORT_ID, CMD_QUERY_KEY_MODES))
        resp_m[6:11] = bytes((0, 1, 2, 3, 0xA5))
        self.assertEqual(parse_modes_response(bytes(resp_m), CMD_QUERY_KEY_MODES), [0, 1, 2, 3])

        qsm = build_query_side_modes()
        self.assertEqual((len(qsm), qsm[0], qsm[1]), (PACKET_SIZE, REPORT_ID, CMD_QUERY_SIDE_MODES))

    def test_lighting_and_per_key_packets(self) -> None:
        pkt = build_set_light_mode(2, 4, 3, "38BDF8", "001122", direction=1, full_color=True, is_side=False)
        self.assertEqual(len(pkt), PACKET_SIZE)
        self.assertEqual(pkt[:17], bytes((
            0x01, CMD_SET_KEY_LIGHT, 0x00, 0x00, 0x00, 0x0E,
            2, 4, 3,
            0x38, 0xBD, 0xF8,
            0x00, 0x11, 0x22,
            1, 1,
        )))
        spkt = build_set_light_mode(4, 3, 2, "FFFFFF", is_side=True)
        self.assertEqual(spkt[1], CMD_SET_SIDE_LIGHT)
        self.assertEqual(spkt[5], 0x0D)

        # Scaling 0..255 -> 0..0xC1
        self.assertEqual(scale_per_key_channel(0), 0)
        self.assertEqual(scale_per_key_channel(255), 0xC1)
        self.assertEqual(scale_per_key_channel(128), (128 * 0xC1) // 255)

        # 8 packets + 1 commit (0x07 effect=0x0A)
        pkts = build_per_key_packets({22: "FF00FF", 125: "00FF00"}, brightness=4)
        self.assertEqual(len(pkts), 9)
        for i in range(7):
            self.assertEqual(pkts[i][:6], bytes((0x01, CMD_SET_PER_KEY_RGB, 0, 0, i, 0x36)))
        self.assertEqual(pkts[7][:6], bytes((0x01, CMD_SET_PER_KEY_RGB, 0, 0, 7, 0x12)))
        # Slot 22 -> pkt 1, key 4 -> offset 6 + 12 = 18
        self.assertEqual(pkts[1][18:21], bytes((0xC1, 0x00, 0xC1)))
        # Slot 125 -> pkt 6 (108..125), key 17 -> offset 6 + 51 = 57
        self.assertEqual(pkts[6][57:60], bytes((0x00, 0xC1, 0x00)))
        # Commit packet
        self.assertEqual(pkts[8][1], CMD_SET_KEY_LIGHT)
        self.assertEqual(pkts[8][6], 0x0A)
        self.assertEqual(pkts[8][7], 4)
        self.assertEqual(pkts[8][16], 1)

        # Side light included when has_side_light=True
        lt = KeyboardLighting(enabled=True, effect_id=3, brightness=3, speed=2, fg_hex="38BDF8")
        lpkts = build_lighting_packets(lt, has_side_light=True)
        self.assertEqual(len(lpkts), 2)
        self.assertEqual(lpkts[1][1], CMD_SET_SIDE_LIGHT)
        self.assertEqual(lpkts[1][6], 4)  # logo_neon

        # Factory reset is strictly 0x14 (never 0x0B!)
        rst = build_factory_reset()
        self.assertEqual(rst[:7], bytes((0x01, CMD_FACTORY_RESET, 0, 0, 0, 0, 1)))
        self.assertNotEqual(rst[1], 0x0B)

    def test_keymap_0x18_encoding_and_win_lock(self) -> None:
        self.assertEqual(encode_key_bind(KeyBind(kind="disabled"), 0x04, False, {}), bytes((0, 0, 0, 0)))
        self.assertEqual(encode_key_bind(KeyBind(kind="key", codes=[0x05]), 0x04, False, {}), bytes((0x00, 0x05, 0, 0)))
        self.assertEqual(encode_key_bind(KeyBind(kind="fn"), 0x04, False, {}), bytes((0x01, 0, 0, 0)))
        self.assertEqual(encode_key_bind(KeyBind(kind="fn1"), 0x04, False, {}), bytes((0x14, 0, 0, 0)))
        self.assertEqual(
            encode_key_bind(KeyBind(kind="combo", codes=[0xE0, 0xE1, 0x29]), 0x04, False, {}),
            bytes((0x13, 0xE0, 0xE1, 0x29)),
        )
        self.assertEqual(
            encode_key_bind(KeyBind(kind="media", media_code=0x14), 0x04, False, {}),
            bytes((0x07, 0x14, 0, 0)),
        )
        self.assertEqual(
            encode_key_bind(KeyBind(kind="mouse", mouse_is_scroll=True, mouse_code=0xFF), 0x04, False, {}),
            bytes((0x12, 0x01, 0xFF, 0)),
        )
        self.assertEqual(
            encode_key_bind(KeyBind(kind="macro", macro_id="m1", macro_repeat_flag=1), 0x04, False, {"m1": 3}),
            bytes((0x10, 0x01, 0x03, 0)),
        )

        raw_default = build_keymap_bytes("68", {}, KEYMAP_LAYER_DEFAULT, {}, win_lock=True)
        self.assertEqual(len(raw_default), 528)
        # Esc (slot 22) kept as 0x29
        self.assertEqual(raw_default[22 * 4 : 22 * 4 + 4], bytes((0x00, 0x29, 0x00, 0x00)))
        # Left Win (slot 111) disabled due to win_lock
        self.assertEqual(raw_default[111 * 4 : 111 * 4 + 4], bytes((0x00, 0x00, 0x00, 0x00)))
        # Fn (slot 121) encoded as factory Fn (0x01)
        self.assertEqual(raw_default[121 * 4 : 121 * 4 + 4], bytes((0x01, 0x00, 0x00, 0x00)))

        pkts = build_keymap_packets("68", {}, KEYMAP_LAYER_DEFAULT, {}, win_lock=False)
        self.assertEqual(len(pkts), 10)
        for i in range(9):
            self.assertEqual(pkts[i][:6], bytes((0x01, CMD_SET_KEYMAP, 0, 0, i, 0x38)))
        self.assertEqual(pkts[9][:6], bytes((0x01, CMD_SET_KEYMAP, 0, 0, 9, 0x18)))

    def test_macro_0x19_encoding(self) -> None:
        mac = KeyboardMacro(
            macro_id="m1",
            name="Test",
            repeat_mode=1,
            repeat_count=3,
            steps=[
                MacroStep(hid_code=0x04, is_down=True, delay_ms=0x0102, dev_type=0, key_name="A"),
                MacroStep(hid_code=0x04, is_down=False, delay_ms=30, dev_type=0, key_name="A"),
            ],
        )
        raw = build_macro_slot_bytes(mac)
        self.assertEqual(len(raw), 256)
        self.assertEqual(raw[:8], bytes((0x00, 1, 0x00, 8, 0x00, 3, 0x00, 0x00)))
        self.assertEqual(raw[8:12], bytes((0x04, 0x10, 0x01, 0x02)))
        self.assertEqual(raw[12:16], bytes((0x04, 0x00, 0x00, 30)))

        pkts = build_macro_slot_packets(2, mac)
        self.assertEqual(len(pkts), 5)
        for i in range(4):
            self.assertEqual(pkts[i][:6], bytes((0x01, CMD_SET_MACRO, 2, 0, i, 0x3A)))
        self.assertEqual(pkts[4][:6], bytes((0x01, CMD_SET_MACRO, 2, 0, 4, 0x18)))

    def test_gdk_helper_and_describe(self) -> None:
        self.assertEqual(gdk_key_to_hid(ord("a"), "a"), 0x04)
        self.assertEqual(gdk_key_to_hid(0xFF1B, "Escape"), 0x29)
        self.assertEqual(gdk_key_to_hid(0, None, hardware_keycode=38), 0x04)  # evdev 30 = KEY_A
        self.assertIn("Ctrl", describe_key_bind(KeyBind(kind="combo", codes=[0xE0, 0x06])))


class TestArdorKeyboardServiceAndUI(unittest.TestCase):
    def test_service_read_persistence_and_upload(self) -> None:
        mock = MockKeyboardHidTransport()
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "ardor.json"
            svc = ArdorKeyboardService(transport=mock, store_path=store)

            st = svc.read_state()
            self.assertTrue(st.connected)
            self.assertTrue(st.online)
            self.assertIn("V1.05.03", st.firmware_version)
            self.assertEqual(st.serial_number, "ARDOR-MOCK-001")
            self.assertEqual(st.supported_effects, [0, 1, 2, 3, 5, 6, 7, 8, 10])

            # Create macro and bind to slot 68 ('A')
            mac = svc.create_macro("Комбо")
            mac.steps = [
                MacroStep(hid_code=0x04, is_down=True, delay_ms=15, key_name="A"),
                MacroStep(hid_code=0x04, is_down=False, delay_ms=15, key_name="A"),
            ]
            svc.save_macro(mac)
            svc.set_key_bind(KEYMAP_LAYER_DEFAULT, 68, KeyBind(kind="macro", macro_id=mac.macro_id, label=mac.name))
            svc.set_key_bind(KEYMAP_LAYER_FN1, 46, KeyBind(kind="media", media_code=0x14))
            self.assertTrue(store.is_file())

            # Persistence check with a fresh service instance
            svc2 = ArdorKeyboardService(transport=mock, store_path=store)
            st2 = svc2.get_state()
            self.assertEqual(len(st2.macros), 1)
            self.assertIn(68, st2.active_profile.default_layer)  # type: ignore[union-attr]

            # Upload full onboard profile (2x 10 packets 0x18 + 9x 5 packets 0x19 + lighting 0x07)
            mock.written_packets.clear()
            mock.exchanged_packets.clear()
            ok, msg, _ = svc2.download_onboard_profile()
            self.assertTrue(ok, msg)
            keymap_pkts = [p for p in mock.written_packets if p[1] == CMD_SET_KEYMAP]
            macro_pkts = [p for p in mock.exchanged_packets if p[1] == CMD_SET_MACRO]
            self.assertEqual(len(keymap_pkts), 20)
            self.assertEqual(len(macro_pkts), MACRO_MAX_SLOTS * 5)
            # Ensure bootloader 0x0B was NEVER sent
            for p in mock.written_packets + mock.exchanged_packets:
                self.assertNotEqual(p[1], 0x0B)

            # Export / Import profile JSON
            exported = svc2.export_profile_json()
            ok_imp, _, st_imp = svc2.import_profile_json(exported)
            self.assertTrue(ok_imp)
            self.assertEqual(len(st_imp.profiles), 2)

            # Deleting macro unbinds it from profiles
            st_del = svc2.delete_macro(mac.macro_id)
            self.assertEqual(len(st_del.macros), 0)
            self.assertNotIn(68, st_del.profiles[0].default_layer)

    def test_aura_sync_skips_thermal_and_nack_handled(self) -> None:
        mock = MockKeyboardHidTransport(nack_macro=True)
        with tempfile.TemporaryDirectory() as tmp:
            svc = ArdorKeyboardService(transport=mock, store_path=Path(tmp) / "ardor.json")
            ok_th, _, _ = svc.sync_from_aura("thermal", "F20D2F", "med", "high")
            self.assertFalse(ok_th)

            ok_st, _, st = svc.sync_from_aura("static", "0EA5E9", "high", "high")
            self.assertTrue(ok_st)
            assert st is not None and st.active_profile is not None
            self.assertEqual(st.active_profile.lighting.fg_hex, "0EA5E9")
            self.assertEqual(st.active_profile.lighting.brightness, 4)

            ok_up, msg_up, _ = svc.download_onboard_profile()
            self.assertFalse(ok_up)
            self.assertIn("0x19", msg_up)

    def test_permission_denied_state(self) -> None:
        mock = MockKeyboardHidTransport(permission_denied=True)
        with tempfile.TemporaryDirectory() as tmp:
            svc = ArdorKeyboardService(transport=mock, store_path=Path(tmp) / "ardor.json")
            st = svc.read_state()
            self.assertTrue(st.connected)
            self.assertFalse(st.online)
            self.assertTrue(st.permission_denied)
            self.assertEqual(st.device_path, "/dev/hidraw-kbd-mock")

    def test_gtk_ui_smoke(self) -> None:
        mock_k = MockKeyboardHidTransport()
        mock_m = MockHidTransport()
        with tempfile.TemporaryDirectory() as tmp:
            ksvc = ArdorKeyboardService(transport=mock_k, store_path=Path(tmp) / "kbd.json")
            msvc = MouseService(transport=mock_m, backup_path=Path(tmp) / "mouse.bin")
            ex = ThreadPoolExecutor(max_workers=1)
            try:
                widget = ArdorKeyboardWidget()
                widget.set_palette({"bg_inset": "#080A0F", "bg_card_alt": "#161B26", "accent": "#38BDF8"})
                panel = ArdorKeyboardPanel(
                    service=ksvc,
                    executor=ex,
                    on_status=lambda _m: None,
                    get_aura_state=lambda: {"mode": "static", "color": "38BDF8", "speed": "med", "brightness": "med"},
                    initial_sync_aura=False,
                    on_sync_aura_changed=lambda _v: None,
                )
                panel.set_palette({"bg_inset": "#080A0F", "bg_card_alt": "#161B26", "accent": "#38BDF8"})
                page = PeripheralsPage(
                    service=msvc,
                    executor=ex,
                    on_status=lambda _m: None,
                    on_battery_updated=lambda _b: None,
                    get_aura_state=lambda: {"mode": "static", "color": "38BDF8", "speed": "med", "brightness": "med"},
                    initial_sync_aura=False,
                    on_sync_aura_changed=lambda _v: None,
                    keyboard_service=ksvc,
                )
                page._select_device("ardor-immortality-mini")
                page.set_palette({"bg_inset": "#080A0F", "bg_card_alt": "#161B26", "accent": "#38BDF8"})
                self.assertEqual(page._stack.get_visible_child_name(), "ardor-immortality-mini")
            finally:
                ex.shutdown(wait=False)


if __name__ == "__main__":
    unittest.main()
