"""Core companion widget combining DrawingArea, physics, events, and Cairo rendering."""

from __future__ import annotations

import logging
import math
import random
import time
from typing import Any, List, Optional, Tuple

import cairo
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk

from batsy.animation import AnimationController, BatState
from batsy.behavior import FlightPlanner
from batsy.config import BatConfig
from batsy.menu import CompanionMenu
from batsy.palette import PaletteManager
from batsy.reply_dialog import MessageReplyDialog
from batsy.sensors import (
    CircadianSensor,
    KdeConnectSensor,
    LockSensor,
    get_hyprland_active_window,
)
from batsy.sprites import SpriteManager
from batsy.windowing import WindowPlacement, get_hyprland_cursor_position

_LOGGER = logging.getLogger(__name__)


class Particle:
    def __init__(
        self,
        name: str,
        x: float,
        y: float,
        vx: float,
        vy: float,
        duration: float,
        is_text: bool = False,
        rgba: Optional[Tuple[float, float, float, float]] = None,
    ) -> None:
        self.name = name
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.duration = duration
        self.is_text = is_text
        self.rgba = rgba
        self.born = time.monotonic()

    @property
    def is_alive(self) -> bool:
        return (time.monotonic() - self.born) < self.duration


class BatCompanion(Gtk.DrawingArea):
    """Interactive pixel bat desktop companion widget (Batsy)."""

    BASE_SIZE = 64
    TICK_MS_ACTIVE = 16
    TICK_MS_IDLE = 40
    TICK_MS_FROZEN = 500
    TICK_MS = TICK_MS_ACTIVE

    def __init__(self, config: BatConfig, window_placement: WindowPlacement) -> None:
        super().__init__()
        self.config = config
        self.window_placement = window_placement

        self.sprites = SpriteManager()
        self.palette = PaletteManager()
        self.animation = AnimationController()
        self.flight = FlightPlanner()

        # Update flight bounds
        screen_w, screen_h = self.window_placement.get_screen_bounds()
        insets = self.window_placement.get_screen_insets()
        self.flight.set_screen_bounds(
            screen_w, screen_h, scale=self.config.scale, top_inset=insets[1]
        )

        # Coordinate state
        self.current_x = float(config.x)
        self.current_y = float(config.y)
        self.intended_next_state: str = "hover"
        self.state_enter_time = time.monotonic()
        self.current_dwell_duration: float = float(getattr(self.config, "roam_dwell_seconds", 60))
        self.flight_session_start: float = time.monotonic()
        self.current_flight_duration: float = self._pick_flight_duration()
        self.drop_start_y = 0.0

        # Drag tracking
        self.is_dragging = False
        self._did_drag = False
        self._click_consumed_by_drag = False
        self._click_pressed_time: float = 0.0
        self._last_drag_end_time: float = 0.0
        self._is_mouse_down: bool = False
        self._click_press_local: Tuple[float, float] = (0.0, 0.0)
        self._drag_start_cursor: Tuple[int, int] | None = None
        self.drag_grab_offset: Tuple[int, int] = (32, 32)
        self.drag_start_window_pos: Tuple[int, int] = (int(self.current_x), int(self.current_y))
        self._roam_timer_id: int | None = None

        # Particles (hearts, sonar rings, dust, text)
        self.particles: List[Particle] = []

        # Moth chase and circadian timers
        self._moth_chase_timer_id: int | None = None
        self.moth_chase_start: float = 0.0
        self.moth_chase_angle: float = 0.0
        self.last_late_nudge_time: float = 0.0
        self._last_circadian_record_time: float = 0.0
        self.last_active_window_address: str = ""
        self.is_hovered: bool = False
        self.hover_freeze_until: float = 0.0
        self.hover_cooldown_until: float = 0.0

        # Render caching and adaptive tick rate
        self._last_tick_time = time.monotonic()
        self._current_tick_interval = self.TICK_MS_ACTIVE
        self._last_rendered_frame: str = ""
        self._last_rendered_mirrored: bool = False
        self._force_redraw: bool = True

        # Setup widget size
        self._update_widget_size()

        # Connect drawing function
        self.set_draw_func(self._draw)

        # Event controllers
        self._init_event_controllers()

        # KDE Connect sensor for phone integration
        self.kde_sensor = KdeConnectSensor(
            on_notification=self._on_phone_notification,
            on_phone_battery=self._on_phone_battery,
            on_connection_change=self._on_phone_connection_change,
        )

        # Context menu with modern styling & active state callback
        self.menu = CompanionMenu(
            parent_widget=self,
            on_change_mode=self.set_behavior_mode,
            on_change_scale=self.set_scale,
            on_change_theme=self.set_theme,
            on_action=self.trigger_action,
            on_quit=self.quit,
            get_active_state=lambda: {
                "mode": self.config.behavior_mode,
                "scale": self.config.scale,
                "theme": self.config.theme,
            },
            config=self.config,
            on_update_setting=self._on_update_setting,
            on_preview_sentry=self.preview_sentry,
            kde_sensor=self.kde_sensor,
            on_open_reply=self.open_reply_for_notification,
            palette_mgr=self.palette,
        )

        # Floating phone notification popover
        self.phone_popover = Gtk.Popover()
        self.phone_popover.set_parent(self)
        self.phone_popover.set_has_arrow(True)
        self.phone_popover.add_css_class("batsy-phone-popover")
        self.phone_popover.connect("closed", self._on_phone_popover_closed)
        self.active_phone_window: Optional[MessageReplyDialog] = None

        # Background sensors
        self.circadian = CircadianSensor()
        self.lock_sensor = LockSensor(
            on_locked=self._on_screen_locked,
            on_unlocked=self._on_screen_unlocked,
        )

        # Start sensor loops
        self.lock_sensor.start(interval_sec=2)
        self.kde_sensor.start(interval_sec=6)

        # Schedule periodic moth chase when enabled (duration > 0)
        self._schedule_moth_chase_timer()

        # Start adaptive tick loop
        GLib.timeout_add(self._current_tick_interval, self._on_tick)

        # Start initial flight, roost, or morning groggy state
        self._start_initial_behavior()

    def _update_widget_size(self) -> None:
        scaled_size = self.BASE_SIZE * self.config.scale
        self.set_content_width(scaled_size)
        self.set_content_height(scaled_size)

    def _pick_dwell_duration(self, state: BatState) -> float:
        """Calculate a relaxed, natural dwell duration for perching and roosting."""
        base = float(getattr(self.config, "roam_dwell_seconds", 60))
        if state in (BatState.ROOSTING, BatState.GROGGY_ROOST):
            return random.uniform(base * 0.85, base * 1.6)
        elif state == BatState.PERCHED:
            return random.uniform(base * 0.75, base * 1.4)
        elif state == BatState.WALL_CLING:
            return random.uniform(base * 0.80, base * 1.5)
        elif state == BatState.WINDOW_PERCH:
            return random.uniform(base * 0.85, base * 1.8)
        return base

    def _pick_flight_duration(self) -> float:
        base = float(getattr(self.config, "roam_flight_seconds", 15))
        return max(3.0, random.uniform(base * 0.85, base * 1.15))

    def _start_roam_flight_session(self) -> None:
        self.flight_session_start = time.monotonic()
        self.current_flight_duration = self._pick_flight_duration()

    def _pick_roam_target_for_session(self, win: dict | None = None) -> Tuple[float, float, str]:
        elapsed = time.monotonic() - self.flight_session_start
        target_kind = "midair" if elapsed < self.current_flight_duration else "landing"
        return self.flight.pick_next_roam_target(
            self.current_x,
            self.current_y,
            active_window=win,
            allow_window=self.config.window_roosting,
            custom_islands=self.config.taskbar_islands,
            target_kind=target_kind,
        )

    def _start_initial_behavior(self) -> None:
        if self.circadian.is_groggy_morning() and self.config.behavior_mode not in ("perch", "window", "chase"):
            self.current_x = self.flight.pick_taskbar_roost_x(
                self.BASE_SIZE * self.config.scale, self.config.taskbar_islands
            )
            self.current_y = self.flight.roost_y
            self.window_placement.move_to(round(self.current_x), round(self.flight.roost_y))
            self.animation.set_state(BatState.GROGGY_ROOST)
            self.current_dwell_duration = self._pick_dwell_duration(BatState.GROGGY_ROOST)
            return

        if self.config.behavior_mode == "chase":
            self.start_moth_chase()
        elif self.config.behavior_mode == "window":
            if not self.fly_to_active_window():
                self.animation.set_state(BatState.HOVERING)
                self._schedule_next_roam(delay=random.uniform(6.0, 10.0))
        elif self.config.behavior_mode == "roost":
            self.current_x = self.flight.pick_taskbar_roost_x(
                self.BASE_SIZE * self.config.scale, self.config.taskbar_islands
            )
            self.current_y = self.flight.roost_y
            self.window_placement.move_to(round(self.current_x), round(self.flight.roost_y))
            self.animation.set_state(BatState.ROOSTING)
            self.current_dwell_duration = self._pick_dwell_duration(BatState.ROOSTING)
        elif self.config.behavior_mode == "perch":
            self.current_y = self.flight.perch_y
            self.window_placement.move_to(round(self.current_x), round(self.flight.perch_y))
            self.animation.set_state(BatState.PERCHED)
            self.current_dwell_duration = self._pick_dwell_duration(BatState.PERCHED)
        elif self.config.behavior_mode == "stay":
            screen_w, _ = self.window_placement.get_screen_bounds()
            scaled_w = self.BASE_SIZE * self.config.scale
            dist_top = max(0.0, self.current_y - self.flight.roost_y)
            dist_bottom = max(0.0, self.flight.perch_y - self.current_y)
            dist_left = max(0.0, self.current_x)
            dist_right = max(0.0, (screen_w - scaled_w) - self.current_x)
            min_dist = min(dist_top, dist_bottom, dist_left, dist_right)
            snap_threshold = max(85.0, scaled_w * 0.85)

            if dist_top <= snap_threshold and dist_top == min_dist:
                self.current_y = self.flight.roost_y
                self.window_placement.move_to(round(self.current_x), round(self.flight.roost_y))
                self.animation.set_state(BatState.ROOSTING)
            elif dist_bottom <= snap_threshold and dist_bottom == min_dist:
                self.current_y = self.flight.perch_y
                self.window_placement.move_to(round(self.current_x), round(self.flight.perch_y))
                self.animation.set_state(BatState.PERCHED)
            elif dist_left <= snap_threshold and dist_left == min_dist:
                self.current_x = 0.0
                self.animation.mirrored = False
                self.window_placement.move_to(0, round(self.current_y))
                self.animation.set_state(BatState.WALL_CLING)
            elif dist_right <= snap_threshold and dist_right == min_dist:
                self.current_x = float(screen_w - scaled_w)
                self.animation.mirrored = True
                self.window_placement.move_to(round(self.current_x), round(self.current_y))
                self.animation.set_state(BatState.WALL_CLING)
            else:
                self.animation.set_state(BatState.HOVERING)
        else:
            screen_w, screen_h = self.window_placement.get_screen_bounds()
            scaled_w = self.BASE_SIZE * self.config.scale
            roost_y = float(self.flight.roost_y)
            perch_y = float(self.flight.perch_y)
            if abs(self.current_y - roost_y) <= 20.0 or self.current_y <= roost_y:
                self.current_y = roost_y
                self.window_placement.move_to(round(self.current_x), round(roost_y))
                self.animation.set_state(BatState.ROOSTING)
                self.current_dwell_duration = self._pick_dwell_duration(BatState.ROOSTING)
            elif abs(self.current_y - perch_y) <= 20.0 or self.current_y >= perch_y:
                self.current_y = perch_y
                self.window_placement.move_to(round(self.current_x), round(perch_y))
                self.animation.set_state(BatState.PERCHED)
                self.current_dwell_duration = self._pick_dwell_duration(BatState.PERCHED)
            elif self.current_x <= 20.0:
                self.current_x = 0.0
                self.animation.mirrored = False
                self.window_placement.move_to(0, round(self.current_y))
                self.animation.set_state(BatState.WALL_CLING)
                self.current_dwell_duration = self._pick_dwell_duration(BatState.WALL_CLING)
            elif self.current_x >= (screen_w - scaled_w - 20.0):
                self.current_x = float(screen_w - scaled_w)
                self.animation.mirrored = True
                self.window_placement.move_to(round(self.current_x), round(self.current_y))
                self.animation.set_state(BatState.WALL_CLING)
                self.current_dwell_duration = self._pick_dwell_duration(BatState.WALL_CLING)
            else:
                self.animation.set_state(BatState.HOVERING)
                self._start_roam_flight_session()
                self._schedule_next_roam(delay=1.5)

    def _init_event_controllers(self) -> None:
        # 1. Click Gesture (Button 1: pet/wake; Button 3: menu)
        click = Gtk.GestureClick()
        click.set_button(0)
        click.connect("pressed", self._on_click_pressed)
        click.connect("released", self._on_click_released)
        self.add_controller(click)

        # 2. Drag Gesture (left-click only)
        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        drag.connect("cancel", lambda g, *a: self._on_drag_end(g, 0, 0))
        self.add_controller(drag)

        # 3. Motion controller for hover / curious eye peeking
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_motion_enter)
        motion.connect("leave", self._on_motion_leave)
        self.add_controller(motion)

    def _on_click_pressed(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        button = gesture.get_current_button()
        if button == 3:  # Right-click context menu
            self.menu.popup_at(x, y)
        elif button == 1:  # Left-click begins potential tap or drag
            self._click_pressed_time = time.monotonic()
            self._click_press_local = (x, y)
            self._is_mouse_down = True
            if not self.is_dragging:
                self._did_drag = False
                self._click_consumed_by_drag = False
            cursor = get_hyprland_cursor_position()
            if cursor is not None:
                self._drag_start_cursor = (cursor[0], cursor[1])
            else:
                self._drag_start_cursor = None

    def _on_click_released(self, gesture: Gtk.GestureClick, n_press: int, x: float, y: float) -> None:
        self._is_mouse_down = False
        button = gesture.get_current_button()
        now = time.monotonic()
        # Suppress any click actions if a drag occurred, is ongoing, or click was initiated prior to/during drag
        if button != 1 or self._click_consumed_by_drag or self._did_drag or self.is_dragging:
            self._did_drag = False
            self._click_consumed_by_drag = False
            self.is_dragging = False
            return

        if (now - self._last_drag_end_time) < 0.35 and self._click_pressed_time <= self._last_drag_end_time:
            self._did_drag = False
            self._click_consumed_by_drag = False
            return

        # Double check mouse movement from press
        cursor = get_hyprland_cursor_position()
        if cursor is not None and getattr(self, "_drag_start_cursor", None) is not None:
            dist_moved = math.hypot(cursor[0] - self._drag_start_cursor[0], cursor[1] - self._drag_start_cursor[1])
            if dist_moved > 12.0:
                return
        elif hasattr(self, "_click_press_local"):
            dist_local = math.hypot(x - self._click_press_local[0], y - self._click_press_local[1])
            if dist_local > 12.0:
                return

        # Genuine stationary tap/click:
        if self.config.behavior_mode == "stay":
            self.config.behavior_mode = "roam"
            self.config.save()
            self.menu.sync_active_states(mode="roam", scale=self.config.scale, theme=self.config.theme)

        if self.animation.state in (BatState.ROOSTING, BatState.ROOST_LANDING, BatState.GROGGY_ROOST, BatState.WINDOW_PERCH):
            self._wake_from_roost()
        elif self.animation.state in (BatState.PERCHED, BatState.PERCH_LANDING):
            self._takeoff_from_perch()
        elif self.animation.state == BatState.WALL_CLING:
            self._takeoff_from_wall()
        elif self.animation.state == BatState.STONE_GARGOYLE:
            # Tapping stone spawns small dust particles
            for _ in range(4):
                ang = random.uniform(0, 2 * math.pi)
                spd = random.uniform(10.0, 30.0)
                self.particles.append(
                    Particle("dust", self.BASE_SIZE * 0.5, self.BASE_SIZE * 0.5,
                             math.cos(ang) * spd, math.sin(ang) * spd, duration=0.4)
                )
            self._force_redraw = True
        elif self.animation.state in (BatState.HOVERING, BatState.FLYING, BatState.MOTH_CHASE, BatState.PETTED):
            self.trigger_action("pet")
            if self.config.behavior_mode == "roam":
                self._schedule_next_roam(delay=0.6)
        else:
            self.trigger_action("pet")

    def _on_drag_begin(self, gesture: Gtk.GestureDrag, start_x: float, start_y: float) -> None:
        self.is_dragging = True
        self._did_drag = True
        self._click_consumed_by_drag = True
        self._cancel_roam_timer()
        if self.active_phone_window:
            try:
                self.active_phone_window.close()
            except Exception:
                pass
            self.active_phone_window = None
        self._force_redraw = True
        self.animation.set_state(BatState.DRAGGED)
        self.drag_start_window_pos = (int(self.current_x), int(self.current_y))

        cursor = get_hyprland_cursor_position()
        if cursor is not None:
            self.drag_grab_offset = (cursor[0] - int(self.current_x), cursor[1] - int(self.current_y))
            self._drag_start_cursor = (cursor[0], cursor[1])
        else:
            self.drag_grab_offset = (int(start_x), int(start_y))
            self._drag_start_cursor = None

    def _on_drag_update(self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if not self.is_dragging:
            return

        cursor = get_hyprland_cursor_position()
        if cursor is not None:
            new_x = cursor[0] - self.drag_grab_offset[0]
            new_y = cursor[1] - self.drag_grab_offset[1]
        else:
            new_x = self.drag_start_window_pos[0] + int(offset_x)
            new_y = self.drag_start_window_pos[1] + int(offset_y)

        # Clamp within monitor bounds (allow touching the absolute bezels)
        screen_w, screen_h = self.window_placement.get_screen_bounds()
        scaled_size = self.BASE_SIZE * self.config.scale
        min_x = 0
        max_x = max(0, screen_w - scaled_size)
        min_y = int(self.flight.roost_y)
        max_y = int(self.flight.perch_y)

        new_x = max(min_x, min(max_x, new_x))
        new_y = max(min_y, min(max_y, new_y))

        self.current_x = float(new_x)
        self.current_y = float(new_y)
        self.window_placement.move_to(new_x, new_y)

    def _on_drag_end(self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        self._is_mouse_down = False
        self.is_dragging = False
        self._last_drag_end_time = time.monotonic()
        self._cancel_roam_timer()
        self._force_redraw = True

        screen_w, _ = self.window_placement.get_screen_bounds()
        scaled_w = self.BASE_SIZE * self.config.scale

        dist_top = max(0.0, self.current_y - self.flight.roost_y)
        dist_bottom = max(0.0, self.flight.perch_y - self.current_y)
        dist_left = max(0.0, self.current_x)
        dist_right = max(0.0, (screen_w - scaled_w) - self.current_x)

        snap_threshold = max(110.0, scaled_w * 1.1)
        min_dist = min(dist_top, dist_bottom, dist_left, dist_right)

        # Decide landing behavior based on drop position without overriding user's chosen behavior mode
        if dist_top <= snap_threshold and dist_top == min_dist:
            self.current_y = self.flight.roost_y
            self.window_placement.move_to(int(self.current_x), int(self.flight.roost_y))
            self.animation.set_state(BatState.ROOST_LANDING)
            self.state_enter_time = time.monotonic()
            self.current_dwell_duration = self._pick_dwell_duration(BatState.ROOSTING)
        elif dist_bottom <= snap_threshold and dist_bottom == min_dist:
            self.current_y = self.flight.perch_y
            self.window_placement.move_to(int(self.current_x), int(self.flight.perch_y))
            self.animation.set_state(BatState.PERCH_LANDING)
            self.state_enter_time = time.monotonic()
            self.current_dwell_duration = self._pick_dwell_duration(BatState.PERCHED)
        elif dist_left <= snap_threshold and dist_left == min_dist:
            # Cling to left vertical wall (claws at col 0 touch left edge)
            self.current_x = 0.0
            self.animation.mirrored = False
            self.window_placement.move_to(0, int(self.current_y))
            self.animation.set_state(BatState.WALL_CLING)
            self.state_enter_time = time.monotonic()
            self.current_dwell_duration = self._pick_dwell_duration(BatState.WALL_CLING)
        elif dist_right <= snap_threshold and dist_right == min_dist:
            # Cling to right vertical wall (claws at col 63 touch right edge)
            self.current_x = float(screen_w - scaled_w)
            self.animation.mirrored = True
            self.window_placement.move_to(int(self.current_x), int(self.current_y))
            self.animation.set_state(BatState.WALL_CLING)
            self.state_enter_time = time.monotonic()
            self.current_dwell_duration = self._pick_dwell_duration(BatState.WALL_CLING)
        else:
            if self.config.behavior_mode == "chase":
                self.start_moth_chase()
            else:
                self.animation.set_state(BatState.HOVERING)
                self.state_enter_time = time.monotonic()
                if self.config.behavior_mode == "roam":
                    self._start_roam_flight_session()
                    self._schedule_next_roam(delay=random.uniform(0.5, 1.2))

        self.menu.sync_active_states(mode=self.config.behavior_mode, scale=self.config.scale, theme=self.config.theme)

        # Save new position to config
        self.config.x = int(self.current_x)
        self.config.y = int(self.current_y)
        self.config.save()

    def _on_motion_enter(self, controller: Gtk.EventControllerMotion, x: float, y: float) -> None:
        self.is_hovered = True
        now = time.monotonic()
        if now >= self.hover_cooldown_until:
            self.hover_freeze_until = now + 2.0
            if self.animation.state == BatState.MOTH_CHASE:
                self.animation.set_state(BatState.HOVERING)
                self._force_redraw = True

        if self.animation.state in (BatState.ROOSTING, BatState.GROGGY_ROOST, BatState.WINDOW_PERCH):
            self.animation.is_peeking = True
            self._force_redraw = True

    def _on_motion_leave(self, controller: Gtk.EventControllerMotion) -> None:
        self.is_hovered = False
        if self.animation.state in (BatState.ROOSTING, BatState.GROGGY_ROOST, BatState.WINDOW_PERCH):
            self.animation.is_peeking = False
            self._force_redraw = True

    def _wake_from_roost(self) -> None:
        self._start_roam_flight_session()
        self.animation.set_state(BatState.DROPPING)
        self.state_enter_time = time.monotonic()
        self.drop_start_y = self.current_y

    def fly_to_active_window(self) -> bool:
        """Find active Hyprland window and fly over to roost on its top edge."""
        win = get_hyprland_active_window()
        if win and "at" in win and "size" in win:
            target_x, target_y = self.flight.get_window_roost_pos(win)
            self._start_flight(target_x, target_y, intended="window_perch")
            self.last_active_window_address = win.get("address", "")
            return True
        return False

    def _takeoff_from_perch(self) -> None:
        win = get_hyprland_active_window()
        if self.config.behavior_mode == "window" and win:
            self.fly_to_active_window()
            return
        self._start_roam_flight_session()
        target_x, target_y, intended = self._pick_roam_target_for_session(win)
        self._start_flight(target_x, target_y, intended=intended)

    def _takeoff_from_wall(self) -> None:
        win = get_hyprland_active_window()
        if self.config.behavior_mode == "window" and win:
            self.fly_to_active_window()
            return
        self._start_roam_flight_session()
        target_x, target_y, intended = self._pick_roam_target_for_session(win)
        self._start_flight(target_x, target_y, intended=intended)

    def _start_flight(self, target_x: float, target_y: float, intended: str = "hover") -> None:
        self._cancel_roam_timer()
        self.intended_next_state = intended
        self.flight.start_flight_to(
            self.current_x, self.current_y, target_x, target_y, speed=self.config.speed
        )
        self.animation.set_state(BatState.FLYING)
        self.state_enter_time = time.monotonic()

    def _cancel_roam_timer(self) -> None:
        if self._roam_timer_id is not None:
            try:
                GLib.source_remove(self._roam_timer_id)
            except Exception:
                pass
            self._roam_timer_id = None

    def _schedule_next_roam(self, delay: float = 2.0) -> None:
        if self.config.behavior_mode != "roam":
            return
        self._cancel_roam_timer()
        self._roam_timer_id = GLib.timeout_add(int(delay * 1000), self._trigger_next_roam)

    def _trigger_next_roam(self) -> bool:
        self._roam_timer_id = None
        if self.is_dragging or self.animation.state not in (BatState.HOVERING, BatState.PETTED):
            return GLib.SOURCE_REMOVE
        if self.config.behavior_mode != "roam":
            return GLib.SOURCE_REMOVE

        win = get_hyprland_active_window()
        target_x, target_y, intended = self._pick_roam_target_for_session(win)
        self._start_flight(target_x, target_y, intended)
        return GLib.SOURCE_REMOVE

    def set_behavior_mode(self, mode: str) -> None:
        self.config.behavior_mode = mode
        self.config.save()

        if mode == "chase":
            self._cancel_roam_timer()
            if self.animation.state == BatState.STONE_GARGOYLE:
                self.animation.set_state(BatState.HOVERING)
            self.start_moth_chase()
        elif mode == "window":
            if not self.fly_to_active_window():
                self.animation.set_state(BatState.HOVERING)
                self._schedule_next_roam(delay=random.uniform(6.0, 10.0))
        elif mode == "roost":
            target_x = self.flight.pick_taskbar_roost_x(
                self.BASE_SIZE * self.config.scale, self.config.taskbar_islands
            )
            self._start_flight(target_x, self.flight.roost_y, intended="roost")
        elif mode == "perch":
            target_x = self.current_x
            self._start_flight(target_x, self.flight.perch_y, intended="perch")
        elif mode == "roam":
            if self.animation.state in (BatState.ROOSTING, BatState.GROGGY_ROOST, BatState.WINDOW_PERCH):
                self._wake_from_roost()
            elif self.animation.state in (BatState.PERCHED, BatState.WALL_CLING):
                self._takeoff_from_perch()
            elif self.animation.state in (BatState.MOTH_CHASE, BatState.HOVERING):
                self._start_roam_flight_session()
                win = get_hyprland_active_window()
                target_x, target_y, intended = self._pick_roam_target_for_session(win)
                self._start_flight(target_x, target_y, intended)
            else:
                self._start_roam_flight_session()
                self._schedule_next_roam(delay=0.5)
        elif mode == "stay":
            if self.animation.state not in (
                BatState.ROOSTING,
                BatState.ROOST_LANDING,
                BatState.GROGGY_ROOST,
                BatState.PERCHED,
                BatState.PERCH_LANDING,
                BatState.WALL_CLING,
                BatState.WINDOW_PERCH,
                BatState.STONE_GARGOYLE,
            ):
                self.animation.set_state(BatState.HOVERING)

    def set_scale(self, scale: int) -> None:
        self.config.scale = scale
        self.config.save()
        self._update_widget_size()
        scaled_size = self.BASE_SIZE * scale
        if self.window_placement.window is not None:
            self.window_placement.window.set_default_size(scaled_size, scaled_size)
        screen_w, screen_h = self.window_placement.get_screen_bounds()
        insets = self.window_placement.get_screen_insets()
        self.flight.set_screen_bounds(
            screen_w, screen_h, scale=scale, top_inset=insets[1]
        )
        if self.animation.state in (BatState.PERCHED, BatState.PERCH_LANDING):
            self.current_y = self.flight.perch_y
        elif self.animation.state in (BatState.ROOSTING, BatState.ROOST_LANDING, BatState.GROGGY_ROOST):
            self.current_y = self.flight.roost_y
        self.window_placement.move_to(int(self.current_x), int(self.current_y))
        self._force_redraw = True
        self.queue_draw()

    def set_theme(self, theme: str) -> None:
        self.config.theme = theme
        self.config.save()
        self._force_redraw = True
        self.queue_draw()

    def _on_update_setting(self, key: str, value: Any) -> None:
        setattr(self.config, key, value)
        self.config.save()
        if key == "roam_dwell_seconds":
            self.current_dwell_duration = self._pick_dwell_duration(self.animation.state)
        elif key == "roam_flight_seconds":
            self.current_flight_duration = self._pick_flight_duration()
            if self.config.behavior_mode == "roam" and self.animation.state == BatState.HOVERING:
                remaining = self.current_flight_duration - (time.monotonic() - self.flight_session_start)
                delay = min(remaining, random.uniform(0.4, 1.2)) if remaining > 0.4 else 0.3
                self._schedule_next_roam(delay=delay)
        elif key == "moth_chase_duration_seconds":
            if int(value) <= 0:
                self._cancel_moth_chase_timer()
                if self.animation.state == BatState.MOTH_CHASE and self.config.behavior_mode != "chase":
                    win = get_hyprland_active_window()
                    target_x, target_y, intended = self._pick_roam_target_for_session(win)
                    self._start_flight(target_x, target_y, intended)
            else:
                if self._moth_chase_timer_id is None:
                    self._schedule_moth_chase_timer()
        elif key == "phone_sentry" and not value:
            self.phone_popover.popdown()
        _LOGGER.info("Setting %s updated to %s", key, value)

    def trigger_action(self, action: str) -> None:
        self._force_redraw = True
        if action == "sonar":
            self.particles.append(
                Particle(
                    name="sonar",
                    x=self.BASE_SIZE * 0.7,
                    y=self.BASE_SIZE * 0.3,
                    vx=30.0 if not self.animation.mirrored else -30.0,
                    vy=0.0,
                    duration=0.8,
                )
            )
        elif action == "pet":
            self.animation.set_state(BatState.PETTED)
            self.particles.append(
                Particle(
                    name="heart",
                    x=self.BASE_SIZE * 0.4,
                    y=self.BASE_SIZE * 0.1,
                    vx=random.uniform(-5, 5),
                    vy=-25.0,
                    duration=1.2,
                )
            )
            GLib.timeout_add(1000, self._on_pet_finished)
        elif action == "wake":
            self._wake_from_roost()
        elif action == "roost":
            self.set_behavior_mode("roost")
        elif action == "moth_chase":
            self.start_moth_chase()

    def _on_pet_finished(self) -> bool:
        if self.animation.state == BatState.PETTED:
            if self.config.behavior_mode == "chase":
                self.start_moth_chase()
            elif self.config.behavior_mode == "roam":
                win = get_hyprland_active_window()
                target_x, target_y, intended = self._pick_roam_target_for_session(win)
                self._start_flight(target_x, target_y, intended=intended)
            else:
                self.animation.set_state(BatState.HOVERING)
        return GLib.SOURCE_REMOVE

    # ------------------------------------------------------------------
    # Desktop Utility Actions & Callbacks
    # ------------------------------------------------------------------

    def _on_phone_notification(self, notif_data: dict) -> None:
        if not self.config.phone_sentry:
            return

        # Wake from roost or perk up
        if self.animation.state in (BatState.ROOSTING, BatState.GROGGY_ROOST):
            self._wake_from_roost()

        # Emit sonar wave particle
        self.particles.append(
            Particle(
                name="sonar",
                x=self.BASE_SIZE * 0.5,
                y=self.BASE_SIZE * 0.3,
                vx=12.0 if not self.animation.mirrored else -12.0,
                vy=0.0,
                duration=1.2,
            )
        )
        self._force_redraw = True

        self._show_phone_notification(notif_data)

    def _on_phone_window_closed(self) -> None:
        self.active_phone_window = None
        if self.config.behavior_mode == "roam":
            self._schedule_next_roam(delay=1.5)

    def _on_phone_popover_closed(self, _popover=None) -> None:
        self._on_phone_window_closed()

    def open_reply_for_notification(self, notif_data: dict) -> None:
        """Opens the floating reply dialog next to Batsy for a phone message."""
        self._cancel_roam_timer()
        if self.active_phone_window:
            try:
                self.active_phone_window.close()
            except Exception:
                pass
            self.active_phone_window = None

        active_theme = self.palette.get_theme(self.config.theme)
        self.active_phone_window = MessageReplyDialog(
            notif_data,
            on_sent=lambda text: self._on_reply_sent(text),
            theme=active_theme,
            window_placement=self.window_placement,
            scale=self.config.scale,
            mode="reply",
            on_close=self._on_phone_window_closed,
        )
        self.active_phone_window.present_and_focus()

    def _on_reply_sent(self, text: str) -> None:
        self.particles.append(
            Particle(
                name="pet_heart",
                x=self.BASE_SIZE * 0.5,
                y=self.BASE_SIZE * 0.2,
                vx=0.0,
                vy=-20.0,
                duration=1.0,
            )
        )
        self._force_redraw = True

    def _show_phone_notification(self, notif_data: dict) -> None:
        """Presents phone notification card positioned directly next to Batsy."""
        self._cancel_roam_timer()
        if self.active_phone_window:
            try:
                self.active_phone_window.close()
            except Exception:
                pass
            self.active_phone_window = None

        active_theme = self.palette.get_theme(self.config.theme)
        self.active_phone_window = MessageReplyDialog(
            notif_data,
            on_sent=lambda text: self._on_reply_sent(text),
            theme=active_theme,
            window_placement=self.window_placement,
            scale=self.config.scale,
            mode="notification",
            on_close=self._on_phone_window_closed,
        )
        self.active_phone_window.present_and_focus()

    def _on_phone_battery(self, device_name: str, charge: int, is_charging: bool) -> None:
        if not self.config.phone_sentry:
            return
        if charge <= 15 and not is_charging:
            self.particles.append(
                Particle(
                    name="sonar",
                    x=self.BASE_SIZE * 0.5,
                    y=self.BASE_SIZE * 0.3,
                    vx=15.0 if not self.animation.mirrored else -15.0,
                    vy=0.0,
                    duration=0.9,
                )
            )
            self._force_redraw = True

    def _on_phone_connection_change(self, connected: bool, device_name: str) -> None:
        if not self.config.phone_sentry:
            return
        if connected:
            self.trigger_action("pet")

    def preview_sentry(self, sentry_key: str) -> None:
        """Demonstrate the visual behavior of a desktop sentry on demand."""
        self._cancel_roam_timer()
        self._force_redraw = True

        if sentry_key == "lock_gargoyle":
            # 1. Hyperlock Statue preview: turn to stone gargoyle, then burst out dust on awakening
            self.particles.append(
                Particle(
                    name="Gargoyle Statue",
                    x=self.BASE_SIZE * 0.2,
                    y=self.BASE_SIZE * 0.1,
                    vx=0.0,
                    vy=-25.0,
                    duration=1.8,
                    is_text=True,
                    rgba=(0.75, 0.75, 0.75, 1.0),
                )
            )
            self.animation.set_state(BatState.STONE_GARGOYLE)
            self._force_redraw = True

            def _finish_lock():
                self._on_screen_unlocked()
                return GLib.SOURCE_REMOVE

            GLib.timeout_add(3000, _finish_lock)

        elif sentry_key == "window_roosting":
            # 2. Roost on Windows preview: take off and fly to roost on active Hyprland window
            self.particles.append(
                Particle(
                    name="Window Roost",
                    x=self.BASE_SIZE * 0.2,
                    y=self.BASE_SIZE * 0.1,
                    vx=0.0,
                    vy=-25.0,
                    duration=1.8,
                    is_text=True,
                    rgba=(0.55, 0.72, 0.52, 1.0),
                )
            )
            if not self.fly_to_active_window():
                target_x = self.flight.pick_taskbar_roost_x(
                    self.BASE_SIZE * self.config.scale, self.config.taskbar_islands
                )
                self._start_flight(target_x, self.flight.roost_y, intended="roost")

        elif sentry_key == "phone_sentry":
            # 3. Phone Sentry preview: simulate incoming phone notification with reply field
            self.particles.append(
                Particle(
                    name="Phone Alert",
                    x=self.BASE_SIZE * 0.2,
                    y=self.BASE_SIZE * 0.1,
                    vx=0.0,
                    vy=-25.0,
                    duration=1.8,
                    is_text=True,
                    rgba=(0.60, 0.78, 0.55, 1.0),
                )
            )
            fake_notif = {
                "id": "preview_notif_1",
                "device_id": "phone_preview",
                "device_name": "My Phone",
                "app_name": "Messenger",
                "title": "Alice (Preview)",
                "text": "Batsy is guarding your notifications!",
                "can_reply": True,
                "reply_id": "reply_preview",
                "send_reply": lambda msg: _LOGGER.info("Preview reply sent: %s", msg),
                "dismiss": lambda: None,
            }
            self._on_phone_notification(fake_notif)

    def _cancel_moth_chase_timer(self) -> None:
        if self._moth_chase_timer_id is not None:
            try:
                GLib.source_remove(self._moth_chase_timer_id)
            except Exception:
                pass
            self._moth_chase_timer_id = None

    def _schedule_moth_chase_timer(self) -> None:
        self._cancel_moth_chase_timer()
        if getattr(self.config, "moth_chase_duration_seconds", 0) <= 0:
            return
        interval_sec = random.randint(720, 1500)  # 12 to 25 minutes
        self._moth_chase_timer_id = GLib.timeout_add_seconds(
            interval_sec, self._on_moth_chase_timer_fired
        )

    def _on_moth_chase_timer_fired(self) -> bool:
        self._moth_chase_timer_id = None
        if (
            getattr(self.config, "moth_chase_duration_seconds", 0) > 0
            and self.config.behavior_mode == "roam"
            and not self.is_dragging
        ):
            self.start_moth_chase()
        self._schedule_moth_chase_timer()
        return GLib.SOURCE_REMOVE

    def start_moth_chase(self) -> None:
        if getattr(self.config, "moth_chase_duration_seconds", 0) <= 0 and self.config.behavior_mode != "chase":
            return
        if self.animation.state == BatState.STONE_GARGOYLE or self.is_dragging:
            return
        self.animation.set_state(BatState.MOTH_CHASE)
        now = time.monotonic()
        self.moth_chase_start = now

        cursor = get_hyprland_cursor_position()
        if cursor is not None:
            cx, cy = cursor
            scaled_size = float(self.BASE_SIZE * self.config.scale)
            half_size = scaled_size / 2.0
            dx = (self.current_x + half_size) - cx
            dy = (self.current_y + half_size) - cy
            dist = math.hypot(dx, dy)
            if dist > 10.0:
                self.moth_chase_angle = math.atan2(dy, dx)
            else:
                self.moth_chase_angle = 0.0
        else:
            self.moth_chase_angle = 0.0

        self.hover_freeze_until = 0.0
        self.hover_cooldown_until = now + 1.5
        self.is_hovered = False
        self._force_redraw = True

    def _update_moth_chase(self, now: float, dt: float) -> None:
        elapsed = now - self.moth_chase_start
        max_duration = float(getattr(self.config, "moth_chase_duration_seconds", 5))
        if elapsed > max_duration and self.config.behavior_mode != "chase":
            # End chase, swoop back to roaming
            win = get_hyprland_active_window()
            target_x, target_y, intended = self._pick_roam_target_for_session(win)
            self._start_flight(target_x, target_y, intended)
            return

        # 1. Fully stop when options menu is open
        if self.menu.is_open:
            if self.animation.state != BatState.HOVERING:
                self.animation.set_state(BatState.HOVERING)
                self._force_redraw = True
            return

        # 2. Stop in one place for 2 seconds when hovered
        if now < self.hover_freeze_until:
            if self.animation.state != BatState.HOVERING:
                self.animation.set_state(BatState.HOVERING)
                self._force_redraw = True
            return

        # Cooldown after 2s hover freeze ends so Batsy doesn't instantly re-freeze
        if self.hover_freeze_until > 0.0:
            self.hover_freeze_until = 0.0
            self.hover_cooldown_until = now + 1.5

        # Resume moth chase animation if returning from hover stop
        if self.animation.state == BatState.HOVERING:
            self.animation.set_state(BatState.MOTH_CHASE)
            self._force_redraw = True

        cursor = get_hyprland_cursor_position()
        if cursor is not None:
            cx, cy = cursor
        else:
            cx, cy = (self.flight.screen_w / 2, self.flight.screen_h / 2)

        # The first original moth chase loop:
        self.moth_chase_angle += dt * 7.0
        radius = 75.0 + 20.0 * math.sin(elapsed * 4.0)
        scaled_size = float(self.BASE_SIZE * self.config.scale)
        target_x = cx + math.cos(self.moth_chase_angle) * radius - (scaled_size / 2.0)
        target_y = cy + math.sin(self.moth_chase_angle) * radius - (scaled_size / 2.0)

        # Clamp target inside screen boundaries so Batsy doesn't clip off-screen
        target_x = max(0.0, min(float(self.flight.screen_w - scaled_size), target_x))
        target_y = max(float(self.flight.roost_y), min(float(self.flight.perch_y), target_y))

        dx = target_x - self.current_x
        dy = target_y - self.current_y
        dist = math.hypot(dx, dy)

        # When cursor moves quickly, flutter at a normal pace instead of snapping right to it
        normal_speed = 340.0 * max(0.4, getattr(self.config, "speed", 1.0))
        max_step = normal_speed * dt
        if dist > max_step * 2.5:
            # Cursor is moving away quickly: follow at steady natural flight speed
            self.current_x += (dx / dist) * max_step
            self.current_y += (dy / dist) * max_step
        else:
            lerp_speed = 8.0 * dt
            self.current_x += dx * min(1.0, lerp_speed)
            self.current_y += dy * min(1.0, lerp_speed)

        # Face travel direction if moving fast across screen, else face orbit direction
        if abs(dx) > 25.0:
            self.animation.mirrored = (dx > 0)
        else:
            self.animation.mirrored = (math.cos(self.moth_chase_angle) > 0)

        self.window_placement.move_to(round(self.current_x), round(self.current_y))

    def _on_screen_locked(self) -> None:
        if not self.config.lock_gargoyle:
            return
        self.config.x = int(self.current_x)
        self.config.y = int(self.current_y)
        self.config.mirrored = self.animation.mirrored
        self.config.save()
        self.animation.set_state(BatState.STONE_GARGOYLE)
        self._force_redraw = True

    def _on_screen_unlocked(self) -> None:
        if self.animation.state == BatState.STONE_GARGOYLE:
            self.animation.set_state(BatState.HOVERING)
            if self.config.behavior_mode == "chase":
                self.start_moth_chase()
            else:
                self._start_roam_flight_session()
                self._schedule_next_roam(delay=random.uniform(0.5, 1.2))
            # Spawn outward bursting stone dust particles
            for _ in range(12):
                ang = random.uniform(0, 2 * math.pi)
                spd = random.uniform(25.0, 75.0)
                self.particles.append(
                    Particle(
                        name="dust",
                        x=self.BASE_SIZE * 0.5,
                        y=self.BASE_SIZE * 0.5,
                        vx=math.cos(ang) * spd,
                        vy=math.sin(ang) * spd,
                        duration=0.7,
                    )
                )
            self._force_redraw = True

    def quit(self) -> None:
        self._cancel_roam_timer()
        self._cancel_moth_chase_timer()
        if self.active_phone_window:
            try:
                self.active_phone_window.close()
            except Exception:
                pass
            self.active_phone_window = None
        self.lock_sensor.stop()
        self.kde_sensor.stop()
        app = self.window_placement.window.get_application()
        if app is not None:
            app.quit()

    # ------------------------------------------------------------------
    # Physics & Tick Loop
    # ------------------------------------------------------------------

    def _on_tick(self) -> bool:
        now = time.monotonic()
        dt = max(0.001, min(0.1, now - self._last_tick_time))
        self._last_tick_time = now

        # Update physics
        if not self.is_dragging and not self.menu.is_open:
            self._update_physics(now, dt)

        # Advance animation frame
        self.animation.tick(now)

        # Circadian check (sleep tracking & 1 AM bedtime nudge)
        self._check_circadian_nudge(now)

        # Dirty frame check - redraw when frame changed, particles active, or forced
        current_frame = self.animation.current_frame_name
        current_mirrored = self.animation.mirrored
        frame_changed = (
            current_frame != self._last_rendered_frame
            or current_mirrored != self._last_rendered_mirrored
        )
        if self._force_redraw or frame_changed or bool(self.particles):
            self._force_redraw = False
            self._last_rendered_frame = current_frame
            self._last_rendered_mirrored = current_mirrored
            self.queue_draw()

        # Adaptive tick rate: 500ms when frozen gargoyle, 40ms when idle, 16ms active
        if self.animation.state == BatState.STONE_GARGOYLE:
            desired_interval = self.TICK_MS_FROZEN
        elif (
            self.animation.state in (BatState.PERCHED, BatState.ROOSTING, BatState.GROGGY_ROOST, BatState.WALL_CLING, BatState.WINDOW_PERCH)
            and not self.particles
            and not self.is_dragging
        ):
            desired_interval = self.TICK_MS_IDLE
        else:
            desired_interval = self.TICK_MS_ACTIVE

        # In window mode, seek active window when hovering/idle and fly over
        if (
            self.config.behavior_mode == "window"
            and self.animation.state in (BatState.HOVERING, BatState.PERCHED)
            and not self.is_dragging
        ):
            win = get_hyprland_active_window()
            if win and win.get("address", "") != self.last_active_window_address:
                self.fly_to_active_window()

        # In chase mode, ensure moth chase active when not dragged, stone, or petted, and menu not open
        if (
            self.config.behavior_mode == "chase"
            and not self.menu.is_open
            and self.animation.state not in (
                BatState.MOTH_CHASE,
                BatState.HOVERING,
                BatState.DRAGGED,
                BatState.STONE_GARGOYLE,
                BatState.PETTED,
                BatState.WALL_CLING,
                BatState.ROOSTING,
                BatState.ROOST_LANDING,
                BatState.PERCHED,
                BatState.PERCH_LANDING,
                BatState.WINDOW_PERCH,
            )
            and not self.is_dragging
        ):
            self.start_moth_chase()

        if desired_interval != self._current_tick_interval:
            self._current_tick_interval = desired_interval
            GLib.timeout_add(desired_interval, self._on_tick)
            return GLib.SOURCE_REMOVE

        return GLib.SOURCE_CONTINUE

    def _check_circadian_nudge(self, now: float) -> None:
        if (now - self._last_circadian_record_time) >= 60.0 or self._last_circadian_record_time == 0.0:
            self._last_circadian_record_time = now
            self.circadian.record_activity()
        if (
            self.config.wrap_up_enabled
            and self.circadian.is_late_night(self.config.wrap_up_hour)
            and self.config.behavior_mode == "roam"
            and (self.last_late_nudge_time == 0.0 or (now - self.last_late_nudge_time) > 900.0)
            and self.animation.state in (BatState.HOVERING, BatState.FLYING)
        ):
            cursor = get_hyprland_cursor_position()
            if cursor is not None:
                self.last_late_nudge_time = now
                target_x = max(20.0, min(self.flight.screen_w - 120.0, cursor[0] + 45.0))
                target_y = max(float(self.flight.roost_y), min(self.flight.perch_y, cursor[1] - 40.0))
                self._start_flight(target_x, target_y, intended="hover")

    def _update_physics(self, now: float, dt: float = 0.016) -> None:
        if self.menu.is_open:
            return
        if self.animation.state == BatState.STONE_GARGOYLE or self.is_dragging or self.animation.state == BatState.PETTED or self._is_mouse_down:
            return

        if (
            (self.config.behavior_mode == "chase" or self.animation.state == BatState.MOTH_CHASE)
            and self.animation.state not in (
                BatState.WALL_CLING,
                BatState.ROOSTING,
                BatState.ROOST_LANDING,
                BatState.PERCHED,
                BatState.PERCH_LANDING,
                BatState.WINDOW_PERCH,
            )
        ):
            self._update_moth_chase(now, dt)
        elif self.animation.state == BatState.FLYING:
            x, y, vx, done = self.flight.sample_flight_position(now)
            self.current_x = x
            self.current_y = y
            self.animation.mirrored = (vx > 0)
            self.window_placement.move_to(round(x), round(y))

            if done:
                if self.intended_next_state == "roost":
                    self.current_y = self.flight.roost_y
                    self.window_placement.move_to(round(self.current_x), round(self.flight.roost_y))
                    self.animation.set_state(BatState.ROOST_LANDING)
                    self.state_enter_time = now
                    self.current_dwell_duration = self._pick_dwell_duration(BatState.ROOSTING)
                elif self.intended_next_state == "perch":
                    self.current_y = self.flight.perch_y
                    self.window_placement.move_to(round(self.current_x), round(self.flight.perch_y))
                    self.animation.set_state(BatState.PERCH_LANDING)
                    self.state_enter_time = now
                    self.current_dwell_duration = self._pick_dwell_duration(BatState.PERCHED)
                elif self.intended_next_state == "wall_cling":
                    self.animation.set_state(BatState.WALL_CLING)
                    self.state_enter_time = now
                    self.current_dwell_duration = self._pick_dwell_duration(BatState.WALL_CLING)
                    scaled_w = self.BASE_SIZE * self.config.scale
                    # Ensure claws touch the bezel: mirrored=True on right wall, False on left wall
                    if self.current_x >= (self.flight.screen_w / 2):
                        self.current_x = float(self.flight.screen_w - scaled_w)
                        self.animation.mirrored = True
                    else:
                        self.current_x = 0.0
                        self.animation.mirrored = False
                    self.window_placement.move_to(round(self.current_x), round(self.current_y))
                elif self.intended_next_state == "window_perch":
                    self.animation.set_state(BatState.WINDOW_PERCH)
                    self.state_enter_time = now
                    self.current_dwell_duration = self._pick_dwell_duration(BatState.WINDOW_PERCH)
                    win = get_hyprland_active_window()
                    if win:
                        tx, ty = self.flight.get_window_roost_pos(win)
                        self.current_x = tx
                        self.current_y = ty
                        self.window_placement.move_to(round(tx), round(ty))
                        self.last_active_window_address = win.get("address", "")
                else:
                    self.animation.set_state(BatState.HOVERING)
                    self.state_enter_time = now
                    if self.config.behavior_mode == "roam":
                        remaining = self.current_flight_duration - (now - self.flight_session_start)
                        if remaining > 0.4:
                            self._schedule_next_roam(delay=min(remaining, random.uniform(0.4, 1.2)))
                        else:
                            self._schedule_next_roam(delay=0.3)

        elif self.animation.state == BatState.HOVERING:
            bob_offset = 3.5 * math.sin((now - self.state_enter_time) * 3.5)
            y_bob = self.current_y + bob_offset
            self.window_placement.move_to(round(self.current_x), round(y_bob))

        elif self.animation.state == BatState.ROOST_LANDING:
            elapsed = now - self.state_enter_time
            swing_x = 10.0 * math.exp(-3.5 * elapsed) * math.sin(14.0 * elapsed)
            self.window_placement.move_to(round(self.current_x + swing_x), round(self.flight.roost_y))

        elif self.animation.state == BatState.PERCH_LANDING:
            elapsed = now - self.state_enter_time
            bounce_y = -3.0 * math.exp(-4.5 * elapsed) * math.sin(12.0 * elapsed)
            self.window_placement.move_to(round(self.current_x), round(self.flight.perch_y + bounce_y))

        elif self.animation.state in (BatState.ROOSTING, BatState.GROGGY_ROOST):
            sway_offset = 1.0 * math.sin((now - self.state_enter_time) * 2.0)
            self.window_placement.move_to(round(self.current_x), round(self.flight.roost_y + sway_offset))
            if self.config.behavior_mode == "roam" and (now - self.state_enter_time) > self.current_dwell_duration:
                self._wake_from_roost()

        elif self.animation.state == BatState.DROPPING:
            elapsed = now - self.state_enter_time
            if elapsed < 0.35:
                drop_dist = 420.0 * (elapsed ** 1.8)
                self.current_y = min(self.drop_start_y + 80.0, self.drop_start_y + drop_dist)
                self.window_placement.move_to(round(self.current_x), round(self.current_y))
            else:
                win = get_hyprland_active_window()
                if self.config.behavior_mode == "window" and win:
                    tx, ty = self.flight.get_window_roost_pos(win)
                    self._start_flight(tx, ty, intended="window_perch")
                else:
                    target_x, target_y, intended = self._pick_roam_target_for_session(win)
                    self._start_flight(target_x, target_y, intended=intended)

        elif self.animation.state == BatState.PERCHED:
            self.window_placement.move_to(round(self.current_x), round(self.flight.perch_y))
            if self.config.behavior_mode == "roam" and (now - self.state_enter_time) > self.current_dwell_duration:
                self._takeoff_from_perch()

        elif self.animation.state == BatState.WALL_CLING:
            scaled_w = self.BASE_SIZE * self.config.scale
            # Lock orientation to the wall edge: claws touch right bezel if on right side
            if self.current_x >= (self.flight.screen_w / 2):
                self.current_x = float(self.flight.screen_w - scaled_w)
                self.animation.mirrored = True
            else:
                self.current_x = 0.0
                self.animation.mirrored = False
            sway_offset = 0.8 * math.sin((now - self.state_enter_time) * 2.5)
            self.window_placement.move_to(round(self.current_x), round(self.current_y + sway_offset))
            if self.config.behavior_mode == "roam" and (now - self.state_enter_time) > self.current_dwell_duration:
                self._takeoff_from_wall()

        elif self.animation.state == BatState.WINDOW_PERCH:
            win = get_hyprland_active_window()
            if win and "at" in win and "size" in win:
                addr = win.get("address", "")
                dest_x, dest_y = self.flight.get_window_roost_pos(win)
                dx = dest_x - self.current_x
                dy = dest_y - self.current_y
                dist = math.hypot(dx, dy)

                time_settled = now - self.state_enter_time
                if (addr and addr != self.last_active_window_address) or dist > 180.0:
                    # Switch windows only if settled for at least 15s or window moved very far
                    if time_settled > 15.0 or dist > 260.0:
                        self.last_active_window_address = addr
                        self._start_flight(dest_x, dest_y, intended="window_perch")
                        return

                # Smoothly hitch along as user moves/resizes window
                self.current_x += dx * min(1.0, 12.0 * dt)
                self.current_y += dy * min(1.0, 12.0 * dt)
                sway = 0.8 * math.sin((now - self.state_enter_time) * 2.0)
                self.window_placement.move_to(round(self.current_x), round(self.current_y + sway))
            else:
                if self.config.behavior_mode == "window":
                    self.animation.set_state(BatState.HOVERING)
                else:
                    self._wake_from_roost()
                return

            if self.config.behavior_mode == "roam" and (now - self.state_enter_time) > self.current_dwell_duration:
                self._wake_from_roost()

        elif self.animation.state == BatState.BLIND_ROAM:
            speed = 90.0 * dt
            scaled_w = self.BASE_SIZE * self.config.scale
            if not self.animation.mirrored:
                self.current_x -= speed
                if self.current_x <= 15:
                    self.current_x = 15
                    self.animation.mirrored = True
            else:
                self.current_x += speed
                if self.current_x >= self.flight.screen_w - scaled_w - 15:
                    self.current_x = self.flight.screen_w - scaled_w - 15
                    self.animation.mirrored = False
            bob = 2.5 * math.sin((now - self.state_enter_time) * 3.5)
            self.window_placement.move_to(round(self.current_x), round(self.current_y + bob))

        elif self.animation.state == BatState.STONE_GARGOYLE:
            pass

        # Update particles
        alive_particles = []
        for p in self.particles:
            if p.is_alive:
                p.x += p.vx * dt
                p.y += p.vy * dt
                alive_particles.append(p)
        self.particles = alive_particles

    def _draw(self, area: Gtk.DrawingArea, context: cairo.Context, width: int, height: int) -> None:
        context.set_operator(cairo.OPERATOR_SOURCE)
        context.set_source_rgba(0, 0, 0, 0)
        context.paint()

        context.set_operator(cairo.OPERATOR_OVER)
        scale = float(self.config.scale)
        now = time.monotonic()

        theme = self.palette.get_theme(self.config.theme)
        frame_name = self.animation.current_frame_name
        self._last_rendered_frame = frame_name
        self._last_rendered_mirrored = self.animation.mirrored
        surface = self.sprites.get_surface(
            frame_name, theme, mirrored=self.animation.mirrored
        )

        if surface is not None:
            context.save()
            context.scale(scale, scale)
            context.set_source_surface(surface, 0, 0)
            pattern = context.get_source()
            pattern.set_filter(cairo.FILTER_NEAREST)
            context.paint()
            context.restore()

        # Render active particles
        for p in self.particles:
            alpha = max(0.0, 1.0 - (now - p.born) / p.duration)
            if p.is_text:
                context.save()
                r, g, b, _ = p.rgba if p.rgba else (0.49, 0.64, 0.46, 1.0)
                context.set_source_rgba(r, g, b, alpha)
                context.select_font_face("Serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                context.set_font_size(9.0 * scale)
                context.move_to(p.x * scale, p.y * scale)
                context.show_text(p.name)
                context.restore()
            elif p.name == "dust":
                context.save()
                context.set_source_rgba(0.7, 0.7, 0.72, alpha * 0.8)
                context.arc(p.x * scale, p.y * scale, 2.5 * scale, 0, 2 * math.pi)
                context.fill()
                context.restore()
            else:
                p_surf = self.sprites.get_surface(p.name, theme)
                if p_surf is not None:
                    context.save()
                    context.scale(scale, scale)
                    context.set_source_surface(p_surf, p.x, p.y)
                    pattern = context.get_source()
                    pattern.set_filter(cairo.FILTER_NEAREST)
                    context.paint()
                    context.restore()
