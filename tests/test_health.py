from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from taiex_copilot.health import classify_health


ZONE = ZoneInfo("Asia/Taipei")
NOW = datetime(2026, 7, 27, 9, 0, tzinfo=ZONE)


def item(value):
    return {"value": value, "updated_at": NOW.isoformat()}


def test_health_levels(settings):
    state = {
        "mode": item("live"),
        "api_connected": item(True),
        "subscribed": item(True),
        "heartbeat_at": item(NOW.isoformat()),
        "last_tick_at": item(NOW.isoformat()),
    }
    assert classify_health(NOW, settings, state)["level"] == "green"
    state["last_tick_at"] = {
        "value": NOW.isoformat(),
        "updated_at": (
            NOW - timedelta(seconds=settings.yellow_stale_seconds + 1)
        ).isoformat(),
    }
    assert classify_health(NOW, settings, state)["level"] == "yellow"
    state["last_tick_at"] = {
        "value": NOW.isoformat(),
        "updated_at": (
            NOW - timedelta(seconds=settings.red_stale_seconds + 1)
        ).isoformat(),
    }
    assert classify_health(NOW, settings, state)["level"] == "red"


def test_idle_is_gray(settings):
    assert classify_health(NOW, settings, {"mode": item("idle")})["level"] == "gray"
