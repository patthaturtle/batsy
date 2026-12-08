"""Animation controller and state machine definitions for Batsy."""

from __future__ import annotations

from enum import Enum, auto
import time


class BatState(Enum):
    FLYING = auto()
    HOVERING = auto()
    ROOST_LANDING = auto()
    ROOSTING = auto()
    DROPPING = auto()
    PERCH_LANDING = auto()
    PERCHED = auto()
    DRAGGED = auto()
    PETTED = auto()
    STONE_GARGOYLE = auto()
    MOTH_CHASE = auto()
    BLIND_ROAM = auto()
    GROGGY_ROOST = auto()
    WALL_CLING = auto()
    WINDOW_PERCH = auto()


class AnimationController:
    """Manages playback of sprite frames, timings, and state transitions."""

    def __init__(self) -> None:
        self.state: BatState = BatState.FLYING
        self.mirrored: bool = False
        self._current_frame_name: str = "fly_0"
        self._frame_index: int = 0
        self._last_frame_time: float = time.monotonic()
        self._state_enter_time: float = time.monotonic()
        self.is_peeking: bool = False

    def set_state(self, new_state: BatState) -> None:
        if self.state == new_state:
            return
        self.state = new_state
        self._frame_index = 0
        self._last_frame_time = time.monotonic()
        self._state_enter_time = time.monotonic()
        self.is_peeking = False

    @property
    def current_frame_name(self) -> str:
        return self._current_frame_name

    def tick(self, now: float | None = None) -> str:
        """Advance animation based on elapsed time and return current frame name."""
        if now is None:
            now = time.monotonic()

        dt = now - self._last_frame_time
        elapsed = now - self._state_enter_time

        if self.state in (BatState.FLYING, BatState.HOVERING):
            interval = 0.050 if self.state == BatState.FLYING else 0.080
            if dt >= interval:
                steps = int(dt // interval)
                self._frame_index = (self._frame_index + steps) % 8
                self._last_frame_time = now
            self._current_frame_name = f"fly_{self._frame_index}"

        elif self.state == BatState.ROOST_LANDING:
            # Landing sequence: catch ceiling -> fold wings -> wrap cloak
            if elapsed < 0.22:
                self._current_frame_name = "hang_open"
            elif elapsed < 0.45:
                self._current_frame_name = "hang_fold"
            elif elapsed < 0.70:
                self._current_frame_name = "hang_sleep_1"
            else:
                self.set_state(BatState.ROOSTING)
                self._current_frame_name = "hang_sleep_1"

        elif self.state == BatState.ROOSTING:
            if self.is_peeking:
                self._current_frame_name = "hang_peek"
            else:
                # Active sleep: 2-frame breathing + periodic ear twitch
                cycle = elapsed % 6.0
                if 4.8 <= cycle <= 5.05:
                    self._current_frame_name = "hang_twitch"
                elif 2.8 <= (elapsed % 3.0) <= 3.0:
                    self._current_frame_name = "hang_sleep_2"  # breathing chest rise
                else:
                    self._current_frame_name = "hang_sleep_1"

        elif self.state == BatState.DROPPING:
            # Wake up sequence: eyes open -> wings unfold -> gravity drop
            if elapsed < 0.12:
                self._current_frame_name = "hang_peek"
            elif elapsed < 0.24:
                self._current_frame_name = "hang_fold"
            elif elapsed < 0.36:
                self._current_frame_name = "hang_open"
            else:
                self._current_frame_name = "fly_4"

        elif self.state == BatState.PERCH_LANDING:
            # Touchdown -> fold wings -> settle
            if elapsed < 0.20:
                self._current_frame_name = "perch_land"
            elif elapsed < 0.42:
                self._current_frame_name = "perch_fold"
            elif elapsed < 0.65:
                self._current_frame_name = "perch_idle_1"
            else:
                self.set_state(BatState.PERCHED)
                self._current_frame_name = "perch_idle_1"

        elif self.state == BatState.PERCHED:
            # Rich living idle loop on ledge:
            # Breathing + blinking + looking left/right + wing shuffle
            cycle = elapsed % 10.0
            if 3.4 <= cycle <= 3.6:
                # Blink
                self._current_frame_name = "perch_blink"
            elif 4.5 <= cycle <= 5.3:
                # Look left
                self._current_frame_name = "perch_look_l"
            elif 7.0 <= cycle <= 7.8:
                # Look right
                self._current_frame_name = "perch_look_r"
            elif 8.8 <= cycle <= 9.2:
                # Wing ruffle / shuffle
                self._current_frame_name = "perch_shuffle"
            elif 1.2 <= (elapsed % 2.5) <= 2.0:
                # Breathing chest expansion
                self._current_frame_name = "perch_idle_2"
            else:
                self._current_frame_name = "perch_idle_1"

        elif self.state == BatState.DRAGGED:
            cycle = int((now * 15) % 2)
            self._current_frame_name = "drag" if cycle == 0 else "fly_2"

        elif self.state == BatState.PETTED:
            self._current_frame_name = "happy_pet"

        elif self.state == BatState.STONE_GARGOYLE:
            self._current_frame_name = "gargoyle_stone"

        elif self.state == BatState.MOTH_CHASE:
            interval = 0.035
            if dt >= interval:
                steps = int(dt // interval)
                self._frame_index = (self._frame_index + steps) % 8
                self._last_frame_time = now
            self._current_frame_name = f"fly_{self._frame_index}"

        elif self.state == BatState.BLIND_ROAM:
            self._current_frame_name = "blind_roam"

        elif self.state == BatState.GROGGY_ROOST:
            self._current_frame_name = "groggy_roost"

        elif self.state == BatState.WALL_CLING:
            self._current_frame_name = "wall_cling"

        elif self.state == BatState.WINDOW_PERCH:
            # Upside down on active window top edge: roosting sleep, gentle breathing, ear twitch, peek
            if self.is_peeking:
                self._current_frame_name = "hang_peek"
            else:
                cycle = elapsed % 6.0
                if 4.8 <= cycle <= 5.05:
                    self._current_frame_name = "hang_twitch"
                elif 2.8 <= (elapsed % 3.0) <= 3.0:
                    self._current_frame_name = "hang_sleep_2"  # breathing chest rise
                else:
                    self._current_frame_name = "hang_sleep_1"

        return self._current_frame_name
