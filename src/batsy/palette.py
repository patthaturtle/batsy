"""Dynamic theme and Ryoku/Matugen desktop palette integration."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import time
from typing import NamedTuple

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
        self._cached_theme: ColorTheme = PRESET_THEMES["classic"]
        self._raw_palette: dict[str, str] = {}

    def _find_palette_path(self) -> Path:
        cache_home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        candidate = cache_home / "ryoku" / "colors.json"
        if candidate.exists():
            return candidate
        candidate2 = cache_home / "ryogami" / "colors.json"
        if candidate2.exists():
            return candidate2
        return candidate

    def get_palette_mtime(self) -> float:
        return self._last_mtime

    def get_ryoku_palette(self) -> dict[str, str]:
        now = time.monotonic()
        if (now - self._last_check_time) >= 1.0 or not self._raw_palette:
            self._last_check_time = now
            try:
                mtime = self._palette_path.stat().st_mtime
                if mtime != self._last_mtime or not self._raw_palette:
                    self._last_mtime = mtime
                    data = json.loads(self._palette_path.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        self._raw_palette = data
            except Exception as err:
                _LOGGER.debug("Could not read palette from %s: %s", self._palette_path, err)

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
        now = time.monotonic()
        if (now - self._last_check_time) < 1.0 and self._cached_theme.name == "wallpaper":
            return self._cached_theme
        self._last_check_time = now

        try:
            mtime = self._palette_path.stat().st_mtime
            if mtime == self._last_mtime and self._cached_theme.name == "wallpaper":
                return self._cached_theme
            self._last_mtime = mtime
            data = json.loads(self._palette_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._raw_palette = data
                primary_hex = data.get("primary") or data.get("color1")
                bg_hex = data.get("background") or data.get("color0")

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
        except Exception as err:
            _LOGGER.debug("Could not read palette from %s: %s", self._palette_path, err)

        return PRESET_THEMES["classic"]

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

