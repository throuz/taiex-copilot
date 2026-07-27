from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from taiex_copilot.models import Position
from taiex_copilot.trial import trial_status


ZONE = ZoneInfo("Asia/Taipei")


def test_long_and_short_floating_points():
    long = Position(True, "long", Decimal("18000"), Decimal("60"))
    short = Position(True, "short", Decimal("18000"), Decimal("60"))
    assert long.floating_points(Decimal("18020")) == Decimal("20")
    assert short.floating_points(Decimal("17980")) == Decimal("20")


def test_trial_expires_after_fourteen_days():
    start = datetime(2026, 7, 1, 12, tzinfo=ZONE)
    assert trial_status(start, start + timedelta(days=13), "Asia/Taipei").active
    assert not trial_status(start, start + timedelta(days=14), "Asia/Taipei").active

