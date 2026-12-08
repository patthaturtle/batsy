"""Rustic cavern-styled floating phone message and reply window for Batsy integration."""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell
except (ImportError, ValueError):
    Gtk4LayerShell = None

from batsy.palette import ensure_phone_theme_css

_LOGGER = logging.getLogger(__name__)


class MessageReplyDialog(Gtk.Window):
    """Floating native GTK4 window positioned next to Batsy for phone notifications and replies."""

    def __init__(
        self,
        notif_data: dict,
        on_sent: Optional[Callable[[str], None]] = None,
        theme: Optional[Any] = None,
        window_placement: Optional[Any] = None,
        scale: int = 2,
        mode: str = "reply",
        on_close: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__()
        self.notif_data = notif_data
        self.on_sent = on_sent
        self.on_close_cb = on_close
        self.mode = mode
        self.window_placement = window_placement
        self.scale = scale
        self._auto_dismiss_id: Optional[int] = None

        ensure_phone_theme_css(theme)

        sender = notif_data.get("title", "Sender") or "Sender"
        app_name = notif_data.get("app_name", "Phone")
        self.set_title(f"Message from {sender} ({app_name})")
        self.set_default_size(350, 190)
        self.set_decorated(False)
        self.set_resizable(False)
        self.add_css_class("batsy-phone-dialog")

        # Configure Wayland Layer Shell so the card sits directly next to Batsy
        self._setup_layer_shell(is_reply=(mode == "reply"))

        # Main vertical container
        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        root_box.set_margin_top(12)
        root_box.set_margin_bottom(12)
        root_box.set_margin_start(14)
        root_box.set_margin_end(14)

        if theme is not None and hasattr(theme, "wings"):
            w_rgb = theme.wings
            accent_hex = f"#{w_rgb[0]:02x}{w_rgb[1]:02x}{w_rgb[2]:02x}"
        else:
            accent_hex = "#ffb5a0"

        # 1. Header: App name, Sender, Close button
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header_lbl = Gtk.Label(
            label=f"<span weight='bold' color='#ffffff'>{GLib.markup_escape_text(app_name.upper())}</span> <span color='{accent_hex}'>•</span> <span weight='bold' color='#fbf8f5'>{GLib.markup_escape_text(sender)}</span>",
            use_markup=True,
            xalign=0,
            hexpand=True,
        )
        header_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        header_lbl.add_css_class("batsy-phone-header")
        header_box.append(header_lbl)

        close_btn = Gtk.Button(label="✕")
        close_btn.add_css_class("batsy-phone-btn")
        close_btn.connect("clicked", lambda _: self.close())
        header_box.append(close_btn)
        root_box.append(header_box)

        # 2. Quoted message preview
        msg_text = notif_data.get("text", "").strip()
        timestamp = notif_data.get("timestamp", "")
        quote_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        quote_frame.add_css_class("batsy-phone-quote")

        quote_lbl = Gtk.Label(
            label=f"<span color='#ded8cf' style='italic'>“{GLib.markup_escape_text(msg_text)}”</span>" if msg_text else "<i>(Empty message)</i>",
            use_markup=True,
            xalign=0,
            wrap=True,
            max_width_chars=34,
        )
        quote_lbl.add_css_class("batsy-phone-text")
        quote_frame.append(quote_lbl)

        if timestamp:
            time_lbl = Gtk.Label(
                label=f"<span color='#8e8880' size='small'>{timestamp}</span>",
                use_markup=True,
                xalign=1.0,
            )
            quote_frame.append(time_lbl)

        quote_scrolled = Gtk.ScrolledWindow()
        quote_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        quote_scrolled.set_propagate_natural_height(True)
        quote_scrolled.set_max_content_height(105)
        quote_scrolled.set_child(quote_frame)
        root_box.append(quote_scrolled)

        # 3. Status label for feedback / warnings
        self.status_lbl = Gtk.Label(label="", use_markup=True, xalign=0)
        root_box.append(self.status_lbl)

        # 4. In-Place Reply Section (revealed in reply mode)
        self.reply_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        self.entry = Gtk.Entry(hexpand=True)
        self.entry.set_placeholder_text("Type reply... (Press Enter to Send)")
        self.entry.set_overwrite_mode(False)
        self.entry.add_css_class("batsy-phone-entry")
        self.entry.connect("activate", lambda _: self._do_send())

        # Prevent typing from auto-selecting and replacing characters
        def _on_entry_changed(e: Gtk.Entry) -> None:
            pos = e.get_position()
            e.select_region(pos, pos)

        self.entry.connect("changed", _on_entry_changed)

        focus_ctrl = Gtk.EventControllerFocus()
        focus_ctrl.connect("enter", lambda _ctrl: GLib.idle_add(self._focus_and_position_entry))
        self.entry.add_controller(focus_ctrl)

        self.reply_section.append(self.entry)

        reply_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        dismiss_btn = Gtk.Button(label="Dismiss on Phone")
        dismiss_btn.add_css_class("batsy-phone-btn")
        dismiss_btn.set_tooltip_text("Clear this notification from your phone")
        dismiss_btn.connect("clicked", lambda _: self._do_dismiss())
        reply_btn_row.append(dismiss_btn)

        cancel_btn = Gtk.Button(label="Cancel", hexpand=True)
        cancel_btn.add_css_class("batsy-phone-btn")
        cancel_btn.connect("clicked", lambda _: self.close())
        reply_btn_row.append(cancel_btn)

        self.send_btn = Gtk.Button(label="Send", hexpand=True)
        self.send_btn.add_css_class("batsy-phone-btn-action")
        self.send_btn.connect("clicked", lambda _: self._do_send())
        reply_btn_row.append(self.send_btn)

        self.reply_section.append(reply_btn_row)
        root_box.append(self.reply_section)

        # 5. Notification Actions (used when mode == 'notification')
        self.notif_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        can_reply = notif_data.get("can_reply", False)

        if can_reply:
            notif_reply_btn = Gtk.Button(label="Reply", hexpand=True)
            notif_reply_btn.add_css_class("batsy-phone-btn-action")
            notif_reply_btn.connect("clicked", lambda _: self.switch_to_reply_mode())
            self.notif_btn_box.append(notif_reply_btn)

        notif_dismiss_btn = Gtk.Button(label="Dismiss", hexpand=not can_reply)
        notif_dismiss_btn.add_css_class("batsy-phone-btn")
        notif_dismiss_btn.connect("clicked", lambda _: self._do_dismiss())
        self.notif_btn_box.append(notif_dismiss_btn)

        root_box.append(self.notif_btn_box)

        self.set_child(root_box)

        # Set mode visibility
        if self.mode == "notification":
            self.reply_section.set_visible(False)
            self.notif_btn_box.set_visible(True)
            # Auto-dismiss after 14s if user does not interact
            self._auto_dismiss_id = GLib.timeout_add_seconds(14, self._on_auto_dismiss)
        else:
            self.reply_section.set_visible(True)
            self.notif_btn_box.set_visible(False)

        # Keyboard controller for Escape to close
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("destroy", self._on_destroy)

    def _setup_layer_shell(self, is_reply: bool = False) -> None:
        if Gtk4LayerShell is None or not Gtk4LayerShell.is_supported():
            return
        try:
            Gtk4LayerShell.init_for_window(self)
            Gtk4LayerShell.set_namespace(self, "batsy-phone")
            Gtk4LayerShell.set_layer(self, Gtk4LayerShell.Layer.OVERLAY)
            k_mode = Gtk4LayerShell.KeyboardMode.EXCLUSIVE if is_reply else Gtk4LayerShell.KeyboardMode.NONE
            Gtk4LayerShell.set_keyboard_mode(self, k_mode)
            Gtk4LayerShell.set_anchor(self, Gtk4LayerShell.Edge.LEFT, True)
            Gtk4LayerShell.set_anchor(self, Gtk4LayerShell.Edge.TOP, True)

            self._update_position(is_reply=is_reply)
        except Exception as err:
            _LOGGER.debug("Could not initialize Gtk4LayerShell on phone dialog: %s", err)

    def _update_position(self, is_reply: bool = False) -> None:
        if Gtk4LayerShell is None or not Gtk4LayerShell.is_supported():
            return
        try:
            placement = self.window_placement
            scale = self.scale

            if placement is not None:
                screen_w, screen_h = placement.get_screen_bounds()
                insets = placement.get_screen_insets() if hasattr(placement, "get_screen_insets") else (0, 39, 0, 0)
                bat_x = placement.x
                bat_y = placement.y
                bat_size = 64 * scale
            else:
                screen_w, screen_h = (1920, 1080)
                insets = (0, 39, 0, 0)
                bat_x, bat_y = (500, 200)
                bat_size = 128

            card_w = 350
            card_h = 320 if is_reply else 220
            gap = 14

            # Safe screen boundaries respecting top/bottom desktop bars and side padding
            min_x = insets[0] + 16
            max_x = screen_w - insets[2] - card_w - 16
            min_y = insets[1] + 16
            max_y = screen_h - insets[3] - card_h - 16

            # Horizontal placement: to the right of Batsy if it fits, else left
            if (bat_x + bat_size + card_w + gap) <= max_x + card_w:
                target_x = bat_x + bat_size + gap
            elif (bat_x - card_w - gap) >= min_x:
                target_x = bat_x - card_w - gap
            else:
                target_x = bat_x + bat_size + gap

            # Strictly clamp inside monitor visible area
            target_x = max(min_x, min(max_x, target_x))
            target_y = max(min_y, min(max_y, bat_y))

            Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.LEFT, int(target_x))
            Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.TOP, int(target_y))
        except Exception as err:
            _LOGGER.debug("Could not update layer shell position: %s", err)

    def _focus_and_position_entry(self) -> None:
        self.entry.grab_focus()
        self.entry.set_position(-1)
        pos = self.entry.get_position()
        self.entry.select_region(pos, pos)

    def switch_to_reply_mode(self) -> None:
        """Transitions in-place from notification view to reply text entry."""
        self._cancel_auto_dismiss()
        self.notif_btn_box.set_visible(False)
        self.reply_section.set_visible(True)
        if Gtk4LayerShell is not None and Gtk4LayerShell.is_supported():
            try:
                Gtk4LayerShell.set_keyboard_mode(self, Gtk4LayerShell.KeyboardMode.EXCLUSIVE)
            except Exception:
                pass
        self._update_position(is_reply=True)
        GLib.idle_add(self._focus_and_position_entry)

    def _cancel_auto_dismiss(self) -> None:
        if self._auto_dismiss_id is not None:
            try:
                GLib.source_remove(self._auto_dismiss_id)
            except Exception:
                pass
            self._auto_dismiss_id = None

    def _on_auto_dismiss(self) -> bool:
        self._auto_dismiss_id = None
        self.close()
        return GLib.SOURCE_REMOVE

    def _on_key_pressed(self, _controller, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _do_send(self) -> None:
        text = self.entry.get_text().strip()
        if not text:
            return
        self._cancel_auto_dismiss()

        success = True
        if "send_reply" in self.notif_data:
            try:
                res = self.notif_data["send_reply"](text)
                if res is False:
                    success = False
            except Exception as err:
                _LOGGER.error("send_reply invocation failed: %s", err)
                success = False

        if success:
            if self.on_sent:
                self.on_sent(text)
            self.close()
        else:
            self.status_lbl.set_markup(
                "<span color='#ff7a7a' size='small'>Reply could not be delivered to phone</span>"
            )

    def _do_dismiss(self) -> None:
        self._cancel_auto_dismiss()
        if "dismiss" in self.notif_data:
            try:
                self.notif_data["dismiss"]()
            except Exception as err:
                _LOGGER.debug("dismiss invocation failed: %s", err)
        self.close()

    def present_and_focus(self) -> None:
        self.present()
        if self.reply_section.get_visible():
            if Gtk4LayerShell is not None and Gtk4LayerShell.is_supported():
                try:
                    Gtk4LayerShell.set_keyboard_mode(self, Gtk4LayerShell.KeyboardMode.EXCLUSIVE)
                except Exception:
                    pass
            self._update_position(is_reply=True)
            GLib.idle_add(self._focus_and_position_entry)

    def _on_destroy(self, _widget) -> None:
        self._cancel_auto_dismiss()
        if Gtk4LayerShell is not None and Gtk4LayerShell.is_supported():
            try:
                Gtk4LayerShell.set_keyboard_mode(self, Gtk4LayerShell.KeyboardMode.NONE)
            except Exception:
                pass
        if self.on_close_cb:
            self.on_close_cb()
