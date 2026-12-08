"""Autonomous flight AI, swooping physics, and waypoint generation."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import random
import time
from typing import List, Optional, Tuple

from batsy.animation import BatState


def cubic_bezier(
    p0: float, p1: float, p2: float, p3: float, t: float
) -> float:
    """Calculate point along a 1D cubic Bezier curve at t in [0, 1]."""
    u = 1.0 - t
    return (u * u * u * p0) + (3 * u * u * t * p1) + (3 * u * t * t * p2) + (t * t * t * p3)


class FlightPlanner:
    """Plans realistic curved flight paths and autonomous bat behaviors."""

    EDGE_PADDING_PX = 8
    BOTTOM_PADDING_PX = 12
    BASE_SIZE = 64

    def __init__(
        self,
        screen_w: int = 1920,
        screen_h: int = 1200,
        scale: int = 2,
        top_inset: int = 39,
    ) -> None:
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.scale = scale
        self.top_inset = top_inset
        self.start_pos: Tuple[float, float] = (500.0, 150.0)
        self.target_pos: Tuple[float, float] = (500.0, 150.0)
        self.ctrl1: Tuple[float, float] = (500.0, 150.0)
        self.ctrl2: Tuple[float, float] = (500.0, 150.0)
        self.flight_duration: float = 2.0
        self.flight_start_time: float = time.monotonic()
        self.state_timer: float = time.monotonic()
        self.roost_y: float = float(max(0, top_inset - 1)) if top_inset > 0 else 0.0
        self.perch_y: float = float(screen_h - (self.BASE_SIZE * scale) - self.BOTTOM_PADDING_PX)

    def set_screen_bounds(
        self,
        w: int,
        h: int,
        scale: int | None = None,
        top_inset: int | None = None,
    ) -> None:
        self.screen_w = max(640, w)
        self.screen_h = max(480, h)
        if scale is not None:
            self.scale = scale
        if top_inset is not None:
            self.top_inset = top_inset

        if self.top_inset > 0:
            self.roost_y = float(max(0, self.top_inset - 1))
        else:
            self.roost_y = 0.0

        scaled_h = self.BASE_SIZE * self.scale
        self.perch_y = float(self.screen_h - scaled_h - self.BOTTOM_PADDING_PX)

    def start_flight_to(
        self,
        current_x: float,
        current_y: float,
        target_x: float,
        target_y: float,
        speed: float = 1.0,
    ) -> None:
        self.start_pos = (current_x, current_y)
        self.target_pos = (target_x, target_y)
        self.flight_start_time = time.monotonic()

        dx = target_x - current_x
        dy = target_y - current_y
        dist = math.hypot(dx, dy)

        # Base duration scaled by distance (320 px/sec base flight speed)
        base_speed = 320.0 * max(0.4, speed)
        self.flight_duration = max(0.8, min(4.5, dist / base_speed))

        # Authentic bat swoop: dipping down in mid-flight then swooping up
        swoop_depth = min(120.0, max(30.0, dist * 0.25))

        # Control points creating a parabolic dive arc
        self.ctrl1 = (
            current_x + dx * 0.3,
            current_y + dy * 0.2 + swoop_depth,
        )
        self.ctrl2 = (
            current_x + dx * 0.7,
            current_y + dy * 0.8 + swoop_depth * 0.6,
        )

    def get_window_roost_pos(self, active_window: dict) -> Tuple[float, float]:
        """Calculate coordinates on the top edge of the active window for upside-down roosting."""
        at = active_window.get("at", [0, 0])
        sz = active_window.get("size", [0, 0])
        scaled_w = self.BASE_SIZE * self.scale
        # Claws at row 0 grip top edge of window header at[1]; horizontally placed near top-right
        target_x = float(at[0] + sz[0] - scaled_w - 18)
        target_y = float(max(int(self.roost_y), at[1]))
        target_x = max(10.0, min(float(self.screen_w - scaled_w - 10), target_x))
        target_y = max(float(self.roost_y), min(float(self.perch_y), target_y))
        return (target_x, target_y)

    def get_taskbar_islands(
        self, custom_islands: list[list[int]] | list[tuple[float, float]] | None = None
    ) -> List[Tuple[float, float]]:
        """Return horizontal pixel intervals (start_x, end_x) where taskbar islands actually exist.

        In Ryoku QSBar ('islands' style), widgets are grouped into physical pill islands:
          - Left cluster: Launcher, Workspaces, Status, AI
          - Center cluster: Clock & Weather
          - Right cluster: System monitors, Connectivity, Audio, Battery
        The gaps between these physical islands are empty screen channels where only the
        Ryoku electrical lightning bolt / particle animation resides.
        Batsy must strictly perch / roost on the physical islands and never in the bolt gaps.
        """
        if custom_islands:
            out = []
            for pair in custom_islands:
                s, e = float(pair[0]), float(pair[1])
                if e > s:
                    out.append((max(0.0, s), min(float(self.screen_w), e)))
            if out:
                return out

        # Try reading Ryoku shell configuration (default to full continuous bar on other setups)
        shell_json_path = (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "ryoku"
            / "shell.json"
        )
        bar_style = "continuous"
        layout: dict = {}
        if shell_json_path.exists():
            try:
                data = json.loads(shell_json_path.read_text(encoding="utf-8"))
                qs = data.get("qsbar", {})
                bar_style = qs.get("barShellStyle", "islands")
                layout = qs.get("layout", {})
            except Exception:
                pass

        if bar_style != "islands":
            # Continuous full bar
            return [(20.0, float(self.screen_w - 20))]

        # Scaled to screen resolution from 1920 reference width
        ratio = float(self.screen_w) / 1920.0
        islands: List[Tuple[float, float]] = []

        # Left Island: Launcher, Workspaces, Status, AI (approx 15..455 on 1920)
        has_left = bool(layout.get("left")) if layout else True
        if has_left:
            islands.append((max(10.0, 15.0 * ratio), min(float(self.screen_w), 455.0 * ratio)))

        # Center Island: Clock & Weather (approx 895..1025 on 1920)
        has_center = bool(layout.get("center")) if layout else True
        if has_center:
            islands.append((895.0 * ratio, 1025.0 * ratio))

        # Right Island: Network, Volume, Hardware monitor, Battery (approx 1515..1905 on 1920)
        has_right = bool(layout.get("right")) if layout else True
        if has_right:
            islands.append((1515.0 * ratio, min(float(self.screen_w - 10), 1905.0 * ratio)))

        return islands if islands else [(20.0, float(self.screen_w - 20))]

    def pick_taskbar_roost_x(
        self,
        scaled_w: float,
        custom_islands: list[list[int]] | list[tuple[float, float]] | None = None,
    ) -> float:
        """Pick a horizontal coordinate on an actual taskbar island, avoiding bolt animation gaps."""
        islands = self.get_taskbar_islands(custom_islands)
        # Filter islands wide enough to accommodate the bat sprite
        valid = [(s, e) for (s, e) in islands if (e - s) >= (scaled_w + 4.0)]
        if not valid:
            valid = [(s, e) for (s, e) in islands if (e - s) >= scaled_w]
        if not valid:
            # Fallback to centering on first island
            if islands:
                s, e = islands[0]
                return float(max(0.0, (s + e - scaled_w) / 2.0))
            return float(self.screen_w / 2 - scaled_w / 2)

        # Weight selection by available landing width so wider islands receive proportional visits
        weights = [max(1.0, (e - s) - scaled_w) for (s, e) in valid]
        chosen_s, chosen_e = random.choices(valid, weights=weights, k=1)[0]

        min_x = chosen_s + 4.0
        max_x = max(min_x, chosen_e - scaled_w - 4.0)
        return random.uniform(min_x, max_x)

    def pick_next_roam_target(
        self,
        current_x: float,
        current_y: float,
        active_window: dict | None = None,
        allow_window: bool = True,
        custom_islands: list[list[int]] | None = None,
        target_kind: Optional[str] = None,
    ) -> Tuple[float, float, str]:
        """Choose a new interesting desktop location for the bat to fly to.

        Args:
            target_kind: Optional constraint:
                - "midair": Always pick a mid-air swoop waypoint ("hover").
                - "landing": Always pick a landing spot ("window_perch", "wall_cling", "roost", or "perch").
                - None: Weighted random mix of all targets.
        """
        scaled_w = self.BASE_SIZE * self.scale
        pad_x = 40
        pad_y = max(40, int(self.roost_y + 20))
        max_x = max(pad_x + 1, self.screen_w - scaled_w - 40)
        max_y = max(pad_y + 50, self.screen_h - scaled_w - 40)

        if target_kind == "midair":
            # Pick a mid-air waypoint with a pleasant swoop distance from current position
            best_x = random.uniform(pad_x, max_x)
            best_y = random.uniform(pad_y + 40, max_y * 0.75)
            for _ in range(4):
                cand_x = random.uniform(pad_x, max_x)
                cand_y = random.uniform(pad_y + 40, max_y * 0.75)
                if math.hypot(cand_x - current_x, cand_y - current_y) >= 220.0:
                    best_x, best_y = cand_x, cand_y
                    break
            return (best_x, best_y, "hover")

        # 35% chance to fly and roost upside down on active Hyprland window top edge
        if allow_window and active_window and random.random() < 0.35:
            sz = active_window.get("size", [0, 0])
            if sz[0] > 150 and sz[1] > 150:
                tx, ty = self.get_window_roost_pos(active_window)
                return (tx, ty, "window_perch")

        choice = random.random()

        if target_kind == "landing":
            if choice < 0.25:
                target_x = 0.0 if current_x > self.screen_w / 2 else float(self.screen_w - scaled_w)
                target_y = random.uniform(pad_y + 40, max_y * 0.75)
                intended = "wall_cling"
            elif choice < 0.62:
                target_x = self.pick_taskbar_roost_x(scaled_w, custom_islands=custom_islands)
                target_y = self.roost_y
                intended = "roost"
            else:
                target_x = random.uniform(pad_x, max_x)
                target_y = self.perch_y
                intended = "perch"
            return (target_x, target_y, intended)

        if choice < 0.18:
            # Cling to left or right monitor vertical wall
            target_x = 0.0 if current_x > self.screen_w / 2 else float(self.screen_w - scaled_w)
            target_y = random.uniform(pad_y + 40, max_y * 0.75)
            intended = "wall_cling"
        elif choice < 0.42:
            # Fly up to top bar to roost on an actual physical taskbar island (never bolt gaps)
            target_x = self.pick_taskbar_roost_x(scaled_w, custom_islands=custom_islands)
            target_y = self.roost_y
            intended = "roost"
        elif choice < 0.70:
            # Mid-air sweep across screen
            target_x = random.uniform(pad_x, max_x)
            target_y = random.uniform(pad_y + 40, max_y * 0.75)
            intended = "hover"
        else:
            # Bottom edge / ledge perch zone
            target_x = random.uniform(pad_x, max_x)
            target_y = self.perch_y
            intended = "perch"

        return (target_x, target_y, intended)

    def sample_flight_position(self, now: float) -> Tuple[float, float, float, bool]:
        """Sample (x, y, vx, done) along active flight trajectory."""
        t = (now - self.flight_start_time) / max(0.01, self.flight_duration)
        if t >= 1.0:
            return (self.target_pos[0], self.target_pos[1], 0.0, True)

        # Smooth easing parameter for flight
        t_eased = (1.0 - math.cos(t * math.pi)) / 2.0

        x = cubic_bezier(
            self.start_pos[0], self.ctrl1[0], self.ctrl2[0], self.target_pos[0], t_eased
        )
        y = cubic_bezier(
            self.start_pos[1], self.ctrl1[1], self.ctrl2[1], self.target_pos[1], t_eased
        )

        # Approximate vx for directional facing
        dt_small = 0.02
        t_next = min(1.0, t_eased + dt_small)
        x_next = cubic_bezier(
            self.start_pos[0], self.ctrl1[0], self.ctrl2[0], self.target_pos[0], t_next
        )
        vx = (x_next - x) / dt_small

        return (x, y, vx, False)
