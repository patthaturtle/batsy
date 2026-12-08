"""Configuration persistence for Batsy companion."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
import os
from pathlib import Path

_LOGGER = logging.getLogger(__name__)


@dataclass
class BatConfig:
    scale: int = 2
    behavior_mode: str = "roam"  # "roam", "window", "roost", "perch", "chase", "stay"
    theme: str = "wallpaper"     # "wallpaper", "classic", "vampire", "ghost"
    speed: float = 1.0
    x: int = 500
    y: int = 150
    mirrored: bool = False
    # Feature Toggles & Sanctuary Parameters
    wrap_up_enabled: bool = True
    wrap_up_hour: int = 1  # 0..23 (e.g. 1 for 1:00 AM)
    phone_sentry: bool = True
    lock_gargoyle: bool = True
    window_roosting: bool = True
    roam_dwell_seconds: int = 60  # Default rest duration at perches during free roam (seconds)
    roam_flight_seconds: int = 15  # Flight duration between perches during free roam (seconds)
    moth_chase_duration_seconds: int = 5  # Duration of periodic moth chase (0 = Off)
    taskbar_islands: list[list[int]] | None = None  # Optional custom taskbar island pixel spans [[start, end], ...]

    @property
    def moth_chase_enabled(self) -> bool:
        """True when periodic moth chasing is enabled (duration > 0)."""
        return self.moth_chase_duration_seconds > 0

    @classmethod
    def default_config_path(cls) -> Path:
        config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        return config_home / "batsy" / "config.json"

    @classmethod
    def load(cls, path: Path | None = None) -> BatConfig:
        config_path = path or cls.default_config_path()
        if not config_path.exists():
            # Check old bat-companion path for migration
            old_path = config_path.parent.parent / "bat-companion" / "config.json"
            if old_path.exists():
                config_path = old_path
            else:
                return cls()
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return cls()
            raw_islands = data.get("taskbar_islands")
            taskbar_islands = None
            if isinstance(raw_islands, list):
                taskbar_islands = [
                    [int(pair[0]), int(pair[1])]
                    for pair in raw_islands
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2
                ]
            raw_flutter = int(data.get("moth_chase_duration_seconds", 5))
            if data.get("moth_chase_enabled") is False and "moth_chase_duration_seconds" not in data:
                raw_flutter = 0
            return cls(
                scale=max(1, min(4, int(data.get("scale", 2)))),
                behavior_mode=str(data.get("behavior_mode", "roam")),
                theme=str(data.get("theme", "wallpaper")),
                speed=max(0.2, min(3.0, float(data.get("speed", 1.0)))),
                x=int(data.get("x", 500)),
                y=int(data.get("y", 150)),
                mirrored=bool(data.get("mirrored", False)),
                wrap_up_enabled=bool(data.get("wrap_up_enabled", True)),
                wrap_up_hour=max(0, min(23, int(data.get("wrap_up_hour", 1)))),
                phone_sentry=bool(data.get("phone_sentry", True)),
                lock_gargoyle=bool(data.get("lock_gargoyle", True)),
                window_roosting=bool(data.get("window_roosting", True)),
                roam_dwell_seconds=max(15, min(300, int(data.get("roam_dwell_seconds", 60)))),
                roam_flight_seconds=max(5, min(300, int(data.get("roam_flight_seconds", 15)))),
                moth_chase_duration_seconds=max(0, min(60, raw_flutter)),
                taskbar_islands=taskbar_islands,
            )
        except Exception as err:
            _LOGGER.warning("Could not read config %s: %s", config_path, err)
            return cls()

    def save(self, path: Path | None = None) -> None:
        config_path = path or self.default_config_path()
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except Exception as err:
            _LOGGER.warning("Could not write config %s: %s", config_path, err)
