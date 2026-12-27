"""Eclipse color palettes and GTK4 CSS generation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemePreset:
    id: str
    title: str
    subtitle: str
    primary_hex: str
    accent_hex: str
    is_light: bool = False


PRESETS: tuple[ThemePreset, ...] = (
    ThemePreset("obsidian-crimson", "Obsidian & Crimson", "Default Eclipse", "#0C0E13", "#F20D2F"),
    ThemePreset("carbon-cyan", "Carbon & Ice Cyan", "Arctic Stealth", "#11151D", "#38BDF8"),
    ThemePreset("void-violet", "Void & Violet", "Nebula Pulse", "#120F1D", "#8B5CF6"),
    ThemePreset("graphite-emerald", "Graphite & Emerald", "Tactical Jade", "#111816", "#10B981"),
    ThemePreset("slate-amber", "Slate & Amber", "Solar Forge", "#16181F", "#F59E0B"),
    ThemePreset("daylight-crimson", "Daylight & Crimson", "Light Contrast", "#EEF2F7", "#E11D48", is_light=True),
)

PRESET_MAP: dict[str, ThemePreset] = {p.id: p for p in PRESETS}


def get_preset(theme_id: str) -> ThemePreset:
    return PRESET_MAP.get(theme_id, PRESETS[0])


def hex_to_rgb_tuple(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return (0.95, 0.05, 0.18)
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return (r, g, b)


def _mix_hex(hex_a: str, hex_b: str, t: float) -> str:
    ra, ga, ba = hex_to_rgb_tuple(hex_a)
    rb, gb, bb = hex_to_rgb_tuple(hex_b)
    r = round((ra + (rb - ra) * t) * 255)
    g = round((ga + (gb - ga) * t) * 255)
    b = round((ba + (bb - ba) * t) * 255)
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.strip().lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def palette_tokens(preset: ThemePreset) -> dict[str, str]:
    p = preset.primary_hex
    a = preset.accent_hex
    if preset.is_light:
        bg_window = p
        bg_card = "#FFFFFF"
        bg_card_alt = "#F8FAFC"
        bg_inset = "#E2E8F0"
        bg_control = "#EDF2F7"
        bg_control_hover = "#E2E8F0"
        border = "rgba(15, 23, 42, 0.12)"
        border_strong = "rgba(15, 23, 42, 0.22)"
        text_primary = "#0F172A"
        text_secondary = "#475569"
        text_muted = "#64748B"
        ring_track = "#CBD5E1"
        ring_inner = "#F8FAFC"
        chart_secondary = "#0284C7"
    else:
        bg_window = p
        bg_card = _mix_hex(p, "#FFFFFF", 0.05)
        bg_card_alt = _mix_hex(p, "#FFFFFF", 0.08)
        bg_inset = _mix_hex(p, "#000000", 0.35)
        bg_control = _mix_hex(p, "#FFFFFF", 0.07)
        bg_control_hover = _mix_hex(p, "#FFFFFF", 0.13)
        border = "rgba(255, 255, 255, 0.09)"
        border_strong = "rgba(255, 255, 255, 0.18)"
        text_primary = "#F1F5F9"
        text_secondary = "#94A3B8"
        text_muted = "#64748B"
        ring_track = _mix_hex(p, "#FFFFFF", 0.11)
        ring_inner = _mix_hex(p, "#000000", 0.22)
        chart_secondary = "#38BDF8"

    return {
        "bg_window": bg_window,
        "bg_card": bg_card,
        "bg_card_alt": bg_card_alt,
        "bg_inset": bg_inset,
        "bg_control": bg_control,
        "bg_control_hover": bg_control_hover,
        "border": border,
        "border_strong": border_strong,
        "text_primary": text_primary,
        "text_secondary": text_secondary,
        "text_muted": text_muted,
        "accent": a,
        "accent_soft": _rgba(a, 0.18),
        "accent_border": _rgba(a, 0.55),
        "accent_hover": _mix_hex(a, "#FFFFFF", 0.14),
        "ring_track": ring_track,
        "ring_inner": ring_inner,
        "chart_secondary": chart_secondary,
        "is_light": "1" if preset.is_light else "0",
    }


def build_css(preset: ThemePreset) -> str:
    """Build clean GTK4 CSS for the given Eclipse theme preset."""
    t = palette_tokens(preset)
    return f"""
