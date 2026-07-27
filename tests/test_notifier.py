from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from taiex_copilot.models import Signal
from taiex_copilot.notifier import format_signal


def test_simulation_message_is_labeled_and_neutral():
    signal = Signal(
        "price_up",
        datetime(2026, 7, 27, 9, 5, tzinfo=ZoneInfo("Asia/Taipei")),
        "TXF202608",
        Decimal("18040"),
        "day",
        Decimal("40"),
        Decimal("40"),
        123,
        "simulation",
    )
    message = format_signal(signal)
    assert message.startswith("[SIMULATION]")
    assert "進場" not in message
    assert "做多" not in message

