"""Sprite management, recoloring, and Cairo surface caching."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Tuple

import cairo
import numpy as np
from PIL import Image

from batsy.palette import ColorTheme

_LOGGER = logging.getLogger(__name__)

# Base palette used in source asset PNGs
BASE_DARK = (32, 32, 32)
BASE_SLATE = (84, 85, 107)
BASE_WHITE = (255, 255, 255)


def pil_to_cairo_surface(im: Image.Image) -> cairo.ImageSurface:
    """Convert PIL RGBA image into an owned Cairo ImageSurface."""
    im = im.convert("RGBA")
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, im.width, im.height)
    data = surf.get_data()
    raw_bgra = im.tobytes("raw", "BGRA")
    data[: len(raw_bgra)] = raw_bgra
    surf.mark_dirty()
    return surf


class SpriteManager:
    """Loads and caches themed Cairo ImageSurfaces for all bat frames."""

    FRAME_NAMES = [
        "fly_0", "fly_1", "fly_2", "fly_3",
        "fly_4", "fly_5", "fly_6", "fly_7",
        "hang_open", "hang_fold", "hang_sleep", "hang_sleep_1", "hang_sleep_2", "hang_peek", "hang_twitch",
        "perch_land", "perch_fold", "perch_idle", "perch_idle_1", "perch_idle_2",
        "perch_blink", "perch_look_l", "perch_look_r", "perch_shuffle",
        "happy_pet", "drag",
        "heart", "sonar",
        "gargoyle_stone", "gargoyle_crack", "blind_roam", "groggy_roost", "wall_cling",
    ]

    def __init__(self, assets_dir: Path | None = None) -> None:
        if assets_dir is None:
            self.assets_dir = Path(__file__).resolve().parent.parent.parent / "assets" / "sprites"
        else:
            self.assets_dir = assets_dir

        self._raw_images: Dict[str, Image.Image] = {}
        self._surface_cache: Dict[Tuple[str, ColorTheme, bool], cairo.ImageSurface] = {}
        self._preload_raw_assets()

    def _preload_raw_assets(self) -> None:
        for name in self.FRAME_NAMES:
            path = self.assets_dir / f"{name}.png"
            if path.exists():
                try:
                    self._raw_images[name] = Image.open(path).convert("RGBA")
                except Exception as err:
                    _LOGGER.warning("Could not open sprite %s: %s", path, err)
            else:
                _LOGGER.debug("Sprite %s not found in %s", path, self.assets_dir)

    def get_surface(
        self,
        frame_name: str,
        theme: ColorTheme,
        mirrored: bool = False,
    ) -> cairo.ImageSurface | None:
        cache_key = (frame_name, theme, mirrored)
        if cache_key in self._surface_cache:
            return self._surface_cache[cache_key]

        raw = self._raw_images.get(frame_name)
        if raw is None:
            path = self.assets_dir / f"{frame_name}.png"
            if path.exists():
                raw = Image.open(path).convert("RGBA")
                self._raw_images[frame_name] = raw
            else:
                return None

        # Recolor if not a special particle
        if frame_name not in ("heart", "sonar") and theme.name != "classic":
            recolored = self._recolor(raw, theme)
        else:
            recolored = raw.copy()

        if mirrored:
            recolored = recolored.transpose(Image.FLIP_LEFT_RIGHT)

        surface = pil_to_cairo_surface(recolored)
        self._surface_cache[cache_key] = surface
        return surface

    def _recolor(self, im: Image.Image, theme: ColorTheme) -> Image.Image:
        """Remap base sprite colors to match the theme using fast numpy array operations."""
        arr = np.array(im, copy=True)
        alpha = arr[:, :, 3]
        if not np.any(alpha > 0):
            return im

        r = arr[:, :, 0]
        g = arr[:, :, 1]
        b = arr[:, :, 2]

        slate_mask = (alpha > 0) & (np.abs(r - BASE_SLATE[0]) < 10) & (np.abs(g - BASE_SLATE[1]) < 10) & (np.abs(b - BASE_SLATE[2]) < 10)
        dark_mask = (alpha > 0) & (np.abs(r - BASE_DARK[0]) < 10) & (np.abs(g - BASE_DARK[1]) < 10) & (np.abs(b - BASE_DARK[2]) < 10)
        white_mask = (alpha > 0) & (np.abs(r - BASE_WHITE[0]) < 10) & (np.abs(g - BASE_WHITE[1]) < 10) & (np.abs(b - BASE_WHITE[2]) < 10)

        arr[slate_mask, 0:3] = [theme.wings[0], theme.wings[1], theme.wings[2]]
        arr[dark_mask, 0:3] = [theme.body[0], theme.body[1], theme.body[2]]
        arr[white_mask, 0:3] = [theme.eyes[0], theme.eyes[1], theme.eyes[2]]

        return Image.fromarray(arr)
