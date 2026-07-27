from datetime import datetime
from zoneinfo import ZoneInfo

from taiex_copilot.sessions import SessionResolver


ZONE = ZoneInfo("Asia/Taipei")


def dt(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=ZONE)


def test_day_and_cross_midnight_night_sessions(settings):
    resolver = SessionResolver(settings)
    assert resolver.resolve(dt(2026, 7, 27, 9)).name == "day"
    evening = resolver.resolve(dt(2026, 7, 27, 16))
    after_midnight = resolver.resolve(dt(2026, 7, 28, 2))
    assert evening.name == "night"
    assert evening.trading_date == after_midnight.trading_date


def test_weekend_is_closed_except_friday_continuation(settings):
    resolver = SessionResolver(settings)
    friday_night = resolver.resolve(dt(2026, 7, 31, 16))
    saturday_early = resolver.resolve(dt(2026, 8, 1, 2))
    saturday_evening = resolver.resolve(dt(2026, 8, 1, 16))
    assert friday_night is not None
    assert saturday_early is not None
    assert saturday_evening is None


def test_outside_session_returns_none(settings):
    resolver = SessionResolver(settings)
    assert resolver.resolve(dt(2026, 7, 27, 14, 30)) is None

