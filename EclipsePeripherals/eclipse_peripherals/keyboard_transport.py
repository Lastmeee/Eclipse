"""HID transport layer for Winbond/Nuvoton 0416:b23c keyboards on Linux hidraw + Mock."""

from __future__ import annotations

import errno
import os
import select
import threading
import time
from pathlib import Path
from typing import Optional, Protocol

from .keyboard_protocol import (
    CMD_QUERY_KEY_MODES,
    CMD_QUERY_SIDE_MODES,
    CMD_QUERY_SN,
    CMD_QUERY_VERSION,
    CMD_SET_MACRO,
    PACKET_SIZE,
    PRODUCT_ID_GAMING_KBD,
    REPORT_ID,
    VENDOR_ID_WINBOND,
)


class KeyboardHidTransport(Protocol):
    """Abstract transport for 64-byte raw HID Output/Input reports."""

    def is_available(self) -> bool: ...

    def access_state(self) -> tuple[bool, bool]:
        """Return (device_present, rw_accessible)."""
        ...

    def device_info(self) -> tuple[str, str, str]:
        """Return (device_path, vid_pid, product_name)."""
        ...

    def write_packet(self, pkt: bytes) -> tuple[bool, str]: ...

    def exchange(self, pkt: bytes, expected_cmd: int, timeout_sec: float = 0.35) -> tuple[bool, bytes]: ...


def _has_winbond_vendor_interface(report_desc: bytes) -> bool:
    """Check HID report descriptor for Usage Page 0xFF1B (06 1b ff) and Usage 0x91 (09 91)."""
    return b"\x06\x1b\xff" in report_desc and b"\x09\x91" in report_desc


def discover_winbond_keyboard_hidraw(
    vid: int = VENDOR_ID_WINBOND,
    pid: int = PRODUCT_ID_GAMING_KBD,
) -> Optional[tuple[str, str, str]]:
    """Scan /sys/class/hidraw/hidraw* for the Winbond 0416:b23c vendor interface (0xFF1B:0x91)."""
    sys_root = Path("/sys/class/hidraw")
    if not sys_root.exists():
        return None

    vid_hex = f"{vid:08X}"
    pid_hex = f"{pid:08X}"
    for entry in sorted(sys_root.iterdir()):
        uevent_path = entry / "device" / "uevent"
        desc_path = entry / "device" / "report_descriptor"
        try:
            uevent = uevent_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        hid_id = ""
        hid_name = "ARDOR GAMING Immortality mini"
        for line in uevent.splitlines():
            if line.startswith("HID_ID="):
                hid_id = line.split("=", 1)[1].strip()
            elif line.startswith("HID_NAME="):
                hid_name = line.split("=", 1)[1].strip() or hid_name

        parts = hid_id.split(":")
        if len(parts) != 3:
            continue
        if parts[1].upper() != vid_hex or parts[2].upper() != pid_hex:
            continue

        try:
            rdesc = desc_path.read_bytes()
        except OSError:
            continue

        if not _has_winbond_vendor_interface(rdesc):
            continue

        vid_pid = f"{int(parts[1], 16):04x}:{int(parts[2], 16):04x}"
        dev_path = f"/dev/{entry.name}"
        if os.path.exists(dev_path):
            return dev_path, vid_pid, hid_name
    return None


