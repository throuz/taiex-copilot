from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from taiex_copilot.models import Tick
from taiex_copilot.signals import SignalEngine


ZONE = ZoneInfo("Asia/Taipei")
BASE = datetime(2026, 7, 27, 9, 0, tzinfo=ZONE)


def tick(seconds, price=18000, volume=1, tick_id=None, received_offset=0):
    timestamp = BASE + timedelta(seconds=seconds)
    return Tick(
        timestamp=timestamp,
        contract="TXF202608",
        price=Decimal(price),
        volume=volume,
        source="simulation",
        received_at=timestamp + timedelta(seconds=received_offset),
        tick_id=tick_id or f"tick-{seconds}-{price}-{volume}",
    )


def test_volume_equal_threshold_triggers_after_full_window(settings):
    engine = SignalEngine(settings)
    assert engine.ingest(tick(0, volume=50)) == []
    signals = engine.ingest(tick(60, volume=50))
    assert [signal.kind for signal in signals] == ["volume"]
    assert signals[0].volume_60s == 100


def test_volume_below_threshold_does_not_trigger(settings):
    engine = SignalEngine(settings)
    engine.ingest(tick(0, volume=49))
    assert engine.ingest(tick(60, volume=50)) == []


def test_duplicate_tick_does_not_count_twice(settings):
    engine = SignalEngine(settings)
    first = tick(0, volume=50, tick_id="same")
    engine.ingest(first)
    assert engine.ingest(first) == []
    assert engine.volume_60s(BASE) == 50


def test_price_up_and_down_use_separate_cooldowns(settings):
    engine = SignalEngine(settings)
    engine.ingest(tick(0, price=18000))
    up = engine.ingest(tick(300, price=18040))
    assert "price_up" in [signal.kind for signal in up]
    down = engine.ingest(tick(600, price=17990))
    assert "price_down" in [signal.kind for signal in down]


def test_price_requires_300_second_reference(settings):
    engine = SignalEngine(settings)
    engine.ingest(tick(1, price=18000))
    signals = engine.ingest(tick(299, price=18100))
    assert not any(signal.kind.startswith("price") for signal in signals)


def test_same_signal_respects_cooldown(settings):
    engine = SignalEngine(settings)
    engine.ingest(tick(0, price=18000))
    first = engine.ingest(tick(300, price=18040))
    second = engine.ingest(tick(301, price=18041))
    assert any(signal.kind == "price_up" for signal in first)
    assert not any(signal.kind == "price_up" for signal in second)


def test_late_tick_is_ignored(settings):
    engine = SignalEngine(settings)
    assert engine.ingest(tick(0, received_offset=6)) == []
    assert engine.volume_60s(BASE) == 0


def test_unhealthy_tick_is_stored_but_does_not_alert(settings):
    engine = SignalEngine(settings)
    engine.ingest(tick(0, volume=50))
    assert engine.ingest(tick(60, volume=50), healthy=False) == []


def test_contract_change_resets_window(settings):
    engine = SignalEngine(settings)
    engine.ingest(tick(0, volume=50))
    changed = Tick(
        timestamp=BASE + timedelta(seconds=60),
        contract="TXF202609",
        price=Decimal(18000),
        volume=100,
        source="simulation",
        received_at=BASE + timedelta(seconds=60),
        tick_id="new-contract",
    )
    assert engine.ingest(changed) == []

