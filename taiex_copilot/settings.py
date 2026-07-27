import json
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Any, Dict, List


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config" / "default.json"
DEFAULT_DB_PATH = ROOT / "data" / "taiex_copilot.db"


@dataclass(frozen=True)
class SessionConfig:
    start: time
    end: time


@dataclass(frozen=True)
class AppSettings:
    timezone: str
    day_session: SessionConfig
    night_session: SessionConfig
    holidays: List[str]
    day_volume_threshold: int
    night_volume_threshold: int
    day_price_threshold: int
    night_price_threshold: int
    cooldown_seconds: int
    yellow_stale_seconds: int
    red_stale_seconds: int
    heartbeat_stale_seconds: int
    max_tick_lateness_seconds: int
    telegram_chat_id: str
    simulation_notifications: bool
    risk_notifications: bool

    def threshold_for(self, session: str) -> Dict[str, int]:
        prefix = "day" if session == "day" else "night"
        return {
            "volume": int(getattr(self, f"{prefix}_volume_threshold")),
            "price": int(getattr(self, f"{prefix}_price_threshold")),
        }


def _parse_time(value: str) -> time:
    hour, minute = (int(part) for part in value.split(":"))
    return time(hour, minute)


def load_defaults(path: Path = DEFAULT_CONFIG_PATH) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def settings_from_dict(values: Dict[str, Any]) -> AppSettings:
    return AppSettings(
        timezone=str(values["timezone"]),
        day_session=SessionConfig(
            _parse_time(values["day_session"]["start"]),
            _parse_time(values["day_session"]["end"]),
        ),
        night_session=SessionConfig(
            _parse_time(values["night_session"]["start"]),
            _parse_time(values["night_session"]["end"]),
        ),
        holidays=list(values.get("holidays", [])),
        day_volume_threshold=int(values["day_volume_threshold"]),
        night_volume_threshold=int(values["night_volume_threshold"]),
        day_price_threshold=int(values["day_price_threshold"]),
        night_price_threshold=int(values["night_price_threshold"]),
        cooldown_seconds=int(values["cooldown_seconds"]),
        yellow_stale_seconds=int(values["yellow_stale_seconds"]),
        red_stale_seconds=int(values["red_stale_seconds"]),
        heartbeat_stale_seconds=int(values["heartbeat_stale_seconds"]),
        max_tick_lateness_seconds=int(values["max_tick_lateness_seconds"]),
        telegram_chat_id=str(values.get("telegram_chat_id", "")),
        simulation_notifications=bool(values.get("simulation_notifications", False)),
        risk_notifications=bool(values.get("risk_notifications", False)),
    )


def validate_settings(values: Dict[str, Any]) -> None:
    positive = (
        "day_volume_threshold",
        "night_volume_threshold",
        "day_price_threshold",
        "night_price_threshold",
        "cooldown_seconds",
        "yellow_stale_seconds",
        "red_stale_seconds",
        "heartbeat_stale_seconds",
        "max_tick_lateness_seconds",
    )
    for key in positive:
        if int(values[key]) <= 0:
            raise ValueError(f"{key} must be positive")
    if int(values["yellow_stale_seconds"]) >= int(values["red_stale_seconds"]):
        raise ValueError("yellow stale threshold must be lower than red")

