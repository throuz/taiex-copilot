from datetime import datetime
from typing import Dict, Optional

from .sessions import SessionResolver
from .settings import AppSettings


def parse_state_time(state: Dict, key: str) -> Optional[datetime]:
    item = state.get(key)
    if not item:
        return None
    value = item.get("value")
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def parse_state_updated_at(state: Dict, key: str) -> Optional[datetime]:
    item = state.get(key)
    if not item:
        return None
    try:
        return datetime.fromisoformat(item["updated_at"])
    except (KeyError, TypeError, ValueError):
        return None


def classify_health(
    now: datetime, settings: AppSettings, state: Dict[str, Dict]
) -> Dict[str, str]:
    resolver = SessionResolver(settings)
    session = resolver.resolve(now)
    mode = state.get("mode", {}).get("value", "idle")
    connected = bool(state.get("api_connected", {}).get("value", False))
    subscribed = bool(state.get("subscribed", {}).get("value", False))
    # updated_at measures when this machine received the state update. The value
    # itself may be historical event time during CSV replay.
    heartbeat = parse_state_updated_at(state, "heartbeat_at")
    last_tick = parse_state_updated_at(state, "last_tick_at")

    if mode == "idle":
        return {"level": "gray", "label": "尚未啟動"}
    if session is None and mode == "live":
        return {"level": "gray", "label": "休市"}
    if not connected or not subscribed:
        return {"level": "red", "label": "API 或行情訂閱中斷"}
    if heartbeat is None or (now - heartbeat).total_seconds() > settings.heartbeat_stale_seconds:
        return {"level": "red", "label": "Worker heartbeat 過期"}
    if last_tick is None:
        return {"level": "yellow", "label": "等待第一筆成交"}
    age = (now - last_tick).total_seconds()
    if age > settings.red_stale_seconds:
        return {"level": "red", "label": "行情資料已過期"}
    if age > settings.yellow_stale_seconds:
        return {"level": "yellow", "label": "暫時沒有新成交"}
    return {"level": "green", "label": "連線及行情正常"}
