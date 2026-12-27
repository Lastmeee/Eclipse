"""HID transport layer for Compx 2.4G / USB peripherals on Linux hidraw + Mock transport."""

from __future__ import annotations

import errno
import fcntl
import os
import select
import threading
import time
from pathlib import Path
from typing import Optional, Protocol

from .protocol import (
    CMD_BATTERY,
    CMD_HANDSHAKE,
    CMD_ONLINE,
    CMD_READ_FLASH,
    CMD_WRITE_FLASH,
    MAX_FLASH_CHUNK,
    PACKET_SIZE,
    REPORT_ID_IN,
    REPORT_ID_OUT,
    VENDOR_ID_ARESON,
    build_packet,
    checksum_55,
    parse_response,
)

# Linux ioctl HIDIOCSFEATURE(len) = _IOC(_IOC_READ|_IOC_WRITE, 'H', 0x06, len)
_HIDIOCSFEATURE_17 = (3 << 30) | (ord("H") << 8) | 0x06 | (PACKET_SIZE << 16)


class HidTransport(Protocol):
    """Abstract transport for 17-byte Compx HID command/response exchanges."""

    def is_available(self) -> bool: ...

    def access_state(self) -> tuple[bool, bool]:
        """Return (device_present, rw_accessible)."""
        ...

    def device_info(self) -> tuple[str, str, str]:
        """Return (device_path, vid_pid, product_name)."""
        ...

    def exchange(
        self, cmd: int, addr: int = 0, length: int = 0, payload: bytes = b""
    ) -> tuple[bool, int, bytes]: ...


def _has_compx_vendor_reports(report_desc: bytes) -> bool:
    """Check HID report descriptor for Usage Page 0xFF02, Report ID 0x08 (16B), Report ID 0x09 (16B)."""
    has_ff02 = b"\x06\x02\xff" in report_desc
    has_rid_08 = b"\x85\x08" in report_desc
    has_rid_09 = b"\x85\x09" in report_desc
    return has_ff02 and has_rid_08 and has_rid_09


def discover_compx_hidraw(vid: int = VENDOR_ID_ARESON) -> Optional[tuple[str, str, str]]:
    """Scan /sys/class/hidraw/hidraw* for a Compx/Areson control interface.

    Matches by USB VID (0x25A7) and vendor report descriptor signature so it works
    independently of hidraw numbering and supports both 2.4G dongle and wired USB-C.
    """
    sys_root = Path("/sys/class/hidraw")
    if not sys_root.exists():
        return None

    vid_hex = f"{vid:08X}"
    for entry in sorted(sys_root.iterdir()):
        uevent_path = entry / "device" / "uevent"
        desc_path = entry / "device" / "report_descriptor"
        try:
            uevent = uevent_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        hid_id = ""
        hid_name = "Redragon Storm Pro"
        for line in uevent.splitlines():
            if line.startswith("HID_ID="):
                hid_id = line.split("=", 1)[1].strip()
            elif line.startswith("HID_NAME="):
                hid_name = line.split("=", 1)[1].strip() or hid_name

        # HID_ID format: bbbb:vvvvvvvv:pppppppp
        parts = hid_id.split(":")
        if len(parts) != 3 or parts[1].upper() != vid_hex:
            continue

        try:
            rdesc = desc_path.read_bytes()
        except OSError:
            continue

        if not _has_compx_vendor_reports(rdesc):
            continue

        vid_pid = f"{int(parts[1], 16):04x}:{int(parts[2], 16):04x}"
        dev_path = f"/dev/{entry.name}"
        if os.path.exists(dev_path):
            return dev_path, vid_pid, hid_name
    return None


