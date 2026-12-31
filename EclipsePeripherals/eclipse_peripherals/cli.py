"""Standalone CLI for debugging & calibrating Redragon Storm Pro outside Eclipse."""

from __future__ import annotations

import argparse
import sys

from .keyboard_models import KeyboardLighting
from .keyboard_protocol import KBD_RGB_CODE_TO_ID, KBD_RGB_MODE_MAP
from .keyboard_service import ArdorKeyboardService
from .protocol import RGB_CODE_TO_ID, RGB_MODE_MAP
from .service import MouseService


def _cmd_status(svc: MouseService) -> int:
    st = svc.read_state()
    if not st.connected:
        print("Мышь не обнаружена (проверьте ресивер/кабель).")
        return 1
    if st.permission_denied:
        print(
            f"Мышь найдена ({st.vid_pid}, {st.device_path}), но нет прав R/W. "
            "Обновите правило /etc/udev/rules.d/70-eclipse-mouse.rules через «Включить помощник без пароля» в Eclipse."
        )
        return 1
    if not st.online:
        print(f"{st.device_name} ({st.vid_pid}): подключена, но сейчас спит.")
        return 0
    bat = f"{st.battery.percent}%{' (заряжается)' if st.battery.charging else ''}" if st.battery else "--"
    mode_info = RGB_MODE_MAP.get(st.lighting.mode_id)
    mode_name = f"{mode_info.label_ru} ({st.lighting.mode_id})" if mode_info else f"id={st.lighting.mode_id}"
    print(f"Устройство: {st.device_name} [{st.connection_type}, {st.vid_pid}]")
    print(f"Батарея:    {bat}")
    print(f"Опрос:      {st.polling_hz} Гц")
    print(f"Ступеней:   {st.dpi_stage_count} (активна #{st.active_dpi_index + 1})")
    for i in range(st.dpi_stage_count):
        s = st.dpi_stages[i]
        mark = "*" if i == st.active_dpi_index else " "
        print(f"  {mark} DPI {i + 1}: {s.dpi_x} DPI  #{s.color_hex}")
    print(
        f"Подсветка:  {mode_name}, цвет #{st.lighting.color_hex}, "
        f"яркость=0x{st.lighting.brightness:02X}, скорость={st.lighting.speed}"
    )
    print(f"Бэкап:      {'есть' if svc.has_backup() else 'нет'} ({svc.backup_path})")
    return 0


def _cmd_backup(svc: MouseService) -> int:
    st = svc.read_state()
    if not st.connected or not st.online or st.raw_eeprom is None:
        print("Не удалось прочитать EEPROM: мышь не подключена или спит.")
        return 1
    path = svc.ensure_backup(st.raw_eeprom)
    print(f"Бэкап EEPROM сохранён: {path} ({len(st.raw_eeprom)} байт)")
    return 0


def _cmd_dump(svc: MouseService) -> int:
    st = svc.read_state()
    if not st.connected or not st.online or st.raw_eeprom is None:
        print("Не удалось прочитать EEPROM.")
        return 1
    raw = st.raw_eeprom
    for off in range(0, len(raw), 16):
        chunk = raw[off : off + 16]
        print(f"0x{off:04X}: {chunk.hex(' ')}")
    return 0


def _cmd_kbd_status(ksvc: ArdorKeyboardService) -> int:
    st = ksvc.read_state()
    if not st.connected:
        print("Клавиатура ARDOR (0416:b23c) не обнаружена.")
        return 1
    if st.permission_denied:
        print(
            f"Клавиатура найдена ({st.vid_pid}, {st.device_path}), но нет прав R/W. "
            "Обновите правило /etc/udev/rules.d/70-eclipse-keyboard.rules через «Включить помощник без пароля» в Eclipse."
        )
        return 1
    print(f"Устройство: {st.device_name} [{st.vid_pid}]")
    print(f"Путь:       {st.device_path}")
    print(f"Прошивка:   {st.firmware_version or 'не определена'}")
    print(f"Серийник:   {st.serial_number or '--'}")
    print(f"Эффекты:    {st.supported_effects or 'нет ответа'}")
    print(f"Бок. свет:  {'да ' + str(st.supported_side_effects) if st.has_side_light else 'нет'}")
    print(f"Профилей:   {len(st.profiles)} (активен: {st.active_profile.name if st.active_profile else '--'})")
    print(f"Макросов:   {len(st.macros)}")
    return 0


