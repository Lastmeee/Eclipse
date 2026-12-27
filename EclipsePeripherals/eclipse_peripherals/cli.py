"""Standalone CLI for debugging & calibrating Redragon Storm Pro outside Eclipse."""

from __future__ import annotations

import argparse
import sys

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eclipse-peripherals", description="Redragon Storm Pro CLI")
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

    args = parser.parse_args(argv)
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
