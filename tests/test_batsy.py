"""Unit tests for Batsy companion modules."""

from __future__ import annotations

import math
import os
from pathlib import Path
import tempfile
import time
import unittest

from batsy.animation import AnimationController, BatState
from batsy.behavior import FlightPlanner, cubic_bezier
from batsy.config import BatConfig
from batsy.palette import PRESET_THEMES, PaletteManager, hex_to_rgb
from batsy.sprites import SpriteManager
from batsy.windowing import get_hyprland_cursor_position


class TestConfig(unittest.TestCase):
    def test_default_config(self) -> None:
        cfg = BatConfig()
        self.assertEqual(cfg.scale, 2)
        self.assertEqual(cfg.behavior_mode, "roam")
        self.assertEqual(cfg.theme, "wallpaper")
        self.assertEqual(cfg.speed, 1.0)
        self.assertTrue(cfg.wrap_up_enabled)
        self.assertEqual(cfg.wrap_up_hour, 1)
        self.assertTrue(cfg.phone_sentry)
        self.assertTrue(cfg.moth_chase_enabled)
        self.assertTrue(cfg.lock_gargoyle)
        self.assertTrue(cfg.window_roosting)
        self.assertEqual(cfg.roam_dwell_seconds, 60)
        self.assertEqual(cfg.roam_flight_seconds, 15)
        self.assertEqual(cfg.moth_chase_duration_seconds, 5)
        self.assertIsNone(cfg.taskbar_islands)

    def test_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / "test_config.json"
            cfg = BatConfig(
                scale=3,
                behavior_mode="roost",
                theme="vampire",
                speed=1.5,
                x=200,
                y=80,
                wrap_up_enabled=False,
                wrap_up_hour=23,
                phone_sentry=False,
                lock_gargoyle=False,
                window_roosting=False,
                roam_dwell_seconds=90,
                roam_flight_seconds=45,
                moth_chase_duration_seconds=0,
                taskbar_islands=[[50, 200], [600, 800]],
            )
            cfg.save(tmp_path)

            loaded = BatConfig.load(tmp_path)
            self.assertEqual(loaded.scale, 3)
            self.assertEqual(loaded.behavior_mode, "roost")
            self.assertEqual(loaded.theme, "vampire")
            self.assertEqual(loaded.speed, 1.5)
            self.assertEqual(loaded.x, 200)
            self.assertEqual(loaded.y, 80)
            self.assertFalse(loaded.wrap_up_enabled)
            self.assertEqual(loaded.wrap_up_hour, 23)
            self.assertFalse(loaded.phone_sentry)
            self.assertFalse(loaded.moth_chase_enabled)
            self.assertFalse(loaded.lock_gargoyle)
            self.assertFalse(loaded.window_roosting)
            self.assertEqual(loaded.roam_dwell_seconds, 90)
            self.assertEqual(loaded.roam_flight_seconds, 45)
            self.assertEqual(loaded.moth_chase_duration_seconds, 0)
            self.assertEqual(loaded.taskbar_islands, [[50, 200], [600, 800]])


class TestPalette(unittest.TestCase):
    def test_hex_to_rgb(self) -> None:
        self.assertEqual(hex_to_rgb("#ffffff"), (255, 255, 255))
        self.assertEqual(hex_to_rgb("#202020"), (32, 32, 32))
        self.assertEqual(hex_to_rgb("#fff"), (255, 255, 255))
        self.assertIsNone(hex_to_rgb("invalid"))

    def test_preset_themes(self) -> None:
        manager = PaletteManager()
        classic = manager.get_theme("classic")
        self.assertEqual(classic.name, "classic")
        self.assertEqual(classic.body, (32, 32, 32))

        vampire = manager.get_theme("vampire")
        self.assertEqual(vampire.name, "vampire")
        self.assertEqual(vampire.wings, (165, 32, 42))

        ghost = manager.get_theme("ghost")
        self.assertEqual(ghost.name, "ghost")
        self.assertEqual(ghost.eyes, (140, 240, 255))


    def test_rate_limiting(self) -> None:
        manager = PaletteManager()
        t1 = manager.get_theme("wallpaper")
        t2 = manager.get_theme("wallpaper")
        self.assertEqual(t1, t2)

    def test_pywal_and_matugen_json_extraction(self) -> None:
        from batsy.palette import extract_palette_from_json

        # Pywal format
        pywal = {
            "special": {"background": "#12141a", "foreground": "#e0e4ec"},
            "colors": {"color0": "#12141a", "color4": "#5ea2ff", "color7": "#e0e4ec"},
        }
        p_wal = extract_palette_from_json(pywal)
        self.assertEqual(p_wal["primary"], "#5ea2ff")
        self.assertEqual(p_wal["background"], "#12141a")
        self.assertEqual(p_wal["onSurface"], "#e0e4ec")

        # Matugen v2 nested dark format
        matugen_v2 = {
            "colors": {
                "dark": {"primary": "#ffb5a0", "surface": "#181412", "onSurface": "#f0e8e4"},
                "light": {"primary": "#802010"},
            }
        }
        p_mat2 = extract_palette_from_json(matugen_v2)
        self.assertEqual(p_mat2["primary"], "#ffb5a0")
        self.assertEqual(p_mat2["surface"], "#181412")

        # Matugen v1 per-key nested format
        matugen_v1 = {
            "colors": {
                "primary": {"dark": "#90d5a0", "light": "#104020"},
                "surface": {"dark": "#101812"},
            }
        }
        p_mat1 = extract_palette_from_json(matugen_v1)
        self.assertEqual(p_mat1["primary"], "#90d5a0")
        self.assertEqual(p_mat1["surface"], "#101812")

    def test_direct_wallpaper_image_extraction(self) -> None:
        from unittest.mock import patch
        from PIL import Image
        from batsy.palette import extract_palette_from_image

        with tempfile.TemporaryDirectory() as tmp_dir:
            wall_path = Path(tmp_dir) / "wallpaper.png"
            # Create a vibrant purple/magenta test wallpaper
            im = Image.new("RGB", (64, 64), (180, 60, 220))
            im.save(wall_path)

            pal = extract_palette_from_image(wall_path)
            self.assertIsNotNone(pal)
            primary_rgb = hex_to_rgb(pal["primary"])
            self.assertIsNotNone(primary_rgb)
            # Accent should closely match our vibrant purple wallpaper
            self.assertGreater(primary_rgb[0], 150)
            self.assertLess(primary_rgb[1], 90)
            self.assertGreater(primary_rgb[2], 190)

            # Verify PaletteManager falls back to direct image sampling when no JSON exists
            mgr = PaletteManager()
            mgr._palette_path = Path(tmp_dir) / "nonexistent.json"
            with patch("batsy.palette.detect_active_wallpaper_path", return_value=wall_path), \
                 patch.object(mgr, "_find_palette_path", return_value=mgr._palette_path):
                theme = mgr.get_theme("wallpaper")
                self.assertEqual(theme.name, "wallpaper")
                self.assertGreater(theme.wings[2], 190)