def _cmd_kbd_probe(ksvc: ArdorKeyboardService) -> int:
    return _cmd_kbd_status(ksvc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eclipse-peripherals", description="Eclipse Peripherals CLI (Storm Pro & ARDOR Immortality mini)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Показать текущее состояние мыши")
    sub.add_parser("backup", help="Сохранить бэкап EEPROM (если ещё не создан)")
    sub.add_parser("restore", help="Восстановить бэкап EEPROM")
    sub.add_parser("dump", help="Вывести дамп 256 байт EEPROM")

    p_hz = sub.add_parser("set-hz", help="Установить частоту опроса")
    p_hz.add_argument("hz", type=int, choices=[125, 250, 500, 1000])

    p_dpi = sub.add_parser("set-active-dpi", help="Выбрать активный профиль DPI (1..5)")
    p_dpi.add_argument("slot", type=int, choices=[1, 2, 3, 4, 5])

    p_led = sub.add_parser("set-led", help="Установить режим и цвет подсветки")
    p_led.add_argument("--mode", default="static")
    p_led.add_argument("--color", default="38BDF8")
    p_led.add_argument("--brightness", type=lambda x: int(x, 0), default=0x80)
    p_led.add_argument("--speed", type=int, default=3)

    # ARDOR GAMING Immortality mini (0416:b23c) commands
    sub.add_parser("kbd-status", help="Показать состояние клавиатуры ARDOR (0416:b23c)")
    sub.add_parser("kbd-probe", help="Выполнить read-only опрос прошивки и режимов клавиатуры")
    sub.add_parser("kbd-reset", help="Заводской сброс клавиатуры (команда 0x14)")

    p_kled = sub.add_parser("kbd-led", help="Установить режим и цвет подсветки клавиатуры ARDOR")
    p_kled.add_argument("--mode", default="static")
    p_kled.add_argument("--color", default="38BDF8")
    p_kled.add_argument("--bg", default="000000")
    p_kled.add_argument("--brightness", type=int, choices=[0, 1, 2, 3, 4], default=3)
    p_kled.add_argument("--speed", type=int, choices=[0, 1, 2, 3, 4], default=2)
    p_kled.add_argument("--direction", type=int, choices=list(range(8)), default=0)
    p_kled.add_argument("--rainbow", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd.startswith("kbd-"):
        ksvc = ArdorKeyboardService()
        if args.cmd == "kbd-status":
            return _cmd_kbd_status(ksvc)
        if args.cmd == "kbd-probe":
            return _cmd_kbd_probe(ksvc)
        if args.cmd == "kbd-reset":
            ok, msg, _ = ksvc.factory_reset()
            print(msg)
            return 0 if ok else 1
        if args.cmd == "kbd-led":
            eff_id = int(args.mode, 0) if args.mode.isdigit() or args.mode.startswith("0x") else KBD_RGB_CODE_TO_ID.get(args.mode, 0)
            info = KBD_RGB_MODE_MAP.get(eff_id)
            lt = KeyboardLighting(
                enabled=args.brightness > 0,
                effect_id=eff_id,
                brightness=args.brightness,
                speed=args.speed,
                direction=args.direction,
                full_color=bool(args.rainbow),
                fg_hex=args.color.strip().lstrip("#").upper(),
                bg_hex=args.bg.strip().lstrip("#").upper(),
            )
            ok, msg, _ = ksvc.apply_lighting(lt)
            mode_txt = info.label_ru if info else str(eff_id)
            print(f"{msg} ({mode_txt})" if ok else msg)
            return 0 if ok else 1

    svc = MouseService()

    if args.cmd == "status":
        return _cmd_status(svc)
    if args.cmd == "backup":
        return _cmd_backup(svc)
    if args.cmd == "restore":
        ok, msg, _ = svc.restore_backup()
        print(msg)
        return 0 if ok else 1
    if args.cmd == "dump":
        return _cmd_dump(svc)
    if args.cmd == "set-hz":
        ok, msg, _ = svc.set_polling_rate(args.hz)
        print(msg)
        return 0 if ok else 1
    if args.cmd == "set-active-dpi":
        ok, msg, _ = svc.set_active_dpi_index(args.slot - 1)
        print(msg)
        return 0 if ok else 1
    if args.cmd == "set-led":
        st = svc.read_state()
        if not st.connected or not st.online:
            print("Мышь не подключена или спит.")
            return 1
        mode_id = int(args.mode, 0) if args.mode.isdigit() or args.mode.startswith("0x") else RGB_CODE_TO_ID.get(args.mode, 1)
        lt = st.lighting
        lt.mode_id = mode_id
        lt.color_hex = args.color.strip().lstrip("#").upper()
        lt.brightness = args.brightness
        lt.speed = args.speed
        ok, msg, _ = svc.set_lighting(lt)
        print(msg)
        return 0 if ok else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
