"""Right-click context popover menu for Batsy companion with rustic cavern styling and options panel."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from batsy import __version__
from batsy.config import BatConfig
from batsy.palette import PaletteManager, build_menu_css, ensure_menu_css
from batsy.updater import (
    UpdateApplyResult,
    UpdateCheckResult,
    apply_update_async,
    check_latest_release_async,
    schedule_restart,
)


def _ensure_menu_css(palette_mgr: PaletteManager | None = None) -> None:
    ensure_menu_css(palette_mgr)


class CompanionMenu:
    """Rustic cavern and moss-styled GTK4 popover context menu for Batsy companion."""

    HOURS = [20, 21, 22, 23, 0, 1, 2, 3, 4]
    DWELL_TIMES = [15, 30, 45, 60, 90, 120, 180, 300]
    FLIGHT_TIMES = [5, 10, 15, 30, 45, 60, 90, 120]
    FLUTTER_TIMES = [0, 3, 5, 8, 10, 15, 20, 30]

    def __init__(
        self,
        parent_widget: Gtk.Widget,
        on_change_mode: Callable[[str], None],
        on_change_scale: Callable[[int], None],
        on_change_theme: Callable[[str], None],
        on_action: Callable[[str], None],
        on_quit: Callable[[], None],
        get_active_state: Optional[Callable[[], dict]] = None,
        config: Optional[BatConfig] = None,
        on_update_setting: Optional[Callable[[str, Any], None]] = None,
        on_preview_sentry: Optional[Callable[[str], None]] = None,
        kde_sensor: Optional[Any] = None,
        on_open_reply: Optional[Callable[[dict], None]] = None,
        palette_mgr: Optional[PaletteManager] = None,
    ) -> None:
        self.palette_mgr = palette_mgr or PaletteManager()
        self.palette_mgr.ensure_menu_css()

        self.get_active_state = get_active_state
        self._on_quit = on_quit
        self.config = config
        self.on_update_setting = on_update_setting
        self.on_preview_sentry = on_preview_sentry
        self.kde_sensor = kde_sensor
        self.on_open_reply = on_open_reply
        self._is_syncing = False
        self._preview_buttons: Dict[str, Gtk.Button] = {}
        self.preview_inbox_btn: Optional[Gtk.Button] = None
        self.preview_clear_btn: Optional[Gtk.Button] = None

        self.popover = Gtk.Popover()
        self.popover.set_parent(parent_widget)
        self.popover.set_has_arrow(True)
        self.popover.add_css_class("batsy-popover")
        self._is_open = False
        self.popover.connect("closed", self._on_popover_closed)

        # Container stack for smooth transition between Main menu and Options
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(200)

        # -------------------------------------------------------------
        # PAGE 1: MAIN SANCTUARY CONTROLS
        # -------------------------------------------------------------
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        main_box.set_size_request(205, -1)

        # Header (Clean Ryoku typography, settings button)
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_lbl = Gtk.Label(
            label="BATSY",
            xalign=0,
            hexpand=True,
        )
        title_lbl.add_css_class("batsy-header")
        header_box.append(title_lbl)

        gear_btn = Gtk.Button(label="Settings")
        gear_btn.add_css_class("batsy-back-btn")
        gear_btn.connect("clicked", lambda _: self.stack.set_visible_child_name("options"))
        header_box.append(gear_btn)

        main_box.append(header_box)
        main_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Behavior Section
        main_box.append(self._create_section_label("BEHAVIOR"))
        mode_grid = Gtk.Grid(column_spacing=4, row_spacing=4, hexpand=True)
        self._mode_buttons: Dict[str, Gtk.Button] = {}
        modes = [
            ("roam", "Roam", 0, 0, 1, 1),
            ("window", "Window", 1, 0, 1, 1),
            ("roost", "Roost", 0, 1, 1, 1),
            ("perch", "Perch", 1, 1, 1, 1),
            ("chase", "Chase", 0, 2, 1, 1),
            ("stay", "Stay Put", 1, 2, 1, 1),
        ]
        for mode_key, label, col, row, width, height in modes:
            btn = Gtk.Button(label=label, hexpand=True)
            btn.add_css_class("batsy-btn")
            btn.connect("clicked", lambda _, m=mode_key: self._on_mode_clicked(m, on_change_mode))
            mode_grid.attach(btn, col, row, width, height)
            self._mode_buttons[mode_key] = btn
        main_box.append(mode_grid)

        # Scale Section
        main_box.append(self._create_section_label("SCALE"))
        scale_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, hexpand=True)
        self._scale_buttons: Dict[int, Gtk.Button] = {}
        for scale_val in (1, 2, 3, 4):
            btn = Gtk.Button(label=f"{scale_val}x", hexpand=True)
            btn.add_css_class("batsy-btn")
            btn.connect("clicked", lambda _, s=scale_val: self._on_scale_clicked(s, on_change_scale))
            scale_box.append(btn)
            self._scale_buttons[scale_val] = btn
        main_box.append(scale_box)

        # Theme Section
        main_box.append(self._create_section_label("THEME"))
        theme_grid = Gtk.Grid(column_spacing=4, row_spacing=4, hexpand=True)
        self._theme_buttons: Dict[str, Gtk.Button] = {}
        themes = [
            ("wallpaper", "Wallpaper", 0, 0),
            ("classic", "Classic", 1, 0),
            ("vampire", "Vampire", 0, 1),
            ("ghost", "Ghost", 1, 1),
        ]
        for theme_key, label, col, row in themes:
            btn = Gtk.Button(label=label, hexpand=True)
            btn.add_css_class("batsy-btn")
            btn.connect("clicked", lambda _, t=theme_key: self._on_theme_clicked(t, on_change_theme))
            theme_grid.attach(btn, col, row, 1, 1)
            self._theme_buttons[theme_key] = btn
        main_box.append(theme_grid)

        main_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Phone Companion Section
        self.phone_section_label = self._create_section_label("KDE CONNECT / PHONE")
        main_box.append(self.phone_section_label)
        self.phone_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        # Toggle row right on the main menu
        phone_toggle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toggle_lbl = Gtk.Label(label="KDE Connect", xalign=0, hexpand=True)
        toggle_lbl.add_css_class("batsy-row-label")
        phone_toggle_row.append(toggle_lbl)

        self.main_phone_switch = Gtk.Switch()
        self.main_phone_switch.set_valign(Gtk.Align.CENTER)
        self.main_phone_switch.set_active(getattr(self.config, "phone_sentry", True) if self.config else True)
        self.main_phone_switch.connect("state-set", lambda _sw, st: self._on_toggle("phone_sentry", st))
        phone_toggle_row.append(self.main_phone_switch)
        self.phone_box.append(phone_toggle_row)

        # Retractable container for status, action buttons, and messages
        self.phone_revealer = Gtk.Revealer()
        self.phone_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.phone_revealer.set_transition_duration(250)

        self.phone_content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.phone_content_box.set_margin_top(2)

        self.phone_status_lbl = Gtk.Label(label="Phone: Checking...", xalign=0)
        self.phone_status_lbl.set_use_markup(True)
        self.phone_status_lbl.add_css_class("batsy-row-label")
        self.phone_content_box.append(self.phone_status_lbl)

        self.phone_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        ring_btn = Gtk.Button(label="Ring Phone", hexpand=True)
        ring_btn.add_css_class("batsy-btn")
        ring_btn.connect("clicked", lambda _: self._on_ring_phone_clicked())
        self.phone_btn_box.append(ring_btn)

        clip_btn = Gtk.Button(label="Send Clip", hexpand=True)
        clip_btn.add_css_class("batsy-btn")
        clip_btn.connect("clicked", lambda _: self._on_send_clipboard_clicked())
        self.phone_btn_box.append(clip_btn)

        self.phone_content_box.append(self.phone_btn_box)

        # Recent messages preview
        self.inbox_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.phone_content_box.append(self.inbox_box)

        self.phone_revealer.set_child(self.phone_content_box)
        phone_enabled = getattr(self.config, "phone_sentry", True) if self.config else True
        self.phone_revealer.set_reveal_child(phone_enabled)
        self.phone_box.append(self.phone_revealer)

        main_box.append(self.phone_box)
        self.phone_separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        main_box.append(self.phone_separator)

        # Bottom Bar: Settings and Close buttons
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        opts_btn = Gtk.Button(label="Settings", hexpand=True)
        opts_btn.add_css_class("batsy-btn")
        opts_btn.connect("clicked", lambda _: self.stack.set_visible_child_name("options"))
        bottom_box.append(opts_btn)

        quit_btn = Gtk.Button(label="Close", hexpand=True)
        quit_btn.add_css_class("batsy-btn-danger")
        quit_btn.connect("clicked", lambda _: on_quit())
        bottom_box.append(quit_btn)

        main_box.append(bottom_box)
        self.stack.add_named(main_box, "main")

        # -------------------------------------------------------------
        # PAGE 2: SANCTUARY SETTINGS & FEATURE TOGGLES
        # -------------------------------------------------------------
        opts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        opts_box.set_size_request(260, -1)

        # Options Header with Back Button
        opts_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        back_btn = Gtk.Button(label="Back")
        back_btn.add_css_class("batsy-back-btn")
        back_btn.connect("clicked", lambda _: self.stack.set_visible_child_name("main"))
        opts_header.append(back_btn)

        opts_title = Gtk.Label(
            label="SETTINGS",
            xalign=0,
            hexpand=True,
        )
        opts_title.add_css_class("batsy-header")
        opts_header.append(opts_title)

        opts_box.append(opts_header)
        opts_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Wrap-up Reminder Section
        opts_box.append(self._create_section_label("WRAP-UP REMINDER"))

        wrap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        wrap_row.add_css_class("batsy-setting-row")
        wrap_lbl = Gtk.Label(label="Remind at Cursor", xalign=0, hexpand=True)
        wrap_lbl.add_css_class("batsy-row-label")
        wrap_row.append(wrap_lbl)

        self.wrap_switch = Gtk.Switch()
        self.wrap_switch.set_valign(Gtk.Align.CENTER)
        self.wrap_switch.set_active(self.config.wrap_up_enabled if self.config else True)
        self.wrap_switch.connect("state-set", lambda sw, st: self._on_toggle("wrap_up_enabled", st))
        wrap_row.append(self.wrap_switch)
        opts_box.append(wrap_row)

        hour_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        hour_row.add_css_class("batsy-setting-row")
        hour_lbl = Gtk.Label(label="Bedtime Hour", xalign=0, hexpand=True)
        hour_lbl.add_css_class("batsy-row-label")
        hour_row.append(hour_lbl)

        step_prev = Gtk.Button(label="–")
        step_prev.add_css_class("batsy-stepper-btn")
        step_prev.connect("clicked", lambda _: self._step_hour(-1))
        hour_row.append(step_prev)

        initial_hour = self.config.wrap_up_hour if self.config else 1
        self.hour_val_lbl = Gtk.Label(label=self._format_hour(initial_hour))
        self.hour_val_lbl.add_css_class("batsy-stepper-val")
        hour_row.append(self.hour_val_lbl)

        step_next = Gtk.Button(label="+")
        step_next.add_css_class("batsy-stepper-btn")
        step_next.connect("clicked", lambda _: self._step_hour(1))
        hour_row.append(step_next)

        opts_box.append(hour_row)
        opts_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Roaming & Flight Timings Section
        opts_box.append(self._create_section_label("ROAMING & TIMINGS"))

        # 1. Perch / Roost Duration
        dwell_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        dwell_row.add_css_class("batsy-setting-row")
        dwell_lbl = Gtk.Label(label="Perch Duration", xalign=0, hexpand=True)
        dwell_lbl.add_css_class("batsy-row-label")
        dwell_row.append(dwell_lbl)

        step_dwell_prev = Gtk.Button(label="–")
        step_dwell_prev.add_css_class("batsy-stepper-btn")
        step_dwell_prev.connect("clicked", lambda _: self._step_dwell(-1))
        dwell_row.append(step_dwell_prev)

        initial_dwell = getattr(self.config, "roam_dwell_seconds", 60) if self.config else 60
        self.dwell_val_lbl = Gtk.Label(label=self._format_dwell(initial_dwell))
        self.dwell_val_lbl.add_css_class("batsy-stepper-val")
        dwell_row.append(self.dwell_val_lbl)

        step_dwell_next = Gtk.Button(label="+")
        step_dwell_next.add_css_class("batsy-stepper-btn")
        step_dwell_next.connect("clicked", lambda _: self._step_dwell(1))
        dwell_row.append(step_dwell_next)
        opts_box.append(dwell_row)

        # 2. Flight Duration (how long he flies around before next perch)
        flight_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        flight_row.add_css_class("batsy-setting-row")
        flight_lbl = Gtk.Label(label="Flight Duration", xalign=0, hexpand=True)
        flight_lbl.add_css_class("batsy-row-label")
        flight_row.append(flight_lbl)

        step_flight_prev = Gtk.Button(label="–")
        step_flight_prev.add_css_class("batsy-stepper-btn")
        step_flight_prev.connect("clicked", lambda _: self._step_flight(-1))
        flight_row.append(step_flight_prev)

        initial_flight = getattr(self.config, "roam_flight_seconds", 15) if self.config else 15
        self.flight_val_lbl = Gtk.Label(label=self._format_dwell(initial_flight))
        self.flight_val_lbl.add_css_class("batsy-stepper-val")
        flight_row.append(self.flight_val_lbl)

        step_flight_next = Gtk.Button(label="+")
        step_flight_next.add_css_class("batsy-stepper-btn")
        step_flight_next.connect("clicked", lambda _: self._step_flight(1))
        flight_row.append(step_flight_next)
        opts_box.append(flight_row)

        # 3. Moth Chase Duration (0 = Off, otherwise how long he flutters around cursor)
        flutter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        flutter_row.add_css_class("batsy-setting-row")
        flutter_lbl = Gtk.Label(label="Moth Chase", xalign=0, hexpand=True)
        flutter_lbl.add_css_class("batsy-row-label")
        flutter_row.append(flutter_lbl)

        step_flutter_prev = Gtk.Button(label="–")
        step_flutter_prev.add_css_class("batsy-stepper-btn")
        step_flutter_prev.connect("clicked", lambda _: self._step_flutter(-1))
        flutter_row.append(step_flutter_prev)

        initial_flutter = getattr(self.config, "moth_chase_duration_seconds", 5) if self.config else 5
        self.flutter_val_lbl = Gtk.Label(label=self._format_flutter(initial_flutter))
        self.flutter_val_lbl.add_css_class("batsy-stepper-val")
        flutter_row.append(self.flutter_val_lbl)

        step_flutter_next = Gtk.Button(label="+")
        step_flutter_next.add_css_class("batsy-stepper-btn")
        step_flutter_next.connect("clicked", lambda _: self._step_flutter(1))
        flutter_row.append(step_flutter_next)
        opts_box.append(flutter_row)

        opts_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Sentries & Behavior Toggles
        opts_box.append(self._create_section_label("DESKTOP SENTRIES"))

        self._toggles: Dict[str, Gtk.Switch] = {}
        self._preview_buttons: Dict[str, Gtk.Button] = {}
        sentry_items = [
            ("phone_sentry", "KDE Connect Support"),
            ("lock_gargoyle", "Hyperlock Statue"),
            ("window_roosting", "Roost on Windows"),
        ]
        for key, text in sentry_items:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.add_css_class("batsy-setting-row")
            lbl = Gtk.Label(label=text, xalign=0, hexpand=True)
            lbl.add_css_class("batsy-row-label")
            row.append(lbl)

            prev_btn = Gtk.Button(label="Preview")
            prev_btn.add_css_class("batsy-preview-btn")
            prev_btn.set_valign(Gtk.Align.CENTER)
            prev_btn.set_tooltip_text(f"Preview {text}")
            prev_btn.connect("clicked", lambda _, k=key: self._on_preview_clicked(k))
            row.append(prev_btn)
            self._preview_buttons[key] = prev_btn

            sw = Gtk.Switch()
            sw.set_valign(Gtk.Align.CENTER)
            sw.set_active(getattr(self.config, key, True) if self.config else True)
            sw.connect("state-set", lambda _sw, st, k=key: self._on_toggle(k, st))
            row.append(sw)
            self._toggles[key] = sw
            opts_box.append(row)

        opts_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Updates Section
        opts_box.append(self._create_section_label("UPDATES"))

        update_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        update_row.add_css_class("batsy-setting-row")
        self.update_status_lbl = Gtk.Label(
            label=f"v{__version__}",
            xalign=0,
            hexpand=True,
        )
        self.update_status_lbl.add_css_class("batsy-row-label")
        update_row.append(self.update_status_lbl)

        self._latest_release_url: Optional[str] = None
        self._latest_tag_name: Optional[str] = None
        self.update_open_btn = Gtk.Button(label="Update")
        self.update_open_btn.add_css_class("batsy-preview-btn")
        self.update_open_btn.set_valign(Gtk.Align.CENTER)
        self.update_open_btn.set_tooltip_text("Download, install, and restart Batsy")
        self.update_open_btn.set_visible(False)
        self.update_open_btn.connect("clicked", lambda _: self._on_apply_update_clicked())
        update_row.append(self.update_open_btn)

        self.update_check_btn = Gtk.Button(label="Check Update")
        self.update_check_btn.add_css_class("batsy-preview-btn")
        self.update_check_btn.set_valign(Gtk.Align.CENTER)
        self.update_check_btn.set_tooltip_text("Check GitHub for the latest Batsy release")
        self.update_check_btn.connect("clicked", lambda _: self._on_check_updates_clicked())
        update_row.append(self.update_check_btn)
        opts_box.append(update_row)

        opts_scrolled = Gtk.ScrolledWindow()
        opts_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        opts_scrolled.set_propagate_natural_height(True)
        opts_scrolled.set_max_content_height(480)
        opts_scrolled.set_child(opts_box)
        self.stack.add_named(opts_scrolled, "options")

        # -------------------------------------------------------------
        # PAGE 3: PHONE NOTIFICATIONS INBOX
        # -------------------------------------------------------------
        inbox_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        inbox_page.set_size_request(260, -1)

        inbox_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inbox_back = Gtk.Button(label="Back")
        inbox_back.add_css_class("batsy-back-btn")
        inbox_back.connect("clicked", lambda _: self.stack.set_visible_child_name("main"))
        inbox_header.append(inbox_back)

        inbox_title = Gtk.Label(
            label="PHONE INBOX",
            xalign=0,
            hexpand=True,
        )
        inbox_title.add_css_class("batsy-header")
        inbox_header.append(inbox_title)

        clear_all_btn = Gtk.Button(label="Clear")
        clear_all_btn.add_css_class("batsy-preview-btn")
        clear_all_btn.connect("clicked", lambda _: self._on_clear_inbox_clicked())
        inbox_header.append(clear_all_btn)
        inbox_page.append(inbox_header)
        inbox_page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        self.full_inbox_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        inbox_scrolled = Gtk.ScrolledWindow()
        inbox_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        inbox_scrolled.set_propagate_natural_height(True)
        inbox_scrolled.set_max_content_height(420)
        inbox_scrolled.set_child(self.full_inbox_list)
        inbox_page.append(inbox_scrolled)

        self.stack.add_named(inbox_page, "inbox")

        self.popover.set_child(self.stack)

        phone_enabled = getattr(self.config, "phone_sentry", True) if self.config else True
        if hasattr(self, "phone_revealer"):
            self.phone_revealer.set_reveal_child(phone_enabled)
        if hasattr(self, "main_phone_switch"):
            self.main_phone_switch.set_active(phone_enabled)
        if "phone_sentry" in self._preview_buttons:
            self._preview_buttons["phone_sentry"].set_sensitive(phone_enabled)

    def _on_preview_clicked(self, key: str) -> None:
        self.popover.popdown()
        if self.on_preview_sentry:
            self.on_preview_sentry(key)

    def _on_check_updates_clicked(self) -> None:
        self.update_check_btn.set_sensitive(False)
        self.update_open_btn.set_visible(False)
        self.update_status_lbl.set_text("Checking...")
        check_latest_release_async(self._on_update_check_result)

    def _on_update_check_result(self, result: UpdateCheckResult) -> None:
        self.update_check_btn.set_sensitive(True)
        if result.status == "update_available" and result.latest_version:
            self._latest_release_url = result.release_url
            self._latest_tag_name = result.tag_name or f"v{result.latest_version}"
            self.update_status_lbl.set_text(f"v{result.latest_version} available")
            self.update_open_btn.set_sensitive(True)
            self.update_open_btn.set_visible(True)
        elif result.status == "up_to_date":
            self._latest_release_url = result.release_url
            self._latest_tag_name = result.tag_name
            self.update_status_lbl.set_text(f"Up to date (v{result.current_version})")
            self.update_open_btn.set_visible(False)
        else:
            self.update_status_lbl.set_text("Update check failed")
            self.update_open_btn.set_visible(False)

    def _on_apply_update_clicked(self) -> None:
        if not self._latest_tag_name:
            return
        self.update_check_btn.set_sensitive(False)
        self.update_open_btn.set_sensitive(False)
        self.update_status_lbl.set_text("Updating...")
        apply_update_async(self._latest_tag_name, self._on_update_applied)

    def _on_update_applied(self, result: UpdateApplyResult) -> None:
        if result.success:
            self.update_status_lbl.set_text("Restarting...")
            self.popover.popdown()
            schedule_restart()
            if self._on_quit:
                self._on_quit()
        else:
            self.update_check_btn.set_sensitive(True)
            self.update_open_btn.set_sensitive(True)
            self.update_status_lbl.set_text("Update failed")
            self.update_status_lbl.set_tooltip_text(result.message)

    @staticmethod
    def _create_section_label(text: str) -> Gtk.Label:
        lbl = Gtk.Label(
            label=f"<span letter_spacing='1500'>{GLib.markup_escape_text(text)}</span>",
            use_markup=True,
            xalign=0,
        )
        lbl.add_css_class("batsy-section-title")
        return lbl

    @staticmethod
    def _format_hour(hour: int) -> str:
        if hour == 0:
            return "12:00 AM"
        if 1 <= hour <= 11:
            return f"{hour}:00 AM"
        if hour == 12:
            return "12:00 PM"
        return f"{hour - 12}:00 PM"

    @staticmethod
    def _format_dwell(sec: int) -> str:
        if sec < 60:
            return f"{sec}s"
        m = sec // 60
        s = sec % 60
        return f"{m}m" if s == 0 else f"{m}m {s}s"

    @classmethod
    def _format_flutter(cls, sec: int) -> str:
        if sec <= 0:
            return "Off"
        return cls._format_dwell(sec)

    @staticmethod
    def _nearest_index(values: list[int], curr: int) -> int:
        try:
            return values.index(curr)
        except ValueError:
            return min(range(len(values)), key=lambda i: abs(values[i] - curr))

    def _step_hour(self, delta: int) -> None:
        curr = self.config.wrap_up_hour if self.config else 1
        try:
            idx = self.HOURS.index(curr)
        except ValueError:
            idx = 5  # default index for 1 AM
        new_idx = (idx + delta) % len(self.HOURS)
        new_hour = self.HOURS[new_idx]
        if self.config:
            self.config.wrap_up_hour = new_hour
            self.config.save()
        self.hour_val_lbl.set_text(self._format_hour(new_hour))
        if self.on_update_setting:
            self.on_update_setting("wrap_up_hour", new_hour)

    def _step_dwell(self, delta: int) -> None:
        curr = getattr(self.config, "roam_dwell_seconds", 60) if self.config else 60
        idx = self._nearest_index(self.DWELL_TIMES, curr)
        new_idx = max(0, min(len(self.DWELL_TIMES) - 1, idx + delta))
        new_dwell = self.DWELL_TIMES[new_idx]
        if self.config:
            self.config.roam_dwell_seconds = new_dwell
            self.config.save()
        self.dwell_val_lbl.set_text(self._format_dwell(new_dwell))
        if self.on_update_setting:
            self.on_update_setting("roam_dwell_seconds", new_dwell)

    def _step_flight(self, delta: int) -> None:
        curr = getattr(self.config, "roam_flight_seconds", 15) if self.config else 15
        idx = self._nearest_index(self.FLIGHT_TIMES, curr)
        new_idx = max(0, min(len(self.FLIGHT_TIMES) - 1, idx + delta))
        new_flight = self.FLIGHT_TIMES[new_idx]
        if self.config:
            self.config.roam_flight_seconds = new_flight
            self.config.save()
        self.flight_val_lbl.set_text(self._format_dwell(new_flight))
        if self.on_update_setting:
            self.on_update_setting("roam_flight_seconds", new_flight)

    def _step_flutter(self, delta: int) -> None:
        curr = getattr(self.config, "moth_chase_duration_seconds", 5) if self.config else 5
        idx = self._nearest_index(self.FLUTTER_TIMES, curr)
        new_idx = max(0, min(len(self.FLUTTER_TIMES) - 1, idx + delta))
        new_flutter = self.FLUTTER_TIMES[new_idx]
        if self.config:
            self.config.moth_chase_duration_seconds = new_flutter
            self.config.save()
        self.flutter_val_lbl.set_text(self._format_flutter(new_flutter))
        if self.on_update_setting:
            self.on_update_setting("moth_chase_duration_seconds", new_flutter)

    def _on_toggle(self, key: str, state: bool) -> bool:
        if self._is_syncing:
            return False
        if self.config:
            setattr(self.config, key, state)
            self.config.save()
        if self.on_update_setting:
            self.on_update_setting(key, state)
        if key == "phone_sentry":
            mode = self.config.behavior_mode if self.config else "roam"
            scale = self.config.scale if self.config else 2
            theme = self.config.theme if self.config else "wallpaper"
            self.sync_active_states(mode, scale, theme)
        return False

    def _on_mode_clicked(self, mode: str, callback: Callable[[str], None]) -> None:
        self._is_open = False
        self.popover.popdown()
        self._update_button_active(self._mode_buttons, mode)
        callback(mode)

    def _on_scale_clicked(self, scale: int, callback: Callable[[int], None]) -> None:
        self._is_open = False
        self.popover.popdown()
        self._update_button_active(self._scale_buttons, scale)
        callback(scale)

    def _on_theme_clicked(self, theme: str, callback: Callable[[str], None]) -> None:
        self._is_open = False
        self.popover.popdown()
        self._update_button_active(self._theme_buttons, theme)
        callback(theme)

    def _update_button_active(self, buttons: dict, active_key: object) -> None:
        for k, btn in buttons.items():
            if k == active_key:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")

    def sync_active_states(self, mode: str, scale: int, theme: str) -> None:
        """Update active button highlights to match current configuration."""
        self._update_button_active(self._mode_buttons, mode)
        self._update_button_active(self._scale_buttons, scale)
        self._update_button_active(self._theme_buttons, theme)

        if self.config:
            self._is_syncing = True
            try:
                self.wrap_switch.set_active(self.config.wrap_up_enabled)
                self.hour_val_lbl.set_text(self._format_hour(self.config.wrap_up_hour))
                dwell_sec = getattr(self.config, "roam_dwell_seconds", 60)
                self.dwell_val_lbl.set_text(self._format_dwell(dwell_sec))
                flight_sec = getattr(self.config, "roam_flight_seconds", 15)
                self.flight_val_lbl.set_text(self._format_dwell(flight_sec))
                flutter_sec = getattr(self.config, "moth_chase_duration_seconds", 5)
                self.flutter_val_lbl.set_text(self._format_flutter(flutter_sec))
                for k, sw in self._toggles.items():
                    val = getattr(self.config, k, True)
                    sw.set_active(val)
            finally:
                self._is_syncing = False

        phone_enabled = getattr(self.config, "phone_sentry", True) if self.config else True
        if hasattr(self, "phone_revealer"):
            self.phone_revealer.set_reveal_child(phone_enabled)
        if hasattr(self, "main_phone_switch"):
            self.main_phone_switch.set_active(phone_enabled)
        if hasattr(self, "phone_btn_box"):
            self.phone_btn_box.set_sensitive(phone_enabled)
        if hasattr(self, "_preview_buttons") and "phone_sentry" in self._preview_buttons:
            self._preview_buttons["phone_sentry"].set_sensitive(phone_enabled)

        palette = self.palette_mgr.get_ryoku_palette() if hasattr(self, "palette_mgr") else None
        primary_c = palette.get("primary", "#f4bd67") if palette else "#f4bd67"
        var_c = palette.get("on_surface_variant", "#a8adb0") if palette else "#a8adb0"
        dim_c = palette.get("outline", "#888888") if palette else "#888888"

        if hasattr(self, "phone_status_lbl"):
            if not phone_enabled:
                self.phone_status_lbl.set_markup(f"<span color='{dim_c}'>KDE Connect: Disabled in Settings</span>")
            elif self.kde_sensor:
                st = self.kde_sensor.get_status()
                if st.get("connected"):
                    bat = f" ({st['battery_charge']}%)" if st.get("battery_charge", -1) >= 0 else ""
                    bolt = " [Charging]" if st.get("is_charging") else ""
                    self.phone_status_lbl.set_markup(f"<span color='{primary_c}'>{st.get('device_name', 'Phone')}{bat}{bolt}</span>")
                else:
                    self.phone_status_lbl.set_markup(f"<span color='{dim_c}'>No phone connected</span>")
            else:
                self.phone_status_lbl.set_markup(f"<span color='{dim_c}'>KDE Connect inactive</span>")

        self._refresh_inbox_views()

    def _refresh_inbox_views(self) -> None:
        if not hasattr(self, "inbox_box") or not hasattr(self, "full_inbox_list"):
            return

        while self.inbox_box.get_first_child():
            self.inbox_box.remove(self.inbox_box.get_first_child())
        while self.full_inbox_list.get_first_child():
            self.full_inbox_list.remove(self.full_inbox_list.get_first_child())

        palette = self.palette_mgr.get_ryoku_palette() if hasattr(self, "palette_mgr") else None
        primary_c = palette.get("primary", "#f4bd67") if palette else "#f4bd67"
        var_c = palette.get("on_surface_variant", "#a8adb0") if palette else "#a8adb0"
        dim_c = palette.get("outline", "#888888") if palette else "#888888"

        phone_enabled = getattr(self.config, "phone_sentry", True) if self.config else True
        if not phone_enabled:
            self.preview_inbox_btn = None
            self.preview_clear_btn = None
            no_msg = Gtk.Label(label=f"<span color='{dim_c}' size='small'>KDE Connect disabled in Settings</span>", use_markup=True, xalign=0)
            self.inbox_box.append(no_msg)
            no_full = Gtk.Label(label=f"<span color='{dim_c}'>KDE Connect is disabled in Settings</span>", use_markup=True, xalign=0.5)
            self.full_inbox_list.append(no_full)
            return

        history = self.kde_sensor.get_history() if self.kde_sensor else []
        if not history:
            self.preview_inbox_btn = None
            self.preview_clear_btn = None
            no_msg = Gtk.Label(label=f"<span color='{dim_c}' size='small'>No recent messages</span>", use_markup=True, xalign=0)
            self.inbox_box.append(no_msg)
            no_full = Gtk.Label(label=f"<span color='{dim_c}'>No messages in inbox yet</span>", use_markup=True, xalign=0.5)
            self.full_inbox_list.append(no_full)
            return

        # 1. Main menu compact preview (up to 2 recent messages)
        inbox_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        hdr_lbl = Gtk.Label(
            label=f"<span color='{var_c}' size='small' weight='bold'>RECENT TEXTS ({len(history)})</span>",
            use_markup=True,
            xalign=0,
            hexpand=True,
        )
        inbox_hdr.append(hdr_lbl)

        self.preview_inbox_btn = Gtk.Button(label="Inbox")
        self.preview_inbox_btn.add_css_class("batsy-icon-btn")
        self.preview_inbox_btn.connect("clicked", lambda _: self.stack.set_visible_child_name("inbox"))
        inbox_hdr.append(self.preview_inbox_btn)

        self.preview_clear_btn = Gtk.Button(label="Clear")
        self.preview_clear_btn.add_css_class("batsy-icon-btn")
        self.preview_clear_btn.set_tooltip_text("Clear recent messages")
        self.preview_clear_btn.connect("clicked", lambda _: self._on_clear_inbox_clicked())
        inbox_hdr.append(self.preview_clear_btn)
        self.inbox_box.append(inbox_hdr)

        for item in history[:2]:
            sender = item.get("title", "Sender") or "Sender"
            text = item.get("text", "") or ""
            time_str = item.get("timestamp", "")
            replied = item.get("replied", False)
            btn = Gtk.Button()
            btn.add_css_class("batsy-btn")
            btn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            status_dot = f" <span color='{primary_c}'>[Replied]</span>" if replied else ""
            t_lbl = Gtk.Label(
                label=f"<b>{GLib.markup_escape_text(sender)}</b>{status_dot} <span size='small' color='{dim_c}'>{time_str}</span>",
                use_markup=True,
                xalign=0,
            )
            b_lbl = Gtk.Label(label=text, xalign=0)
            b_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            b_lbl.set_max_width_chars(24)
            btn_box.append(t_lbl)
            btn_box.append(b_lbl)
            btn.set_child(btn_box)

            def _click_msg(_, it=item):
                self.popover.popdown()
                if self.on_open_reply:
                    self.on_open_reply(it)
            btn.connect("clicked", _click_msg)
            self.inbox_box.append(btn)

        # 2. Full inbox page list
        for item in history:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            card.add_css_class("batsy-quote-box")

            top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            app_n = item.get("app_name", "Phone")
            s_name = item.get("title", "Sender") or "Sender"
            t_str = item.get("timestamp", "")
            replied = item.get("replied", False)
            status_text = f" <span color='{primary_c}'>[Replied]</span>" if replied else ""
            top_lbl = Gtk.Label(
                label=f"<b>{GLib.markup_escape_text(s_name)}</b> <span color='{primary_c}'>({app_n})</span>{status_text}",
                use_markup=True,
                xalign=0,
                hexpand=True,
            )
            top_row.append(top_lbl)
            if t_str:
                time_w = Gtk.Label(label=f"<span color='{dim_c}' size='small'>{t_str}</span>", use_markup=True)
                top_row.append(time_w)
            card.append(top_row)

            m_lbl = Gtk.Label(label=item.get("text", ""), xalign=0, wrap=True, max_width_chars=28)
            card.append(m_lbl)

            card_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            if item.get("can_reply"):
                r_btn = Gtk.Button(label="Reply", hexpand=True)
                r_btn.add_css_class("batsy-btn-active")
                def _do_reply(_, it=item):
                    self.popover.popdown()
                    if self.on_open_reply:
                        self.on_open_reply(it)
                r_btn.connect("clicked", _do_reply)
                card_actions.append(r_btn)

            d_btn = Gtk.Button(label="Dismiss Phone")
            d_btn.add_css_class("batsy-btn")
            def _do_dis(_, it=item):
                if "dismiss" in it:
                    it["dismiss"]()
                self._refresh_inbox_views()
            d_btn.connect("clicked", _do_dis)
            card_actions.append(d_btn)
            card.append(card_actions)

            self.full_inbox_list.append(card)

    def _on_clear_inbox_clicked(self) -> None:
        if self.kde_sensor:
            self.kde_sensor.clear_history()
        self._refresh_inbox_views()

    def _on_ring_phone_clicked(self) -> None:
        self.popover.popdown()
        if self.kde_sensor:
            self.kde_sensor.ring_phone()

    def _on_send_clipboard_clicked(self) -> None:
        self.popover.popdown()
        if self.kde_sensor:
            try:
                import subprocess
                res = subprocess.run(["wl-paste"], capture_output=True, text=True, timeout=1.0)
                if res.returncode == 0 and res.stdout:
                    self.kde_sensor.send_clipboard(res.stdout)
            except Exception:
                pass

    def _on_popover_closed(self, _popover: Gtk.Popover) -> None:
        self._is_open = False

    @property
    def is_open(self) -> bool:
        return self._is_open

    def popup_at(self, x: float, y: float) -> None:
        if hasattr(self, "palette_mgr"):
            self.palette_mgr.ensure_menu_css()
        else:
            _ensure_menu_css()
        self._is_open = True
        # Always open to main controls first
        self.stack.set_visible_child_name("main")

        if self.get_active_state:
            try:
                st = self.get_active_state()
                self.sync_active_states(
                    mode=st.get("mode", "roam"),
                    scale=st.get("scale", 2),
                    theme=st.get("theme", "wallpaper"),
                )
            except Exception:
                pass
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        self.popover.set_pointing_to(rect)
        self.popover.popup()
