"""Dynamic theme and wallpaper/palette integration (Ryoku, Pywal, Matugen, Wallust, swww, hyprpaper)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Any, NamedTuple, Optional
from urllib.parse import unquote

_LOGGER = logging.getLogger(__name__)


class ColorTheme(NamedTuple):
    name: str
    body: tuple[int, int, int]      # Dark charcoal base
    wings: tuple[int, int, int]     # Wing membrane accent
    eyes: tuple[int, int, int]      # Eyes & highlights


PRESET_THEMES: dict[str, ColorTheme] = {
    "classic": ColorTheme(
        name="classic",
        body=(32, 32, 32),
        wings=(84, 85, 107),
        eyes=(255, 255, 255),
    ),
    "vampire": ColorTheme(
        name="vampire",
        body=(22, 22, 24),
        wings=(165, 32, 42),
        eyes=(255, 215, 64),
    ),
    "ghost": ColorTheme(
        name="ghost",
        body=(28, 38, 48),
        wings=(64, 160, 180),
        eyes=(140, 240, 255),
    ),
}


def hex_to_rgb(hex_str: str) -> tuple[int, int, int] | None:
    if not isinstance(hex_str, str):
        return None
    cleaned = hex_str.strip().lstrip("#")
    try:
        if len(cleaned) in (6, 8):
            return (
                int(cleaned[0:2], 16),
                int(cleaned[2:4], 16),
                int(cleaned[4:6], 16),
            )
        elif len(cleaned) == 3:
            return (
                int(cleaned[0] * 2, 16),
                int(cleaned[1] * 2, 16),
                int(cleaned[2] * 2, 16),
            )
    except ValueError:
        return None
    return None


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{max(0, min(255, rgb[0])):02x}{max(0, min(255, rgb[1])):02x}{max(0, min(255, rgb[2])):02x}"


def extract_palette_from_json(data: dict[str, Any]) -> dict[str, str]:
    """Normalize flat (Ryoku), Pywal, Wallust, or nested Matugen JSON into a flat palette dict."""
    out: dict[str, str] = {}

    # 1. Flat string entries (Ryoku / simple Matugen / custom JSON)
    for k, v in data.items():
        if isinstance(v, str) and hex_to_rgb(v):
            out[k] = v

    # 2. Pywal / Wallust nested format: {"special": {...}, "colors": {"color0": ...}}
    special = data.get("special")
    if isinstance(special, dict):
        if isinstance(special.get("background"), str) and "background" not in out:
            out["background"] = special["background"]
            out.setdefault("surface", special["background"])
        if isinstance(special.get("foreground"), str) and "onSurface" not in out:
            out["onSurface"] = special["foreground"]

    colors = data.get("colors")
    if isinstance(colors, dict):
        # Matugen v2 style: {"colors": {"dark": {"primary": "#..."}, "light": {...}}}
        dark_block = colors.get("dark")
        if isinstance(dark_block, dict):
            for k, v in dark_block.items():
                if isinstance(v, str) and hex_to_rgb(v):
                    out.setdefault(k, v)
        else:
            # Matugen v1 style: {"colors": {"primary": {"dark": "#..."}, ...}}
            # or Pywal style: {"colors": {"color0": "#...", "color1": "#...", ...}}
            for k, v in colors.items():
                if isinstance(v, str) and hex_to_rgb(v):
                    out.setdefault(k, v)
                elif isinstance(v, dict):
                    val = v.get("dark") or v.get("default") or v.get("light")
                    if isinstance(val, str) and hex_to_rgb(val):
                        out.setdefault(k, val)

    # Map Pywal/Wallust color slots if primary/background aren't explicitly set
    if "primary" not in out:
        for slot in ("color4", "color5", "color2", "color1", "color6"):
            if slot in out:
                out["primary"] = out[slot]
                break
    if "background" not in out and "color0" in out:
        out["background"] = out["color0"]
    if "surface" not in out and "background" in out:
        out["surface"] = out["background"]
    if "onSurface" not in out and "color7" in out:
        out["onSurface"] = out["color7"]

    return out


def detect_active_wallpaper_path() -> Optional[Path]:
    """Best-effort detection of the current wallpaper image across common Wayland/Linux tools."""
    # 1. swww (popular on Hyprland/Wayland)
    try:
        res = subprocess.run(["swww", "query"], capture_output=True, text=True, timeout=0.3)
        if res.returncode == 0 and res.stdout:
            m = re.search(r"image:\s*(.+)", res.stdout)
            if m:
                p = Path(m.group(1).strip()).expanduser()
                if p.is_file():
                    return p
    except Exception:
        pass

    # 2. hyprpaper (Hyprland native)
    try:
        res = subprocess.run(
            ["hyprctl", "hyprpaper", "listactive"], capture_output=True, text=True, timeout=0.3
        )
        if res.returncode == 0 and res.stdout:
            for line in res.stdout.splitlines():
                if "=" in line:
                    p = Path(line.split("=", 1)[1].strip()).expanduser()
                    if p.is_file():
                        return p
    except Exception:
        pass

    # 3. GNOME / GTK gsettings
    for key in ("picture-uri-dark", "picture-uri"):
        try:
            res = subprocess.run(
                ["gsettings", "get", "org.gnome.desktop.background", key],
                capture_output=True,
                text=True,
                timeout=0.3,
            )
            if res.returncode == 0 and res.stdout.strip():
                uri = res.stdout.strip().strip("'\"")
                if uri.startswith("file://"):
                    uri = unquote(uri[7:])
                p = Path(uri).expanduser()
                if p.is_file():
                    return p
        except Exception:
            pass

    return None


def extract_palette_from_image(image_path: Path) -> Optional[dict[str, str]]:
    """Extract a dark surface and vibrant accent palette directly from a wallpaper image."""
    try:
        import numpy as np
        from PIL import Image

        with Image.open(image_path) as im:
            small = im.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
            arr = np.asarray(small, dtype=np.float32).reshape(-1, 3)

        if arr.size == 0:
            return None

        # Compute per-pixel brightness (max channel) and chroma (max - min)
        cmax = arr.max(axis=1)
        cmin = arr.min(axis=1)
        chroma = cmax - cmin
        sat = np.where(cmax > 1.0, chroma / cmax, 0.0)

        # Pick vibrant mid-to-bright pixels for the accent / wing color
        vivid_mask = (sat >= 0.25) & (cmax >= 70.0) & (cmax <= 245.0)
        if np.any(vivid_mask):
            vivid = arr[vivid_mask]
            # Favor the upper-saturation half of vivid pixels
            vivid_sat = sat[vivid_mask]
            top_mask = vivid_sat >= np.percentile(vivid_sat, 60)
            accent_arr = vivid[top_mask] if np.any(top_mask) else vivid
            accent = tuple(int(round(v)) for v in np.median(accent_arr, axis=0))
        else:
            # Grayscale/muted wallpaper fallback
            accent = tuple(int(round(v)) for v in np.clip(np.median(arr, axis=0), 90, 200))

        # Derive a dark, subtly tinted surface color for menus & bat body
        mean_rgb = np.mean(arr, axis=0)
        surface_rgb = (
            max(14, min(36, int(round(mean_rgb[0] * 0.14 + 12)))),
            max(14, min(36, int(round(mean_rgb[1] * 0.14 + 12)))),
            max(14, min(38, int(round(mean_rgb[2] * 0.14 + 14)))),
        )
        container_rgb = (
            min(255, surface_rgb[0] + 18),
            min(255, surface_rgb[1] + 18),
            min(255, surface_rgb[2] + 20),
        )

        primary_hex = rgb_to_hex(accent)
        surface_hex = rgb_to_hex(surface_rgb)
        container_hex = rgb_to_hex(container_rgb)

        return {
            "background": surface_hex,
            "surface": surface_hex,
            "surfaceContainerLowest": surface_hex,
            "surfaceContainerLow": container_hex,
            "surfaceContainer": container_hex,
            "primary": primary_hex,
            "onSurface": "#e2e4e6",
            "onSurfaceVariant": "#a8adb0",
        }
    except Exception as err:
        _LOGGER.debug("Could not extract palette from wallpaper %s: %s", image_path, err)
        return None


DEFAULT_RYOKU_PALETTE: dict[str, str] = {
    "background": "#101315",
    "surface": "#101315",
    "surfaceContainerLowest": "#101315",
    "surfaceContainerLow": "#1a1d1f",
    "surfaceContainer": "#2c2f32",
    "surfaceContainerHigh": "#3d4144",
    "surfaceContainerHighest": "#4b4e55",
    "surfaceVariant": "#1a1d1f",
    "onSurface": "#cacccc",
    "onSurfaceVariant": "#a8adb0",
    "outline": "#565d60",
    "outlineVariant": "#343d41",
    "primary": "#798186",
    "onPrimary": "#101315",
    "primaryContainer": "#1a1d1f",
    "secondary": "#a8adb0",
    "secondaryContainer": "#1a1d1f",
    "tertiary": "#de6145",
    "error": "#de6145",
}


class PaletteManager:
    """Monitors desktop theme colors and provides active color themes."""

    def __init__(self) -> None:
        self._palette_path = self._find_palette_path()
        self._last_mtime: float = 0.0
        self._last_check_time: float = 0.0
        self._last_wall_check_time: float = 0.0
        self._cached_wall_path: Optional[Path] = None
        self._cached_theme: ColorTheme = PRESET_THEMES["classic"]
        self._raw_palette: dict[str, str] = {}

    def _find_palette_path(self) -> Path:
        env_path = os.environ.get("BATSY_PALETTE_PATH")
        if env_path:
            p = Path(env_path).expanduser()
            if p.exists():
                return p

        cache_home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        candidates = [
            cache_home / "ryoku" / "colors.json",
            cache_home / "ryogami" / "colors.json",
            cache_home / "wal" / "colors.json",
            cache_home / "matugen" / "colors.json",
            cache_home / "wallust" / "colors.json",
        ]
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return candidates[0]

    def get_palette_mtime(self) -> float:
        return self._last_mtime

    def _refresh_palette_data(self) -> bool:
        """Refresh self._raw_palette from JSON palette file or active wallpaper image.

        Returns True if a valid dynamic palette is loaded.
        """
        now = time.monotonic()
        if (now - self._last_check_time) < 1.0 and self._raw_palette:
            return True
        self._last_check_time = now

        # Re-discover palette file if current path doesn't exist
        if not self._palette_path.exists():
            self._palette_path = self._find_palette_path()

        # 1. Try JSON palette file (Ryoku, Pywal, Matugen, Wallust, or BATSY_PALETTE_PATH)
        if self._palette_path.exists():
            try:
                mtime = self._palette_path.stat().st_mtime
                if mtime == self._last_mtime and self._raw_palette:
                    return True
                data = json.loads(self._palette_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    parsed = extract_palette_from_json(data)
                    if parsed:
                        self._last_mtime = mtime
                        self._raw_palette = parsed
                        return True
            except Exception as err:
                _LOGGER.debug("Could not read palette from %s: %s", self._palette_path, err)

        # 2. Fallback: sample active wallpaper directly (swww, hyprpaper, gsettings)
        if (now - self._last_wall_check_time) >= 5.0 or not self._raw_palette:
            self._last_wall_check_time = now
            wall_path = detect_active_wallpaper_path()
            if wall_path is not None:
                try:
                    mtime = wall_path.stat().st_mtime
                    if wall_path == self._cached_wall_path and mtime == self._last_mtime and self._raw_palette:
                        return True
                    extracted = extract_palette_from_image(wall_path)
                    if extracted:
                        self._cached_wall_path = wall_path
                        self._last_mtime = mtime
                        self._raw_palette = extracted
                        return True
                except Exception as err:
                    _LOGGER.debug("Could not stat wallpaper %s: %s", wall_path, err)

        return bool(self._raw_palette)

    def get_ryoku_palette(self) -> dict[str, str]:
        self._refresh_palette_data()

        pal = dict(DEFAULT_RYOKU_PALETTE)
        for k, v in self._raw_palette.items():
            if isinstance(v, str):
                pal[k] = v

        primary = pal.get("primary", pal.get("color1", "#798186"))
        surface = pal.get("surface", pal.get("background", "#101315"))
        on_surface = pal.get("onSurface", pal.get("foreground", "#cacccc"))

        p_rgb = hex_to_rgb(primary) or (121, 129, 134)
        s_rgb = hex_to_rgb(surface) or (16, 19, 21)

        return {
            "background": pal.get("background", surface),
            "surface": surface,
            "surface_container_lowest": pal.get("surfaceContainerLowest", surface),
            "surface_container_low": pal.get("surfaceContainerLow", "#1a1d1f"),
            "surface_container": pal.get("surfaceContainer", "#2c2f32"),
            "surface_container_high": pal.get("surfaceContainerHigh", "#3d4144"),
            "surface_container_highest": pal.get("surfaceContainerHighest", "#4b4e55"),
            "surface_variant": pal.get("surfaceVariant", "#1a1d1f"),
            "on_surface": on_surface,
            "on_surface_variant": pal.get("onSurfaceVariant", "#a8adb0"),
            "outline": pal.get("outline", "#565d60"),
            "outline_variant": pal.get("outlineVariant", "#343d41"),
            "primary": primary,
            "on_primary": pal.get("onPrimary", "#101315"),
            "primary_container": pal.get("primaryContainer", "#1a1d1f"),
            "secondary": pal.get("secondary", "#a8adb0"),
            "tertiary": pal.get("tertiary", "#de6145"),
            "error": pal.get("error", "#de6145"),
            "primary_rgb_csv": f"{p_rgb[0]}, {p_rgb[1]}, {p_rgb[2]}",
            "surface_rgb_csv": f"{s_rgb[0]}, {s_rgb[1]}, {s_rgb[2]}",
        }

    def get_theme(self, theme_key: str = "wallpaper") -> ColorTheme:
        if theme_key in PRESET_THEMES:
            return PRESET_THEMES[theme_key]

        # "wallpaper" or fallback
        return self._resolve_wallpaper_theme()

    def _resolve_wallpaper_theme(self) -> ColorTheme:
        prev_mtime = self._last_mtime
        has_palette = self._refresh_palette_data()
        if not has_palette:
            return PRESET_THEMES["classic"]

        if self._last_mtime == prev_mtime and self._cached_theme.name == "wallpaper":
            return self._cached_theme

        data = self._raw_palette
        primary_hex = data.get("primary") or data.get("color1")
        bg_hex = data.get("background") or data.get("surface") or data.get("color0")

        wings_rgb = hex_to_rgb(primary_hex) or (84, 85, 107)
        body_rgb = (32, 32, 32)
        if bg_hex:
            parsed_bg = hex_to_rgb(bg_hex)
            if parsed_bg:
                # Keep body dark but subtly influenced by background tint
                body_rgb = (
                    max(18, min(45, (parsed_bg[0] + 32) // 2)),
                    max(18, min(45, (parsed_bg[1] + 32) // 2)),
                    max(18, min(45, (parsed_bg[2] + 32) // 2)),
                )

        self._cached_theme = ColorTheme(
            name="wallpaper",
            body=body_rgb,
            wings=wings_rgb,
            eyes=(255, 255, 255),
        )
        return self._cached_theme

    def ensure_phone_theme_css(self, theme: ColorTheme | None = None) -> None:
        """Injects or updates dynamic GTK4 CSS for phone notifications matching Batsy & wallpaper."""
        ensure_phone_theme_css(theme, self)

    def ensure_menu_css(self) -> None:
        """Injects or updates dynamic GTK4 CSS for Batsy's menu matching Ryoku & wallpaper."""
        ensure_menu_css(self)


