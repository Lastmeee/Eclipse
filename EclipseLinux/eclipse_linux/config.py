"""Persistent JSON configuration for Eclipse Linux."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "eclipse-linux"
CONFIG_FILE = CONFIG_DIR / "config.json"


@dataclass
class EclipseConfig:
    theme_id: str = "obsidian-crimson"
    gpu_optimized: bool = False
    tdp_spl: int = 45
    tdp_sppt: int = 60
    tdp_fppt: int = 75
    gpu_power_limit: int = 80
    gpu_max_clock_mhz: int = 0
    gpu_clock_offset_mhz: int = 0
    gpu_mem_offset_mhz: int = 0
    gpu_dynamic_boost_w: int = 25
    gpu_temp_target_c: int = 87
    gpu_wmi_persist_boot: bool = True
    gpu_wmi_auto_turbo: bool = True
    active_profile_id: str = ""
    aura_mode: str = "static"
    aura_color: str = "F20D2F"
    aura_color2: str = "11151D"
    aura_speed: str = "med"
    aura_brightness: str = "med"
    thermal_reactive: bool = False
    start_minimized: bool = False
    mouse_sync_aura: bool = False
    keyboard_sync_aura: bool = False


def load_config() -> EclipseConfig:
    """Load config from ~/.config/eclipse-linux/config.json with safe defaults."""
    if not CONFIG_FILE.exists():
        return EclipseConfig()
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return EclipseConfig()
        defaults = asdict(EclipseConfig())
        merged = {k: raw.get(k, v) for k, v in defaults.items()}
        return EclipseConfig(**merged)
    except Exception:
        return EclipseConfig()


def save_config(cfg: EclipseConfig) -> None:
    """Atomically write config to ~/.config/eclipse-linux/config.json."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(cfg), indent=2, ensure_ascii=False)
    fd, tmp_path = tempfile.mkstemp(prefix=".config_", suffix=".tmp", dir=str(CONFIG_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, CONFIG_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
