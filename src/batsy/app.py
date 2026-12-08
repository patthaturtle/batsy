"""GTK Application lifecycle, transparent styling, and signal management for Batsy."""

from __future__ import annotations

import logging
import signal
import sys

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from batsy import __version__
from batsy.companion import BatCompanion
from batsy.config import BatConfig
from batsy.windowing import WindowPlacement, get_hyprland_cursor_position

_LOGGER = logging.getLogger(__name__)

BEHAVIOR_MODES: dict[str, str] = {
    "roam": "Free roam between taskbar islands, windows, and desktop perches",
    "window": "Roost on top of the currently focused application window",
    "roost": "Hang upside down on the top taskbar islands",
    "perch": "Perch along the bottom dock / screen edge",
    "chase": "Playfully flutter around and chase the mouse cursor",
    "stay": "Stay put and hover in place at current location",
}

HELP_TEXT: str = """Usage: batsy [OPTION...]

Batsy Desktop Companion - Rustic Cavern Desktop Pet

Options:
  --mode [MODE]     Switch Batsy to MODE, or list all available modes if none specified
  --next-mode       Cycle to the next behavior mode
  --menu            Open Batsy's rustic context menu at the mouse cursor
  --pet             Pet Batsy (trigger heart animations)
  --quit            Gracefully shut down the running Batsy companion
  -v, --version     Show Batsy version
  -h, --help        Show this help message

Available modes for --mode:
  • roam    - Free roam across taskbar islands, windows, and desktop perches
  • window  - Roost on top of the active application window
  • roost   - Hang upside down on top taskbar islands
  • perch   - Perch along the bottom screen edge
  • chase   - Flutter around and playfully chase the mouse cursor
  • stay    - Stay put and hover in place
"""


class BatApplication(Gtk.Application):
    """Main desktop companion application."""

    def __init__(self) -> None:
        super().__init__(
            application_id="io.github.patthaturtle.Batsy",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.window: Gtk.ApplicationWindow | None = None
        self.companion: BatCompanion | None = None
        self.config: BatConfig = BatConfig.load()

    def do_activate(self) -> None:
        if self.window is not None:
            self.window.present()
            return

        # Create transparent GTK window
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title("Batsy")
        self.window.set_decorated(False)
        self.window.set_resizable(False)
        self.window.set_focusable(False)
        scaled_size = 64 * self.config.scale
        self.window.set_default_size(scaled_size, scaled_size)

        # Load transparent CSS styling
        css_provider = Gtk.CssProvider()
        css_provider.load_from_data(b"window, .background { background-color: transparent; }")
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        # Initialize layer-shell placement
        placement = WindowPlacement(self.window, initial_x=self.config.x, initial_y=self.config.y)

        # Initialize companion widget
        self.companion = BatCompanion(self.config, placement)
        self.window.set_child(self.companion)

        # Present window
        self.window.present()

        # Connect clean Unix signals
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._on_signal_exit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._on_signal_exit)

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        raw_args = command_line.get_arguments()
        args = raw_args[1:] if len(raw_args) > 1 else []

        # Check for help
        if "-h" in args or "--help" in args:
            command_line.print_literal(HELP_TEXT)
            return 0

        # Check for version
        if "-v" in args or "--version" in args:
            command_line.print_literal(f"Batsy {__version__}\n")
            return 0

        # Check for --quit
        if "--quit" in args:
            self.quit()
            command_line.print_literal("Batsy companion stopped.\n")
            return 0

        # Check for --mode / -m
        has_mode_flag = False
        mode_val: str | None = None
        for i, a in enumerate(args):
            if a in ("--mode", "-m"):
                has_mode_flag = True
                if i + 1 < len(args) and not args[i + 1].startswith("-"):
                    mode_val = args[i + 1].lower()
                break
            elif a.startswith("--mode="):
                has_mode_flag = True
                parts = a.split("=", 1)
                if len(parts) > 1 and parts[1].strip():
                    mode_val = parts[1].strip().lower()
                break

        if has_mode_flag:
            if not mode_val:
                # User ran 'batsy --mode' with no argument -> list all available modes!
                curr_mode = (
                    self.companion.config.behavior_mode
                    if self.companion
                    else self.config.behavior_mode
                )
                lines = [
                    f"Current mode: {curr_mode}",
                    "",
                    "Available Batsy behavior modes:",
                ]
                for m, desc in BEHAVIOR_MODES.items():
                    bullet = "▶" if m == curr_mode else "•"
                    lines.append(f"  {bullet} {m:<8} - {desc}")
                lines.append("")
                lines.append("To switch mode, run: batsy --mode <name>")
                lines.append("Example: batsy --mode roam")
                command_line.print_literal("\n".join(lines) + "\n")
                return 0
            else:
                if mode_val not in BEHAVIOR_MODES:
                    command_line.printerr_literal(
                        f"Error: Unknown mode '{mode_val}'.\nAvailable modes: {', '.join(BEHAVIOR_MODES.keys())}\n"
                    )
                    return 1
                if self.window is None and self.get_is_registered():
                    self.activate()
                if self.companion:
                    self.companion.set_behavior_mode(mode_val)
                else:
                    self.config.behavior_mode = mode_val
                    self.config.save()
                command_line.print_literal(f"Batsy behavior mode set to: {mode_val}\n")
                return 0

        # Check for --next-mode
        if "--next-mode" in args:
            if self.window is None and self.get_is_registered():
                self.activate()
            modes = list(BEHAVIOR_MODES.keys())
            curr_mode = (
                self.companion.config.behavior_mode
                if self.companion
                else self.config.behavior_mode
            )
            next_idx = (modes.index(curr_mode) + 1) % len(modes) if curr_mode in modes else 0
            next_m = modes[next_idx]
            if self.companion:
                self.companion.set_behavior_mode(next_m)
            else:
                self.config.behavior_mode = next_m
                self.config.save()
            command_line.print_literal(f"Batsy mode cycled to: {next_m} ({BEHAVIOR_MODES[next_m]})\n")
            return 0

        # Check for --menu
        if "--menu" in args:
            cursor = get_hyprland_cursor_position()
            if self.companion:
                if cursor is not None:
                    self.companion.menu.popup_at(cursor[0], cursor[1])
                else:
                    self.companion.menu.popup_at(self.companion.current_x, self.companion.current_y)
                command_line.print_literal("Batsy menu opened at cursor.\n")
            return 0

        # Check for --pet
        if "--pet" in args:
            if self.companion:
                self.companion.trigger_action("pet")
                command_line.print_literal("Petted Batsy! 🦇♥\n")
            return 0

        # If already running and no args (or unhandled flags), open menu at cursor
        if self.window is not None:
            cursor = get_hyprland_cursor_position()
            if self.companion:
                if cursor is not None:
                    self.companion.menu.popup_at(cursor[0], cursor[1])
                else:
                    self.companion.menu.popup_at(self.companion.current_x, self.companion.current_y)
            command_line.print_literal("Batsy is already running. Opened menu at cursor.\n")
            return 0

        # First instance launching with no command line actions -> create GUI
        if self.get_is_registered():
            self.activate()
        return 0

    def _on_signal_exit(self) -> bool:
        _LOGGER.info("Exit signal received. Quitting Batsy.")
        self.quit()
        return GLib.SOURCE_REMOVE


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    app = BatApplication()
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