_MENU_CSS_PROVIDER: Any = None
_LAST_APPLIED_PALETTE_MTIME: float = -1.0


def build_menu_css(palette: dict[str, str]) -> str:
    """Generates Ryoku-style desktop menu CSS dynamically tinted with active wallpaper palette."""
    surf = palette.get("surface", "#101315")
    surf_c = palette.get("surface_container", "#2c2f32")
    surf_c_low = palette.get("surface_container_low", "#1a1d1f")
    surf_c_lowest = palette.get("surface_container_lowest", "#101315")
    surf_c_high = palette.get("surface_container_high", "#3d4144")
    surf_c_highest = palette.get("surface_container_highest", "#4b4e55")
    on_surf = palette.get("on_surface", "#cacccc")
    on_surf_var = palette.get("on_surface_variant", "#a8adb0")
    primary = palette.get("primary", "#798186")
    on_primary = palette.get("on_primary", "#101315")
    outline = palette.get("outline", "#565d60")
    outline_var = palette.get("outline_variant", "#343d41")
    error = palette.get("error", "#de6145")
    p_rgb = palette.get("primary_rgb_csv", "121, 129, 134")

    return f"""
popover.batsy-popover contents, .batsy-popover-box {{
    background-color: {surf};
    border: 1px solid {outline_var};
    border-radius: 8px;
    padding: 10px 12px;
    color: {on_surf};
    box-shadow:
        0 14px 34px rgba(0, 0, 0, 0.75),
        inset 0 1px 0 rgba(255, 255, 255, 0.08);
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}}

popover.batsy-popover > arrow {{
    background-color: {surf};
    border: 1px solid {outline_var};
}}

.batsy-header {{
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 2px;
    text-transform: uppercase;
    color: {on_surf};
    margin-bottom: 2px;
}}

.batsy-section-title {{
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 10px;
    font-weight: 700;
    color: {primary};
    margin-top: 8px;
    margin-bottom: 4px;
    letter-spacing: 1.5px;
    text-transform: uppercase;
}}

.batsy-row-label {{
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 11px;
    font-weight: 500;
    color: {on_surf};
}}

.batsy-btn {{
    background: {surf_c};
    border: 1px solid {outline_var};
    border-radius: 4px;
    padding: 4px 8px;
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.3px;
    color: {on_surf};
    min-height: 26px;
    transition: background 0.12s ease, border-color 0.12s ease, color 0.12s ease;
}}

.batsy-btn:hover {{
    background: {surf_c_high};
    border-color: {primary};
    color: {on_surf};
    box-shadow: 0 0 6px rgba({p_rgb}, 0.25);
}}

.batsy-btn.active {{
    background: {primary};
    border: 1px solid {primary};
    color: {on_primary};
    font-weight: 700;
    box-shadow: 0 0 8px rgba({p_rgb}, 0.35);
}}

.batsy-btn-danger {{
    background: rgba(222, 97, 69, 0.16);
    border: 1px solid rgba(222, 97, 69, 0.45);
    border-radius: 4px;
    padding: 4px 8px;
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.3px;
    color: {error};
    min-height: 26px;
}}

.batsy-btn-danger:hover {{
    background: rgba(222, 97, 69, 0.32);
    border-color: {error};
    color: #ffffff;
    box-shadow: 0 0 8px rgba(222, 97, 69, 0.40);
}}

.batsy-icon-btn {{
    background: {surf_c};
    border: 1px solid {outline_var};
    border-radius: 4px;
    padding: 2px 8px;
    color: {on_surf_var};
    font-family: "Space Grotesk", "Inter", -apple-system, sans-serif;
    font-size: 11px;
    font-weight: 600;
    min-height: 22px;
}}

.batsy-icon-btn:hover {{
    background: {surf_c_high};
    color: {on_surf};
    border-color: {primary};
}}

.batsy-setting-row {{
    background: {surf_c_low};
    border: 1px solid {outline_var};
    border-radius: 6px;
    padding: 5px 8px;
    margin: 1px 0;
    transition: background 0.12s ease, border-color 0.12s ease;
}}

.batsy-setting-row:hover {{
    background: {surf_c};
    border-color: {outline};
}}

.batsy-stepper-btn {{
    background: {surf_c};
    border: 1px solid {outline_var};
    border-radius: 4px;
    padding: 0 6px;
    color: {on_surf};
    font-family: "Space Grotesk", "Inter", -apple-system, sans-serif;
    font-size: 13px;
    font-weight: 700;
    min-height: 22px;
    min-width: 22px;
}}

.batsy-stepper-btn:hover {{
    background: {surf_c_high};
    color: {primary};
    border-color: {primary};
}}

.batsy-stepper-val {{
    font-family: "JetBrainsMono Nerd Font", "JetBrains Mono", monospace;
    font-size: 11px;
    font-weight: 600;
    color: {primary};
    padding: 2px 6px;
    min-width: 52px;
}}

.batsy-back-btn {{
    background: {surf_c};
    border: 1px solid {outline_var};
    border-radius: 4px;
    padding: 2px 10px;
    color: {on_surf};
    font-family: "Space Grotesk", "Inter", -apple-system, sans-serif;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1px;
    text-transform: uppercase;
    min-height: 22px;
}}

.batsy-back-btn:hover {{
    background: {surf_c_high};
    color: {primary};
    border-color: {primary};
}}

.batsy-preview-btn {{
    background: {surf_c};
    border: 1px solid {outline_var};
    border-radius: 4px;
    padding: 2px 8px;
    color: {on_surf_var};
    font-family: "Space Grotesk", "Inter", -apple-system, sans-serif;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    min-height: 20px;
}}

.batsy-preview-btn:hover {{
    background: {surf_c_high};
    color: {primary};
    border-color: {primary};
}}

switch {{
    background: {surf_c_highest};
    border: 1px solid {outline_var};
    border-radius: 11px;
    min-width: 34px;
    min-height: 18px;
}}

switch:checked {{
    background: {primary};
    border-color: {primary};
}}

switch slider {{
    background: {outline};
    border-radius: 9px;
    min-width: 14px;
    min-height: 14px;
    margin: 1px;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.5);
}}

switch:checked slider {{
    background: {on_primary};
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}}

separator {{
    background-color: {outline_var};
    margin: 4px 0;
}}

scrollbar trough {{
    background: transparent;
}}

scrollbar slider {{
    background-color: {outline_var};
    border-radius: 4px;
    min-width: 4px;
}}

scrollbar slider:hover {{
    background-color: {outline};
}}

.batsy-entry {{
    background: {surf_c_lowest};
    border: 1px solid {outline_var};
    border-radius: 4px;
    padding: 6px 10px;
    color: {on_surf};
    font-family: "Space Grotesk", "Inter", -apple-system, sans-serif;
    font-size: 12px;
}}

.batsy-entry:focus {{
    border-color: {primary};
    box-shadow: 0 0 6px rgba({p_rgb}, 0.35);
}}

.batsy-quote-box {{
    background: {surf_c_lowest};
    border-left: 3px solid {primary};
    border-radius: 4px;
    padding: 6px 10px;
    margin: 4px 0;
}}

.batsy-btn-active {{
    background: {primary};
    border: 1px solid {primary};
    color: {on_primary};
    font-weight: 700;
    border-radius: 4px;
    padding: 4px 12px;
    font-family: "Space Grotesk", "Inter", -apple-system, sans-serif;
    font-size: 11px;
}}

.batsy-btn-active:hover {{
    background: {primary};
    box-shadow: 0 0 8px rgba({p_rgb}, 0.45);
}}
"""


