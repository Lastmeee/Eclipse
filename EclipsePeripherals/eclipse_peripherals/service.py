"""High-level Redragon Storm Pro service: caching, EEPROM backup, diff-write, and read-back verification."""

from __future__ import annotations

import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .models import DpiStage, MouseBattery, MouseLighting, MouseState
from .protocol import (
    BRIGHTNESS_LEVELS,
    CMD_BATTERY,
    CMD_ONLINE,
    CMD_READ_FLASH,
    CMD_WRITE_FLASH,
    EEPROM_CONFIG_END,
    EEPROM_READ_SIZE,
    MAX_FLASH_CHUNK,
    POLLING_RATES_HZ,
    RGB_CODE_TO_ID,
    SPEED_LEVELS,
    build_eeprom_image,
    clone_state,
    diff_eeprom_chunks,
    parse_eeprom,
)
from .transport import HidTransport, LinuxHidrawTransport

DEFAULT_BACKUP_PATH = Path.home() / ".config" / "eclipse-linux" / "mouse_eeprom_backup.bin"


class MouseService:
    """Thread-safe controller for Redragon M808-KS Storm Pro over Compx HID."""

    def __init__(
        self,
        transport: Optional[HidTransport] = None,
        backup_path: Path = DEFAULT_BACKUP_PATH,
    ) -> None:
        self._transport: HidTransport = transport or LinuxHidrawTransport()
        self._backup_path = backup_path
        self._lock = threading.RLock()
        self._cached_state: Optional[MouseState] = None
        self._cached_battery: Optional[MouseBattery] = None
        self._last_battery_ts: float = 0.0

    @property
    def backup_path(self) -> Path:
        return self._backup_path

    def has_backup(self) -> bool:
        try:
            return self._backup_path.is_file() and self._backup_path.stat().st_size >= EEPROM_CONFIG_END
        except OSError:
            return False

    def ensure_backup(self, raw_eeprom: bytes) -> Path:
        """Save initial EEPROM dump atomically if backup file does not exist yet."""
        if not self.has_backup():
            self.write_backup(raw_eeprom)
        return self._backup_path

    def write_backup(self, raw_eeprom: bytes) -> Path:
        """Atomically write an EEPROM backup file."""
        self._backup_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".mouse_bak_", suffix=".tmp", dir=str(self._backup_path.parent))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw_eeprom)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self._backup_path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return self._backup_path

    def _read_flash_range(self, start: int, length: int) -> Optional[bytes]:
        buf = bytearray()
        addr = start
        end = start + length
        while addr < end:
            ln = min(MAX_FLASH_CHUNK, end - addr)
            ok, _st, data = self._transport.exchange(CMD_READ_FLASH, addr=addr, length=ln)
            if not ok or len(data) < ln:
                return None
            buf.extend(data[:ln])
            addr += ln
        return bytes(buf)

    def _write_and_verify_chunks(self, chunks: list[tuple[int, bytes]]) -> tuple[bool, str]:
        for addr, data in chunks:
            for off in range(0, len(data), MAX_FLASH_CHUNK):
                part = data[off : off + MAX_FLASH_CHUNK]
                ok, st, _ = self._transport.exchange(
                    CMD_WRITE_FLASH, addr=addr + off, length=len(part), payload=part
                )
                if not ok:
                    return False, f"Ошибка записи EEPROM (0x{addr + off:04X}, status=0x{st:02X})"
                time.sleep(0.015)

        # Read-back verification on written ranges
        for addr, expected in chunks:
            actual = self._read_flash_range(addr, len(expected))
            if actual is None or actual != expected:
                return False, f"Ошибка верификации EEPROM по адресу 0x{addr:04X}"
        return True, "OK"

    def read_battery(self, min_interval_sec: float = 30.0, force: bool = False) -> Optional[MouseBattery]:
        """Query online status & battery percentage, throttled by min_interval_sec."""
        with self._lock:
            now = time.monotonic()
            if not force and self._cached_battery is not None and (now - self._last_battery_ts) < min_interval_sec:
                return self._cached_battery

            if not self._transport.is_available():
                self._cached_battery = None
                return None

            ok_on, _st_on, d_on = self._transport.exchange(CMD_ONLINE)
            if not ok_on or not d_on:
                return self._cached_battery
            online = d_on[0] == 1
            if not online:
                bat = MouseBattery(
                    percent=self._cached_battery.percent if self._cached_battery else 0,
                    charging=False,
                    online=False,
                )
                self._cached_battery = bat
                self._last_battery_ts = now
                return bat

            ok_b, _st_b, d_b = self._transport.exchange(CMD_BATTERY)
            if not ok_b or len(d_b) < 2:
                return self._cached_battery
            pct = max(0, min(100, int(d_b[0]) * 10))
            charging = d_b[1] != 0
            bat = MouseBattery(percent=pct, charging=charging, online=True)
            self._cached_battery = bat
            self._last_battery_ts = now
            return bat

    def read_state(self) -> MouseState:
        """Read full mouse state and EEPROM from hardware."""
        with self._lock:
            if hasattr(self._transport, "access_state"):
                present, accessible = self._transport.access_state()
            else:
                present = self._transport.is_available()
                accessible = present

            if not present:
                return MouseState(connected=False, online=False)

            dev_path, vid_pid, prod_name = self._transport.device_info()
            conn_type = "2.4 GHz" if "2.4g" in prod_name.lower() or vid_pid == "25a7:fa07" else "USB"

            if not accessible:
                return MouseState(
                    connected=True,
                    online=False,
                    permission_denied=True,
                    device_path=dev_path,
                    device_name="Redragon M808-KS Storm Pro",
                    connection_type=conn_type,
                    vid_pid=vid_pid,
                )

            bat = self.read_battery(force=True)
            if bat is None or not bat.online:
                return MouseState(
                    connected=True,
                    online=False,
                    device_name="Redragon M808-KS Storm Pro",
                    connection_type=conn_type,
                    vid_pid=vid_pid,
                    battery=bat,
                )

            raw = self._read_flash_range(0x0000, EEPROM_READ_SIZE)
            if raw is None:
                return MouseState(
                    connected=True,
                    online=False,
                    device_name="Redragon M808-KS Storm Pro",
                    connection_type=conn_type,
                    vid_pid=vid_pid,
                    battery=bat,
                )

            state = parse_eeprom(raw)
            state.device_name = "Redragon M808-KS Storm Pro"
            state.connection_type = conn_type
            state.vid_pid = vid_pid
            state.battery = bat
            self._cached_state = state
            return clone_state(state)

    def get_cached_state(self) -> Optional[MouseState]:
        with self._lock:
            return clone_state(self._cached_state) if self._cached_state is not None else None

    def apply_state_changes(
        self, mutator: Callable[[MouseState], None]
    ) -> tuple[bool, str, Optional[MouseState]]:
        """Apply a mutation to MouseState using minimal EEPROM diff writes + read-back verification."""
        with self._lock:
            if self._cached_state is None or self._cached_state.raw_eeprom is None:
                current = self.read_state()
                if not current.connected or not current.online or current.raw_eeprom is None:
                    return False, "Мышь спит или не подключена — разбудите её движением", current
            else:
                current = clone_state(self._cached_state)

            base_raw = current.raw_eeprom
            assert base_raw is not None
            self.ensure_backup(base_raw)

            updated = clone_state(current)
            mutator(updated)

            new_raw = build_eeprom_image(base_raw, updated)
            chunks = diff_eeprom_chunks(base_raw, new_raw)
            if not chunks:
                return True, "Настройки мыши уже актуальны", current

            ok, msg = self._write_and_verify_chunks(chunks)
            if not ok:
                return False, msg, None

            refreshed = parse_eeprom(new_raw)
            refreshed.device_name = current.device_name
            refreshed.connection_type = current.connection_type
            refreshed.vid_pid = current.vid_pid
            refreshed.battery = self._cached_battery
            self._cached_state = refreshed
            return True, "Настройки мыши применены", clone_state(refreshed)

    def set_polling_rate(self, hz: int) -> tuple[bool, str, Optional[MouseState]]:
        if hz not in POLLING_RATES_HZ:
            return False, f"Неподдерживаемая частота опроса: {hz} Гц", None
        ok, msg, st = self.apply_state_changes(lambda s: setattr(s, "polling_hz", hz))
        if ok:
            return True, f"Частота опроса мыши: {hz} Гц", st
        return False, msg, st

    def set_active_dpi_index(self, index: int) -> tuple[bool, str, Optional[MouseState]]:
        def _mut(s: MouseState) -> None:
            s.active_dpi_index = max(0, min(s.dpi_stage_count - 1, int(index)))

        ok, msg, st = self.apply_state_changes(_mut)
        if ok and st is not None:
            cur_dpi = st.dpi_stages[st.active_dpi_index].dpi_x
            return True, f"Активный профиль DPI {st.active_dpi_index + 1}: {cur_dpi} DPI", st
        return False, msg, st

    def set_dpi_config(
        self, stage_count: int, active_index: int, stages: list[DpiStage]
    ) -> tuple[bool, str, Optional[MouseState]]:
        def _mut(s: MouseState) -> None:
            cnt = max(1, min(5, int(stage_count)))
            s.dpi_stage_count = cnt
            s.active_dpi_index = max(0, min(cnt - 1, int(active_index)))
            for stg in stages:
                if 0 <= stg.index < len(s.dpi_stages):
                    s.dpi_stages[stg.index] = DpiStage(
                        index=stg.index,
                        dpi_x=stg.dpi_x,
                        dpi_y=stg.dpi_y,
                        color_hex=stg.color_hex,
                    )

        ok, msg, st = self.apply_state_changes(_mut)
        if ok and st is not None:
            cur_dpi = st.dpi_stages[st.active_dpi_index].dpi_x
            return True, f"DPI обновлён (активен {cur_dpi} DPI, ступеней: {st.dpi_stage_count})", st
        return False, msg, st

    def set_lighting(self, lighting: MouseLighting) -> tuple[bool, str, Optional[MouseState]]:
        def _mut(s: MouseState) -> None:
            s.lighting = MouseLighting(
                mode_id=lighting.mode_id,
                color_hex=lighting.color_hex,
                brightness=lighting.brightness,
                speed=lighting.speed,
                dpi_led_mode=lighting.dpi_led_mode,
                dpi_led_brightness=lighting.dpi_led_brightness,
                dpi_led_speed=lighting.dpi_led_speed,
            )

        ok, msg, st = self.apply_state_changes(_mut)
        if ok:
            return True, "Подсветка мыши применена", st
        return False, msg, st

    def sync_from_aura(
        self, aura_mode: str, color_hex: str, speed: str = "med", brightness: str = "med"
    ) -> tuple[bool, str, Optional[MouseState]]:
        """Map Eclipse Aura effect/color/speed/brightness to mouse RGB (skips thermal mode)."""
        if aura_mode == "thermal":
            return False, "Режим «По температуре» не синхронизируется с мышью (защита EEPROM)", None

        mode_map = {
            "static": RGB_CODE_TO_ID.get("static", 1),
            "breathe": RGB_CODE_TO_ID.get("breathe", 2),
            "color-cycle": RGB_CODE_TO_ID.get("neon", 3),
            "strobe": RGB_CODE_TO_ID.get("wave", 4),
        }
        target_mode = mode_map.get(aura_mode, RGB_CODE_TO_ID.get("static", 1))
        br_map = {"off": 0x00, "low": BRIGHTNESS_LEVELS[0][1], "med": BRIGHTNESS_LEVELS[1][1], "high": BRIGHTNESS_LEVELS[2][1]}
        sp_map = {"low": SPEED_LEVELS[0][1], "med": SPEED_LEVELS[1][1], "high": SPEED_LEVELS[2][1]}

        if brightness == "off":
            target_mode = RGB_CODE_TO_ID.get("off", 0)

        def _mut(s: MouseState) -> None:
            s.lighting.mode_id = target_mode
            s.lighting.color_hex = color_hex.strip().lstrip("#").upper()
            s.lighting.brightness = br_map.get(brightness, 0x80)
            s.lighting.speed = sp_map.get(speed, 0x03)

        ok, msg, st = self.apply_state_changes(_mut)
        if ok:
            return True, "Подсветка мыши синхронизирована с Aura", st
        return False, msg, st

    def restore_backup(self) -> tuple[bool, str, Optional[MouseState]]:
        """Restore 0x0000..0x005F configuration from saved EEPROM backup."""
        with self._lock:
            if not self.has_backup():
                return False, "Файл бэкапа EEPROM мыши не найден", None
            backup_raw = self._backup_path.read_bytes()
            current = self.read_state()
            if not current.connected or not current.online or current.raw_eeprom is None:
                return False, "Мышь спит или не подключена — разбудите её движением", current

            chunks = diff_eeprom_chunks(current.raw_eeprom, backup_raw, limit=EEPROM_CONFIG_END)
            if not chunks:
                return True, "Память мыши уже совпадает с бэкапом", current

            ok, msg = self._write_and_verify_chunks(chunks)
            if not ok:
                return False, msg, None

            restored = self.read_state()
            return True, "Заводской бэкап EEPROM мыши восстановлен", restored
