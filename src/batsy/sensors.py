"""Sensors and background watchers for Batsy desktop utilities.

Provides lightweight, non-blocking monitoring for:
- Screen lock detection (systemd logind LockedHint & process check)
- Hyprland active window tracking (hyprctl activewindow -j)
- Circadian late-night / morning grogginess tracking
- KDE Connect paired smartphone integration
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Callable, Optional

import gi
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib

_LOGGER = logging.getLogger(__name__)


# ----------------------------------------------------------------------
# 1. LOCK SCREEN SENSOR
# ----------------------------------------------------------------------

class LockSensor:
    """Detects when the desktop is locked to trigger stone gargoyle mode."""

    def __init__(
        self,
        on_locked: Optional[Callable[[], None]] = None,
        on_unlocked: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_locked = on_locked
        self.on_unlocked = on_unlocked
        self.is_locked = False
        self._timer_id: Optional[int] = None

    def check_locked(self) -> bool:
        # 1. Check for running locker binaries or active lockscreen QML
        my_pid = str(os.getpid())
        lockers = ("hyprlock", "qylock", "swaylock", "gtklock")
        for proc in Path("/proc").iterdir():
            if proc.is_dir() and proc.name.isdigit() and proc.name != my_pid:
                try:
                    cmd = (proc / "comm").read_text().strip()
                    if cmd in lockers:
                        return True
                    cmdline = (proc / "cmdline").read_text()
                    if "lock_shell.qml" in cmdline or "quickshell-lockscreen" in cmdline or "ryoku-qylock-lock" in cmdline:
                        return True
                except Exception:
                    continue

        # 2. Check systemd logind LockedHint
        sid = os.environ.get("XDG_SESSION_ID")
        sids = [sid] if sid else []
        if not sids:
            try:
                res = subprocess.run(
                    ["loginctl", "list-sessions", "--no-legend"],
                    capture_output=True,
                    text=True,
                    timeout=0.3,
                )
                for line in res.stdout.strip().splitlines():
                    parts = line.split()
                    if len(parts) >= 6 and parts[5] == "user":
                        sids.append(parts[0])
            except Exception:
                pass

        for s in sids:
            try:
                res = subprocess.run(
                    ["loginctl", "show-session", str(s), "-p", "LockedHint"],
                    capture_output=True,
                    text=True,
                    timeout=0.3,
                )
                if "LockedHint=yes" in res.stdout:
                    return True
            except Exception:
                pass

        return False

    def poll(self) -> bool:
        locked = self.check_locked()
        if locked != self.is_locked:
            self.is_locked = locked
            if locked and self.on_locked:
                self.on_locked()
            elif not locked and self.on_unlocked:
                self.on_unlocked()
        return locked

    def start(self, interval_sec: int = 2) -> None:
        self._timer_id = GLib.timeout_add_seconds(interval_sec, self._on_timer)

    def _on_timer(self) -> bool:
        self.poll()
        return GLib.SOURCE_CONTINUE

    def stop(self) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = None


# ----------------------------------------------------------------------
# 2. ACTIVE HYPRLAND WINDOW SENSOR
# ----------------------------------------------------------------------

_LAST_WINDOW_CACHE: Optional[dict] = None
_LAST_WINDOW_TIME: float = 0.0

def get_hyprland_active_window() -> Optional[dict]:
    """Return dict with at: [x,y], size: [w,h], title, class for focused window."""
    global _LAST_WINDOW_CACHE, _LAST_WINDOW_TIME
    now = time.monotonic()
    if _LAST_WINDOW_CACHE is not None and (now - _LAST_WINDOW_TIME) < 0.35:
        return _LAST_WINDOW_CACHE

    try:
        res = subprocess.run(
            ["hyprctl", "activewindow", "-j"],
            capture_output=True,
            text=True,
            timeout=0.25,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, dict) and data.get("mapped", True) and "at" in data:
                _LAST_WINDOW_CACHE = data
                _LAST_WINDOW_TIME = now
                return data
    except Exception as err:
        _LOGGER.debug("Could not query active window: %s", err)

    _LAST_WINDOW_CACHE = None
    return None


# ----------------------------------------------------------------------
# 7. TIME & SLEEP DEBT / CIRCADIAN SENSOR
# ----------------------------------------------------------------------

class CircadianSensor:
    """Tracks late night hours (1 AM) and records sleep history."""

    def __init__(self, state_file: Optional[Path] = None) -> None:
        if state_file is None:
            config_dir = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "batsy"
            self.state_file = config_dir / "sleep_state.json"
        else:
            self.state_file = state_file

    def record_activity(self) -> None:
        now = time.localtime()
        data = self._read_state()
        data["last_seen_hour"] = now.tm_hour
        data["last_seen_epoch"] = time.time()
        if now.tm_hour in (2, 3, 4):
            data["late_night_recorded_date"] = f"{now.tm_year}-{now.tm_mon}-{now.tm_mday}"
        self._write_state(data)

    def is_late_night(self, wrap_up_hour: int = 1) -> bool:
        """True if current local time is past the user's wrap-up hour until 5:00 AM."""
        hour = time.localtime().tm_hour
        if wrap_up_hour >= 12:
            return hour >= wrap_up_hour or hour < 5
        return wrap_up_hour <= hour < 5

    def is_groggy_morning(self) -> bool:
        """True if user was active past 2 AM and it is now between 6 AM and 11 AM."""
        now = time.localtime()
        if not (6 <= now.tm_hour <= 11):
            return False

        data = self._read_state()
        last_date = data.get("late_night_recorded_date")
        curr_date = f"{now.tm_year}-{now.tm_mon}-{now.tm_mday}"
        return last_date == curr_date

    def _read_state(self) -> dict:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _write_state(self, data: dict) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as err:
            _LOGGER.debug("Could not write sleep state: %s", err)