def ensure_menu_css(palette_mgr: PaletteManager | None = None) -> None:
    """Injects or updates dynamic GTK4 CSS for Batsy's menu matching the active Ryoku wallpaper palette."""
    global _MENU_CSS_PROVIDER, _LAST_APPLIED_PALETTE_MTIME
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk, Gtk
    except Exception:
        return

    mgr = palette_mgr or PaletteManager()
    pal = mgr.get_ryoku_palette()
    mtime = mgr.get_palette_mtime()

    if mtime == _LAST_APPLIED_PALETTE_MTIME and _MENU_CSS_PROVIDER is not None:
        return
    _LAST_APPLIED_PALETTE_MTIME = mtime

    css = build_menu_css(pal)
    if _MENU_CSS_PROVIDER is None:
        _MENU_CSS_PROVIDER = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                _MENU_CSS_PROVIDER,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 10,
            )
    try:
        _MENU_CSS_PROVIDER.load_from_data(css.encode("utf-8"))
    except Exception as err:
        _LOGGER.debug("Could not load menu theme CSS: %s", err)


_PHONE_CSS_PROVIDER: Any = None
_LAST_APPLIED_THEME: ColorTheme | None = None


def build_phone_theme_css(theme: ColorTheme) -> str:
    """Generates modern dark GTK4 CSS with a wallpaper-accent frame matching Batsy."""
    b0, b1, b2 = theme.body
    w0, w1, w2 = theme.wings

    lum = 0.299 * w0 + 0.587 * w1 + 0.114 * w2
    btn_active_text_color = "#12100e" if lum > 130 else "#ffffff"

    bg_top = f"rgba({min(255, b0 + 8)}, {min(255, b1 + 8)}, {min(255, b2 + 8)}, 0.96)"
    bg_bot = f"rgba({b0}, {b1}, {b2}, 0.96)"
    frame_color = f"rgba({w0}, {w1}, {w2}, 0.88)"
    frame_glow = f"rgba({w0}, {w1}, {w2}, 0.28)"
    frame_accent = f"rgb({w0}, {w1}, {w2})"

    return f"""
popover.batsy-phone-popover > contents {{
    background-image: linear-gradient(175deg, {bg_top} 0%, {bg_bot} 100%);
    background-color: {bg_bot};
    border: 1px solid {frame_color};
    border-radius: 6px;
    padding: 10px 12px;
    color: #f2eee9;
    box-shadow:
        0 0 16px {frame_glow},
        0 14px 34px rgba(0, 0, 0, 0.90),
        inset 0 1px 1px rgba(255, 255, 255, 0.14);
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}}

popover.batsy-phone-popover > arrow {{
    background-color: {bg_bot};
    border: 1px solid {frame_color};
}}

window.batsy-phone-dialog {{
    background-image: linear-gradient(175deg, {bg_top} 0%, {bg_bot} 100%);
    background-color: {bg_bot};
    border: 1px solid {frame_color};
    border-radius: 6px;
    color: #f2eee9;
    box-shadow:
        0 0 20px {frame_glow},
        0 18px 42px rgba(0, 0, 0, 0.92),
        inset 0 1px 1px rgba(255, 255, 255, 0.16);
    font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}}

.batsy-phone-header {{
    font-size: 13px;
    font-weight: 700;
    color: #ffffff;
    margin-bottom: 2px;
}}

.batsy-phone-accent {{
    color: {frame_accent};
}}

.batsy-phone-sender {{
    font-size: 12px;
    font-weight: 600;
    color: #fbf8f5;
}}

.batsy-phone-text {{
    font-size: 12px;
    color: #ded8cf;
    line-height: 1.35;
}}

.batsy-phone-btn {{
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 4px;
    color: #e8e2d8;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 500;
}}

.batsy-phone-btn:hover {{
    background: rgba({w0}, {w1}, {w2}, 0.22);
    border-color: {frame_color};
    color: #ffffff;
    box-shadow: 0 0 8px {frame_glow};
}}

.batsy-phone-btn-action {{
    background: linear-gradient(135deg, rgba({w0}, {w1}, {w2}, 0.92) 0%, rgba({max(0, w0 - 25)}, {max(0, w1 - 25)}, {max(0, w2 - 25)}, 0.92) 100%);
    border: 1px solid rgba(255, 255, 255, 0.40);
    border-radius: 4px;
    color: {btn_active_text_color};
    padding: 5px 12px;
    font-size: 11px;
    font-weight: 700;
    box-shadow: 0 0 10px {frame_glow};
}}

.batsy-phone-btn-action:hover {{
    background: {frame_accent};
    box-shadow: 0 0 14px rgba({w0}, {w1}, {w2}, 0.60);
    color: {btn_active_text_color};
}}

.batsy-phone-quote {{
    background: rgba(0, 0, 0, 0.38);
    border-left: 3.5px solid {frame_color};
    border-radius: 4px;
    padding: 8px 10px;
    margin-bottom: 4px;
}}

.batsy-phone-entry {{
    background: rgba(0, 0, 0, 0.45);
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 4px;
    color: #ffffff;
    padding: 7px 10px;
    font-size: 12px;
}}

.batsy-phone-entry:focus {{
    border-color: {frame_color};
    box-shadow: 0 0 8px {frame_glow};
}}
"""


def ensure_phone_theme_css(
    theme: ColorTheme | None = None,
    palette_mgr: PaletteManager | None = None,
) -> None:
    """Injects or updates dynamic GTK4 CSS for phone notifications matching Batsy & wallpaper."""
    global _PHONE_CSS_PROVIDER, _LAST_APPLIED_THEME
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk, Gtk
    except Exception:
        return

    if theme is None:
        mgr = palette_mgr or PaletteManager()
        theme = mgr.get_theme()
    if theme == _LAST_APPLIED_THEME and _PHONE_CSS_PROVIDER is not None:
        return
    _LAST_APPLIED_THEME = theme

    css = build_phone_theme_css(theme)
    if _PHONE_CSS_PROVIDER is None:
        _PHONE_CSS_PROVIDER = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                _PHONE_CSS_PROVIDER,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 20,
            )
    try:
        _PHONE_CSS_PROVIDER.load_from_data(css.encode("utf-8"))
    except Exception as err:
        _LOGGER.debug("Could not load phone theme CSS: %s", err)

