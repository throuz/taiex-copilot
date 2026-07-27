from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from .models import SessionName
from .settings import AppSettings


@dataclass(frozen=True)
class Session:
    name: SessionName
    trading_date: date

    @property
    def key(self) -> str:
        return f"{self.name}:{self.trading_date.isoformat()}"


class SessionResolver:
    def __init__(self, settings: AppSettings):
        self.settings = settings
        self.zone = ZoneInfo(settings.timezone)

    def resolve(self, timestamp: datetime) -> Optional[Session]:
        local = timestamp.astimezone(self.zone)
        current_time = local.time().replace(tzinfo=None)
        holiday_set = set(self.settings.holidays)

        day = self.settings.day_session
        if day.start <= current_time <= day.end:
            if local.weekday() < 5 and local.date().isoformat() not in holiday_set:
                return Session("day", local.date())
            return None

        night = self.settings.night_session
        if current_time >= night.start:
            trading_date = local.date()
        elif current_time <= night.end:
            trading_date = local.date() - timedelta(days=1)
        else:
            return None

        # Friday evening continues through Saturday morning. No Saturday/Sunday start.
        if trading_date.weekday() >= 5 or trading_date.isoformat() in holiday_set:
            return None
        return Session("night", trading_date)

