from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from taiex_copilot.models import Position, Signal
from taiex_copilot.storage import Database


def test_storage_round_trip(tmp_path):
    database = Database(tmp_path / "test.db")
    assert database.get_settings()["day_volume_threshold"] == 2000

    position = Position(True, "short", Decimal("18000"), Decimal("60"))
    database.save_position(position)
    assert database.get_position() == position
    database.mark_position_notified()
    assert database.get_position().notified
    database.clear_position()
    assert database.get_position() is None


def test_event_and_notification_are_persisted(tmp_path):
    database = Database(tmp_path / "test.db")
    signal = Signal(
        "price_up",
        datetime(2026, 7, 27, 9, 5, tzinfo=ZoneInfo("Asia/Taipei")),
        "TXF202608",
        Decimal("18040"),
        "day",
        Decimal("40"),
        Decimal("40"),
        100,
        "simulation",
    )
    event_id = database.add_event(signal)
    database.set_notification(event_id, "failed", "secret-free error")
    row = database.recent_events(1)[0]
    assert row["notification_status"] == "failed"
    assert row["notification_error"] == "secret-free error"

