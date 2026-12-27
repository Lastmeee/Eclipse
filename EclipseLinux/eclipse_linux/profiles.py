"""Game and usage profile model, defaults, fan presets, and atomic persistence."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from typing import Optional

from .config import CONFIG_DIR

PROFILES_FILE = CONFIG_DIR / "profiles.json"

VALID_ASUS_PROFILES = ("Silent", "Balanced", "Turbo")
VALID_FAN_PRESETS = ("keep", "default", "quiet", "balanced", "max_cooling")
VALID_DISPLAY_MODES = ("keep", "max", "min")

FAN_PRESET_POINTS: dict[str, list[tuple[int, int]]] = {
    "quiet": [(40, 0), (50, 8), (60, 18), (70, 28), (78, 42), (85, 58), (92, 76), (98, 92)],
    "balanced": [(38, 0), (48, 12), (58, 25), (66, 38), (74, 54), (82, 70), (88, 85), (95, 100)],
    "max_cooling": [(35, 25), (45, 38), (55, 50), (65, 65), (72, 78), (80, 90), (86, 100), (92, 100)],
}

_CYRILLIC_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


@dataclass
class GameProfile:
    id: str
    name: str
    description: str = ""
    builtin: bool = False
    asus_profile: str = "Balanced"  # "Silent" | "Balanced" | "Turbo"
    apply_cpu_tdp: bool = True
    tdp_spl: int = 45
    tdp_sppt: int = 60
    tdp_fppt: int = 75
    apply_gpu_tuning: bool = True
    gpu_clock_offset_mhz: int = 0  # -300..400 (step 15)
    gpu_mem_offset_mhz: int = 0  # -500..1500 (step 50, x2 MT/s in NVML)
    gpu_max_clock_mhz: int = 0  # 0 = Auto/Max, else 600..3090
    apply_gpu_wmi: bool = True
    gpu_dynamic_boost_w: int = 5  # 5..25
    gpu_temp_target_c: int = 75  # 75..87
    fan_preset: str = "default"  # "keep" | "default" | "quiet" | "balanced" | "max_cooling"
    display_refresh_mode: str = "keep"  # "keep" | "max" | "min"
    panel_overdrive: Optional[bool] = None


def default_profiles() -> list[GameProfile]:
    """Return the 4 built-in Eclipse performance profiles."""
    return [
        GameProfile(
            id="everyday",
            name="Повседневный",
            description="Тихая работа, браузер и откат после игр",
            builtin=True,
            asus_profile="Balanced",
            apply_cpu_tdp=True,
            tdp_spl=35,
            tdp_sppt=45,
            tdp_fppt=55,
            apply_gpu_tuning=True,
            gpu_clock_offset_mhz=0,
            gpu_mem_offset_mhz=0,
            gpu_max_clock_mhz=0,
            apply_gpu_wmi=True,
            gpu_dynamic_boost_w=5,
            gpu_temp_target_c=78,
            fan_preset="default",
            display_refresh_mode="keep",
            panel_overdrive=False,
        ),
        GameProfile(
            id="dota2",
            name="Dota 2 (Киберспорт · CPU)",
            description="Стабильные 1% low и приоритет однопоточного буста CPU",
            builtin=True,
            asus_profile="Turbo",
            apply_cpu_tdp=True,
            tdp_spl=45,
            tdp_sppt=55,
            tdp_fppt=65,
            apply_gpu_tuning=True,
            gpu_clock_offset_mhz=120,
            gpu_mem_offset_mhz=500,
            gpu_max_clock_mhz=2250,
            apply_gpu_wmi=True,
            gpu_dynamic_boost_w=5,
            gpu_temp_target_c=80,
            fan_preset="balanced",
            display_refresh_mode="max",
            panel_overdrive=True,
        ),
        GameProfile(
            id="fortnite",
            name="Fortnite (Онлайн · EAC)",
            description="Ровный фреймтайм UE5 без вызова ryzenadj (совместимо с EAC)",
            builtin=True,
            asus_profile="Turbo",
            apply_cpu_tdp=False,
            tdp_spl=55,
            tdp_sppt=65,
            tdp_fppt=75,
            apply_gpu_tuning=True,
            gpu_clock_offset_mhz=150,
            gpu_mem_offset_mhz=1000,
            gpu_max_clock_mhz=2760,
            apply_gpu_wmi=True,
            gpu_dynamic_boost_w=15,
            gpu_temp_target_c=85,
            fan_preset="max_cooling",
            display_refresh_mode="max",
            panel_overdrive=True,
        ),
        GameProfile(
            id="aaa-gpu",
            name="Dying Light / Сюжетки AAA",
            description="Максимум мощности GPU (100+ Вт, 87 °C) для тяжёлой графики",
            builtin=True,
            asus_profile="Turbo",
            apply_cpu_tdp=True,
            tdp_spl=35,
            tdp_sppt=45,
            tdp_fppt=55,
            apply_gpu_tuning=True,
            gpu_clock_offset_mhz=180,
            gpu_mem_offset_mhz=1250,
            gpu_max_clock_mhz=0,
            apply_gpu_wmi=True,
            gpu_dynamic_boost_w=25,
            gpu_temp_target_c=87,
            fan_preset="max_cooling",
            display_refresh_mode="max",
            panel_overdrive=True,
        ),
    ]


def _clamp_int(val: object, lo: int, hi: int, default: int) -> int:
    try:
        num = int(round(float(val)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _snap_step(val: int, step: int) -> int:
    return int(round(val / step) * step)


def sanitize_profile(raw: dict) -> Optional[GameProfile]:
    """Validate and clamp a raw dictionary into a GameProfile."""
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("id", "")).strip()
    name = str(raw.get("name", "")).strip()
    if not pid or not name:
        return None

    asus_prof = str(raw.get("asus_profile", "Balanced"))
    if asus_prof not in VALID_ASUS_PROFILES:
        asus_prof = "Balanced"

    spl = _clamp_int(raw.get("tdp_spl", 45), 15, 100, 45)
    sppt = _clamp_int(raw.get("tdp_sppt", 60), spl, 100, max(spl, 60))
    fppt = _clamp_int(raw.get("tdp_fppt", 75), sppt, 100, max(sppt, 75))

    core = _clamp_int(_snap_step(_clamp_int(raw.get("gpu_clock_offset_mhz", 0), -300, 400, 0), 15), -300, 400, 0)
    mem = _clamp_int(_snap_step(_clamp_int(raw.get("gpu_mem_offset_mhz", 0), -500, 1500, 0), 50), -500, 1500, 0)

    raw_clk = _clamp_int(raw.get("gpu_max_clock_mhz", 0), 0, 3090, 0)
    max_clk = 0 if raw_clk <= 0 else max(600, min(3090, raw_clk))

    boost = _clamp_int(raw.get("gpu_dynamic_boost_w", 5), 5, 25, 5)
    temp = _clamp_int(raw.get("gpu_temp_target_c", 75), 75, 87, 75)

    fan_preset = str(raw.get("fan_preset", "default"))
    if fan_preset not in VALID_FAN_PRESETS:
        fan_preset = "default"

    disp_mode = str(raw.get("display_refresh_mode", "keep"))
    if disp_mode not in VALID_DISPLAY_MODES:
        disp_mode = "keep"

    od_raw = raw.get("panel_overdrive", None)
    if od_raw is None:
        od: Optional[bool] = None
    elif isinstance(od_raw, bool):
        od = od_raw
    else:
        od = bool(od_raw)

    return GameProfile(
        id=pid,
        name=name,
        description=str(raw.get("description", "")).strip(),
        builtin=bool(raw.get("builtin", False)),
        asus_profile=asus_prof,
        apply_cpu_tdp=bool(raw.get("apply_cpu_tdp", True)),
        tdp_spl=spl,
        tdp_sppt=sppt,
        tdp_fppt=fppt,
        apply_gpu_tuning=bool(raw.get("apply_gpu_tuning", True)),
        gpu_clock_offset_mhz=core,
        gpu_mem_offset_mhz=mem,
        gpu_max_clock_mhz=max_clk,
        apply_gpu_wmi=bool(raw.get("apply_gpu_wmi", True)),
        gpu_dynamic_boost_w=boost,
        gpu_temp_target_c=temp,
        fan_preset=fan_preset,
        display_refresh_mode=disp_mode,
        panel_overdrive=od,
    )


def load_profiles() -> list[GameProfile]:
    """Load profiles from ~/.config/eclipse-linux/profiles.json, merging missing built-ins."""
    builtins = default_profiles()
    if not PROFILES_FILE.exists():
        return builtins
    try:
        raw = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return builtins
        loaded: list[GameProfile] = []
        seen_ids: set[str] = set()
        for item in raw:
            prof = sanitize_profile(item)
            if prof is not None and prof.id not in seen_ids:
                loaded.append(prof)
                seen_ids.add(prof.id)
        if not loaded:
            return builtins
        for b in builtins:
            if b.id not in seen_ids:
                loaded.append(b)
                seen_ids.add(b.id)
        return loaded
    except Exception:
        return builtins


def save_profiles(profiles: list[GameProfile]) -> None:
    """Atomically write profiles to ~/.config/eclipse-linux/profiles.json."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([asdict(p) for p in profiles], indent=2, ensure_ascii=False)
    fd, tmp_path = tempfile.mkstemp(prefix=".profiles_", suffix=".tmp", dir=str(CONFIG_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, PROFILES_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def reset_builtin_profile(profile_id: str) -> Optional[GameProfile]:
    """Return a fresh copy of a built-in profile by ID, or None if not built-in."""
    for p in default_profiles():
        if p.id == profile_id:
            return p
    return None


def make_custom_profile_id(name: str, existing_ids: set[str]) -> str:
    """Generate a unique ASCII slug ID for a custom profile."""
    chars: list[str] = []
    for ch in name.lower():
        if ch in _CYRILLIC_TRANSLIT:
            chars.append(_CYRILLIC_TRANSLIT[ch])
        elif ch.isascii() and (ch.isalnum() or ch in "-_ "):
            chars.append(ch)
    slug = re.sub(r"[\s_]+", "-", "".join(chars)).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if not slug:
        slug = "custom"
    if slug not in existing_ids:
        return slug
    idx = 2
    while f"{slug}-{idx}" in existing_ids:
        idx += 1
    return f"{slug}-{idx}"
