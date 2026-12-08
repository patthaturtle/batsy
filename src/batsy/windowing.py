"""Wayland layer-shell window placement and Hyprland cursor tracking."""

from __future__ import annotations

import logging
import os
import socket
from typing import Tuple

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell
except (ImportError, ValueError):
    Gtk4LayerShell = None

_LOGGER = logging.getLogger(__name__)


def get_hyprland_cursor_position() -> Tuple[int, int] | None:
    """Query Hyprland socket for exact root pointer coordinates."""
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        return None
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    sock_path = f"{runtime_dir}/hypr/{sig}/.socket.sock"
    if not os.path.exists(sock_path):
        return None

    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.04)
        s.connect(sock_path)
        s.sendall(b"cursorpos")
        resp = s.recv(64).decode("utf-8", errors="ignore").strip()
        s.close()
        parts = resp.split(",")
        if len(parts) == 2:
            return (int(parts[0].strip()), int(parts[1].strip()))
    except Exception:
        pass
    return None


class WindowPlacement:
    """Manages Batsy's position on the screen via gtk4-layer-shell."""

    EDGE_PADDING_PX = 8
    BOTTOM_PADDING_PX = 12

    def __init__(self, window: Gtk.Window, initial_x: int = 500, initial_y: int = 150) -> None:
        self.window = window
        self.x = initial_x
        self.y = initial_y
        self.layer_shell_enabled = False
        self._screen_insets = self._query_hyprland_insets()
        self._init_layer_shell()

    def _query_hyprland_insets(self) -> Tuple[int, int, int, int]:
        """Query Hyprland monitor reserved areas (left, top, right, bottom)."""
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
        if sig:
            try:
                import json
                import subprocess

                res = subprocess.run(
                    ["hyprctl", "monitors", "-j"],
                    capture_output=True,
                    text=True,
                    timeout=0.1,
                )
                if res.returncode == 0:
                    mons = json.loads(res.stdout)
                    if mons:
                        r = mons[0].get("reserved", [0, 39, 0, 0])
                        return (int(r[0]), int(r[1]), int(r[2]), int(r[3]))
            except Exception as err:
                _LOGGER.debug("Could not query hyprctl monitor insets: %s", err)
        return (0, 0, 0, 0)

    def get_screen_insets(self) -> Tuple[int, int, int, int]:
        """Return (left, top, right, bottom) reserved insets."""
        return self._screen_insets

    def _init_layer_shell(self) -> bool:
        if Gtk4LayerShell is None or not Gtk4LayerShell.is_supported():
            _LOGGER.info("Gtk4LayerShell not available or not supported; running standard window")
            return False

        try:
            Gtk4LayerShell.init_for_window(self.window)
            Gtk4LayerShell.set_namespace(self.window, "batsy")
            Gtk4LayerShell.set_layer(self.window, Gtk4LayerShell.Layer.OVERLAY)
            Gtk4LayerShell.set_keyboard_mode(self.window, Gtk4LayerShell.KeyboardMode.NONE)
            Gtk4LayerShell.set_exclusive_zone(self.window, -1)
            Gtk4LayerShell.set_anchor(self.window, Gtk4LayerShell.Edge.LEFT, True)
            Gtk4LayerShell.set_anchor(self.window, Gtk4LayerShell.Edge.TOP, True)
            self.layer_shell_enabled = True
            self.move_to(self.x, self.y)
            return True
        except Exception as err:
            _LOGGER.warning("Could not initialize Gtk4LayerShell: %s", err)
            return False

    def set_keyboard_interactive(self, interactive: bool) -> None:
        """Dynamically toggle keyboard focus mode on demand for popover text entries."""
        if self.layer_shell_enabled and Gtk4LayerShell is not None:
            try:
                mode = Gtk4LayerShell.KeyboardMode.ON_DEMAND if interactive else Gtk4LayerShell.KeyboardMode.NONE
                Gtk4LayerShell.set_keyboard_mode(self.window, mode)
            except Exception as err:
                _LOGGER.debug("Could not set keyboard mode: %s", err)

    def get_screen_bounds(self) -> Tuple[int, int]:
        """Return (width, height) of current display monitor."""
        display = self.window.get_display()
        monitors = display.get_monitors()
        if monitors.get_n_items() > 0:
            mon = monitors.get_item(0)
            geom = mon.get_geometry()
            return (geom.width, geom.height)
        return (1920, 1080)

    def move_to(self, x: int, y: int) -> None:
        rx = round(x)
        ry = round(y)
        if rx == self.x and ry == self.y:
            return
        self.x = rx
        self.y = ry
        if self.layer_shell_enabled and Gtk4LayerShell is not None:
            Gtk4LayerShell.set_margin(self.window, Gtk4LayerShell.Edge.LEFT, rx)
            Gtk4LayerShell.set_margin(self.window, Gtk4LayerShell.Edge.TOP, ry)