class LinuxHidrawTransport:
    """Thread-safe Linux /dev/hidrawX transport using HIDIOCSFEATURE + Input Report 0x09."""

    def __init__(self, vid: int = VENDOR_ID_ARESON, timeout_sec: float = 0.45, retries: int = 2) -> None:
        self._vid = vid
        self._timeout = timeout_sec
        self._retries = retries
        self._lock = threading.RLock()
        self._last_info: Optional[tuple[str, str, str]] = None

    def access_state(self) -> tuple[bool, bool]:
        info = discover_compx_hidraw(self._vid)
        if not info:
            return False, False
        self._last_info = info
        return True, os.access(info[0], os.R_OK | os.W_OK)

    def is_available(self) -> bool:
        _present, accessible = self.access_state()
        return accessible

    def device_info(self) -> tuple[str, str, str]:
        info = discover_compx_hidraw(self._vid)
        if info:
            self._last_info = info
            return info
        return self._last_info or ("", "25a7:fa07", "Redragon Storm Pro")

    def exchange(
        self, cmd: int, addr: int = 0, length: int = 0, payload: bytes = b""
    ) -> tuple[bool, int, bytes]:
        with self._lock:
            info = discover_compx_hidraw(self._vid)
            if not info:
                return False, 0xFF, b""
            self._last_info = info
            dev_path = info[0]

            pkt = bytearray(build_packet(cmd, addr=addr, length=length, payload=payload))
            for attempt in range(self._retries + 1):
                fd = -1
                try:
                    fd = os.open(dev_path, os.O_RDWR | os.O_NONBLOCK)
                    # Drain any stale buffered input reports
                    while select.select([fd], [], [], 0.0)[0]:
                        try:
                            os.read(fd, 64)
                        except BlockingIOError:
                            break

                    fcntl.ioctl(fd, _HIDIOCSFEATURE_17, pkt)
                    deadline = time.monotonic() + self._timeout
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        readable, _, _ = select.select([fd], [], [], remaining)
                        if not readable:
                            break
                        try:
                            resp = os.read(fd, 64)
                        except BlockingIOError:
                            continue
                        if len(resp) == PACKET_SIZE and resp[0] == REPORT_ID_IN and resp[1] == (cmd & 0xFF):
                            ok, status, data = parse_response(resp, cmd)
                            if ok or status == 0x01:
                                return ok, status, data
                except OSError as exc:
                    if exc.errno in (errno.EACCES, errno.EPERM):
                        return False, 0xFD, b""
                    if attempt >= self._retries:
                        return False, 0xFE, b""
                finally:
                    if fd >= 0:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                time.sleep(0.025)
            return False, 0xFF, b""


class MockHidTransport:
    """In-memory Compx mouse emulator for unit tests."""

    def __init__(
        self,
        initial_eeprom: Optional[bytes] = None,
        online: bool = True,
        battery_raw: int = 5,
        charging: bool = False,
        fail_writes: bool = False,
        permission_denied: bool = False,
    ) -> None:
        self.eeprom = bytearray(initial_eeprom if initial_eeprom is not None else bytes([0xFF] * 256))
        if len(self.eeprom) < 256:
            self.eeprom.extend([0xFF] * (256 - len(self.eeprom)))
        self.online = online
        self.battery_raw = battery_raw
        self.charging = charging
        self.fail_writes = fail_writes
        self.permission_denied = permission_denied
        self.write_log: list[tuple[int, bytes]] = []
        self.read_count = 0

    def access_state(self) -> tuple[bool, bool]:
        return True, not self.permission_denied

    def is_available(self) -> bool:
        return not self.permission_denied

    def device_info(self) -> tuple[str, str, str]:
        return ("/dev/hidraw-mock", "25a7:fa07", "Compx 2.4G Wireless Receiver (Mock)")

    def exchange(
        self, cmd: int, addr: int = 0, length: int = 0, payload: bytes = b""
    ) -> tuple[bool, int, bytes]:
        if cmd == CMD_ONLINE:
            return True, 0x00, bytes((1 if self.online else 0,))
        if cmd == CMD_BATTERY:
            return True, 0x00, bytes((self.battery_raw & 0xFF, 1 if self.charging else 0))
        if cmd == CMD_HANDSHAKE:
            return True, 0x00, b""
        if cmd == CMD_READ_FLASH:
            self.read_count += 1
            ln = min(MAX_FLASH_CHUNK, length, len(self.eeprom) - addr)
            if ln < 0:
                return False, 0x01, b""
            return True, 0x00, bytes(self.eeprom[addr : addr + ln])
        if cmd == CMD_WRITE_FLASH:
            if self.fail_writes:
                return False, 0x01, b""
            ln = min(MAX_FLASH_CHUNK, length, len(payload))
            self.eeprom[addr : addr + ln] = payload[:ln]
            self.write_log.append((addr, bytes(payload[:ln])))
            return True, 0x00, b""
        return False, 0x01, b""

    def make_packet(self, cmd: int, data: bytes = b"") -> bytes:
        buf = bytearray(PACKET_SIZE)
        buf[0] = REPORT_ID_OUT
        buf[1] = cmd
        buf[6 : 6 + len(data)] = data
        buf[16] = checksum_55(buf[:16])
        return bytes(buf)
