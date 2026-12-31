"""Hardware control and telemetry backend for Eclipse Linux (asusd/asusctl, hwmon, ryzenadj, nvidia-smi, kscreen)."""

from __future__ import annotations

import ctypes
import getpass
import os
import platform
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import psutil

from .profiles import FAN_PRESET_POINTS, GameProfile

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

PROFILE_UI_TO_ASUS = {
    "Silent": "Quiet",
    "Balanced": "Balanced",
    "Turbo": "Performance",
}
PROFILE_ASUS_TO_UI = {v: k for k, v in PROFILE_UI_TO_ASUS.items()}


@dataclass
class SystemInfo:
    product_name: str = "ASUS Laptop"
    board_name: str = ""
    cpu_model: str = "AMD Ryzen"
    asusctl_version: str = ""


@dataclass
class DisplayMode:
    output_name: str
    mode_id: str
    width: int
    height: int
    refresh_hz: float
    active: bool


@dataclass
class FanCurveData:
    fan: str  # "CPU", "GPU", "MID"
    points: list[tuple[int, int]]  # 8 points of (temp_c, pct)
    enabled: bool


@dataclass
class TelemetrySnapshot:
    cpu_temp: Optional[float] = None
    cpu_usage: float = 0.0
    cpu_freq_ghz: Optional[float] = None
    igpu_temp: Optional[float] = None
    igpu_power_w: Optional[float] = None
    igpu_freq_mhz: Optional[float] = None
    igpu_usage: Optional[float] = None
    dgpu_name: str = "NVIDIA dGPU"
    dgpu_temp: Optional[float] = None
    dgpu_usage: Optional[float] = None
    dgpu_power_w: Optional[float] = None
    dgpu_vram_used_mb: Optional[float] = None
    dgpu_vram_total_mb: Optional[float] = None
    dgpu_state: str = "Active"
    cpu_fan_rpm: Optional[int] = None
    gpu_fan_rpm: Optional[int] = None
    nvme_temp: Optional[float] = None
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    ram_pct: float = 0.0
    on_ac: bool = True
    battery_pct: Optional[int] = None
    battery_status: str = ""
    battery_power_w: Optional[float] = None
    battery_limit_pct: Optional[int] = None


@dataclass
class GpuPowerLimits:
    current_w: int = 80
    default_w: int = 55
    min_w: int = 5
    max_w: int = 115
    available: bool = False


@dataclass
class GpuWmiLimits:
    dynamic_boost_w: int = 5
    dynamic_boost_min_w: int = 5
    dynamic_boost_max_w: int = 25
    temp_target_c: int = 75
    temp_target_min_c: int = 75
    temp_target_max_c: int = 87
    base_tgp_w: Optional[int] = None
    persist_boot: bool = False
    nvidia_powerd_active: bool = False
    available: bool = False


@dataclass
class ProfileApplyResult:
    ok: bool
    summary: str
    applied_steps: list[str] = field(default_factory=list)
    skipped_steps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


MEM_NVML_SCALE: int = 2


@dataclass
class GpuClockInfo:
    current_mhz: int = 0
    max_mhz: int = 3090
    available: bool = False


@dataclass
class GpuTuningInfo:
    core_offset_mhz: int = 0
    core_min_mhz: int = -300
    core_max_mhz: int = 400
    mem_offset_nvml: int = 0
    mem_min_nvml: int = -1000
    mem_max_nvml: int = 4000
    available: bool = False


class _NvmlClockOffsetV1(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint),
        ("type", ctypes.c_uint),
        ("pstate", ctypes.c_uint),
        ("clockOffsetMHz", ctypes.c_int),
        ("minClockOffsetMHz", ctypes.c_int),
        ("maxClockOffsetMHz", ctypes.c_int),
    ]


@dataclass
class ControlState:
    profile_ui: str = "Balanced"
    armoury: dict[str, int] = field(default_factory=dict)
    gpu_mode: str = "Standard"  # Eco, Standard, Optimized, Ultimate
    pending_gpu_mode: Optional[str] = None
    battery_limit: int = 80
    panel_overdrive: bool = False
    kbd_brightness: str = "med"
    display_output: str = "eDP-1"
    display_modes: list[DisplayMode] = field(default_factory=list)


def _run(cmd: list[str], timeout: float = 5.0, stdin_text: Optional[str] = None) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        out = ANSI_RE.sub("", out).strip()
        return proc.returncode == 0, out
    except subprocess.TimeoutExpired:
        return False, f"Command timed out: {' '.join(cmd)}"
    except FileNotFoundError:
        return False, f"Binary not found: {cmd[0]}"
    except Exception as exc:
        return False, str(exc)


def _run_asusctl(args: list[str], timeout: float = 5.0) -> tuple[bool, str]:
    ok, out = _run(["asusctl", *args], timeout=timeout)
    if ok and re.search(r"^\s*Error:", out, re.MULTILINE):
        return False, out
    return ok, out


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return None


def _read_int(path: Path) -> Optional[int]:
    txt = _read_text(path)
    if txt is None:
        return None
    try:
        return int(txt)
    except ValueError:
        return None


