from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


TRIAL_DAYS = 14


@dataclass(frozen=True)
class TrialStatus:
    active: bool
    expires_at: datetime
    days_remaining: int


def trial_status(started_at: datetime, now: datetime, timezone: str) -> TrialStatus:
    zone = ZoneInfo(timezone)
    started = started_at.astimezone(zone)
    current = now.astimezone(zone)
    expires = started + timedelta(days=TRIAL_DAYS)
    seconds = max(0.0, (expires - current).total_seconds())
    remaining = int((seconds + 86399) // 86400)
    return TrialStatus(current < expires, expires, remaining)