class LinuxKeyboardHidrawTransport:
    """Thread-safe Linux /dev/hidrawX transport using raw 64-byte Output/Input reports."""

    def __init__(
        self,
        vid: int = VENDOR_ID_WINBOND,
        pid: int = PRODUCT_ID_GAMING_KBD,
        timeout_sec: float = 0.45,
        retries: int = 2,
    ) -> None:
        self._vid = vid
        self._pid = pid
        self._timeout = timeout_sec
        self._retries = retries
        self._lock = threading.RLock()
        self._last_info: Optional[tuple[str, str, str]] = None

    def access_state(self) -> tuple[bool, bool]:
        info = discover_winbond_keyboard_hidraw(self._vid, self._pid)
        if not info:
            return False, False
        self._last_info = info
        return True, os.access(info[0], os.R_OK | os.W_OK)

    def is_available(self) -> bool:
        _present, accessible = self.access_state()
        return accessible

    def device_info(self) -> tuple[str, str, str]:
        info = discover_winbond_keyboard_hidraw(self._vid, self._pid)
        if info:
            self._last_info = info
            return info
        return self._last_info or ("", f"{self._vid:04x}:{self._pid:04x}", "ARDOR GAMING Immortality mini")

    def write_packet(self, pkt: bytes) -> tuple[bool, str]:
        if len(pkt) != PACKET_SIZE:
            return False, f"Неверный размер пакета: {len(pkt)} (ожидалось {PACKET_SIZE})"
        with self._lock:
            info = discover_winbond_keyboard_hidraw(self._vid, self._pid)
            if not info:
                return False, "Клавиатура не подключена"
            self._last_info = info
            dev_path = info[0]

            for attempt in range(self._retries + 1):
                fd = -1
                try:
                    fd = os.open(dev_path, os.O_RDWR | os.O_NONBLOCK)
                    written = os.write(fd, pkt)
                    if written == PACKET_SIZE:
                        return True, "OK"
                except OSError as exc:
                    if exc.errno in (errno.EACCES, errno.EPERM):
                        return False, f"Нет прав доступа к {dev_path}"
                    if attempt >= self._retries:
                        return False, f"Ошибка записи HID: {exc.strerror}"
                finally:
                    if fd >= 0:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                time.sleep(0.015)
            return False, "Не удалось записать пакет HID"

    def exchange(self, pkt: bytes, expected_cmd: int, timeout_sec: float = 0.0) -> tuple[bool, bytes]:
        if len(pkt) != PACKET_SIZE:
            return False, b""
        wait_timeout = timeout_sec if timeout_sec > 0 else self._timeout
        with self._lock:
            info = discover_winbond_keyboard_hidraw(self._vid, self._pid)
            if not info:
                return False, b""
            self._last_info = info
            dev_path = info[0]

            for attempt in range(self._retries + 1):
                fd = -1
                try:
                    fd = os.open(dev_path, os.O_RDWR | os.O_NONBLOCK)
                    # Drain stale buffered input reports
                    while select.select([fd], [], [], 0.0)[0]:
                        try:
                            os.read(fd, 128)
                        except BlockingIOError:
                            break

                    written = os.write(fd, pkt)
                    if written != PACKET_SIZE:
                        continue

                    deadline = time.monotonic() + wait_timeout
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        readable, _, _ = select.select([fd], [], [], remaining)
                        if not readable:
                            break
                        try:
                            resp = os.read(fd, 128)
                        except BlockingIOError:
                            continue
                        if len(resp) >= 2 and resp[0] == REPORT_ID and resp[1] == (expected_cmd & 0xFF):
                            return True, resp[:PACKET_SIZE]
                except OSError as exc:
                    if exc.errno in (errno.EACCES, errno.EPERM):
                        return False, b""
                    if attempt >= self._retries:
                        return False, b""
                finally:
                    if fd >= 0:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                time.sleep(0.02)
            return False, b""


class MockKeyboardHidTransport:
    """In-memory 0416:b23c Winbond keyboard emulator for unit tests."""

    def __init__(
        self,
        present: bool = True,
        permission_denied: bool = False,
        firmware_str: str = "2NUC,01,KB,FL,K225CVRGB,V1.05.03",
        serial_str: str = "ARDOR-MOCK-001",
        key_modes: Optional[list[int]] = None,
        side_modes: Optional[list[int]] = None,
        fail_writes: bool = False,
        nack_macro: bool = False,
    ) -> None:
        self.present = present
        self.permission_denied = permission_denied
        self.firmware_str = firmware_str
        self.serial_str = serial_str
        self.key_modes = list(key_modes) if key_modes is not None else [0, 1, 2, 3, 5, 6, 7, 8, 10]
        self.side_modes = list(side_modes) if side_modes is not None else []
        self.fail_writes = fail_writes
        self.nack_macro = nack_macro
        self.written_packets: list[bytes] = []
        self.exchanged_packets: list[bytes] = []

    def access_state(self) -> tuple[bool, bool]:
        if not self.present:
            return False, False
        return True, not self.permission_denied

    def is_available(self) -> bool:
        return self.present and not self.permission_denied

    def device_info(self) -> tuple[str, str, str]:
        return ("/dev/hidraw-kbd-mock", "0416:b23c", "Gaming Keyboard (Mock)")

    def write_packet(self, pkt: bytes) -> tuple[bool, str]:
        if not self.is_available():
            return False, "Нет доступа"
        if self.fail_writes:
            return False, "Ошибка записи (mock)"
        self.written_packets.append(bytes(pkt))
        return True, "OK"

    def exchange(self, pkt: bytes, expected_cmd: int, timeout_sec: float = 0.0) -> tuple[bool, bytes]:
        if not self.is_available():
            return False, b""
        self.exchanged_packets.append(bytes(pkt))
        buf = bytearray(PACKET_SIZE)
        buf[0] = REPORT_ID
        buf[1] = expected_cmd & 0xFF

        if expected_cmd == CMD_QUERY_VERSION:
            data = self.firmware_str.encode("ascii")
            buf[5 : 5 + len(data)] = data
            return True, bytes(buf)
        if expected_cmd == CMD_QUERY_SN:
            data = self.serial_str.encode("ascii")
            buf[6 : 6 + len(data)] = data
            return True, bytes(buf)
        if expected_cmd == CMD_QUERY_KEY_MODES:
            for i, m in enumerate(self.key_modes[:57]):
                buf[6 + i] = m & 0xFF
            buf[6 + min(57, len(self.key_modes))] = 0xA5
            return True, bytes(buf)
        if expected_cmd == CMD_QUERY_SIDE_MODES:
            if not self.side_modes:
                return False, b""
            for i, m in enumerate(self.side_modes[:57]):
                buf[6 + i] = m & 0xFF
            buf[6 + min(57, len(self.side_modes))] = 0xA5
            return True, bytes(buf)
        if expected_cmd == CMD_SET_MACRO:
            if self.nack_macro or self.fail_writes:
                return False, b""
            buf[2] = pkt[2]
            buf[4] = pkt[4]
            return True, bytes(buf)
        return False, b""