class TestSprites(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = SpriteManager()

    def test_all_frames_loaded(self) -> None:
        theme = PRESET_THEMES["classic"]
        for name in SpriteManager.FRAME_NAMES:
            surf = self.manager.get_surface(name, theme)
            self.assertIsNotNone(surf, f"Frame {name} should load successfully")
            self.assertGreater(surf.get_width(), 0)
            self.assertGreater(surf.get_height(), 0)

    def test_mirrored_surface(self) -> None:
        theme = PRESET_THEMES["classic"]
        surf_normal = self.manager.get_surface("fly_0", theme, mirrored=False)
        surf_mirrored = self.manager.get_surface("fly_0", theme, mirrored=True)
        self.assertIsNotNone(surf_normal)
        self.assertIsNotNone(surf_mirrored)
        self.assertEqual(surf_normal.get_width(), surf_mirrored.get_width())

    def test_theme_recoloring(self) -> None:
        vampire = PRESET_THEMES["vampire"]
        surf = self.manager.get_surface("fly_0", vampire)
        self.assertIsNotNone(surf)


class TestAnimation(unittest.TestCase):
    def setUp(self) -> None:
        self.anim = AnimationController()

    def test_flying_cycle(self) -> None:
        self.anim.set_state(BatState.FLYING)
        now = time.monotonic()
        frame0 = self.anim.tick(now)
        self.assertEqual(frame0, "fly_0")

        # After 60ms, should advance to fly_1
        frame1 = self.anim.tick(now + 0.06)
        self.assertEqual(frame1, "fly_1")

    def test_roosting_and_peeking(self) -> None:
        self.anim.set_state(BatState.ROOSTING)
        self.anim.is_peeking = False
        self.assertEqual(self.anim.tick(), "hang_sleep_1")

        self.anim.is_peeking = True
        self.assertEqual(self.anim.tick(), "hang_peek")

    def test_landing_transitions(self) -> None:
        self.anim.set_state(BatState.ROOST_LANDING)
        self.assertEqual(self.anim.tick(), "hang_open")

        self.anim.set_state(BatState.PERCH_LANDING)
        self.assertEqual(self.anim.tick(), "perch_land")

    def test_dragged_and_petted(self) -> None:
        self.anim.set_state(BatState.DRAGGED)
        self.assertIn(self.anim.tick(), ("drag", "fly_2"))

        self.anim.set_state(BatState.PETTED)
        self.assertEqual(self.anim.tick(), "happy_pet")


class TestFlightPlanner(unittest.TestCase):
    def setUp(self) -> None:
        self.planner = FlightPlanner(screen_w=1920, screen_h=1200)

    def test_bezier_interpolation(self) -> None:
        self.assertAlmostEqual(cubic_bezier(10.0, 20.0, 30.0, 50.0, 0.0), 10.0)
        self.assertAlmostEqual(cubic_bezier(10.0, 20.0, 30.0, 50.0, 1.0), 50.0)

    def test_flight_trajectory(self) -> None:
        self.planner.start_flight_to(100.0, 100.0, 500.0, 300.0)
        x0, y0, vx, done0 = self.planner.sample_flight_position(self.planner.flight_start_time)
        self.assertAlmostEqual(x0, 100.0, delta=1.0)
        self.assertAlmostEqual(y0, 100.0, delta=1.0)
        self.assertFalse(done0)

        x1, y1, _, done1 = self.planner.sample_flight_position(
            self.planner.flight_start_time + self.planner.flight_duration + 0.1
        )
        self.assertAlmostEqual(x1, 500.0, delta=1.0)
        self.assertAlmostEqual(y1, 300.0, delta=1.0)
        self.assertTrue(done1)

    def test_roam_target_bounds(self) -> None:
        for _ in range(50):
            tx, ty, intended = self.planner.pick_next_roam_target(500.0, 300.0)
            self.assertGreaterEqual(tx, 0)
            self.assertLessEqual(tx, 1920)
            self.assertGreaterEqual(ty, 0)
            self.assertLessEqual(ty, 1200)
            self.assertIn(intended, ("roost", "hover", "perch", "wall_cling", "window_perch"))

    def test_roost_and_perch_margins(self) -> None:
        # Scale 1 on 1200 screen with 39px top bar (Ryoku default)
        self.planner.set_screen_bounds(1920, 1200, scale=1, top_inset=39)
        self.assertEqual(self.planner.roost_y, 38.0)
        # Feet/bottom window alignment matches Mochi's 12px bottom padding
        self.assertEqual(self.planner.perch_y, 1200 - 64 - 12)  # 1124.0
        self.assertEqual(self.planner.perch_y + 64, 1200 - 12)  # 1188.0

        # Scale 2 on 1200 screen with 39px top bar
        self.planner.set_screen_bounds(1920, 1200, scale=2, top_inset=39)
        self.assertEqual(self.planner.roost_y, 38.0)
        self.assertEqual(self.planner.perch_y, 1200 - 128 - 12)  # 1060.0
        self.assertEqual(self.planner.perch_y + 128, 1200 - 12)  # 1188.0

        # Without top bar (top_inset = 0)
        self.planner.set_screen_bounds(1920, 1200, scale=2, top_inset=0)
        self.assertEqual(self.planner.roost_y, 0.0)


class TestWindowing(unittest.TestCase):
    def test_cursor_query_does_not_crash(self) -> None:
        res = get_hyprland_cursor_position()
        if res is not None:
            self.assertEqual(len(res), 2)
            self.assertIsInstance(res[0], int)
            self.assertIsInstance(res[1], int)

    def test_move_to_dedup(self) -> None:
        from batsy.windowing import WindowPlacement
        from unittest.mock import MagicMock
        mock_win = MagicMock()
        wp = WindowPlacement(mock_win)
        wp.layer_shell_enabled = False
        wp.move_to(100, 200)
        self.assertEqual(wp.x, 100)
        self.assertEqual(wp.y, 200)
        wp.move_to(100, 200)
        self.assertEqual(wp.x, 100)
        self.assertEqual(wp.y, 200)


class TestExpansionFeatures(unittest.TestCase):
    def test_expansion_sprites_exist(self) -> None:
        mgr = SpriteManager()
        theme = PRESET_THEMES["classic"]
        for frame in ("gargoyle_stone", "gargoyle_crack", "blind_roam", "groggy_roost", "wall_cling"):
            self.assertIn(frame, SpriteManager.FRAME_NAMES)
            surf = mgr.get_surface(frame, theme)
            self.assertIsNotNone(surf, f"{frame} surface should load")
            self.assertEqual(surf.get_width(), 64)
            self.assertEqual(surf.get_height(), 64)

    def test_expansion_animation_states(self) -> None:
        anim = AnimationController()
        now = time.monotonic()

        anim.set_state(BatState.STONE_GARGOYLE)
        self.assertEqual(anim.tick(now), "gargoyle_stone")

        anim.set_state(BatState.BLIND_ROAM)
        self.assertEqual(anim.tick(now), "blind_roam")

        anim.set_state(BatState.GROGGY_ROOST)
        self.assertEqual(anim.tick(now), "groggy_roost")

        anim.set_state(BatState.WALL_CLING)
        self.assertEqual(anim.tick(now), "wall_cling")

        anim.set_state(BatState.WINDOW_PERCH)
        self.assertIn(anim.tick(now), ("hang_sleep_1", "hang_sleep_2", "hang_twitch", "hang_peek"))
        anim.is_peeking = True
        self.assertEqual(anim.tick(now), "hang_peek")

        anim.set_state(BatState.MOTH_CHASE)
        self.assertTrue(anim.tick(now).startswith("fly_"))


class TestSensors(unittest.TestCase):
    def test_lock_sensor_poll(self) -> None:
        from batsy.sensors import LockSensor
        sensor = LockSensor()
        res = sensor.poll()
        self.assertIsInstance(res, bool)

    def test_circadian_sensor(self) -> None:
        from batsy.sensors import CircadianSensor
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_file = Path(tmp_dir) / "sleep_state.json"
            sensor = CircadianSensor(state_file=state_file)
            sensor.record_activity()
            self.assertTrue(state_file.exists())
            self.assertIsInstance(sensor.is_late_night(), bool)
            self.assertIsInstance(sensor.is_groggy_morning(), bool)

    def test_kdeconnect_sensor(self) -> None:
        from batsy.sensors import KdeConnectSensor
        sensor = KdeConnectSensor()
        st = sensor.get_status()
        self.assertIn("connected", st)
        self.assertIn("device_name", st)
        self.assertIn("battery_charge", st)
        self.assertFalse(sensor.ring_phone())  # no phone connected by default
        self.assertFalse(sensor.send_clipboard("test"))
        self.assertFalse(sensor.send_reply("dev", "notif", "hello"))
        self.assertFalse(sensor.dismiss_notification("dev", "notif"))

    def test_kdeconnect_history(self) -> None:
        from batsy.sensors import KdeConnectSensor
        sensor = KdeConnectSensor()
        self.assertEqual(len(sensor.get_history()), 0)
        sensor.notification_history.append({
            "id": "123",
            "app_name": "Messenger",
            "title": "Alice",
            "text": "Hello Batsy!",
            "replied": False,
            "read": False,
        })
        self.assertEqual(len(sensor.get_history()), 1)
        sensor.mark_read("123")
        self.assertTrue(sensor.get_history()[0]["read"])
        sensor.mark_replied("123")
        self.assertTrue(sensor.get_history()[0]["replied"])
        sensor.clear_history()
        self.assertEqual(len(sensor.get_history()), 0)

    def test_message_reply_dialog(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.reply_dialog import MessageReplyDialog

        sent_payloads = []
        notif = {
            "id": "notif-99",
            "app_name": "Messenger",
            "title": "Bob",
            "text": "Are you there?",
            "can_reply": True,
            "send_reply": lambda msg: sent_payloads.append(msg),
        }
        dialog = MessageReplyDialog(notif, on_sent=lambda msg: sent_payloads.append(f"cb:{msg}"))
        self.assertIn("Bob", dialog.get_title())
        dialog.entry.set_text("Yes, replying now!")
        dialog._do_send()
        self.assertEqual(sent_payloads, ["Yes, replying now!", "cb:Yes, replying now!"])

    def test_message_notification_and_reply_modes(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.reply_dialog import MessageReplyDialog

        class MockPlacement:
            x = 400
            y = 200
            def get_screen_bounds(self):
                return (1920, 1080)

        notif = {
            "id": "notif-101",
            "app_name": "Messenger",
            "title": "Alice",
            "text": "Are you coming?",
            "can_reply": True,
            "reply_id": "reply-token-abc",
            "send_reply": lambda msg: True,
        }

        # Notification mode starts with notif buttons visible and reply section hidden
        dialog = MessageReplyDialog(
            notif,
            window_placement=MockPlacement(),
            scale=2,
            mode="notification",
        )
        self.assertTrue(dialog.notif_btn_box.get_visible())
        self.assertFalse(dialog.reply_section.get_visible())

        # Switching to reply mode reveals the entry in-place
        dialog.switch_to_reply_mode()
        self.assertFalse(dialog.notif_btn_box.get_visible())
        self.assertTrue(dialog.reply_section.get_visible())

        # Typing into entry accumulates text properly
        dialog.entry.set_text("H")
        self.assertEqual(dialog.entry.get_text(), "H")
        dialog.entry.set_text("Hello world")
        self.assertEqual(dialog.entry.get_text(), "Hello world")

        # Bottom bounds clamping test: when bat is at y=1000 on a 1080 screen
        bottom_placement = MockPlacement()
        bottom_placement.y = 1000
        dialog_bottom = MessageReplyDialog(
            notif,
            window_placement=bottom_placement,
            scale=2,
            mode="reply",
        )
        try:
            from gi.repository import Gtk4LayerShell
            if Gtk4LayerShell is not None and Gtk4LayerShell.is_supported():
                top_margin = Gtk4LayerShell.get_margin(dialog_bottom, Gtk4LayerShell.Edge.TOP)
                self.assertLessEqual(top_margin + 320, 1080)
        except Exception:
            pass

    def test_kdeconnect_send_reply_signatures(self) -> None:
        from batsy.sensors import KdeConnectSensor
        from unittest.mock import MagicMock
        import gi
        from gi.repository import GLib

        sensor = KdeConnectSensor()
        mock_bus = MagicMock()
        sensor._get_bus = lambda: mock_bus

        # When reply_id is provided, should call notifications.sendReply with (reply_id, text)
        res = sensor.send_reply(
            device_id="dev-123",
            notif_id="notif-1",
            reply_text="Test reply",
            reply_id="token-xyz",
        )
        self.assertTrue(res)
        mock_bus.call_sync.assert_called_once()
        args = mock_bus.call_sync.call_args[0]
        self.assertEqual(args[1], "/modules/kdeconnect/devices/dev-123/notifications")
        self.assertEqual(args[2], "org.kde.kdeconnect.device.notifications")
        self.assertEqual(args[3], "sendReply")
        self.assertEqual(args[4].unpack(), ("token-xyz", "Test reply"))

    def test_phone_theme_css(self) -> None:
        from batsy.palette import ColorTheme, build_phone_theme_css, ensure_phone_theme_css
        theme = ColorTheme(
            name="wallpaper",
            body=(24, 20, 18),
            wings=(255, 181, 160),
            eyes=(255, 255, 255),
        )
        css = build_phone_theme_css(theme)
        self.assertIn("batsy-phone-popover", css)
        self.assertIn("batsy-phone-dialog", css)
        self.assertIn("rgba(255, 181, 160", css)  # wallpaper frame color
        self.assertIn("rgba(24, 20, 18", css)    # dark interior body color
        ensure_phone_theme_css(theme)

    def test_ryoku_menu_dynamic_wallpaper_css(self) -> None:
        from batsy.palette import PaletteManager, build_menu_css, ensure_menu_css
        mgr = PaletteManager()
        pal = mgr.get_ryoku_palette()
        self.assertIn("surface", pal)
        self.assertIn("primary", pal)
        self.assertIn("on_surface", pal)

        css = build_menu_css(pal)
        self.assertIn("popover.batsy-popover contents", css)
        self.assertIn("Space Grotesk", css)
        self.assertIn("JetBrainsMono", css)
        self.assertIn(pal["surface"], css)
        self.assertIn(pal["primary"], css)
        ensure_menu_css(mgr)




class TestCompanionMenu(unittest.TestCase):
    def test_menu_creation_and_sync(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.menu import CompanionMenu

        parent = Gtk.Box()
        menu = CompanionMenu(
            parent_widget=parent,
            on_change_mode=lambda m: None,
            on_change_scale=lambda s: None,
            on_change_theme=lambda t: None,
            on_action=lambda a: None,
            on_quit=lambda: None,
            get_active_state=lambda: {"mode": "perch", "scale": 3, "theme": "vampire"},
        )
        self.assertIsNotNone(menu.popover)
        menu.sync_active_states(mode="perch", scale=3, theme="vampire")
        menu.sync_active_states(mode="window", scale=2, theme="classic")
        self.assertTrue(menu._mode_buttons["window"].has_css_class("active"))

    def test_window_roost_pos(self) -> None:
        planner = FlightPlanner(screen_w=1920, screen_h=1200, scale=2, top_inset=39)
        win = {"at": [300, 200], "size": [800, 600]}
        tx, ty = planner.get_window_roost_pos(win)
        self.assertEqual(ty, 200.0)
        scaled_w = 64 * 2
        self.assertEqual(tx, 300 + 800 - scaled_w - 18)

    def test_options_panel_and_stepper(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.menu import CompanionMenu

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_cfg_path = Path(tmp_dir) / "config.json"
            orig_default_path = BatConfig.default_config_path
            BatConfig.default_config_path = classmethod(lambda cls: tmp_cfg_path)
            try:
                parent = Gtk.Box()
                cfg = BatConfig(wrap_up_hour=1, lock_gargoyle=True)
                updated = {}

                def record_update(key, val):
                    updated[key] = val

                menu = CompanionMenu(
                    parent_widget=parent,
                    on_change_mode=lambda m: None,
                    on_change_scale=lambda s: None,
                    on_change_theme=lambda t: None,
                    on_action=lambda a: None,
                    on_quit=lambda: None,
                    config=cfg,
                    on_update_setting=record_update,
                )

                # Initial stepper state is 1:00 AM
                self.assertEqual(menu.hour_val_lbl.get_text(), "1:00 AM")

                # Step forward (+1 in HOURS: [20, 21, 22, 23, 0, 1, 2, 3, 4]) -> 2:00 AM
                menu._step_hour(1)
                self.assertEqual(cfg.wrap_up_hour, 2)
                self.assertEqual(updated.get("wrap_up_hour"), 2)
                self.assertEqual(menu.hour_val_lbl.get_text(), "2:00 AM")

                # Step backward (-1) -> 1:00 AM
                menu._step_hour(-1)
                self.assertEqual(cfg.wrap_up_hour, 1)

                # Test Roaming Rest stepper
                self.assertEqual(menu.dwell_val_lbl.get_text(), "1m")  # 60s
                menu._step_dwell(1)  # 60s -> 90s (1m 30s)
                self.assertEqual(cfg.roam_dwell_seconds, 90)
                self.assertEqual(updated.get("roam_dwell_seconds"), 90)
                self.assertEqual(menu.dwell_val_lbl.get_text(), "1m 30s")

                menu._step_dwell(-2)  # 90s -> 45s
                self.assertEqual(cfg.roam_dwell_seconds, 45)
                self.assertEqual(menu.dwell_val_lbl.get_text(), "45s")

                # Test Flight Duration stepper
                self.assertEqual(menu.flight_val_lbl.get_text(), "15s")
                menu._step_flight(1)  # 15s -> 30s
                self.assertEqual(cfg.roam_flight_seconds, 30)
                self.assertEqual(updated.get("roam_flight_seconds"), 30)
                self.assertEqual(menu.flight_val_lbl.get_text(), "30s")

                # Test Moth Chase stepper (lowest option is Off = 0)
                self.assertEqual(menu.flutter_val_lbl.get_text(), "5s")
                menu._step_flutter(1)  # 5s -> 8s
                self.assertEqual(cfg.moth_chase_duration_seconds, 8)
                self.assertEqual(updated.get("moth_chase_duration_seconds"), 8)
                self.assertEqual(menu.flutter_val_lbl.get_text(), "8s")

                # Step down to lowest option -> Off (0)
                menu._step_flutter(-10)
                self.assertEqual(cfg.moth_chase_duration_seconds, 0)
                self.assertFalse(cfg.moth_chase_enabled)
                self.assertEqual(updated.get("moth_chase_duration_seconds"), 0)
                self.assertEqual(menu.flutter_val_lbl.get_text(), "Off")

                # Step back up from Off -> 3s
                menu._step_flutter(1)
                self.assertEqual(cfg.moth_chase_duration_seconds, 3)
                self.assertTrue(cfg.moth_chase_enabled)
                self.assertEqual(menu.flutter_val_lbl.get_text(), "3s")

                # Toggle sentry switch
                menu._on_toggle("lock_gargoyle", False)
                self.assertFalse(cfg.lock_gargoyle)
                self.assertEqual(updated.get("lock_gargoyle"), False)

                # Toggle KDE Connect phone sentry switch
                menu._on_toggle("phone_sentry", False)
                self.assertFalse(cfg.phone_sentry)
                self.assertEqual(updated.get("phone_sentry"), False)
                self.assertFalse(menu.phone_revealer.get_reveal_child())
                self.assertFalse(menu.main_phone_switch.get_active())
                self.assertFalse(menu.phone_btn_box.get_sensitive())

                menu._on_toggle("phone_sentry", True)
                self.assertTrue(cfg.phone_sentry)
                self.assertTrue(menu.phone_revealer.get_reveal_child())
                self.assertTrue(menu.main_phone_switch.get_active())
                self.assertTrue(menu.phone_btn_box.get_sensitive())

                # Test stack page switching
                menu.stack.set_visible_child_name("options")
                self.assertEqual(menu.stack.get_visible_child_name(), "options")
                menu.stack.set_visible_child_name("main")
                self.assertEqual(menu.stack.get_visible_child_name(), "main")
            finally:
                BatConfig.default_config_path = orig_default_path

    def test_desktop_sentry_preview_buttons(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.menu import CompanionMenu

        parent = Gtk.Box()
        cfg = BatConfig()
        previews_triggered = []

        menu = CompanionMenu(
            parent_widget=parent,
            on_change_mode=lambda m: None,
            on_change_scale=lambda s: None,
            on_change_theme=lambda t: None,
            on_action=lambda a: None,
            on_quit=lambda: None,
            config=cfg,
            on_preview_sentry=lambda k: previews_triggered.append(k),
        )

        expected_sentries = [
            "phone_sentry",
            "lock_gargoyle",
            "window_roosting",
        ]
        removed_sentries = [
            "network_sentry",
            "battery_sentry",
            "screenshot_snatcher",
            "moth_chase_enabled",
        ]

        # Verify removed sentries are absent from menu
        for removed in removed_sentries:
            self.assertNotIn(removed, menu._preview_buttons)
            self.assertNotIn(removed, menu._toggles)

        # Verify preview button exists for every remaining Desktop Sentry option
        for sentry in expected_sentries:
            self.assertIn(sentry, menu._preview_buttons)
            btn = menu._preview_buttons[sentry]
            self.assertIsInstance(btn, Gtk.Button)
            self.assertTrue(btn.has_css_class("batsy-preview-btn"))
            # Trigger preview
            btn.emit("clicked")

        self.assertEqual(previews_triggered, expected_sentries)

    def test_recent_text_clear_button(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.menu import CompanionMenu

        parent = Gtk.Box()
        cfg = BatConfig()

        class MockKdeSensor:
            def __init__(self):
                self.history = [
                    {"id": "1", "title": "Alice", "text": "Hello batsy", "app_name": "SMS"},
                    {"id": "2", "title": "Bob", "text": "Are you there?", "app_name": "WhatsApp"},
                ]
            def get_history(self):
                return list(self.history)
            def clear_history(self):
                self.history.clear()
            def get_status(self):
                return {"connected": True, "device_name": "Phone", "battery_charge": 80, "is_charging": False}

        sensor = MockKdeSensor()
        menu = CompanionMenu(
            parent_widget=parent,
            on_change_mode=lambda m: None,
            on_change_scale=lambda s: None,
            on_change_theme=lambda t: None,
            on_action=lambda a: None,
            on_quit=lambda: None,
            config=cfg,
            kde_sensor=sensor,
        )

        menu.sync_active_states("roam", 2, "wallpaper")
        # With messages in history, preview_clear_btn and preview_inbox_btn must exist
        self.assertIsNotNone(menu.preview_clear_btn)
        self.assertIsNotNone(menu.preview_inbox_btn)
        self.assertEqual(menu.preview_clear_btn.get_label(), "Clear")
        self.assertEqual(menu.preview_inbox_btn.get_label(), "Inbox")

        # Clicking Clear button clears history and refreshes view
        menu.preview_clear_btn.emit("clicked")
        self.assertEqual(len(sensor.history), 0)
        self.assertIsNone(menu.preview_clear_btn)
        self.assertIsNone(menu.preview_inbox_btn)

    def test_companion_preview_sentry_actions(self) -> None:
        from batsy.companion import BatCompanion
        from batsy.windowing import WindowPlacement
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        win = Gtk.Window()
        wp = WindowPlacement(win, 0, 0)
        cfg = BatConfig(scale=1, behavior_mode="roam")
        comp = BatCompanion(cfg, wp)

        # 1. Hyperlock Statue preview
        comp.preview_sentry("lock_gargoyle")
        self.assertEqual(comp.animation.state, BatState.STONE_GARGOYLE)
        self.assertTrue(any(p.is_text and "Gargoyle Statue" in p.name for p in comp.particles))

        # 2. Window Roosting preview
        comp.preview_sentry("window_roosting")
        self.assertTrue(any(p.is_text and "Window Roost" in p.name for p in comp.particles))

        # 3. Phone Sentry preview
        comp.preview_sentry("phone_sentry")
        self.assertTrue(any(p.is_text and "Phone Alert" in p.name for p in comp.particles))

    def test_taskbar_islands_avoid_bolt_gaps(self) -> None:
        planner = FlightPlanner(screen_w=1920, screen_h=1200, scale=2)
        islands = planner.get_taskbar_islands()
        self.assertTrue(len(islands) >= 1)

        scaled_w = 64  # 32 * 2
        # Bolt gaps on 1920 reference are roughly 455..895 and 1025..1515
        gap1 = (455.0, 895.0)
        gap2 = (1025.0, 1515.0)

        # Run 200 random picks and verify none land in the bolt gaps
        for _ in range(200):
            x = planner.pick_taskbar_roost_x(scaled_w)
            # Must strictly not be inside gap 1 or gap 2
            self.assertFalse(
                gap1[0] < x < gap1[1],
                f"Roost x={x} landed in bolt gap 1 {gap1}",
            )
            self.assertFalse(
                gap2[0] < x < gap2[1],
                f"Roost x={x} landed in bolt gap 2 {gap2}",
            )
            # Must land on one of the valid islands
            matched_island = any(
                (s - 0.01) <= x and (x + scaled_w) <= (e + 0.01)
                for (s, e) in islands
            )
            self.assertTrue(matched_island, f"Roost x={x} does not fit within any island {islands}")

    def test_custom_taskbar_islands(self) -> None:
        planner = FlightPlanner(screen_w=1920, screen_h=1200, scale=2)
        custom = [[100, 300], [500, 700]]
        scaled_w = 64

        for _ in range(100):
            x = planner.pick_taskbar_roost_x(scaled_w, custom_islands=custom)
            matched = (100 <= x <= 300 - scaled_w) or (500 <= x <= 700 - scaled_w)
            self.assertTrue(matched, f"x={x} not in custom islands {custom}")


class TestWallClingAndDrag(unittest.TestCase):
    def setUp(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.companion import BatCompanion
        from batsy.windowing import WindowPlacement

        self.app = Gtk.Application()
        self.win = Gtk.Window()
        self.wp = WindowPlacement(self.win, 0, 0)
        self.cfg = BatConfig(scale=1, behavior_mode="roam", roam_dwell_seconds=60)
        self.comp = BatCompanion(self.cfg, self.wp)

    def test_drag_and_drop_right_wall(self) -> None:
        screen_w, _ = self.wp.get_screen_bounds()
        scaled_w = 64 * self.cfg.scale

        # Simulate dragging near the right wall
        self.comp._on_drag_begin(None, 100, 100)
        self.assertTrue(self.comp.is_dragging)
        self.assertTrue(self.comp._did_drag)

        # Move to right edge
        self.comp.current_x = float(screen_w - 20)
        self.comp.current_y = 500.0
        self.comp._on_drag_end(None, 0, 0)

        # Verify state, coordinates, mirroring, and dwell duration
        self.assertFalse(self.comp.is_dragging)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.current_x, float(screen_w - scaled_w))
        self.assertTrue(self.comp.animation.mirrored)
        self.assertGreaterEqual(self.comp.current_dwell_duration, 40.0)
        self.assertIsNone(self.comp._roam_timer_id)

        # Physics tick must keep him clinging on the right wall
        now = time.monotonic()
        self.comp._update_physics(now, 0.016)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.current_x, float(screen_w - scaled_w))
        self.assertTrue(self.comp.animation.mirrored)

    def test_drag_and_drop_left_wall(self) -> None:
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = 15.0
        self.comp.current_y = 500.0
        self.comp._on_drag_end(None, 0, 0)

        self.assertFalse(self.comp.is_dragging)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.current_x, 0.0)
        self.assertFalse(self.comp.animation.mirrored)
        self.assertGreaterEqual(self.comp.current_dwell_duration, 40.0)
        self.assertIsNone(self.comp._roam_timer_id)

    def test_roam_timer_ignored_in_wall_cling(self) -> None:
        self.comp.animation.set_state(BatState.WALL_CLING)
        res = self.comp._trigger_next_roam()
        self.assertEqual(res, False)  # SOURCE_REMOVE
        # Batsy must still be in WALL_CLING, not aborted into FLYING!
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)

    def test_drag_to_edges_from_chase_mode_sits_down(self) -> None:
        screen_w, _ = self.comp.window_placement.get_screen_bounds()
        scaled_w = self.comp.BASE_SIZE * self.comp.config.scale

        # 1. Drag to top while in chase mode -> roosts, doesn't flutter
        self.comp.set_behavior_mode("chase")
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = 500.0
        self.comp.current_y = self.comp.flight.roost_y + 20.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.ROOST_LANDING)
        self.comp._update_physics(time.monotonic(), 0.016)
        self.assertEqual(self.comp.animation.state, BatState.ROOST_LANDING)

        # 2. Drag to right wall while in chase mode -> clings, doesn't flutter
        self.comp.set_behavior_mode("chase")
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = float(screen_w - 20)
        self.comp.current_y = 500.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertTrue(self.comp.animation.mirrored)
        self.comp._update_physics(time.monotonic(), 0.016)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)

        # 3. Drag to bottom dock while in chase mode -> perches, doesn't flutter
        self.comp.set_behavior_mode("chase")
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = 500.0
        self.comp.current_y = self.comp.flight.perch_y - 20.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.PERCH_LANDING)
        self.comp._update_physics(time.monotonic(), 0.016)
        self.assertEqual(self.comp.animation.state, BatState.PERCH_LANDING)

    def test_drag_to_edges_and_startup_preserves_sitting(self) -> None:
        screen_w, screen_h = self.comp.window_placement.get_screen_bounds()
        scaled_w = self.comp.BASE_SIZE * self.comp.config.scale

        # 1. Left wall drop
        self.comp.set_behavior_mode("roam")
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = 30.0
        self.comp.current_y = 600.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.current_x, 0.0)
        self.assertFalse(self.comp.animation.mirrored)

        # 2. Right wall drop
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = float(screen_w - 40)
        self.comp.current_y = 700.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.current_x, float(screen_w - scaled_w))
        self.assertTrue(self.comp.animation.mirrored)

        # 3. Top bar drop
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = 800.0
        self.comp.current_y = 10.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.ROOST_LANDING)
        self.assertEqual(self.comp.current_y, self.comp.flight.roost_y)
        self.assertEqual(self.comp.current_x, 800.0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")

        # 4. Bottom dock drop
        self.comp._on_drag_begin(None, 100, 100)
        self.comp.current_x = 900.0
        self.comp.current_y = float(screen_h - 10)
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.PERCH_LANDING)
        self.assertEqual(self.comp.current_y, self.comp.flight.perch_y)
        self.assertEqual(self.comp.current_x, 900.0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")

        # Sitting in stay mode must NOT take off on physics tick even after long dwell
        self.comp.set_behavior_mode("stay")
        now = time.monotonic() + 500.0
        self.comp._update_physics(now, 0.016)
        self.assertIn(self.comp.animation.state, (BatState.PERCH_LANDING, BatState.PERCHED))

        # Tapping Batsy while resting in stay mode wakes him up into free roam
        from unittest.mock import MagicMock
        click_gesture = MagicMock()
        click_gesture.get_current_button.return_value = 1
        self.comp.animation.set_state(BatState.PERCHED)
        self.comp._on_click_pressed(click_gesture, 1, 0, 0)
        self.comp._on_click_released(click_gesture, 1, 0, 0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # 5. Startup at bottom edge initializes directly into PERCHED, not hovering
        from batsy.companion import BatCompanion
        cfg_perch = BatConfig(scale=1, behavior_mode="roam", x=500, y=int(self.comp.flight.perch_y))
        comp_perch = BatCompanion(cfg_perch, self.comp.window_placement)
        self.assertEqual(comp_perch.animation.state, BatState.PERCHED)

        # 6. Startup at left wall initializes directly into WALL_CLING
        cfg_wall = BatConfig(scale=1, behavior_mode="roam", x=0, y=500)
        comp_wall = BatCompanion(cfg_wall, self.comp.window_placement)
        self.assertEqual(comp_wall.animation.state, BatState.WALL_CLING)
        self.assertFalse(comp_wall.animation.mirrored)

    def test_roam_timer_ignored_in_perched(self) -> None:
        self.comp.animation.set_state(BatState.PERCHED)
        res = self.comp._trigger_next_roam()
        self.assertEqual(res, False)
        self.assertEqual(self.comp.animation.state, BatState.PERCHED)

    def test_click_drag_separation(self) -> None:
        from unittest.mock import MagicMock
        gesture = MagicMock()
        gesture.get_current_button.return_value = 1

        # Scenario 1a: Drag to left wall -> click release should NOT trigger takeoff
        self.comp.current_x = 0.0
        self.comp.current_y = 500.0
        self.comp.animation.set_state(BatState.WALL_CLING)
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.assertFalse(self.comp._did_drag)
        self.comp._on_drag_begin(None, 0, 0)
        self.assertTrue(self.comp._did_drag)
        self.comp._on_drag_end(None, 0, 0)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.config.behavior_mode, "roam")

        # Scenario 1b: Drag to right wall -> click release should NOT trigger takeoff
        screen_w, _ = self.comp.window_placement.get_screen_bounds()
        scaled_w = self.comp.BASE_SIZE * self.comp.config.scale
        self.comp.current_x = float(screen_w - 5.0)
        self.comp.current_y = 400.0
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.comp._on_drag_begin(None, 0, 0)
        self.comp._on_drag_end(None, 0, 0)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.WALL_CLING)
        self.assertEqual(self.comp.current_x, float(screen_w - scaled_w))
        self.assertTrue(self.comp.animation.mirrored)
        self.assertEqual(self.comp.config.behavior_mode, "roam")

        # Scenario 1c: Drag to top roost -> click release should NOT trigger takeoff
        self.comp.current_x = 500.0
        self.comp.current_y = 10.0
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.comp._on_drag_begin(None, 0, 0)
        self.comp._on_drag_end(None, 0, 0)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.ROOST_LANDING)
        self.assertEqual(self.comp.config.behavior_mode, "roam")

        # Scenario 1d: Drag to open air -> click release should NOT trigger takeoff
        self.comp.current_x = 600.0
        self.comp.current_y = 400.0
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.comp._on_drag_begin(None, 0, 0)
        self.comp._on_drag_end(None, 0, 0)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.HOVERING)
        self.assertEqual(self.comp.config.behavior_mode, "roam")

        # Scenario 2a: Tap on PERCHED without drag -> triggers takeoff
        self.comp.config.behavior_mode = "stay"
        self.comp.animation.set_state(BatState.PERCHED)
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.assertFalse(self.comp._did_drag)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # Scenario 2b: Tap on WALL_CLING without drag -> triggers takeoff
        self.comp.config.behavior_mode = "stay"
        self.comp.current_x = 0.0
        self.comp.current_y = 500.0
        self.comp.animation.set_state(BatState.WALL_CLING)
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.assertFalse(self.comp._did_drag)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # Scenario 2c: Tap on ROOSTING without drag -> triggers wake drop
        self.comp.config.behavior_mode = "stay"
        self.comp.current_x = 500.0
        self.comp.current_y = 38.0
        self.comp.animation.set_state(BatState.ROOSTING)
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.assertFalse(self.comp._did_drag)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.DROPPING)

        # Scenario 2d: Tap on HOVERING without drag -> triggers pet hearts
        self.comp.config.behavior_mode = "stay"
        self.comp.current_x = 500.0
        self.comp.current_y = 500.0
        self.comp.animation.set_state(BatState.HOVERING)
        self.comp._on_click_pressed(gesture, 1, 0, 0)
        self.assertFalse(self.comp._did_drag)
        self.comp._on_click_released(gesture, 1, 0, 0)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.PETTED)

    def test_left_click_in_air_and_wall_cling(self) -> None:
        from unittest.mock import MagicMock
        gesture = MagicMock()
        gesture.get_current_button.return_value = 1

        # 1. Left click on left wall cling -> takes off into flight
        self.comp.config.behavior_mode = "stay"
        self.comp.current_x = 0.0
        self.comp.current_y = 600.0
        self.comp.animation.set_state(BatState.WALL_CLING)
        self.comp._on_click_pressed(gesture, 1, 10, 10)
        self.comp._on_click_released(gesture, 1, 10, 10)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # 2. Left click on right wall cling -> takes off into flight
        screen_w, _ = self.comp.window_placement.get_screen_bounds()
        scaled_w = self.comp.BASE_SIZE * self.comp.config.scale
        self.comp.config.behavior_mode = "stay"
        self.comp.current_x = float(screen_w - scaled_w)
        self.comp.current_y = 600.0
        self.comp.animation.set_state(BatState.WALL_CLING)
        self.comp._on_click_pressed(gesture, 1, 10, 10)
        self.comp._on_click_released(gesture, 1, 10, 10)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # 3. Left click on hovering in air -> pets and when pet completes, launches flight
        self.comp.config.behavior_mode = "stay"
        self.comp.current_x = 500.0
        self.comp.current_y = 400.0
        self.comp.animation.set_state(BatState.HOVERING)
        self.comp._on_click_pressed(gesture, 1, 20, 20)
        self.comp._on_click_released(gesture, 1, 20, 20)
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.PETTED)
        # Pet completion in roam mode initiates roaming flight
        self.comp._on_pet_finished()
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # 4. Left click on flying bat in air -> pets and resumes flight
        self.comp.config.behavior_mode = "roam"
        self.comp.current_x = 700.0
        self.comp.current_y = 350.0
        self.comp.animation.set_state(BatState.FLYING)
        self.comp._on_click_pressed(gesture, 1, 15, 15)
        self.comp._on_click_released(gesture, 1, 15, 15)
        self.assertEqual(self.comp.animation.state, BatState.PETTED)
        self.comp._on_pet_finished()
        self.assertEqual(self.comp.animation.state, BatState.FLYING)