# ----------------------------------------------------------------------
# 8. KDE CONNECT SENSOR (PHONE COMPANION)
# ----------------------------------------------------------------------

class KdeConnectSensor:
    """Monitors paired smartphones via KDE Connect's D-Bus interface.

    Listens for incoming phone notifications (Messenger, WhatsApp, SMS),
    remote battery levels, and allows bidirectional actions like inline replies,
    ringing the phone, and pushing clipboard text.
    """

    SERVICE_NAME = "org.kde.kdeconnect"
    DAEMON_PATH = "/modules/kdeconnect"
    DAEMON_IFACE = "org.kde.kdeconnect.daemon"

    def __init__(
        self,
        on_notification: Optional[Callable[[dict], None]] = None,
        on_phone_battery: Optional[Callable[[str, int, bool], None]] = None,
        on_connection_change: Optional[Callable[[bool, str], None]] = None,
    ) -> None:
        self.on_notification = on_notification
        self.on_phone_battery = on_phone_battery
        self.on_connection_change = on_connection_change

        self._bus: Optional[Gio.DBusConnection] = None
        self._sub_ids: list[int] = []
        self._timer_id: Optional[int] = None

        self.is_connected: bool = False
        self.device_id: Optional[str] = None
        self.device_name: str = "Smartphone"
        self.battery_charge: int = -1
        self.is_charging: bool = False
        self._last_notif_ids: set[str] = set()
        self._seeded_initial_notifs: bool = False
        self.notification_history: list[dict] = []

    def get_status(self) -> dict:
        return {
            "connected": self.is_connected,
            "device_id": self.device_id,
            "device_name": self.device_name,
            "battery_charge": self.battery_charge,
            "is_charging": self.is_charging,
        }

    def get_history(self) -> list[dict]:
        """Returns copies of stored recent notifications (newest first)."""
        return list(self.notification_history)

    def clear_history(self) -> None:
        """Clears all stored notification history."""
        self.notification_history.clear()

    def mark_replied(self, notif_id: str) -> None:
        for item in self.notification_history:
            if item.get("id") == notif_id:
                item["replied"] = True

    def mark_read(self, notif_id: str) -> None:
        for item in self.notification_history:
            if item.get("id") == notif_id:
                item["read"] = True

    def _get_bus(self) -> Optional[Gio.DBusConnection]:
        if self._bus is None:
            try:
                self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except Exception as err:
                _LOGGER.debug("Could not connect to session D-Bus: %s", err)
                self._bus = None
        return self._bus

    def start(self, interval_sec: int = 6) -> None:
        bus = self._get_bus()
        if bus is not None:
            self._setup_subscriptions(bus)
        self.poll()
        self._timer_id = GLib.timeout_add_seconds(interval_sec, self._on_timer)

    def _on_timer(self) -> bool:
        self.poll()
        return GLib.SOURCE_CONTINUE

    def stop(self) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        if self._bus and self._sub_ids:
            for sub_id in self._sub_ids:
                try:
                    self._bus.signal_unsubscribe(sub_id)
                except Exception:
                    pass
            self._sub_ids.clear()

    def _setup_subscriptions(self, bus: Gio.DBusConnection) -> None:
        try:
            # 1. Daemon-level signals (device connectivity)
            sub1 = bus.signal_subscribe(
                self.SERVICE_NAME,
                self.DAEMON_IFACE,
                None,
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_daemon_signal,
                None,
            )
            self._sub_ids.append(sub1)

            # 2. Device-level signals (reachableChanged)
            sub2 = bus.signal_subscribe(
                self.SERVICE_NAME,
                "org.kde.kdeconnect.device",
                None,
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_device_signal,
                None,
            )
            self._sub_ids.append(sub2)

            # 3. Notification signals (notificationAdded, notificationRemoved)
            sub3 = bus.signal_subscribe(
                self.SERVICE_NAME,
                "org.kde.kdeconnect.device.notifications",
                None,
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_notification_signal,
                None,
            )
            self._sub_ids.append(sub3)

            # 4. Battery signals
            sub4 = bus.signal_subscribe(
                self.SERVICE_NAME,
                "org.kde.kdeconnect.device.battery",
                None,
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_battery_signal,
                None,
            )
            self._sub_ids.append(sub4)
        except Exception as err:
            _LOGGER.debug("Could not subscribe to KDE Connect D-Bus signals: %s", err)

    def poll(self) -> None:
        """Polls active paired devices and battery state."""
        bus = self._get_bus()
        if not bus:
            return

        try:
            res = bus.call_sync(
                self.SERVICE_NAME,
                self.DAEMON_PATH,
                self.DAEMON_IFACE,
                "devices",
                GLib.Variant("(bb)", (True, True)),  # onlyReachable=True, onlyPaired=True
                GLib.VariantType("(as)"),
                Gio.DBusCallFlags.NONE,
                150,
                None,
            )
            device_ids = res.unpack()[0]
            if device_ids:
                active_id = device_ids[0]
                was_connected = self.is_connected
                self.is_connected = True
                self.device_id = active_id
                self._refresh_device_info(active_id)
                if not was_connected and self.on_connection_change:
                    self.on_connection_change(True, self.device_name)

                # Check active notifications
                try:
                    notifs_res = bus.call_sync(
                        self.SERVICE_NAME,
                        f"/modules/kdeconnect/devices/{active_id}/notifications",
                        "org.kde.kdeconnect.device.notifications",
                        "activeNotifications",
                        None,
                        GLib.VariantType("(as)"),
                        Gio.DBusCallFlags.NONE,
                        150,
                        None,
                    )
                    active_ids = set(notifs_res.unpack()[0])
                    if not self._seeded_initial_notifs:
                        self._last_notif_ids = active_ids
                        self._seeded_initial_notifs = True
                    else:
                        new_ids = active_ids - self._last_notif_ids
                        self._last_notif_ids = active_ids
                        for nid in new_ids:
                            notif_data = self._fetch_notification(active_id, nid)
                            if notif_data and self.on_notification:
                                self.on_notification(notif_data)
                except Exception as err:
                    _LOGGER.debug("Could not query active notifications: %s", err)
            else:
                if self.is_connected:
                    old_name = self.device_name
                    self.is_connected = False
                    self.device_id = None
                    self._last_notif_ids.clear()
                    if self.on_connection_change:
                        self.on_connection_change(False, old_name)
        except Exception as err:
            # KDE Connect daemon not running or not responding
            if self.is_connected:
                self.is_connected = False
                self._last_notif_ids.clear()
                if self.on_connection_change:
                    self.on_connection_change(False, self.device_name)
            _LOGGER.debug("KDE Connect poll error: %s", err)

    def _refresh_device_info(self, dev_id: str) -> None:
        bus = self._get_bus()
        if not bus:
            return
        dev_path = f"/modules/kdeconnect/devices/{dev_id}"
        try:
            # Fetch device name
            name_res = bus.call_sync(
                self.SERVICE_NAME,
                dev_path,
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.kde.kdeconnect.device", "name")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                150,
                None,
            )
            self.device_name = str(name_res.unpack()[0])
        except Exception:
            pass

        try:
            # Fetch battery info
            bat_path = f"{dev_path}/battery"
            charge_res = bus.call_sync(
                self.SERVICE_NAME,
                bat_path,
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.kde.kdeconnect.device.battery", "charge")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                150,
                None,
            )
            self.battery_charge = int(charge_res.unpack()[0])

            state_res = bus.call_sync(
                self.SERVICE_NAME,
                bat_path,
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", ("org.kde.kdeconnect.device.battery", "isCharging")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                150,
                None,
            )
            self.is_charging = bool(state_res.unpack()[0])
        except Exception:
            pass

    def _on_daemon_signal(
        self,
        connection: Gio.DBusConnection,
        sender_name: str,
        object_path: str,
        interface_name: str,
        signal_name: str,
        parameters: GLib.Variant,
        *args: Any,
    ) -> None:
        self.poll()

    def _on_device_signal(
        self,
        connection: Gio.DBusConnection,
        sender_name: str,
        object_path: str,
        interface_name: str,
        signal_name: str,
        parameters: GLib.Variant,
        *args: Any,
    ) -> None:
        if signal_name == "reachableChanged":
            self.poll()

    def _on_battery_signal(
        self,
        connection: Gio.DBusConnection,
        sender_name: str,
        object_path: str,
        interface_name: str,
        signal_name: str,
        parameters: GLib.Variant,
        *args: Any,
    ) -> None:
        val = parameters.unpack()
        if signal_name == "chargeChanged" and len(val) >= 1:
            self.battery_charge = int(val[0])
            if self.on_phone_battery:
                self.on_phone_battery(self.device_name, self.battery_charge, self.is_charging)
        elif signal_name == "stateChanged" and len(val) >= 1:
            self.is_charging = bool(val[0])
            if self.on_phone_battery:
                self.on_phone_battery(self.device_name, self.battery_charge, self.is_charging)

    def _fetch_notification(self, dev_id: str, notif_id: str) -> Optional[dict]:
        bus = self._get_bus()
        if not bus:
            return None
        notif_path = f"/modules/kdeconnect/devices/{dev_id}/notifications/{notif_id}"

        try:
            props_res = bus.call_sync(
                self.SERVICE_NAME,
                notif_path,
                "org.freedesktop.DBus.Properties",
                "GetAll",
                GLib.Variant("(s)", ("org.kde.kdeconnect.device.notifications.notification",)),
                GLib.VariantType("(a{sv})"),
                Gio.DBusCallFlags.NONE,
                250,
                None,
            )
            props = props_res.unpack()[0]
            app_name = str(props.get("appName", "Phone"))
            title = str(props.get("title", ""))
            text = str(props.get("text", ""))
            reply_id = str(props.get("replyId", ""))

            notif_item = {
                "id": notif_id,
                "device_id": dev_id,
                "device_name": self.device_name,
                "app_name": app_name,
                "title": title,
                "text": text,
                "timestamp": time.strftime("%H:%M"),
                "can_reply": bool(reply_id),
                "reply_id": reply_id,
                "replied": False,
                "read": False,
                "send_reply": lambda msg, d=dev_id, n=notif_id, r=reply_id: self.send_reply(d, n, msg, r),
                "open_reply_dialog": lambda d=dev_id, n=notif_id: self.open_reply_dialog(d, n),
                "dismiss": lambda d=dev_id, n=notif_id: self.dismiss_notification(d, n),
            }

            # Deduplicate and prepend to notification history
            self.notification_history = [
                n for n in self.notification_history
                if not (n.get("id") == notif_id or (n.get("title") == title and n.get("text") == text))
            ]
            self.notification_history.insert(0, notif_item)
            if len(self.notification_history) > 30:
                self.notification_history = self.notification_history[:30]

            return notif_item
        except Exception as err:
            _LOGGER.debug("Could not read notification %s: %s", notif_path, err)
            return None

    def _on_notification_signal(
        self,
        connection: Gio.DBusConnection,
        sender_name: str,
        object_path: str,
        interface_name: str,
        signal_name: str,
        parameters: GLib.Variant,
        *args: Any,
    ) -> None:
        if signal_name not in ("notificationPosted", "notificationAdded", "notificationUpdated"):
            return
        vals = parameters.unpack()
        if not vals:
            return
        notif_id = str(vals[0])
        parts = object_path.split("/")
        dev_id = parts[4] if len(parts) > 4 else (self.device_id or "")
        if not dev_id:
            return

        self._last_notif_ids.add(notif_id)
        notif_data = self._fetch_notification(dev_id, notif_id)
        if notif_data and self.on_notification:
            self.on_notification(notif_data)

    def ring_phone(self, device_id: Optional[str] = None) -> bool:
        """Triggers the find-my-phone bell on the target device."""
        target_id = device_id or self.device_id
        if not target_id:
            return False
        bus = self._get_bus()
        if not bus:
            return False
        try:
            bus.call_sync(
                self.SERVICE_NAME,
                f"/modules/kdeconnect/devices/{target_id}/findmyphone",
                "org.kde.kdeconnect.device.findmyphone",
                "ring",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            return True
        except Exception as err:
            _LOGGER.warning("Could not ring phone: %s", err)
            return False

    def send_clipboard(self, text: str, device_id: Optional[str] = None) -> bool:
        """Pushes text to the phone clipboard / share handler."""
        target_id = device_id or self.device_id
        if not target_id:
            return False
        bus = self._get_bus()
        if not bus:
            return False
        try:
            bus.call_sync(
                self.SERVICE_NAME,
                f"/modules/kdeconnect/devices/{target_id}/share",
                "org.kde.kdeconnect.device.share",
                "shareText",
                GLib.Variant("(s)", (text,)),
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            return True
        except Exception as err:
            _LOGGER.debug("Could not send clipboard to phone: %s", err)
            return False

    def send_reply(
        self,
        device_id: str,
        notif_id: str,
        reply_text: str,
        reply_id: Optional[str] = None,
    ) -> bool:
        """Sends an inline message reply to a phone notification."""
        bus = self._get_bus()
        if not bus:
            return False
        sent = False

        # 1. Primary KDE Connect method:
        # org.kde.kdeconnect.device.notifications.sendReply(replyId, message)
        if reply_id:
            try:
                bus.call_sync(
                    self.SERVICE_NAME,
                    f"/modules/kdeconnect/devices/{device_id}/notifications",
                    "org.kde.kdeconnect.device.notifications",
                    "sendReply",
                    GLib.Variant("(ss)", (reply_id, reply_text)),
                    None,
                    Gio.DBusCallFlags.NONE,
                    2000,
                    None,
                )
                sent = True
                _LOGGER.info("KDE Connect sendReply succeeded for reply_id=%s", reply_id)
            except Exception as err:
                _LOGGER.warning("KDE Connect sendReply(reply_id, text) failed: %s", err)

        # 2. Fallback to child notification node:
        # org.kde.kdeconnect.device.notifications.notification.sendReply(message)
        if not sent and notif_id:
            try:
                bus.call_sync(
                    self.SERVICE_NAME,
                    f"/modules/kdeconnect/devices/{device_id}/notifications/{notif_id}",
                    "org.kde.kdeconnect.device.notifications.notification",
                    "sendReply",
                    GLib.Variant("(s)", (reply_text,)),
                    None,
                    Gio.DBusCallFlags.NONE,
                    1500,
                    None,
                )
                sent = True
                _LOGGER.info("Child notification sendReply succeeded for notif_id=%s", notif_id)
            except Exception as err:
                _LOGGER.debug("Child notification sendReply failed: %s", err)

        if sent:
            self.mark_replied(notif_id)
            return True
        return False

    def dismiss_notification(self, device_id: str, notif_id: str) -> bool:
        """Dismisses the notification on the phone."""
        bus = self._get_bus()
        if not bus:
            return False
        try:
            bus.call_sync(
                self.SERVICE_NAME,
                f"/modules/kdeconnect/devices/{device_id}/notifications/{notif_id}",
                "org.kde.kdeconnect.device.notifications.notification",
                "dismiss",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            return True
        except Exception as err:
            _LOGGER.debug("Could not dismiss notification %s: %s", notif_id, err)
            return False

    def open_reply_dialog(self, device_id: str, notif_id: str) -> bool:
        """Opens KDE Connect's native floating reply window on the desktop."""
        bus = self._get_bus()
        if not bus:
            return False
        try:
            bus.call_sync(
                self.SERVICE_NAME,
                f"/modules/kdeconnect/devices/{device_id}/notifications/{notif_id}",
                "org.kde.kdeconnect.device.notifications.notification",
                "reply",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            return True
        except Exception as err:
            _LOGGER.debug("Could not open reply dialog for notification %s: %s", notif_id, err)
            return False