window.eclipse-window {{
    background-color: {t["bg_window"]};
    color: {t["text_primary"]};
}}

.eclipse-header {{
    background-color: {t["bg_inset"]};
    border-bottom: 1px solid {t["border"]};
    padding: 8px 14px;
}}

.eclipse-title {{
    font-size: 16px;
    font-weight: 800;
    letter-spacing: 0.8px;
    color: {t["text_primary"]};
}}

.eclipse-subtitle {{
    font-size: 11px;
    color: {t["text_secondary"]};
}}

.eclipse-badge {{
    background-color: {t["bg_control"]};
    border: 1px solid {t["border"]};
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
    color: {t["text_secondary"]};
}}

.eclipse-badge-accent {{
    background-color: {t["accent_soft"]};
    border: 1px solid {t["accent_border"]};
    color: {t["text_primary"]};
}}

.eclipse-nav {{
    background-color: {t["bg_inset"]};
    border-radius: 10px;
    padding: 4px;
    border: 1px solid {t["border"]};
}}

.eclipse-nav-btn {{
    background-color: transparent;
    color: {t["text_secondary"]};
    border: none;
    border-radius: 8px;
    padding: 6px 11px;
    font-weight: 600;
    font-size: 12px;
}}

.eclipse-nav-btn:hover {{
    background-color: {t["bg_control"]};
    color: {t["text_primary"]};
}}

.eclipse-nav-btn.active {{
    background-color: {t["accent"]};
    color: #FFFFFF;
}}

.eclipse-card {{
    background-color: {t["bg_card"]};
    border: 1px solid {t["border"]};
    border-radius: 14px;
    padding: 14px;
}}

.eclipse-card-title {{
    font-size: 13px;
    font-weight: 700;
    color: {t["text_primary"]};
    letter-spacing: 0.4px;
}}

.eclipse-section-label {{
    font-size: 11px;
    font-weight: 700;
    color: {t["text_secondary"]};
    letter-spacing: 0.6px;
}}

.eclipse-metric-value {{
    font-size: 15px;
    font-weight: 700;
    color: {t["text_primary"]};
}}

.eclipse-metric-label {{
    font-size: 11px;
    color: {t["text_secondary"]};
}}

.eclipse-metric-btn {{
    padding: 2px 6px;
    margin: -2px -6px;
    border-radius: 8px;
}}

.eclipse-pill-btn {{
    background-color: {t["bg_control"]};
    color: {t["text_primary"]};
    border: 1px solid {t["border"]};
    border-radius: 10px;
    padding: 8px 12px;
    font-weight: 600;
    font-size: 12px;
}}

.eclipse-pill-btn:hover {{
    background-color: {t["bg_control_hover"]};
    border-color: {t["border_strong"]};
}}

.eclipse-pill-btn.active {{
    background-color: {t["accent_soft"]};
    border: 1px solid {t["accent"]};
    color: {t["text_primary"]};
}}

.eclipse-primary-btn {{
    background-color: {t["accent"]};
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
    font-size: 12px;
}}

.eclipse-primary-btn:hover {{
    background-color: {t["accent_hover"]};
}}

.eclipse-statusbar {{
    background-color: {t["bg_inset"]};
    border-top: 1px solid {t["border"]};
    padding: 6px 16px;
    font-size: 11px;
    color: {t["text_secondary"]};
}}

scale trough {{
    background-color: {t["ring_track"]};
    border-radius: 999px;
    min-height: 6px;
}}

scale highlight {{
    background-color: {t["accent"]};
    border-radius: 999px;
    min-height: 6px;
}}

scale slider {{
    background-color: #FFFFFF;
    border: 2px solid {t["accent"]};
    border-radius: 999px;
    min-width: 16px;
    min-height: 16px;
}}

switch {{
    background-color: {t["bg_control"]};
    border: 1px solid {t["border_strong"]};
    border-radius: 999px;
}}

switch:checked {{
    background-color: {t["accent"]};
    border-color: {t["accent"]};
}}

.theme-swatch-card {{
    background-color: {t["bg_card_alt"]};
    border: 1px solid {t["border"]};
    border-radius: 12px;
    padding: 10px;
}}

.theme-swatch-card.active {{
    border: 2px solid {t["accent"]};
}}
"""
