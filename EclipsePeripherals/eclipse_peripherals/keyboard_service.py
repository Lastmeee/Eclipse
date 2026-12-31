"""High-level controller service for ARDOR GAMING Immortality mini (0416:b23c).

Manages persistent JSON profiles & macros, hardware queries, RGB lighting / per-key painting,
onboard keymap layers (0x18), hardware macros (0x19), Win-lock, factory reset (0x14),
and Eclipse Aura sync.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from .keyboard_models import (
    KeyBind,
    KeyboardLighting,
    KeyboardMacro,
    KeyboardProfile,
    KeyboardState,
    clone_keyboard_state,
    clone_lighting,
    clone_macro,
    clone_profile,
)
from .keyboard_protocol import (
    CMD_QUERY_KEY_MODES,
    CMD_QUERY_SIDE_MODES,
    CMD_QUERY_SN,
    CMD_QUERY_VERSION,
    CMD_SET_MACRO,
    KBD_RGB_CODE_TO_ID,
    KEYMAP_LAYER_DEFAULT,
    KEYMAP_LAYER_FN1,
    MACRO_MAX_SLOTS,
    build_factory_reset,
    build_keymap_packets,
    build_lighting_packets,
    build_macro_slot_packets,
    build_per_key_packets,
    build_query_key_modes,
    build_query_side_modes,
    build_query_sn,
    build_query_version,
    parse_modes_response,
    parse_sn_response,
    parse_version_response,
)
from .keyboard_transport import KeyboardHidTransport, LinuxKeyboardHidrawTransport

DEFAULT_PROFILES_PATH = Path.home() / ".config" / "eclipse-linux" / "ardor_keyboard_profiles.json"


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


class ArdorKeyboardService:
    """Thread-safe controller for ARDOR GAMING Immortality mini over raw 64B HID reports."""

    def __init__(
        self,
        transport: Optional[KeyboardHidTransport] = None,
        store_path: Path = DEFAULT_PROFILES_PATH,
    ) -> None:
        self._transport: KeyboardHidTransport = transport or LinuxKeyboardHidrawTransport()
        self._store_path = store_path
        self._lock = threading.RLock()
        self._state = KeyboardState()
        self._load_store()

    @property
    def store_path(self) -> Path:
        return self._store_path

    # ------------------------------------------------------------------
    # Persistent JSON store (atomic write)
    # ------------------------------------------------------------------

    def _default_profile(self) -> KeyboardProfile:
        return KeyboardProfile(
            profile_id="default",
            name="Основной",
            layout="68",
            win_lock=False,
            lighting=KeyboardLighting(
                enabled=True,
                effect_id=0,
                brightness=3,
                speed=2,
                direction=0,
                full_color=False,
                fg_hex="38BDF8",
                bg_hex="000000",
            ),
        )

    def _load_store(self) -> None:
        with self._lock:
            if not self._store_path.is_file():
                prof = self._default_profile()
                self._state.profiles = [prof]
                self._state.active_profile_id = prof.profile_id
                self._state.macros = []
                return
            try:
                raw = json.loads(self._store_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("Invalid profile store format")
                profs = [
                    KeyboardProfile.from_dict(p)
                    for p in (raw.get("profiles") or [])
                    if isinstance(p, dict)
                ]
                macros = [
                    KeyboardMacro.from_dict(m)
                    for m in (raw.get("macros") or [])
                    if isinstance(m, dict)
                ]
                if not profs:
                    profs = [self._default_profile()]
                active_id = str(raw.get("active_profile_id", profs[0].profile_id))
                if not any(p.profile_id == active_id for p in profs):
                    active_id = profs[0].profile_id
                self._state.profiles = profs
                self._state.active_profile_id = active_id
                self._state.macros = macros
            except Exception:
                prof = self._default_profile()
                self._state.profiles = [prof]
                self._state.active_profile_id = prof.profile_id
                self._state.macros = []

    def _save_store(self) -> None:
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_profile_id": self._state.active_profile_id,
            "profiles": [p.to_dict() for p in self._state.profiles],
            "macros": [m.to_dict() for m in self._state.macros],
        }
        txt = json.dumps(payload, indent=2, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(prefix=".ardor_kbd_", suffix=".tmp", dir=str(self._store_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(txt)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self._store_path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def get_state(self) -> KeyboardState:
        with self._lock:
            return clone_keyboard_state(self._state)

    def _require_profile(self, profile_id: Optional[str] = None) -> KeyboardProfile:
        target = profile_id or self._state.active_profile_id
        for p in self._state.profiles:
            if p.profile_id == target:
                return p
        if not self._state.profiles:
            prof = self._default_profile()
            self._state.profiles = [prof]
            self._state.active_profile_id = prof.profile_id
            return prof
        return self._state.profiles[0]

    # ------------------------------------------------------------------
    # Hardware detection & read-only queries
    # ------------------------------------------------------------------

    def read_state(self) -> KeyboardState:
        """Probe connection, firmware version, SN, and supported lighting modes."""
        with self._lock:
            present, accessible = self._transport.access_state()
            if not present:
                self._state.connected = False
                self._state.online = False
                self._state.permission_denied = False
                self._state.device_path = ""
                return clone_keyboard_state(self._state)

            dev_path, vid_pid, prod_name = self._transport.device_info()
            self._state.connected = True
            self._state.device_path = dev_path
            self._state.vid_pid = vid_pid
            if prod_name and prod_name != "Gaming Keyboard":
                self._state.device_name = f"ARDOR Immortality mini ({prod_name})"
            else:
                self._state.device_name = "ARDOR GAMING Immortality mini"

            if not accessible:
                self._state.online = False
                self._state.permission_denied = True
                return clone_keyboard_state(self._state)

            self._state.permission_denied = False
            self._state.online = True

            ok_v, resp_v = self._transport.exchange(build_query_version(), CMD_QUERY_VERSION)
            if ok_v:
                ver = parse_version_response(resp_v)
                if ver:
                    self._state.firmware_version = ver

            ok_sn, resp_sn = self._transport.exchange(build_query_sn(), CMD_QUERY_SN)
            if ok_sn:
                sn = parse_sn_response(resp_sn)
                if sn:
                    self._state.serial_number = sn

            ok_km, resp_km = self._transport.exchange(build_query_key_modes(), CMD_QUERY_KEY_MODES)
            if ok_km:
                modes = parse_modes_response(resp_km, CMD_QUERY_KEY_MODES)
                if modes is not None:
                    self._state.supported_effects = modes

            ok_sm, resp_sm = self._transport.exchange(build_query_side_modes(), CMD_QUERY_SIDE_MODES)
            if ok_sm:
                smodes = parse_modes_response(resp_sm, CMD_QUERY_SIDE_MODES)
                if smodes:
                    self._state.supported_side_effects = smodes
                    self._state.has_side_light = True
                else:
                    self._state.has_side_light = False
            else:
                self._state.has_side_light = False

            return clone_keyboard_state(self._state)

    def _send_packets(self, packets: list[bytes], delay_sec: float = 0.005) -> tuple[bool, str]:
        for pkt in packets:
            ok, msg = self._transport.write_packet(pkt)
            if not ok:
                return False, msg
            if delay_sec > 0:
                time.sleep(delay_sec)
        return True, "OK"

    # ------------------------------------------------------------------
    # Lighting operations (0x07, 0x08, 0x09)
    # ------------------------------------------------------------------

    def update_lighting_local(self, lighting: KeyboardLighting) -> KeyboardState:
        with self._lock:
            prof = self._require_profile()
            prof.lighting = clone_lighting(lighting)
            self._save_store()
            return clone_keyboard_state(self._state)

    def apply_lighting(self, lighting: Optional[KeyboardLighting] = None) -> tuple[bool, str, KeyboardState]:
        with self._lock:
            prof = self._require_profile()
            if lighting is not None:
                prof.lighting = clone_lighting(lighting)
                self._save_store()

            present, accessible = self._transport.access_state()
            if not present:
                return False, "Клавиатура не подключена", clone_keyboard_state(self._state)
            if not accessible:
                return False, "Нет прав доступа к hidraw — установите правило udev в «Настройках»", clone_keyboard_state(self._state)

            pkts = build_lighting_packets(prof.lighting, has_side_light=self._state.has_side_light)
            ok, msg = self._send_packets(pkts, delay_sec=0.006)
            if not ok:
                return False, msg, clone_keyboard_state(self._state)
            return True, "Подсветка клавиатуры применена", clone_keyboard_state(self._state)

    def apply_per_key_colors(
        self, per_key_colors: dict[int, str], brightness: Optional[int] = None
    ) -> tuple[bool, str, KeyboardState]:
        with self._lock:
            prof = self._require_profile()
            prof.lighting.effect_id = 10
            prof.lighting.enabled = True
            prof.lighting.per_key_colors = {int(k): v.strip().lstrip("#").upper() for k, v in per_key_colors.items()}
            if brightness is not None:
                prof.lighting.brightness = max(0, min(4, int(brightness)))
            self._save_store()

            present, accessible = self._transport.access_state()
            if not present:
                return False, "Клавиатура не подключена", clone_keyboard_state(self._state)
            if not accessible:
                return False, "Нет прав доступа к hidraw", clone_keyboard_state(self._state)

            pkts = build_per_key_packets(prof.lighting.per_key_colors, brightness=prof.lighting.brightness)
            ok, msg = self._send_packets(pkts, delay_sec=0.006)
            if not ok:
                return False, msg, clone_keyboard_state(self._state)
            return True, "Поклавишная RGB-подсветка применена", clone_keyboard_state(self._state)

    def sync_from_aura(
        self, aura_mode: str, color_hex: str, speed: str = "med", brightness: str = "med"
    ) -> tuple[bool, str, Optional[KeyboardState]]:
        """Sync Eclipse Aura effect/color/speed/brightness to the keyboard (skips thermal mode)."""
        if aura_mode == "thermal":
            return False, "Режим «По температуре» не синхронизируется с клавиатурой", None

        mode_map = {
            "static": (KBD_RGB_CODE_TO_ID["static"], False),
            "breathe": (KBD_RGB_CODE_TO_ID["breathe"], False),
            "color-cycle": (KBD_RGB_CODE_TO_ID["neon"], True),
            "strobe": (KBD_RGB_CODE_TO_ID["wave"], True),
        }
        effect_id, full_color = mode_map.get(aura_mode, (0, False))
        br_map = {"off": 0, "low": 1, "med": 3, "high": 4}
        sp_map = {"low": 1, "med": 2, "high": 4}
        br_val = br_map.get(brightness, 3)

        lt = KeyboardLighting(
            enabled=br_val > 0,
            effect_id=effect_id,
            brightness=br_val,
            speed=sp_map.get(speed, 2),
            direction=0,
            full_color=full_color,
            fg_hex=color_hex.strip().lstrip("#").upper() or "38BDF8",
            bg_hex="000000",
        )
        with self._lock:
            prof = self._require_profile()
            lt.per_key_colors = dict(prof.lighting.per_key_colors)
            lt.side_enabled = prof.lighting.side_enabled
            lt.side_effect_id = prof.lighting.side_effect_id
        ok, msg, st = self.apply_lighting(lt)
        if ok:
            return True, "Подсветка клавиатуры синхронизирована с Aura", st
        return False, msg, st

    # ------------------------------------------------------------------
    # Onboard profile download (0x18 layers + 0x19 macros + lighting)
    # ------------------------------------------------------------------

    def _collect_macro_slot_map(self, profile: KeyboardProfile) -> dict[str, int]:
        """Assign hardware slots 1..9 to macros referenced by profile keybinds."""
        macros_by_id = {m.macro_id: m for m in self._state.macros}
        slot_map: dict[str, int] = {}
        next_slot = 1
        for layer in (profile.default_layer, profile.fn1_layer):
            for bind in layer.values():
                if bind.kind == "macro" and bind.macro_id in macros_by_id and bind.macro_id not in slot_map:
                    if next_slot <= MACRO_MAX_SLOTS:
                        slot_map[bind.macro_id] = next_slot
                        next_slot += 1
        return slot_map

    def download_onboard_profile(
        self,
        include_lighting: bool = True,
        include_macros: bool = True,
    ) -> tuple[bool, str, KeyboardState]:
        """Upload active profile Default + FN1 layers (0x18), macros (0x19), and lighting to flash."""
        with self._lock:
            prof = self._require_profile()
            self._save_store()

            present, accessible = self._transport.access_state()
            if not present:
                return False, "Клавиатура не подключена", clone_keyboard_state(self._state)
            if not accessible:
                return False, "Нет прав доступа к hidraw — установите правило udev в «Настройках»", clone_keyboard_state(self._state)

            macro_slots = self._collect_macro_slot_map(prof)
            slot_to_macro: dict[int, KeyboardMacro] = {}
            macros_by_id = {m.macro_id: m for m in self._state.macros}
            for mid, snum in macro_slots.items():
                slot_to_macro[snum] = macros_by_id[mid]

            # 1. Default layer (0x18 layer 0)
            def_pkts = build_keymap_packets(
                prof.layout, prof.default_layer, KEYMAP_LAYER_DEFAULT, macro_slots, win_lock=prof.win_lock
            )
            ok, msg = self._send_packets(def_pkts, delay_sec=0.008)
            if not ok:
                return False, f"Ошибка записи основного слоя (0x18): {msg}", clone_keyboard_state(self._state)

            # 2. FN1 layer (0x18 layer 1)
            fn1_pkts = build_keymap_packets(
                prof.layout, prof.fn1_layer, KEYMAP_LAYER_FN1, macro_slots, win_lock=False
            )
            ok, msg = self._send_packets(fn1_pkts, delay_sec=0.008)
            if not ok:
                return False, f"Ошибка записи слоя FN1 (0x18): {msg}", clone_keyboard_state(self._state)

            # 3. Hardware macros (0x19 slots 1..9, unused zero-filled)
            if include_macros:
                for snum in range(1, MACRO_MAX_SLOTS + 1):
                    macro = slot_to_macro.get(snum)
                    m_pkts = build_macro_slot_packets(snum, macro)
                    for pkg_idx, mpkt in enumerate(m_pkts):
                        ok_ex, resp = self._transport.exchange(mpkt, CMD_SET_MACRO, timeout_sec=0.35)
                        if not ok_ex or len(resp) < 2:
                            return (
                                False,
                                f"Ошибка записи макроса (слот {snum}, пакет {pkg_idx + 1}/5) — клавиатура не подтвердила 0x19",
                                clone_keyboard_state(self._state),
                            )
                        time.sleep(0.005)

            # 4. Lighting
            if include_lighting:
                l_pkts = build_lighting_packets(prof.lighting, has_side_light=self._state.has_side_light)
                ok, msg = self._send_packets(l_pkts, delay_sec=0.006)
                if not ok:
                    return False, f"Ошибка применения подсветки: {msg}", clone_keyboard_state(self._state)

            used_m = len(slot_to_macro)
            return (
                True,
                f"Профиль «{prof.name}» записан в клавиатуру (макросов: {used_m}/{MACRO_MAX_SLOTS})",
                clone_keyboard_state(self._state),
            )

    def set_win_lock(self, locked: bool, apply_now: bool = True) -> tuple[bool, str, KeyboardState]:
        with self._lock:
            prof = self._require_profile()
            prof.win_lock = bool(locked)
            self._save_store()
        if apply_now:
            ok, msg, st = self.download_onboard_profile(include_lighting=False, include_macros=False)
            if ok:
                label = "включён (Win заблокирована)" if locked else "выключен (Win активна)"
                return True, f"Игровой режим {label}", st
            return False, msg, st
        return True, "Игровой режим сохранён в профиль", self.get_state()

    def factory_reset(self) -> tuple[bool, str, KeyboardState]:
        with self._lock:
            present, accessible = self._transport.access_state()
            if not present:
                return False, "Клавиатура не подключена", clone_keyboard_state(self._state)
            if not accessible:
                return False, "Нет прав доступа к hidraw", clone_keyboard_state(self._state)
            ok, msg = self._transport.write_packet(build_factory_reset())
            if not ok:
                return False, f"Ошибка сброса: {msg}", clone_keyboard_state(self._state)
            return True, "Команда заводского сброса (0x14) отправлена", clone_keyboard_state(self._state)

    # ------------------------------------------------------------------
    # Profile CRUD & Import/Export
    # ------------------------------------------------------------------

    def set_layout(self, layout: str) -> KeyboardState:
        with self._lock:
            if layout not in ("68", "61"):
                return clone_keyboard_state(self._state)
            prof = self._require_profile()
            prof.layout = layout
            self._save_store()
            return clone_keyboard_state(self._state)

    def select_profile(self, profile_id: str) -> KeyboardState:
        with self._lock:
            if any(p.profile_id == profile_id for p in self._state.profiles):
                self._state.active_profile_id = profile_id
                self._save_store()
            return clone_keyboard_state(self._state)

    def create_profile(self, name: str, layout: Optional[str] = None) -> KeyboardProfile:
        with self._lock:
            cur = self._require_profile()
            prof = KeyboardProfile(
                profile_id=_new_id("prof"),
                name=name.strip() or f"Профиль {len(self._state.profiles) + 1}",
                layout=layout if layout in ("68", "61") else cur.layout,
                lighting=KeyboardLighting(fg_hex="38BDF8"),
            )
            self._state.profiles.append(prof)
            self._state.active_profile_id = prof.profile_id
            self._save_store()
            return clone_profile(prof)

    def rename_profile(self, profile_id: str, new_name: str) -> KeyboardState:
        with self._lock:
            cleaned = new_name.strip()
            if cleaned:
                for p in self._state.profiles:
                    if p.profile_id == profile_id:
                        p.name = cleaned
                        self._save_store()
                        break
            return clone_keyboard_state(self._state)

    def duplicate_profile(self, profile_id: str) -> Optional[KeyboardProfile]:
        with self._lock:
            for p in self._state.profiles:
                if p.profile_id == profile_id:
                    copy = clone_profile(p)
                    copy.profile_id = _new_id("prof")
                    copy.name = f"{p.name} (копия)"
                    self._state.profiles.append(copy)
                    self._state.active_profile_id = copy.profile_id
                    self._save_store()
                    return clone_profile(copy)
            return None

    def delete_profile(self, profile_id: str) -> tuple[bool, str, KeyboardState]:
        with self._lock:
            if len(self._state.profiles) <= 1:
                return False, "Нужно оставить хотя бы один профиль", clone_keyboard_state(self._state)
            self._state.profiles = [p for p in self._state.profiles if p.profile_id != profile_id]
            if not any(p.profile_id == self._state.active_profile_id for p in self._state.profiles):
                self._state.active_profile_id = self._state.profiles[0].profile_id
            self._save_store()
            return True, "Профиль удалён", clone_keyboard_state(self._state)

    def reset_active_profile(self) -> KeyboardState:
        with self._lock:
            prof = self._require_profile()
            prof.win_lock = False
            prof.default_layer = {}
            prof.fn1_layer = {}
            prof.lighting = KeyboardLighting(fg_hex="38BDF8")
            self._save_store()
            return clone_keyboard_state(self._state)

    def set_key_bind(self, layer_id: int, slot: int, bind: KeyBind) -> KeyboardState:
        with self._lock:
            prof = self._require_profile()
            layer = prof.fn1_layer if layer_id == KEYMAP_LAYER_FN1 else prof.default_layer
            if bind.kind == "default":
                layer.pop(slot, None)
            else:
                layer[slot] = KeyBind.from_dict(bind.to_dict())
            self._save_store()
            return clone_keyboard_state(self._state)

    def clear_layer(self, layer_id: int, keep_fn_keys: bool = True) -> KeyboardState:
        with self._lock:
            prof = self._require_profile()
            layer = prof.fn1_layer if layer_id == KEYMAP_LAYER_FN1 else prof.default_layer
            if keep_fn_keys:
                kept = {k: v for k, v in layer.items() if v.kind in ("fn", "fn1")}
                layer.clear()
                layer.update(kept)
            else:
                layer.clear()
            self._save_store()
            return clone_keyboard_state(self._state)

    def export_profile_json(self, profile_id: Optional[str] = None) -> str:
        with self._lock:
            prof = self._require_profile(profile_id)
            return json.dumps({"eclipse_ardor_profile": 1, "profile": prof.to_dict()}, indent=2, ensure_ascii=False)

    def import_profile_json(self, json_text: str) -> tuple[bool, str, KeyboardState]:
        with self._lock:
            try:
                raw = json.loads(json_text)
                p_raw = raw.get("profile", raw) if isinstance(raw, dict) else None
                if not isinstance(p_raw, dict):
                    return False, "Неверный формат JSON профиля", clone_keyboard_state(self._state)
                prof = KeyboardProfile.from_dict(p_raw)
                prof.profile_id = _new_id("prof")
                self._state.profiles.append(prof)
                self._state.active_profile_id = prof.profile_id
                self._save_store()
                return True, f"Импортирован профиль «{prof.name}»", clone_keyboard_state(self._state)
            except Exception as exc:
                return False, f"Ошибка импорта профиля: {exc}", clone_keyboard_state(self._state)

    # ------------------------------------------------------------------
    # Macro CRUD & Import/Export
    # ------------------------------------------------------------------

    def create_macro(self, name: str) -> KeyboardMacro:
        with self._lock:
            macro = KeyboardMacro(macro_id=_new_id("macro"), name=name.strip() or f"Макрос {len(self._state.macros) + 1}")
            self._state.macros.append(macro)
            self._save_store()
            return clone_macro(macro)

    def save_macro(self, macro: KeyboardMacro) -> KeyboardState:
        with self._lock:
            copy = clone_macro(macro)
            for i, m in enumerate(self._state.macros):
                if m.macro_id == copy.macro_id:
                    self._state.macros[i] = copy
                    break
            else:
                self._state.macros.append(copy)
            self._save_store()
            return clone_keyboard_state(self._state)

    def duplicate_macro(self, macro_id: str) -> Optional[KeyboardMacro]:
        with self._lock:
            for m in self._state.macros:
                if m.macro_id == macro_id:
                    copy = clone_macro(m)
                    copy.macro_id = _new_id("macro")
                    copy.name = f"{m.name} (копия)"
                    self._state.macros.append(copy)
                    self._save_store()
                    return clone_macro(copy)
            return None

    def delete_macro(self, macro_id: str) -> KeyboardState:
        with self._lock:
            self._state.macros = [m for m in self._state.macros if m.macro_id != macro_id]
            # Unbind deleted macro from all profiles
            for prof in self._state.profiles:
                for layer in (prof.default_layer, prof.fn1_layer):
                    to_del = [slot for slot, b in layer.items() if b.kind == "macro" and b.macro_id == macro_id]
                    for slot in to_del:
                        layer.pop(slot, None)
            self._save_store()
            return clone_keyboard_state(self._state)

    def export_macro_json(self, macro_id: str) -> Optional[str]:
        with self._lock:
            for m in self._state.macros:
                if m.macro_id == macro_id:
                    return json.dumps({"eclipse_ardor_macro": 1, "macro": m.to_dict()}, indent=2, ensure_ascii=False)
            return None

    def import_macro_json(self, json_text: str) -> tuple[bool, str, Optional[KeyboardMacro]]:
        with self._lock:
            try:
                raw: Any = json.loads(json_text)
                m_raw = raw.get("macro", raw) if isinstance(raw, dict) else None
                if not isinstance(m_raw, dict):
                    return False, "Неверный формат JSON макроса", None
                macro = KeyboardMacro.from_dict(m_raw)
                macro.macro_id = _new_id("macro")
                self._state.macros.append(macro)
                self._save_store()
                return True, f"Импортирован макрос «{macro.name}»", clone_macro(macro)
            except Exception as exc:
                return False, f"Ошибка импорта макроса: {exc}", None