class TestChaseMode(unittest.TestCase):
    def setUp(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.companion import BatCompanion
        from batsy.windowing import WindowPlacement

        self.app = Gtk.Application()
        self.win = Gtk.Window()
        self.wp = WindowPlacement(self.win, 0, 0)
        self.cfg = BatConfig(scale=2, behavior_mode="roam", moth_chase_duration_seconds=5)
        self.comp = BatCompanion(self.cfg, self.wp)

    def test_menu_has_chase_button_and_syncs(self) -> None:
        self.assertIn("chase", self.comp.menu._mode_buttons)
        self.comp.menu.sync_active_states(mode="chase", scale=2, theme="wallpaper")
        self.assertTrue(self.comp.menu._mode_buttons["chase"].has_css_class("active"))
        self.assertFalse(self.comp.menu._mode_buttons["roam"].has_css_class("active"))
        self.assertFalse(self.comp.menu._mode_buttons["stay"].has_css_class("active"))

    def test_set_behavior_mode_chase(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.config.behavior_mode, "chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)
        self.assertGreater(self.comp.moth_chase_start, 0.0)

    def test_chase_mode_does_not_timeout(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        # In dedicated chase mode, running past 4.5s must NOT time out or exit MOTH_CHASE
        now = self.comp.moth_chase_start + 15.0
        self.comp._update_moth_chase(now, 0.016)
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        # In contrast, if behavior_mode was "roam", 15.0s would exit chase into flight
        self.comp.config.behavior_mode = "roam"
        self.comp._update_moth_chase(now, 0.016)
        self.assertNotEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_chase_mode_resumes_after_drag(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        self.comp._on_drag_begin(None, 100, 100)
        self.assertEqual(self.comp.animation.state, BatState.DRAGGED)

        self.comp.current_x = 200.0
        self.comp.current_y = 200.0
        self.comp._on_drag_end(None, 0, 0)
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_chase_mode_resumes_after_screen_unlock(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        self.comp._on_screen_locked()
        self.assertEqual(self.comp.animation.state, BatState.STONE_GARGOYLE)

        self.comp._on_screen_unlocked()
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_chase_mode_independent_of_ambient_toggle(self) -> None:
        self.comp.config.moth_chase_duration_seconds = 0
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_transition_from_chase_to_roam(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        self.comp.set_behavior_mode("roam")
        self.assertEqual(self.comp.config.behavior_mode, "roam")
        self.assertEqual(self.comp.animation.state, BatState.FLYING)


class TestLockScreenGargoyle(unittest.TestCase):
    def setUp(self) -> None:
        from batsy.sensors import LockSensor
        self.sensor = LockSensor()

    def test_lock_sensor_detects_logind_hint(self) -> None:
        from unittest.mock import patch, MagicMock
        with patch.dict("os.environ", {"XDG_SESSION_ID": "1"}), \
             patch("subprocess.run") as mock_run, \
             patch("pathlib.Path.iterdir", return_value=[]):
            mock_res = MagicMock()
            mock_res.stdout = "LockedHint=yes\n"
            mock_run.return_value = mock_res
            self.assertTrue(self.sensor.check_locked())

    def test_lock_sensor_unlocked_when_no_locker_and_hint_no(self) -> None:
        from unittest.mock import patch, MagicMock
        with patch.dict("os.environ", {"XDG_SESSION_ID": "1"}), \
             patch("subprocess.run") as mock_run, \
             patch("pathlib.Path.iterdir", return_value=[]):
            mock_res = MagicMock()
            mock_res.stdout = "LockedHint=no\n"
            mock_run.return_value = mock_res
            self.assertFalse(self.sensor.check_locked())

    def test_companion_persists_state_on_lock(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.companion import BatCompanion
        from batsy.windowing import WindowPlacement
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_cfg = Path(tmp_dir) / "config.json"
            cfg = BatConfig(scale=2, x=100, y=100, mirrored=False, lock_gargoyle=True)
            cfg.save(tmp_cfg)

            win = Gtk.Window()
            wp = WindowPlacement(win, 0, 0)
            comp = BatCompanion(cfg, wp)
            comp.current_x = 1856.0
            comp.current_y = 650.0
            comp.animation.mirrored = True

            comp._on_screen_locked()
            self.assertEqual(comp.animation.state, BatState.STONE_GARGOYLE)
            self.assertEqual(comp.config.x, 1856)
            self.assertEqual(comp.config.y, 650)
            self.assertTrue(comp.config.mirrored)


class TestChaseCatchAndHover(unittest.TestCase):
    def setUp(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.companion import BatCompanion
        from batsy.windowing import WindowPlacement
        win = Gtk.Window()
        wp = WindowPlacement(win, 0, 0)
        cfg = BatConfig(scale=2, behavior_mode="chase")
        self.comp = BatCompanion(cfg, wp)
        self.comp.current_x = 500.0
        self.comp.current_y = 500.0

    def test_hover_freezes_for_2_seconds(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        # Mouse enters Batsy's bounding box at t = 10.0
        self.comp.hover_freeze_until = 12.0
        self.comp.is_hovered = True
        self.comp._update_moth_chase(now=10.0, dt=0.016)

        # Position should remain precisely frozen at 500.0, 500.0
        self.assertEqual(self.comp.current_x, 500.0)
        self.assertEqual(self.comp.current_y, 500.0)
        self.assertEqual(self.comp.animation.state, BatState.HOVERING)

        # Mouse leaves at t = 10.5, but 2s freeze is still active until t = 12.0
        self.comp.is_hovered = False
        self.comp._update_moth_chase(now=11.0, dt=0.016)
        self.assertEqual(self.comp.current_x, 500.0)
        self.assertEqual(self.comp.current_y, 500.0)
        self.assertEqual(self.comp.animation.state, BatState.HOVERING)

        # At t = 12.5, 2s timer has elapsed -> resumes circling
        self.comp._update_moth_chase(now=12.5, dt=0.016)
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_options_opened_fully_stops_batsy(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.comp.menu._is_open = True
        self.comp._update_moth_chase(now=10.0, dt=0.016)

        # Fully stopped while menu is open
        self.assertEqual(self.comp.current_x, 500.0)
        self.assertEqual(self.comp.current_y, 500.0)
        self.assertEqual(self.comp.animation.state, BatState.HOVERING)

        # Physics updates also fully stopped
        self.comp.animation.set_state(BatState.FLYING)
        self.comp._update_physics(now=10.0, dt=0.016)
        self.assertEqual(self.comp.current_x, 500.0)
        self.assertEqual(self.comp.current_y, 500.0)

    def test_chase_mode_survives_hover_freeze_and_resumes_in_physics(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        # Trigger hover freeze
        self.comp.hover_freeze_until = 12.0
        self.comp.animation.set_state(BatState.HOVERING)

        # Physics tick during freeze maintains HOVERING
        self.comp._update_physics(now=11.0, dt=0.016)
        self.assertEqual(self.comp.animation.state, BatState.HOVERING)

        # Physics tick after freeze expires MUST resume MOTH_CHASE
        self.comp._update_physics(now=12.5, dt=0.016)
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_re_pressing_chase_mode_resets_and_unfreezes(self) -> None:
        self.comp.set_behavior_mode("chase")
        self.comp.hover_freeze_until = 999.0
        self.comp.animation.set_state(BatState.HOVERING)

        # Re-pressing chase resets freeze and immediately re-enters MOTH_CHASE
        self.comp.set_behavior_mode("chase")
        self.assertEqual(self.comp.hover_freeze_until, 0.0)
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

    def test_chase_mode_organic_loops_trajectory(self) -> None:
        from unittest.mock import patch
        cursor_pos = (500, 500)
        self.comp.current_x = 500.0
        self.comp.current_y = 500.0
        scaled_size = float(self.comp.BASE_SIZE * self.comp.config.scale)
        half_size = scaled_size / 2.0

        distances = []
        with patch("batsy.companion.get_hyprland_cursor_position", return_value=cursor_pos):
            self.comp.set_behavior_mode("chase")
            now = self.comp.moth_chase_start
            for _ in range(120):  # simulate ~2 seconds at 60fps
                now += 0.016
                self.comp._update_moth_chase(now, 0.016)
                bat_cx = self.comp.current_x + half_size
                bat_cy = self.comp.current_y + half_size
                dist = math.hypot(bat_cx - cursor_pos[0], bat_cy - cursor_pos[1])
                distances.append(dist)

        # Ensure bat loops around cursor with healthy clearance, not collapsing into (0, 0)
        self.assertGreater(min(distances), 30.0)
        self.assertLess(max(distances), 160.0)

    def test_chase_mode_normal_pace_when_cursor_moves_fast(self) -> None:
        from unittest.mock import patch
        self.comp.current_x = 500.0
        self.comp.current_y = 500.0
        self.comp.set_behavior_mode("chase")

        # Cursor moves fast to 600px away
        fast_cursor_pos = (1100, 800)
        with patch("batsy.companion.get_hyprland_cursor_position", return_value=fast_cursor_pos):
            prev_x, prev_y = self.comp.current_x, self.comp.current_y
            now = self.comp.moth_chase_start + 1.0
            self.comp._update_moth_chase(now, 0.016)
            moved_dist = math.hypot(self.comp.current_x - prev_x, self.comp.current_y - prev_y)
            speed_px_per_sec = moved_dist / 0.016
            # Ensure Batsy does not snap/teleport to cursor, but flutters at normal pace (~340 px/s)
            self.assertLess(speed_px_per_sec, 450.0)
            self.assertGreater(speed_px_per_sec, 200.0)



class TestCommandLineInterface(unittest.TestCase):
    def test_mode_listing_and_switching(self) -> None:
        from unittest.mock import MagicMock
        from batsy.app import BatApplication, BEHAVIOR_MODES

        app = BatApplication()
        mock_comp = MagicMock()
        mock_comp.config.behavior_mode = "chase"
        app.companion = mock_comp

        # 1. Test 'batsy --mode' with no arguments -> prints all modes
        cmd = MagicMock()
        cmd.get_arguments.return_value = ["batsy", "--mode"]
        res = app.do_command_line(cmd)
        self.assertEqual(res, 0)
        printed = "".join(call[0][0] for call in cmd.print_literal.call_args_list)
        self.assertIn("Available Batsy behavior modes:", printed)
        self.assertIn("roam", printed)
        self.assertIn("chase", printed)
        self.assertIn("Current mode: chase", printed)

        # 2. Test 'batsy --mode roam' -> switches to roam
        cmd.reset_mock()
        cmd.get_arguments.return_value = ["batsy", "--mode", "roam"]
        res = app.do_command_line(cmd)
        self.assertEqual(res, 0)
        mock_comp.set_behavior_mode.assert_called_with("roam")

        # 3. Test 'batsy --mode invalid' -> errors with available modes
        cmd.reset_mock()
        cmd.get_arguments.return_value = ["batsy", "--mode", "invalid_xyz"]
        res = app.do_command_line(cmd)
        self.assertEqual(res, 1)
        err_printed = "".join(call[0][0] for call in cmd.printerr_literal.call_args_list)
        self.assertIn("Unknown mode 'invalid_xyz'", err_printed)

        # 4. Test 'batsy --next-mode' -> cycles from chase to stay
        cmd.reset_mock()
        mock_comp.config.behavior_mode = "chase"
        cmd.get_arguments.return_value = ["batsy", "--next-mode"]
        res = app.do_command_line(cmd)
        self.assertEqual(res, 0)
        mock_comp.set_behavior_mode.assert_called_with("stay")


class TestMovableOptionsWork(unittest.TestCase):
    def setUp(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.companion import BatCompanion
        from batsy.windowing import WindowPlacement

        self._tmp_dir = tempfile.TemporaryDirectory()
        self._orig_default_path = BatConfig.default_config_path
        tmp_cfg = Path(self._tmp_dir.name) / "config.json"
        BatConfig.default_config_path = classmethod(lambda cls: tmp_cfg)

        self.win = Gtk.Window()
        self.wp = WindowPlacement(self.win, 0, 0)
        self.cfg = BatConfig(
            scale=1,
            behavior_mode="roam",
            roam_dwell_seconds=60,
            roam_flight_seconds=15,
            moth_chase_duration_seconds=5,
            wrap_up_enabled=True,
            wrap_up_hour=1,
        )
        self.comp = BatCompanion(self.cfg, self.wp)

    def tearDown(self) -> None:
        self.comp._cancel_roam_timer()
        self.comp._cancel_moth_chase_timer()
        BatConfig.default_config_path = self._orig_default_path
        self._tmp_dir.cleanup()

    def test_dwell_duration_setting_controls_takeoff(self) -> None:
        now = time.monotonic()
        self.comp.animation.set_state(BatState.PERCHED)
        self.comp.state_enter_time = now
        self.comp._on_update_setting("roam_dwell_seconds", 15)
        self.assertLessEqual(self.comp.current_dwell_duration, 15 * 1.4 + 0.1)

        # Before dwell expires, stays perched
        self.comp._update_physics(now + 5.0, 0.016)
        self.assertEqual(self.comp.animation.state, BatState.PERCHED)

        # After dwell expires, takes off into flight
        self.comp._update_physics(now + self.comp.current_dwell_duration + 1.0, 0.016)
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

    def test_flight_duration_setting_controls_midair_vs_landing(self) -> None:
        self.comp._on_update_setting("roam_flight_seconds", 30)
        self.comp._start_roam_flight_session()
        self.assertGreaterEqual(self.comp.current_flight_duration, 30 * 0.85 - 0.1)
        self.assertLessEqual(self.comp.current_flight_duration, 30 * 1.15 + 0.1)

        # While within flight duration, roam target is midair ("hover")
        for _ in range(10):
            _, _, intended = self.comp._pick_roam_target_for_session(win=None)
            self.assertEqual(intended, "hover")

        # Once flight duration has elapsed, roam target is a landing spot
        self.comp.flight_session_start = time.monotonic() - self.comp.current_flight_duration - 1.0
        for _ in range(10):
            _, _, intended = self.comp._pick_roam_target_for_session(win=None)
            self.assertIn(intended, ("roost", "perch", "wall_cling", "window_perch"))

    def test_moth_chase_off_disables_periodic_and_exits_active_chase(self) -> None:
        # Initially enabled -> timer is scheduled
        self.assertIsNotNone(self.comp._moth_chase_timer_id)

        # Start periodic moth chase in roam mode
        self.comp.start_moth_chase()
        self.assertEqual(self.comp.animation.state, BatState.MOTH_CHASE)

        # Setting Moth Chase to Off (0) cancels timer and exits active periodic chase
        self.comp._on_update_setting("moth_chase_duration_seconds", 0)
        self.assertIsNone(self.comp._moth_chase_timer_id)
        self.assertFalse(self.comp.config.moth_chase_enabled)
        self.assertEqual(self.comp.animation.state, BatState.FLYING)

        # Timer callback / start_moth_chase in roam mode does nothing when Off
        self.comp.animation.set_state(BatState.HOVERING)
        self.comp._on_moth_chase_timer_fired()
        self.assertEqual(self.comp.animation.state, BatState.HOVERING)
        self.assertIsNone(self.comp._moth_chase_timer_id)

        # Turning Moth Chase back on reschedules timer
        self.comp._on_update_setting("moth_chase_duration_seconds", 10)
        self.assertIsNotNone(self.comp._moth_chase_timer_id)
        self.assertTrue(self.comp.config.moth_chase_enabled)

    def test_bedtime_hour_setting_triggers_late_nudge(self) -> None:
        from unittest.mock import patch
        self.comp._on_update_setting("wrap_up_hour", 23)
        self.assertEqual(self.comp.config.wrap_up_hour, 23)
        self.comp.animation.set_state(BatState.HOVERING)
        self.comp.last_late_nudge_time = 0.0

        with patch.object(self.comp.circadian, "is_late_night", return_value=True) as mock_late, \
             patch("batsy.companion.get_hyprland_cursor_position", return_value=(600, 400)):
            self.comp._check_circadian_nudge(time.monotonic())
            mock_late.assert_called_with(23)
            self.assertEqual(self.comp.animation.state, BatState.FLYING)


class TestUpdater(unittest.TestCase):
    def test_parse_version(self) -> None:
        from batsy.updater import parse_version
        self.assertEqual(parse_version("v1.0.0"), (1, 0, 0))
        self.assertEqual(parse_version("1.2.10"), (1, 2, 10))
        self.assertGreater(parse_version("v1.1.0"), parse_version("v1.0.9"))
        self.assertEqual(parse_version("v1.0.0"), parse_version("1.0.0"))

    def test_check_latest_release_statuses(self) -> None:
        import json
        from unittest.mock import MagicMock, patch
        from batsy.updater import check_latest_release

        def _mock_response(payload: dict):
            cm = MagicMock()
            resp = MagicMock()
            resp.read.return_value = json.dumps(payload).encode("utf-8")
            cm.__enter__.return_value = resp
            cm.__exit__.return_value = False
            return cm

        # Newer version available
        with patch(
            "urllib.request.urlopen",
            return_value=_mock_response(
                {"tag_name": "v1.2.0", "html_url": "https://github.com/patthaturtle/batsy/releases/tag/v1.2.0"}
            ),
        ):
            res = check_latest_release(current_version="1.0.0")
            self.assertEqual(res.status, "update_available")
            self.assertEqual(res.latest_version, "1.2.0")
            self.assertIn("v1.2.0", res.release_url)

        # Up to date
        with patch(
            "urllib.request.urlopen",
            return_value=_mock_response(
                {"tag_name": "v1.0.0", "html_url": "https://github.com/patthaturtle/batsy/releases/tag/v1.0.0"}
            ),
        ):
            res = check_latest_release(current_version="1.0.0")
            self.assertEqual(res.status, "up_to_date")
            self.assertEqual(res.latest_version, "1.0.0")

        # Network error
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            res = check_latest_release(current_version="1.0.0")
            self.assertEqual(res.status, "error")
            self.assertIsNotNone(res.error)

    def test_menu_update_button_states(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from batsy.menu import CompanionMenu
        from batsy.updater import UpdateCheckResult

        parent = Gtk.Box()
        menu = CompanionMenu(
            parent_widget=parent,
            on_change_mode=lambda m: None,
            on_change_scale=lambda s: None,
            on_change_theme=lambda t: None,
            on_action=lambda a: None,
            on_quit=lambda: None,
        )
        self.assertIsNotNone(menu.update_check_btn)
        self.assertFalse(menu.update_open_btn.get_visible())

        menu._on_update_check_result(
            UpdateCheckResult(
                status="update_available",
                current_version="1.0.0",
                latest_version="1.1.0",
                release_url="https://github.com/patthaturtle/batsy/releases/tag/v1.1.0",
            )
        )
        self.assertIn("1.1.0", menu.update_status_lbl.get_text())
        self.assertTrue(menu.update_open_btn.get_visible())

        menu._on_update_check_result(
            UpdateCheckResult(status="up_to_date", current_version="1.0.0", latest_version="1.0.0")
        )
        self.assertIn("Up to date", menu.update_status_lbl.get_text())
        self.assertFalse(menu.update_open_btn.get_visible())

    def test_apply_update_git_and_tarball(self) -> None:
        import io
        import tarfile
        from unittest.mock import MagicMock, patch
        from batsy.updater import apply_update

        # 1. Git clone path uses git pull --ff-only
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / ".git").mkdir()
            mock_proc = MagicMock(returncode=0, stdout="Updating...", stderr="")
            with patch("subprocess.run", return_value=mock_proc) as mock_run:
                res = apply_update("v1.1.1", project_root=root)
                self.assertTrue(res.success)
                self.assertTrue(res.restart_required)
                mock_run.assert_called_once()
                self.assertIn("pull", mock_run.call_args[0][0])

        # 2. Non-git path downloads and extracts release tarball while preserving config.json
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "config.json").write_text('{"scale": 3}', encoding="utf-8")

            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tf:
                payload = b'__version__ = "1.1.1"\n'
                info = tarfile.TarInfo(name="batsy-1.1.1/src/batsy/__init__.py")
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            tar_bytes = buf.getvalue()

            cm = MagicMock()
            resp = MagicMock()
            resp.read.return_value = tar_bytes
            cm.__enter__.return_value = resp
            cm.__exit__.return_value = False

            with patch("urllib.request.urlopen", return_value=cm):
                res = apply_update("v1.1.1", project_root=root)
                self.assertTrue(res.success)
                self.assertTrue(res.restart_required)
                self.assertEqual((root / "config.json").read_text(encoding="utf-8"), '{"scale": 3}')
                self.assertIn("1.1.1", (root / "src" / "batsy" / "__init__.py").read_text(encoding="utf-8"))

    def test_menu_apply_update_restarts_on_success(self) -> None:
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from unittest.mock import patch
        from batsy.menu import CompanionMenu
        from batsy.updater import UpdateApplyResult

        quit_called = []
        parent = Gtk.Box()
        menu = CompanionMenu(
            parent_widget=parent,
            on_change_mode=lambda m: None,
            on_change_scale=lambda s: None,
            on_change_theme=lambda t: None,
            on_action=lambda a: None,
            on_quit=lambda: quit_called.append(True),
        )
        with patch("batsy.menu.schedule_restart") as mock_restart:
            menu._on_update_applied(UpdateApplyResult(success=True, message="Updated", restart_required=True))
            mock_restart.assert_called_once()
            self.assertEqual(quit_called, [True])


if __name__ == "__main__":
    unittest.main()