class HardwareBackend:
    """Thread-safe hardware service wrapping asusctl, hwmon, ryzenadj, nvidia-smi, kscreen-doctor."""

    def __init__(self) -> None:
        self._hwmon_cache: dict[str, Path] = {}
        self._nvidia_pci_dir: Optional[Path] = self._find_nvidia_pci_dir()
        self._last_dgpu_disabled: bool = False
        self._pending_gpu_mode: Optional[str] = None
        psutil.cpu_percent(interval=None)

    def _find_nvidia_pci_dir(self) -> Optional[Path]:
        pci_root = Path("/sys/bus/pci/devices")
        if not pci_root.exists():
            return None
        for dev in pci_root.iterdir():
            vendor = _read_text(dev / "vendor")
            cls = _read_text(dev / "class")
            if vendor == "0x10de" and cls and cls.startswith("0x03"):
                return dev
        return None

    def _find_hwmon(self, *names: str) -> Optional[Path]:
        for name in names:
            cached = self._hwmon_cache.get(name)
            if cached and cached.exists():
                return cached
        hwmon_root = Path("/sys/class/hwmon")
        if not hwmon_root.exists():
            return None
        for d in sorted(hwmon_root.iterdir()):
            n = _read_text(d / "name")
            if n in names:
                self._hwmon_cache[n] = d
                return d
        return None

    def get_system_info(self) -> SystemInfo:
        info = SystemInfo()
        prod = _read_text(Path("/sys/class/dmi/id/product_name"))
        if prod:
            info.product_name = prod.split("_")[0].strip()
        board = _read_text(Path("/sys/class/dmi/id/board_name"))
        if board:
            info.board_name = board
        cpuinfo = _read_text(Path("/proc/cpuinfo"))
        if cpuinfo:
            for line in cpuinfo.splitlines():
                if line.startswith("model name"):
                    info.cpu_model = line.split(":", 1)[1].strip()
                    break
        ok, out = _run(["asusctl", "info"], timeout=3.0)
        if ok:
            for line in out.splitlines():
                if line.startswith("asusctl"):
                    info.asusctl_version = line.strip()
                    break
        return info

    # --- Profiles ---

    def get_profile(self) -> str:
        ok, out = _run(["asusctl", "profile", "get"])
        if ok:
            for line in out.splitlines():
                if "Active profile:" in line:
                    raw = line.split("Active profile:", 1)[1].strip()
                    return PROFILE_ASUS_TO_UI.get(raw, raw)
        return "Balanced"

    def set_profile(self, ui_name: str) -> tuple[bool, str]:
        asus_name = PROFILE_UI_TO_ASUS.get(ui_name, ui_name)
        ru_map = {"Silent": "Тихий", "Balanced": "Сбалансированный", "Turbo": "Турбо"}
        ok, out = _run(["asusctl", "profile", "set", asus_name])
        if ok:
            return True, f"Профиль переключён на «{ru_map.get(ui_name, ui_name)}»"
        return False, out or "Не удалось переключить профиль"

    # --- Armoury / GPU / Panel ---

    def get_armoury(self) -> dict[str, int]:
        ok, out = _run(["asusctl", "armoury", "list"])
        result: dict[str, int] = {}
        if not ok:
            return result
        current_key: Optional[str] = None
        for line in out.splitlines():
            s = line.strip()
            if s.endswith(":") and not s.startswith("["):
                current_key = s[:-1]
            elif current_key and s.startswith("current:"):
                val_part = s.split("current:", 1)[1].strip()
                if val_part == "unavailable":
                    current_key = None
                    continue
                m = re.search(r"\((\d+)\)", val_part)
                if m:
                    result[current_key] = int(m.group(1))
                else:
                    try:
                        result[current_key] = int(val_part)
                    except ValueError:
                        pass
                current_key = None
        return result

    def set_armoury(self, attr: str, value: int) -> tuple[bool, str]:
        ok, out = _run(["asusctl", "armoury", "set", attr, str(value)])
        if ok:
            return True, f"Set {attr} = {value}"
        return False, out or f"Failed to set {attr}"

    def infer_gpu_mode(self, armoury: dict[str, int], optimized_flag: bool) -> str:
        mux = armoury.get("gpu_mux_mode", 1)
        dgpu_dis = armoury.get("dgpu_disable", 0)
        self._last_dgpu_disabled = (dgpu_dis == 1)
        if mux == 0:
            return "Ultimate"
        if optimized_flag:
            return "Optimized"
        if dgpu_dis == 1:
            return "Eco"
        return "Standard"

    def set_gpu_mode(self, mode: str, armoury: Optional[dict[str, int]] = None) -> tuple[bool, str]:
        if armoury is None:
            armoury = self.get_armoury()
        mux = armoury.get("gpu_mux_mode", 1)

        if mode == "Ultimate":
            ok, msg = self.set_armoury("gpu_mux_mode", 0)
            if ok:
                self._pending_gpu_mode = "Ultimate"
                return True, "Режим Ultimate (MUX) поставлен в очередь — требуется перезагрузка"
            return False, msg

        if mode == "Eco":
            if mux == 0:
                ok1, m1 = self.set_armoury("gpu_mux_mode", 1)
                if not ok1:
                    return False, m1
                self._pending_gpu_mode = "Eco"
                return True, "MUX переключён в гибридный режим — перезагрузите ноутбук для отключения dGPU"
            ok, msg = self.set_armoury("dgpu_disable", 1)
            if ok:
                self._pending_gpu_mode = "Eco"
                return True, "Режим Эко поставлен в очередь asusd — dGPU отключится после перезагрузки"
            return False, msg

        if mode == "Standard":
            notes: list[str] = []
            if mux == 0:
                ok1, m1 = self.set_armoury("gpu_mux_mode", 1)
                if not ok1:
                    return False, m1
                self._pending_gpu_mode = "Standard"
                notes.append("MUX переключён в гибридный режим (требуется перезагрузка)")
            ok2, m2 = self.set_armoury("dgpu_disable", 0)
            if not ok2:
                return False, m2
            self._last_dgpu_disabled = False
            if not notes:
                self._pending_gpu_mode = None
            if notes:
                return True, "; ".join(notes)
            return True, "Установлен режим видеокарты «Стандарт» (гибридный)"

        if mode == "Optimized":
            on_ac = self.is_on_ac()
            target_disable = 0 if on_ac else 1
            if mux == 0:
                ok1, m1 = self.set_armoury("gpu_mux_mode", 1)
                if not ok1:
                    return False, m1
            ok, msg = self.set_armoury("dgpu_disable", target_disable)
            if ok:
                self._pending_gpu_mode = "Eco (после перезагрузки)" if target_disable == 1 else None
                state = "Стандарт (от сети)" if on_ac else "Эко (от батареи, после перезагрузки)"
                return True, f"Включён оптимальный режим GPU → {state}"
            return False, msg

        return False, f"Неизвестный режим GPU: {mode}"

    # --- CPU TDP (RyzenAdj) & GPU Power Limit (nvidia-smi) ---

    def is_ryzen_smu_loaded(self) -> bool:
        """Check whether the ryzen_smu kernel module sysfs interface is available."""
        return self.RYZEN_SMU_SYSFS.exists()

    def is_eac_locked_kernel(self) -> bool:
        """Check whether the running kernel enforces EAC integrity lockdown & module signing."""
        if "eac" in platform.release().lower():
            return True
        cmdline = _read_text(Path("/proc/cmdline")) or ""
        return "lockdown=integrity" in cmdline and "module.sig_enforce=1" in cmdline

    def apply_ryzen_tdp(self, spl_w: int, sppt_w: int, fppt_w: int) -> tuple[bool, str]:
        spl_w = max(15, min(100, int(spl_w)))
        sppt_w = max(spl_w, min(100, int(sppt_w)))
        fppt_w = max(sppt_w, min(100, int(fppt_w)))

        if not self.is_ryzen_smu_loaded() and not self.is_eac_locked_kernel():
            modprobe_bin = shutil.which("modprobe") or "/usr/bin/modprobe"
            _run(["pkexec", modprobe_bin, "ryzen_smu"], timeout=20.0)

        ryzenadj = shutil.which("ryzenadj") or "/usr/bin/ryzenadj"
        cmd = [
            "pkexec",
            ryzenadj,
            f"--stapm-limit={spl_w * 1000}",
            f"--slow-limit={sppt_w * 1000}",
            f"--fast-limit={fppt_w * 1000}",
        ]
        ok, out = _run(cmd, timeout=30.0)
        if ok and not re.search(r"\b(unable|error|fail)\b", out, re.IGNORECASE):
            via_smu = " (через ryzen_smu)" if self.is_ryzen_smu_loaded() else ""
            return True, f"Лимиты CPU применены: SPL={spl_w} Вт, sPPT={sppt_w} Вт, fPPT={fppt_w} Вт{via_smu}"

        if out and re.search(
            r"(PCI Bus is not writeable|no compatible ryzen_smu|Operation not permitted)",
            out,
            re.IGNORECASE,
        ):
            if self.is_eac_locked_kernel():
                return (
                    False,
                    "Ядро linux-cachyos-eac принудительно блокирует /dev/mem и сторонние модули "
                    "(module.sig_enforce=1, lockdown=integrity). Для управления TDP при включённом "
                    "Secure Boot загрузитесь в ядро linux-cachyos или linux-cachyos-lts.",
                )
            return (
                False,
                "Модуль ядра ryzen_smu не загружен. Включите автозагрузку через «Установить правила» "
                "в настройках Eclipse или выполните: sudo modprobe ryzen_smu",
            )

        return False, out or "Не удалось применить лимиты CPU (отменено или ошибка ryzenadj)"

    def get_gpu_power_limits(self) -> GpuPowerLimits:
        if self._last_dgpu_disabled or not shutil.which("nvidia-smi"):
            return GpuPowerLimits(available=False)
        ok, out = _run(["nvidia-smi", "-q", "-d", "POWER"], timeout=3.0)
        if not ok or not out:
            return GpuPowerLimits(available=False)

        def _extract_w(label: str) -> Optional[int]:
            m = re.search(rf"{re.escape(label)}\s*:\s*([0-9.]+)\s*W", out)
            if m:
                return round(float(m.group(1)))
            return None

        default_w = _extract_w("Default Power Limit")
        min_w = _extract_w("Min Power Limit")
        max_w = _extract_w("Max Power Limit")
        current_w = _extract_w("Current Power Limit")

        if min_w is None or max_w is None or max_w <= min_w:
            return GpuPowerLimits(available=False)
        if default_w is None:
            default_w = min(max_w, max(min_w, 55))
        if current_w is None:
            current_w = default_w
        return GpuPowerLimits(
            current_w=current_w,
            default_w=default_w,
            min_w=min_w,
            max_w=max_w,
            available=True,
        )

    def apply_gpu_power_limit(self, watts: int) -> tuple[bool, str]:
        limits = self.get_gpu_power_limits()
        lo = limits.min_w if limits.available else 15
        hi = limits.max_w if limits.available else 115
        target = max(lo, min(hi, int(watts)))
        nvsmi = shutil.which("nvidia-smi") or "/usr/bin/nvidia-smi"
        ok, out = _run(["pkexec", nvsmi, "-pl", str(target)], timeout=30.0)
        if not ok or re.search(r"\b(not supported|unable|error|fail)\b", out, re.IGNORECASE):
            return False, out or "Не удалось установить лимит мощности GPU (отменено или ошибка)"
        after = self.get_gpu_power_limits()
        applied = after.current_w if after.available else target
        return True, f"Лимит мощности GPU установлен: {applied} Вт"

    def get_gpu_clock_info(self) -> GpuClockInfo:
        if self._last_dgpu_disabled or not shutil.which("nvidia-smi"):
            return GpuClockInfo(available=False)
        ok, out = _run(["nvidia-smi", "-q", "-d", "CLOCK"], timeout=3.0)
        if not ok or not out:
            return GpuClockInfo(available=False)
        matches = re.findall(r"Graphics\s*:\s*(\d+)\s*MHz", out)
        if not matches:
            return GpuClockInfo(available=False)
        cur = int(matches[0])
        mx = int(matches[1]) if len(matches) > 1 else 3090
        return GpuClockInfo(current_mhz=cur, max_mhz=max(1200, mx), available=True)

    def apply_gpu_clock_limit(self, max_mhz: int) -> tuple[bool, str]:
        info = self.get_gpu_clock_info()
        hi = info.max_mhz if info.available else 3090
        nvsmi = shutil.which("nvidia-smi") or "/usr/bin/nvidia-smi"
        if max_mhz <= 0 or max_mhz >= hi:
            ok, out = _run(["pkexec", nvsmi, "-rgc"], timeout=30.0)
            if not ok or re.search(r"\b(not supported|unable|error|fail)\b", out, re.IGNORECASE):
                return False, out or "Не удалось сбросить частоту GPU"
            return True, f"Частота GPU сброшена на Авто (до {hi} МГц)"
        target = max(600, min(hi, int(max_mhz)))
        ok, out = _run(["pkexec", nvsmi, "-lgc", f"210,{target}"], timeout=30.0)
        if not ok or re.search(r"\b(not supported|unable|error|fail)\b", out, re.IGNORECASE):
            return False, out or "Не удалось ограничить частоту GPU"
        return True, f"Лимит частоты GPU установлен: до {target} МГц"

    @staticmethod
    def _is_nvml_available() -> bool:
        try:
            ctypes.CDLL("libnvidia-ml.so.1")
            return True
        except OSError:
            return False

    def get_gpu_tuning_info(self, allow_wake: bool = False) -> GpuTuningInfo:
        if self._last_dgpu_disabled or (not allow_wake and not self._is_dgpu_awake()):
            return GpuTuningInfo(available=False)
        try:
            nvml = ctypes.CDLL("libnvidia-ml.so.1")
            nvml.nvmlInit_v2.argtypes = []
            nvml.nvmlInit_v2.restype = ctypes.c_int
            nvml.nvmlShutdown.argtypes = []
            nvml.nvmlShutdown.restype = ctypes.c_int
            nvml.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
            nvml.nvmlDeviceGetHandleByIndex_v2.restype = ctypes.c_int
        except OSError:
            return GpuTuningInfo(available=False)

        if nvml.nvmlInit_v2() != 0:
            return GpuTuningInfo(available=False)

        try:
            handle = ctypes.c_void_p()
            if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
                return GpuTuningInfo(available=False)

            get_offsets = getattr(nvml, "nvmlDeviceGetClockOffsets", None)
            if get_offsets is not None:
                get_offsets.argtypes = [ctypes.c_void_p, ctypes.POINTER(_NvmlClockOffsetV1)]
                get_offsets.restype = ctypes.c_int

                def _read_v1(ctype: int) -> Optional[_NvmlClockOffsetV1]:
                    st = _NvmlClockOffsetV1()
                    st.version = (1 << 24) | ctypes.sizeof(_NvmlClockOffsetV1)
                    st.type = ctype
                    st.pstate = 0
                    if get_offsets(handle, ctypes.byref(st)) == 0:
                        return st
                    return None

                g_st = _read_v1(0)
                m_st = _read_v1(2)
                if g_st is not None and m_st is not None:
                    return GpuTuningInfo(
                        core_offset_mhz=int(g_st.clockOffsetMHz),
                        core_min_mhz=int(g_st.minClockOffsetMHz),
                        core_max_mhz=int(g_st.maxClockOffsetMHz),
                        mem_offset_nvml=int(m_st.clockOffsetMHz),
                        mem_min_nvml=int(m_st.minClockOffsetMHz),
                        mem_max_nvml=int(m_st.maxClockOffsetMHz),
                        available=True,
                    )

            get_gpc = getattr(nvml, "nvmlDeviceGetGpcClkVfOffset", None)
            get_mem = getattr(nvml, "nvmlDeviceGetMemClkVfOffset", None)
            if get_gpc is not None and get_mem is not None:
                get_gpc.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
                get_gpc.restype = ctypes.c_int
                get_mem.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
                get_mem.restype = ctypes.c_int
                g_val, m_val = ctypes.c_int(0), ctypes.c_int(0)
                if get_gpc(handle, ctypes.byref(g_val)) == 0 and get_mem(handle, ctypes.byref(m_val)) == 0:
                    return GpuTuningInfo(
                        core_offset_mhz=int(g_val.value),
                        mem_offset_nvml=int(m_val.value),
                        available=True,
                    )
            return GpuTuningInfo(available=False)
        except Exception:
            return GpuTuningInfo(available=False)
        finally:
            try:
                nvml.nvmlShutdown()
            except Exception:
                pass

    def _resolve_gpu_helper(self) -> Optional[Path]:
        if self.GPU_TUNE_HELPER.exists() and os.access(self.GPU_TUNE_HELPER, os.X_OK):
            return self.GPU_TUNE_HELPER
        if self.LOCAL_GPU_TUNE_HELPER.exists():
            return self.LOCAL_GPU_TUNE_HELPER
        return None

    def apply_gpu_tuning(
        self, core_offset_mhz: int, mem_offset_mhz: int, max_clock_mhz: int
    ) -> tuple[bool, str]:
        helper = self._resolve_gpu_helper()
        if helper is None:
            return False, "Не найден хелпер eclipse-gpu-tune"

        core = max(-300, min(400, int(core_offset_mhz)))
        mem_ui = max(-500, min(1500, int(mem_offset_mhz)))
        mem_nvml = mem_ui * MEM_NVML_SCALE

        info = self.get_gpu_clock_info()
        hi = info.max_mhz if info.available else 3090
        raw_clk = int(max_clock_mhz)
        clk = 0 if (raw_clk <= 0 or raw_clk >= hi) else max(600, min(hi, raw_clk))

        ok, out = _run(
            [
                "pkexec",
                str(helper),
                "--core-offset",
                str(core),
                "--mem-offset-nvml",
                str(mem_nvml),
                "--max-clock",
                str(clk),
            ],
            timeout=30.0,
        )
        if not ok:
            return False, out or "Не удалось применить настройки GPU (отменено или ошибка NVML)"

        after = self.get_gpu_tuning_info(allow_wake=True)
        eff_core = after.core_offset_mhz if after.available else core
        eff_mem_nvml = after.mem_offset_nvml if after.available else mem_nvml
        eff_mem_ui = round(eff_mem_nvml / MEM_NVML_SCALE) if MEM_NVML_SCALE > 1 else eff_mem_nvml
        mem_txt = (
            f"{eff_mem_ui:+d} МГц ({eff_mem_nvml:+d} MT/s)"
            if MEM_NVML_SCALE > 1
            else f"{eff_mem_ui:+d} МГц"
        )
        clk_txt = "Авто" if clk == 0 else f"{clk} МГц"
        return (
            True,
            f"Андервольтинг GPU применён: ядро {eff_core:+d} МГц, память {mem_txt}, потолок {clk_txt}",
        )

    def reset_gpu_tuning(self) -> tuple[bool, str]:
        helper = self._resolve_gpu_helper()
        if helper is None:
            return False, "Не найден хелпер eclipse-gpu-tune"
        ok, out = _run(["pkexec", str(helper), "--reset"], timeout=30.0)
        if not ok:
            return False, out or "Не удалось сбросить настройки GPU"
        return True, "Настройки GPU сброшены в сток (0 МГц / Авто)"

    # --- GPU WMI Dynamic Boost & Temp Target (asus-nb-wmi) ---

    def get_gpu_wmi_limits(self) -> GpuWmiLimits:
        boost = _read_int(self.ASUS_WMI_NV_BOOST)
        temp = _read_int(self.ASUS_WMI_NV_TEMP)
        base_tgp = _read_int(self.ASUS_ARMOURY_BASE_TGP)
        ok_pd, out_pd = _run(["systemctl", "is-active", "nvidia-powerd"], timeout=2.0)
        nv_powerd_active = ok_pd and out_pd.strip() == "active"
        available = boost is not None and temp is not None
        return GpuWmiLimits(
            dynamic_boost_w=boost if boost is not None else 5,
            dynamic_boost_min_w=5,
            dynamic_boost_max_w=25,
            temp_target_c=temp if temp is not None else 75,
            temp_target_min_c=75,
            temp_target_max_c=87,
            base_tgp_w=base_tgp,
            persist_boot=self.GPU_LIMITS_CONF.exists(),
            nvidia_powerd_active=nv_powerd_active,
            available=available,
        )

    def apply_gpu_wmi_limits(
        self,
        dynamic_boost_w: int,
        temp_target_c: int,
        persist_boot: bool = True,
        ensure_turbo: bool = False,
    ) -> tuple[bool, str]:
        helper = self._resolve_gpu_helper()
        if helper is None:
            return False, "Не найден хелпер eclipse-gpu-tune"

        boost = max(5, min(25, int(dynamic_boost_w)))
        temp = max(75, min(87, int(temp_target_c)))

        if ensure_turbo and self.get_profile() != "Turbo":
            ok_prof, msg_prof = self.set_profile("Turbo")
            if not ok_prof:
                return False, f"Не удалось переключить профиль в «Турбо»: {msg_prof}"

        cmd = [
            "pkexec",
            str(helper),
            "--dynamic-boost",
            str(boost),
            "--temp-target",
            str(temp),
            "--persist",
            "1" if persist_boot else "0",
        ]
        ok, out = _run(cmd, timeout=30.0)
        if not ok:
            return False, out or "Не удалось применить лимиты мощности/температуры GPU"

        wmi = self.get_gpu_wmi_limits()
        pl = self.get_gpu_power_limits()
        tgp_txt = f"TGP {pl.current_w} Вт" if pl.available else "TGP н/д"
        persist_txt = " (сохранено для автозагрузки)" if wmi.persist_boot else ""
        return (
            True,
            f"Лимиты GPU применены: {tgp_txt}, Dynamic Boost +{wmi.dynamic_boost_w} Вт, "
            f"T.Target {wmi.temp_target_c} °C{persist_txt}",
        )

    def reset_gpu_wmi_limits(self) -> tuple[bool, str]:
        helper = self._resolve_gpu_helper()
        if helper is None:
            return False, "Не найден хелпер eclipse-gpu-tune"
        ok, out = _run(
            ["pkexec", str(helper), "--wmi-reset", "--persist", "0"],
            timeout=30.0,
        )
        if not ok:
            return False, out or "Не удалось сбросить лимиты мощности/температуры GPU"
        return True, "Лимиты GPU сброшены в сток (Dynamic Boost +5 Вт, T.Target 75 °C)"

    # --- Complete Game Profile Application ---

    def apply_game_profile(self, profile: GameProfile) -> ProfileApplyResult:
        applied: list[str] = []
        skipped: list[str] = []
        warnings: list[str] = []
        errors: list[str] = []

        prof_ru = {"Silent": "Тихий", "Balanced": "Баланс", "Turbo": "Турбо"}.get(
            profile.asus_profile, profile.asus_profile
        )
        fan_ru = {
            "default": "Заводские",
            "quiet": "Тихая",
            "balanced": "Баланс",
            "max_cooling": "Макс. охл.",
        }

        # 1. ASUS profile (must be applied first so EC sets base TGP and active fan-curve slot)
        ok_prof, msg_prof = self.set_profile(profile.asus_profile)
        if ok_prof:
            applied.append(f"ASUS: {prof_ru}")
        else:
            errors.append(f"ASUS: {msg_prof}")

        # 2. Fan curves for the target ASUS profile
        if profile.fan_preset == "keep":
            skipped.append("Вентиляторы (не менять)")
        elif profile.fan_preset == "default":
            ok_fan, msg_fan = self.reset_fan_curves(profile.asus_profile)
            if ok_fan:
                applied.append("Вент.: Заводские")
            else:
                warnings.append(f"Вентиляторы: {msg_fan}")
        elif profile.fan_preset in FAN_PRESET_POINTS:
            pts = FAN_PRESET_POINTS[profile.fan_preset]
            ok_cpu_f, msg_cpu_f = self.set_fan_curve(profile.asus_profile, "CPU", pts, True)
            ok_gpu_f, msg_gpu_f = self.set_fan_curve(profile.asus_profile, "GPU", pts, True)
            if ok_cpu_f and ok_gpu_f:
                applied.append(f"Вент.: {fan_ru.get(profile.fan_preset, profile.fan_preset)}")
            else:
                warnings.append(f"Вентиляторы: {msg_cpu_f if not ok_cpu_f else msg_gpu_f}")

        # 3. GPU WMI + GPU NVML in a single pkexec eclipse-gpu-tune call (without --persist)
        gpu_args: list[str] = []
        gpu_desc: list[str] = []
        if profile.apply_gpu_wmi:
            if self.ASUS_WMI_NV_BOOST.exists() and self.ASUS_WMI_NV_TEMP.exists():
                boost = max(5, min(25, int(profile.gpu_dynamic_boost_w)))
                temp = max(75, min(87, int(profile.gpu_temp_target_c)))
                gpu_args.extend(["--dynamic-boost", str(boost), "--temp-target", str(temp)])
                gpu_desc.append(f"Boost +{boost} Вт / {temp} °C")
            else:
                skipped.append("GPU WMI (недоступно)")

        if profile.apply_gpu_tuning:
            if self._last_dgpu_disabled:
                skipped.append("GPU NVML (dGPU отключена)")
            else:
                info = self.get_gpu_clock_info()
                hi = info.max_mhz if info.available else 3090
                core = max(-300, min(400, int(profile.gpu_clock_offset_mhz)))
                mem_ui = max(-500, min(1500, int(profile.gpu_mem_offset_mhz)))
                mem_nvml = mem_ui * MEM_NVML_SCALE
                raw_clk = int(profile.gpu_max_clock_mhz)
                clk = 0 if (raw_clk <= 0 or raw_clk >= hi) else max(600, min(hi, raw_clk))
                gpu_args.extend(
                    [
                        "--core-offset",
                        str(core),
                        "--mem-offset-nvml",
                        str(mem_nvml),
                        "--max-clock",
                        str(clk),
                    ]
                )
                clk_txt = "Авто" if clk == 0 else f"{clk} МГц"
                gpu_desc.append(f"GPU {core:+d}/{mem_ui:+d} МГц ({clk_txt})")

        if gpu_args:
            helper = self._resolve_gpu_helper()
            if helper is None:
                errors.append("Не найден хелпер eclipse-gpu-tune")
            else:
                ok_gpu, out_gpu = _run(["pkexec", str(helper), *gpu_args], timeout=30.0)
                if ok_gpu:
                    applied.extend(gpu_desc)
                else:
                    errors.append(f"GPU: {out_gpu or 'ошибка eclipse-gpu-tune'}")

        # 4. CPU TDP (ryzenadj) with EAC safety guard
        if not profile.apply_cpu_tdp:
            skipped.append("CPU TDP (выкл. в профиле)")
        elif self.is_eac_locked_kernel() and not self.is_ryzen_smu_loaded():
            skipped.append("CPU TDP (ядро EAC)")
        else:
            ok_cpu, msg_cpu = self.apply_ryzen_tdp(
                profile.tdp_spl, profile.tdp_sppt, profile.tdp_fppt
            )
            if ok_cpu:
                applied.append(f"CPU {profile.tdp_spl}/{profile.tdp_sppt}/{profile.tdp_fppt} Вт")
            else:
                warnings.append(f"CPU TDP: {msg_cpu}")

        # 5. Display refresh rate & Panel Overdrive
        if profile.display_refresh_mode in ("max", "min"):
            out_name, modes = self.get_display_modes()
            if modes:
                target_mode = modes[-1] if profile.display_refresh_mode == "max" else modes[0]
                if not target_mode.active:
                    ok_disp, msg_disp = self.set_display_mode(out_name, target_mode.mode_id)
                    if ok_disp:
                        applied.append(f"{round(target_mode.refresh_hz)} Гц")
                    else:
                        warnings.append(f"Экран: {msg_disp}")
                else:
                    applied.append(f"{round(target_mode.refresh_hz)} Гц")

        if profile.panel_overdrive is not None:
            ok_od, msg_od = self.set_armoury("panel_overdrive", 1 if profile.panel_overdrive else 0)
            if ok_od:
                applied.append(f"Overdrive {'Вкл' if profile.panel_overdrive else 'Выкл'}")
            else:
                warnings.append(f"Overdrive: {msg_od}")

        ok = len(errors) == 0
        parts: list[str] = []
        if ok:
            parts.append(f"Профиль «{profile.name}» применён")
        else:
            parts.append(f"Профиль «{profile.name}» применён с ошибками")
        if applied:
            parts.append(", ".join(applied))
        if skipped:
            parts.append(f"Пропущено: {', '.join(skipped)}")
        if warnings:
            parts.append(f"Предупреждения: {'; '.join(warnings)}")
        if errors:
            parts.append(f"Ошибки: {'; '.join(errors)}")

        return ProfileApplyResult(
            ok=ok,
            summary=" · ".join(parts),
            applied_steps=applied,
            skipped_steps=skipped,
            warnings=warnings,
        )

    # --- Fan Curves ---

    def get_fan_curves(self, ui_profile: str) -> dict[str, FanCurveData]:
        asus_prof = PROFILE_UI_TO_ASUS.get(ui_profile, ui_profile)
        ok, out = _run(["asusctl", "fan-curve", "--mod-profile", asus_prof])
        curves: dict[str, FanCurveData] = {}
        if not ok:
            return curves

        block_re = re.compile(
            r"fan:\s*(\w+),\s*pwm:\s*\(([^)]+)\),\s*temp:\s*\(([^)]+)\),\s*enabled:\s*(true|false)",
            re.MULTILINE,
        )
        for m in block_re.finditer(out):
            fan_name = m.group(1).upper()
            pwms = [int(x.strip()) for x in m.group(2).split(",")]
            temps = [int(x.strip()) for x in m.group(3).split(",")]
            enabled = m.group(4) == "true"
            points: list[tuple[int, int]] = []
            for t, p in zip(temps, pwms):
                pct = max(0, min(100, round(p * 100 / 255)))
                points.append((t, pct))
            curves[fan_name] = FanCurveData(fan=fan_name, points=points, enabled=enabled)
        return curves

    def set_fan_curve(
        self,
        ui_profile: str,
        fan: str,
        points: list[tuple[int, int]],
        enabled: bool,
    ) -> tuple[bool, str]:
        asus_prof = PROFILE_UI_TO_ASUS.get(ui_profile, ui_profile)
        fan_arg = fan.lower()

        # Ensure 8 monotonic points
        clean: list[tuple[int, int]] = []
        last_t, last_p = 20, 0
        for t, p in points[:8]:
            tc = max(last_t, min(100, int(t)))
            pc = max(last_p, min(100, int(p)))
            clean.append((tc, pc))
            last_t, last_p = tc, pc

        data_str = ",".join(f"{t}c:{p}%" for t, p in clean)

        # asusctl v6.5 resets `enabled: false` when --data and --enable-fan-curve
        # are passed in a single invocation; run them sequentially.
        ok1, out1 = _run_asusctl(
            ["fan-curve", "--mod-profile", asus_prof, "--fan", fan_arg, "--data", data_str]
        )
        if not ok1:
            return False, out1 or f"Failed to write {fan} fan curve data"

        ok2, out2 = _run_asusctl(
            [
                "fan-curve",
                "--mod-profile",
                asus_prof,
                "--fan",
                fan_arg,
                "--enable-fan-curve",
                "true" if enabled else "false",
            ]
        )
        if not ok2:
            return False, out2 or f"Failed to set {fan} fan curve enabled={enabled}"

        curves = self.get_fan_curves(ui_profile)
        applied = curves.get(fan.upper())
        if applied and applied.enabled != enabled:
            return False, f"asusd did not persist enabled={enabled} for {fan.upper()} ({ui_profile})"

        state_txt = "включена" if enabled else "сохранена (выкл.)"
        fan_ru = "CPU" if fan.upper() == "CPU" else "GPU"
        prof_ru = {"Silent": "Тихий", "Balanced": "Сбалансированный", "Turbo": "Турбо"}.get(ui_profile, ui_profile)
        return True, f"Кривая вентилятора {fan_ru} {state_txt} для профиля «{prof_ru}»"

    def reset_fan_curves(self, ui_profile: str) -> tuple[bool, str]:
        asus_prof = PROFILE_UI_TO_ASUS.get(ui_profile, ui_profile)
        ok, out = _run(["asusctl", "fan-curve", "--mod-profile", asus_prof, "--default"])
        if ok:
            return True, "Кривые вентиляторов сброшены к заводским"
        return False, out or "Не удалось сбросить кривые вентиляторов"

    # --- Battery ---

    def get_battery_limit(self) -> int:
        ok, out = _run(["asusctl", "battery", "info"])
        if ok:
            m = re.search(r"(\d+)%", out)
            if m:
                return int(m.group(1))
        return 80

    def set_battery_limit(self, pct: int) -> tuple[bool, str]:
        pct = max(40, min(100, int(pct)))
        ok, out = _run(["asusctl", "battery", "limit", str(pct)])
        if ok:
            return True, f"Лимит заряда батареи установлен: {pct}%"
        return False, out or "Не удалось установить лимит заряда"

    def battery_oneshot(self) -> tuple[bool, str]:
        ok, out = _run(["asusctl", "battery", "oneshot"])
        if ok:
            return True, "Включена разовая зарядка до 100%"
        return False, out or "Не удалось включить разовую зарядку"

    # --- Display (kscreen-doctor) ---

    def get_display_modes(self) -> tuple[str, list[DisplayMode]]:
        ok, out = _run(["kscreen-doctor", "-o"])
        if not ok:
            return "eDP-1", []

        current_output = "eDP-1"
        modes_by_output: dict[str, list[DisplayMode]] = {}
        for line in out.splitlines():
            s = line.strip()
            if s.startswith("Output:"):
                parts = s.split()
                if len(parts) >= 3:
                    current_output = parts[2]
                    modes_by_output.setdefault(current_output, [])
            elif s.startswith("Modes:"):
                raw_modes = s.split("Modes:", 1)[1].strip()
                for token in raw_modes.split():
                    m = re.match(r"^(\d+):(\d+)x(\d+)@([0-9.]+)(\*?)!?$", token)
                    if m:
                        modes_by_output.setdefault(current_output, []).append(
                            DisplayMode(
                                output_name=current_output,
                                mode_id=m.group(1),
                                width=int(m.group(2)),
                                height=int(m.group(3)),
                                refresh_hz=float(m.group(4)),
                                active=(m.group(5) == "*"),
                            )
                        )

        # Pick eDP panel if present, else first output with modes
        chosen_out = "eDP-1" if "eDP-1" in modes_by_output else next(iter(modes_by_output), "eDP-1")
        all_modes = modes_by_output.get(chosen_out, [])
        if not all_modes:
            return chosen_out, []

        active_mode = next((m for m in all_modes if m.active), all_modes[0])
        same_res = [m for m in all_modes if m.width == active_mode.width and m.height == active_mode.height]
        # Deduplicate by rounded Hz, keeping active if duplicate
        by_hz: dict[int, DisplayMode] = {}
        for m in same_res:
            hz_key = round(m.refresh_hz)
            if hz_key not in by_hz or m.active:
                by_hz[hz_key] = m
        return chosen_out, sorted(by_hz.values(), key=lambda m: m.refresh_hz)

    def set_display_mode(self, output_name: str, mode_id: str) -> tuple[bool, str]:
        ok, out = _run(["kscreen-doctor", f"output.{output_name}.mode.{mode_id}"])
        if ok:
            return True, f"Частота обновления экрана изменена ({output_name})"
        return False, out or "Не удалось изменить частоту обновления"

    # --- Aura & Keyboard LEDs ---

    def get_kbd_brightness(self) -> str:
        ok, out = _run(["asusctl", "leds", "get"])
        if ok:
            low = out.lower()
            for lvl in ("off", "low", "med", "high"):
                if lvl in low:
                    return lvl
        return "med"

    def set_kbd_brightness(self, level: str) -> tuple[bool, str]:
        lvl = level.lower()
        if lvl not in ("off", "low", "med", "high"):
            lvl = "med"
        lvl_ru = {"off": "Выкл", "low": "Низкая", "med": "Средняя", "high": "Макс"}.get(lvl, lvl)
        ok, out = _run(["asusctl", "leds", "set", lvl])
        if ok:
            return True, f"Яркость клавиатуры: {lvl_ru}"
        return False, out or "Не удалось изменить яркость клавиатуры"

    KBD_RGB_MODE_PATH = Path("/sys/class/leds/asus::kbd_backlight/kbd_rgb_mode")

    def set_tuf_kbd_rgb(
        self, mode_id: int, r: int, g: int, b: int, speed_idx: int = 1
    ) -> tuple[bool, str]:
        """Write native TUF RGB mode via sysfs (direct if writable, else pkexec tee)."""
        payload = f"1 {mode_id} {r} {g} {b} {speed_idx}\n"
        if not self.KBD_RGB_MODE_PATH.exists():
            return False, "TUF kbd_rgb_mode sysfs node not found"
        try:
            self.KBD_RGB_MODE_PATH.write_text(payload, encoding="ascii")
            return True, "TUF Aura effect applied"
        except PermissionError:
            ok, out = _run(
                ["pkexec", "/usr/bin/tee", str(self.KBD_RGB_MODE_PATH)],
                timeout=30.0,
                stdin_text=payload,
            )
            if ok:
                return True, "TUF Aura effect applied"
            return False, out or "Failed to write kbd_rgb_mode (authentication cancelled)"
        except OSError as exc:
            return False, str(exc)

    def set_aura_effect(
        self,
        mode: str,
        color_hex: str,
        color2_hex: str = "11151D",
        speed: str = "med",
    ) -> tuple[bool, str]:
        c1 = color_hex.strip().lstrip("#").lower()
        if len(c1) != 6:
            c1 = "f20d2f"
        r, g, b = int(c1[0:2], 16), int(c1[2:4], 16), int(c1[4:6], 16)
        speed_map = {"low": 0, "slow": 0, "med": 1, "high": 2, "fast": 2}
        speed_idx = speed_map.get(speed.lower(), 1)

        if mode == "static":
            ok, out = _run_asusctl(["aura", "effect", "static", "-c", c1])
            if ok:
                return True, "Подсветка Aura «Статика» применена"
            return self.set_tuf_kbd_rgb(0, r, g, b, 1)

        tuf_modes = {
            "breathe": 1,
            "color-cycle": 2,
            "rainbow-cycle": 2,
            "strobe": 10,
            "pulse": 10,
        }
        mode_ru = {
            "breathe": "Дыхание",
            "color-cycle": "Цикл цветов",
            "strobe": "Стробоскоп",
        }.get(mode, mode)
        if mode in tuf_modes:
            ok, msg = self.set_tuf_kbd_rgb(tuf_modes[mode], r, g, b, speed_idx)
            if ok:
                return True, f"Подсветка Aura «{mode_ru}» применена"
            return False, msg

        return self.set_tuf_kbd_rgb(0, r, g, b, 1)

    # --- Telemetry ---

    def is_on_ac(self) -> bool:
        acad = _read_int(Path("/sys/class/power_supply/ACAD/online"))
        if acad is not None:
            return acad == 1
        ac = _read_int(Path("/sys/class/power_supply/AC/online"))
        return ac == 1 if ac is not None else True

    def _is_dgpu_awake(self) -> bool:
        if self._last_dgpu_disabled:
            return False
        if self._nvidia_pci_dir is not None:
            status = _read_text(self._nvidia_pci_dir / "power" / "runtime_status")
            if status == "suspended":
                return False
        return True

    def read_telemetry(self) -> TelemetrySnapshot:
        snap = TelemetrySnapshot()

        # CPU
        k10 = self._find_hwmon("k10temp", "coretemp", "zenpower")
        if k10:
            t = _read_int(k10 / "temp1_input")
            if t is not None:
                snap.cpu_temp = t / 1000.0
        snap.cpu_usage = psutil.cpu_percent(interval=None)
        freq = psutil.cpu_freq()
        if freq:
            snap.cpu_freq_ghz = freq.current / 1000.0

        # iGPU (amdgpu)
        amdgpu = self._find_hwmon("amdgpu")
        if amdgpu:
            t = _read_int(amdgpu / "temp1_input")
            if t is not None:
                snap.igpu_temp = t / 1000.0
            p = _read_int(amdgpu / "power1_average") or _read_int(amdgpu / "power1_input")
            if p is not None:
                snap.igpu_power_w = p / 1_000_000.0
            f = _read_int(amdgpu / "freq1_input")
            if f is not None:
                snap.igpu_freq_mhz = f / 1_000_000.0
            busy = _read_int(amdgpu / "device" / "gpu_busy_percent")
            if busy is not None:
                snap.igpu_usage = float(busy)

        # dGPU (NVIDIA) - skip if Eco/suspended so we don't wake it
        if not self._is_dgpu_awake():
            snap.dgpu_state = "Eco / Suspended"
        elif shutil.which("nvidia-smi"):
            ok, out = _run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,temperature.gpu,utilization.gpu,power.draw,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                timeout=2.0,
            )
            if ok and out:
                parts = [p.strip() for p in out.splitlines()[0].split(",")]
                if len(parts) >= 6:
                    snap.dgpu_name = parts[0]
                    try:
                        snap.dgpu_temp = float(parts[1])
                    except ValueError:
                        pass
                    try:
                        snap.dgpu_usage = float(parts[2])
                    except ValueError:
                        pass
                    try:
                        snap.dgpu_power_w = float(parts[3])
                    except ValueError:
                        pass
                    try:
                        snap.dgpu_vram_used_mb = float(parts[4])
                        snap.dgpu_vram_total_mb = float(parts[5])
                    except ValueError:
                        pass
                    snap.dgpu_state = "Active"
            else:
                snap.dgpu_state = "Unavailable"
        else:
            snap.dgpu_state = "No driver"

        # Fans (asus)
        asus_hw = self._find_hwmon("asus")
        if asus_hw:
            snap.cpu_fan_rpm = _read_int(asus_hw / "fan1_input")
            snap.gpu_fan_rpm = _read_int(asus_hw / "fan2_input")

        # NVMe
        nvme = self._find_hwmon("nvme")
        if nvme:
            t = _read_int(nvme / "temp1_input")
            if t is not None:
                snap.nvme_temp = t / 1000.0

        # RAM
        vm = psutil.virtual_memory()
        snap.ram_used_gb = vm.used / (1024 ** 3)
        snap.ram_total_gb = vm.total / (1024 ** 3)
        snap.ram_pct = vm.percent

        # Power / Battery
        snap.on_ac = self.is_on_ac()
        bat_dir = Path("/sys/class/power_supply/BAT1")
        if not bat_dir.exists():
            bat_dir = Path("/sys/class/power_supply/BAT0")
        if bat_dir.exists():
            snap.battery_pct = _read_int(bat_dir / "capacity")
            snap.battery_status = _read_text(bat_dir / "status") or ""
            snap.battery_limit_pct = _read_int(bat_dir / "charge_control_end_threshold")
            p_uw = _read_int(bat_dir / "power_now")
            if p_uw is not None:
                snap.battery_power_w = p_uw / 1_000_000.0
            else:
                cur_ua = _read_int(bat_dir / "current_now")
                volt_uv = _read_int(bat_dir / "voltage_now")
                if cur_ua is not None and volt_uv is not None:
                    snap.battery_power_w = (abs(cur_ua) * volt_uv) / 1_000_000_000_000.0

        return snap

    def read_control_state(self, optimized_flag: bool) -> ControlState:
        armoury = self.get_armoury()
        out_name, modes = self.get_display_modes()
        return ControlState(
            profile_ui=self.get_profile(),
            armoury=armoury,
            gpu_mode=self.infer_gpu_mode(armoury, optimized_flag),
            pending_gpu_mode=self._pending_gpu_mode,
            battery_limit=self.get_battery_limit(),
            panel_overdrive=(armoury.get("panel_overdrive", 0) == 1),
            kbd_brightness=self.get_kbd_brightness(),
            display_output=out_name,
            display_modes=modes,
        )

    # --- Autostart, Hotkey & Privileges ---

    AUTOSTART_FILE = Path.home() / ".config" / "autostart" / "io.github.lastmeee.Eclipse.desktop"
    POLKIT_RULE = Path("/etc/polkit-1/rules.d/50-eclipse-asus.rules")
    UDEV_RULE = Path("/etc/udev/rules.d/99-eclipse-tuf-kbd.rules")
    MOUSE_UDEV_RULE = Path("/etc/udev/rules.d/70-eclipse-mouse.rules")
    KEYBOARD_UDEV_RULE = Path("/etc/udev/rules.d/70-eclipse-keyboard.rules")
    LEGACY_MOUSE_UDEV_RULE = Path("/etc/udev/rules.d/99-eclipse-mouse.rules")
    RYZEN_SMU_SYSFS = Path("/sys/kernel/ryzen_smu_drv")
    RYZEN_SMU_LOAD_CONF = Path("/etc/modules-load.d/ryzen_smu.conf")
    GPU_TUNE_HELPER = Path("/usr/local/sbin/eclipse-gpu-tune")
    LOCAL_GPU_TUNE_HELPER = Path(__file__).resolve().parent.parent / "scripts" / "eclipse-gpu-tune"
    ASUS_WMI_NV_BOOST = Path("/sys/devices/platform/asus-nb-wmi/nv_dynamic_boost")
    ASUS_WMI_NV_TEMP = Path("/sys/devices/platform/asus-nb-wmi/nv_temp_target")
    ASUS_ARMOURY_BASE_TGP = Path(
        "/sys/class/firmware-attributes/asus-armoury/attributes/nv_base_tgp/current_value"
    )
    GPU_LIMITS_CONF = Path("/etc/eclipse-gpu-limits.conf")
    GPU_LIMITS_SERVICE = Path("/etc/systemd/system/eclipse-gpu-limits.service")

    def is_autostart_enabled(self) -> bool:
        return self.AUTOSTART_FILE.exists()

    def set_autostart(self, enabled: bool, minimized: bool = False) -> tuple[bool, str]:
        try:
            if not enabled:
                if self.AUTOSTART_FILE.exists():
                    self.AUTOSTART_FILE.unlink()
                return True, "Автозапуск отключён"
            self.AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
            exec_cmd = str(Path.home() / ".local" / "bin" / "eclipse") + (" --minimized" if minimized else "")
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Eclipse\n"
                "Comment=Центр управления ASUS TUF/ROG\n"
                f"Exec={exec_cmd}\n"
                "Icon=io.github.lastmeee.Eclipse\n"
                "Terminal=false\n"
                "Categories=System;Settings;HardwareSettings;\n"
                "StartupWMClass=io.github.lastmeee.Eclipse\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
            self.AUTOSTART_FILE.write_text(content, encoding="utf-8")
            return True, f"Автозапуск включён{' (в трей)' if minimized else ''}"
        except OSError as exc:
            return False, str(exc)

    def bind_armoury_hotkey(self) -> tuple[bool, str]:
        _run(["kbuildsycoca6"], timeout=5.0)
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib

            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            action_id = [
                "io.github.lastmeee.Eclipse.desktop",
                "Toggle",
                "Eclipse",
                "Показать/Скрыть Eclipse",
            ]
            bus.call_sync(
                "org.kde.kglobalaccel",
                "/kglobalaccel",
                "org.kde.KGlobalAccel",
                "doRegister",
                GLib.Variant("(as)", (action_id,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            # Qt::Key_Launch3 (16777381 = XF86Launch1/KEY_PROG1), Launch6 (16777384),
            # Launch5 (16777383), Launch1 (16777379)
            qt_keys = [16777381, 16777384, 16777383, 16777379]
            bus.call_sync(
                "org.kde.kglobalaccel",
                "/kglobalaccel",
                "org.kde.KGlobalAccel",
                "setForeignShortcut",
                GLib.Variant("(asai)", (action_id, qt_keys)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            res = bus.call_sync(
                "org.kde.kglobalaccel",
                "/component/io_github_lastmeee_Eclipse_desktop",
                "org.kde.kglobalaccel.Component",
                "allShortcutInfos",
                None,
                GLib.VariantType("(a(ssssssaiai))"),
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            infos = res.unpack()[0]
            for info in infos:
                if info[0] == "Toggle" and any(k != 33554431 for k in info[6]):
                    return True, "Клавиша Armoury Crate привязана к Eclipse (Показать/Скрыть)"
            return False, "KGlobalAccel не сохранил код клавиши — проверьте Параметры KDE → Сочетания клавиш"
        except Exception as exc:
            return False, f"Ошибка привязки клавиши в KGlobalAccel: {exc}"

    def get_privilege_status(self) -> dict[str, bool]:
        ok_asusd, out_asusd = _run(["systemctl", "is-active", "asusd"], timeout=2.0)
        ok_svc, out_svc = _run(["systemctl", "is-enabled", "eclipse-gpu-limits.service"], timeout=2.0)
        return {
            "asusd_active": ok_asusd and out_asusd.strip() == "active",
            "ryzenadj_present": shutil.which("ryzenadj") is not None,
            "ryzen_smu_loaded": self.is_ryzen_smu_loaded(),
            "ryzen_smu_autoload": self.RYZEN_SMU_LOAD_CONF.exists(),
            "eac_locked_kernel": self.is_eac_locked_kernel(),
            "nvidia_smi_present": shutil.which("nvidia-smi") is not None,
            "nvml_available": self._is_nvml_available(),
            "gpu_helper_installed": self.GPU_TUNE_HELPER.exists() and os.access(self.GPU_TUNE_HELPER, os.X_OK),
            "gpu_limits_service_enabled": ok_svc and out_svc.strip() == "enabled",
            "kscreen_present": shutil.which("kscreen-doctor") is not None,
            "polkit_rule_installed": self.POLKIT_RULE.exists() or self.UDEV_RULE.exists(),
            "mouse_udev_installed": self.MOUSE_UDEV_RULE.exists(),
            "keyboard_udev_installed": self.KEYBOARD_UDEV_RULE.exists(),
            "kbd_rgb_writable": self.KBD_RGB_MODE_PATH.exists() and os.access(self.KBD_RGB_MODE_PATH, os.W_OK),
        }

    def install_passwordless_rules(self) -> tuple[bool, str]:
        user = getpass.getuser()
        ryzenadj_bin = shutil.which("ryzenadj") or "/usr/bin/ryzenadj"
        nvsmi_bin = shutil.which("nvidia-smi") or "/usr/bin/nvidia-smi"
        gpu_helper_bin = str(self.GPU_TUNE_HELPER)
        polkit_js = (
            "polkit.addRule(function(action, subject) {\n"
            "    if (action.id == \"org.freedesktop.policykit.exec\" &&\n"
            f"        (action.lookup(\"program\") == \"{ryzenadj_bin}\" ||\n"
            f"         action.lookup(\"program\") == \"{nvsmi_bin}\" ||\n"
            f"         action.lookup(\"program\") == \"{gpu_helper_bin}\") &&\n"
            f"        subject.user == \"{user}\" && subject.local && subject.active) {{\n"
            "        return polkit.Result.YES;\n"
            "    }\n"
            "});\n"
        )
        udev_txt = (
            'ACTION=="add", SUBSYSTEM=="leds", KERNEL=="asus::kbd_backlight", '
            'RUN+="/bin/chmod 0666 /sys/class/leds/asus::kbd_backlight/kbd_rgb_mode"\n'
        )
        mouse_udev_txt = (
            'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", MODE="0660", TAG+="uaccess"\n'
        )
        kbd_udev_txt = (
            'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0416", ATTRS{idProduct}=="b23c", MODE="0660", TAG+="uaccess"\n'
        )
        gpu_limits_unit = (
            "[Unit]\n"
            "Description=Apply saved Eclipse GPU WMI power and temperature limits\n"
            "After=asusd.service multi-user.target\n"
            "Wants=asusd.service\n"
            "\n"
            "[Service]\n"
            "Type=oneshot\n"
            f"ExecStart={self.GPU_TUNE_HELPER} --apply-saved\n"
            "RemainAfterExit=yes\n"
            "\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
        )
        script = (
            f"install -Dm755 -o root -g root {shlex.quote(str(self.LOCAL_GPU_TUNE_HELPER))} {self.GPU_TUNE_HELPER}\n"
            f"cat > {self.POLKIT_RULE} << 'EOF'\n{polkit_js}EOF\n"
            f"chmod 644 {self.POLKIT_RULE}\n"
            f"cat > {self.UDEV_RULE} << 'EOF'\n{udev_txt}EOF\n"
            f"chmod 644 {self.UDEV_RULE}\n"
            f"cat > {self.MOUSE_UDEV_RULE} << 'EOF'\n{mouse_udev_txt}EOF\n"
            f"chmod 644 {self.MOUSE_UDEV_RULE}\n"
            f"cat > {self.KEYBOARD_UDEV_RULE} << 'EOF'\n{kbd_udev_txt}EOF\n"
            f"chmod 644 {self.KEYBOARD_UDEV_RULE}\n"
            f"rm -f {self.LEGACY_MOUSE_UDEV_RULE}\n"
            f"cat > {self.GPU_LIMITS_SERVICE} << 'EOF'\n{gpu_limits_unit}EOF\n"
            f"chmod 644 {self.GPU_LIMITS_SERVICE}\n"
            f"printf 'ryzen_smu\\n' > {self.RYZEN_SMU_LOAD_CONF}\n"
            f"chmod 644 {self.RYZEN_SMU_LOAD_CONF}\n"
            "systemctl daemon-reload >/dev/null 2>&1 || true\n"
            "systemctl enable eclipse-gpu-limits.service >/dev/null 2>&1 || true\n"
            "modprobe ryzen_smu >/dev/null 2>&1 || true\n"
            f"if [ -e {self.KBD_RGB_MODE_PATH} ]; then chmod 0666 {self.KBD_RGB_MODE_PATH}; fi\n"
            "udevadm control --reload-rules >/dev/null 2>&1 || true\n"
            "udevadm trigger --action=add --subsystem-match=hidraw >/dev/null 2>&1 || true\n"
        )
        ok, out = _run(["pkexec", "/bin/sh", "-c", script], timeout=30.0)
        if ok:
            return True, "Правила Polkit (CPU/GPU), udev (подсветка), сервис лимитов GPU и автозагрузка ryzen_smu установлены"
        return False, out or "Не удалось установить правила (отменено)"

    def remove_passwordless_rules(self) -> tuple[bool, str]:
        script = (
            "systemctl disable --now eclipse-gpu-limits.service >/dev/null 2>&1 || true\n"
            f"rm -f {self.POLKIT_RULE} {self.UDEV_RULE} {self.MOUSE_UDEV_RULE} {self.KEYBOARD_UDEV_RULE} {self.LEGACY_MOUSE_UDEV_RULE} {self.GPU_TUNE_HELPER} {self.GPU_LIMITS_SERVICE} {self.GPU_LIMITS_CONF}\n"
            "systemctl daemon-reload >/dev/null 2>&1 || true\n"
            f"if [ -e {self.KBD_RGB_MODE_PATH} ]; then chmod 0200 {self.KBD_RGB_MODE_PATH}; fi\n"
            "udevadm control --reload-rules >/dev/null 2>&1 || true\n"
        )
        ok, out = _run(["pkexec", "/bin/sh", "-c", script], timeout=30.0)
        if ok:
            return True, "Правила работы без пароля удалены"
        return False, out or "Не удалось удалить правила"
