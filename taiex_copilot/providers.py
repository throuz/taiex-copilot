import csv
import os
import threading
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from .models import Tick


TickCallback = Callable[[Tick], None]
StateCallback = Callable[[str, object], None]


class CsvReplayProvider:
    def __init__(self, path: Path, speed: int, timezone: str = "Asia/Taipei"):
        if speed not in (1, 5, 20):
            raise ValueError("speed must be 1, 5, or 20")
        self.path = path
        self.speed = speed
        self.zone = ZoneInfo(timezone)

    def run(
        self,
        on_tick: TickCallback,
        on_state: StateCallback,
        stop_event: threading.Event,
    ) -> None:
        rows = self._read_rows()
        on_state("api_connected", True)
        on_state("subscribed", True)
        on_state("contract", rows[0]["contract"])
        previous: Optional[datetime] = None
        try:
            for index, row in enumerate(rows):
                if stop_event.is_set():
                    break
                event_at = self._timestamp(row["timestamp"])
                if previous is not None:
                    delay = max(0.0, (event_at - previous).total_seconds() / self.speed)
                    if stop_event.wait(delay):
                        break
                received_at = event_at
                tick = Tick(
                    timestamp=event_at,
                    contract=row["contract"],
                    price=Decimal(row["price"]),
                    volume=int(row["volume"]),
                    source="simulation",
                    received_at=received_at,
                    tick_id=f"csv:{index}",
                )
                on_state("heartbeat_at", received_at.isoformat())
                on_tick(tick)
                previous = event_at
        finally:
            on_state("subscribed", False)
            on_state("api_connected", False)

    def _timestamp(self, value: str) -> datetime:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=self.zone)
        return parsed.astimezone(self.zone)

    def _read_rows(self):
        with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"timestamp", "contract", "price", "volume"}
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise ValueError(f"CSV must contain: {', '.join(sorted(required))}")
            rows = list(reader)
        if not rows:
            raise ValueError("CSV contains no ticks")
        rows.sort(key=lambda item: item["timestamp"])
        return rows


class ShioajiProvider:
    """Shioaji v1.7+ quote adapter. It never places or subscribes to trades."""

    def __init__(self, timezone: str = "Asia/Taipei", stale_reconnect_seconds: int = 30):
        self.zone = ZoneInfo(timezone)
        self.stale_reconnect_seconds = max(30, stale_reconnect_seconds)
        self.api = None
        self.contract = None

    def run(
        self,
        on_tick: TickCallback,
        on_state: StateCallback,
        stop_event: threading.Event,
    ) -> None:
        try:
            import shioaji as sj
        except ImportError as exc:
            raise RuntimeError("請先安裝 live 依賴：pip install -e '.[live]'") from exc

        api_key = os.getenv("SHIOAJI_API_KEY", "")
        secret_key = os.getenv("SHIOAJI_SECRET_KEY", "")
        if not api_key or not secret_key:
            raise RuntimeError("缺少 SHIOAJI_API_KEY 或 SHIOAJI_SECRET_KEY")

        self.api = sj.Shioaji(simulation=False)
        last_tick_received: Optional[datetime] = None
        try:
            self.api.login(
                api_key=api_key,
                secret_key=secret_key,
                subscribe_trade=False,
            )
            on_state("api_connected", True)
            contract = self.api.contracts.get("TXFR1")
            if contract is None:
                raise RuntimeError("找不到 TXFR1 近月契約")
            self.contract = contract
            actual_code = getattr(contract, "target_code", None) or contract.code
            on_state("contract", actual_code)

            def quote_callback(exchange, raw_tick) -> None:
                nonlocal last_tick_received
                received_at = datetime.now(self.zone)
                last_tick_received = received_at
                raw_dt = getattr(raw_tick, "datetime", None)
                if isinstance(raw_dt, tuple):
                    event_at = datetime(*raw_dt, tzinfo=self.zone)
                elif isinstance(raw_dt, datetime):
                    event_at = raw_dt.replace(tzinfo=raw_dt.tzinfo or self.zone)
                else:
                    event_at = received_at
                if bool(getattr(raw_tick, "simtrade", False)):
                    return
                tick = Tick(
                    timestamp=event_at.astimezone(self.zone),
                    contract=str(raw_tick.code),
                    price=Decimal(str(raw_tick.close)),
                    volume=int(raw_tick.volume),
                    source="live",
                    received_at=received_at,
                    tick_id=None,
                )
                on_state("heartbeat_at", received_at.isoformat())
                on_tick(tick)

            self.api.set_on_tick_fop_v1_callback(quote_callback)
            self.api.subscribe(contract, quote_type=sj.QuoteType.Tick)
            on_state("subscribed", True)

            while not stop_event.wait(1):
                on_state("heartbeat_at", datetime.now(self.zone).isoformat())
                if (
                    last_tick_received is not None
                    and (datetime.now(self.zone) - last_tick_received).total_seconds()
                    > self.stale_reconnect_seconds
                ):
                    raise RuntimeError("行情超過允許時間未更新，準備重新連線")
        finally:
            on_state("subscribed", False)
            if self.api is not None:
                try:
                    if self.contract is not None:
                        self.api.unsubscribe(self.contract, quote_type=sj.QuoteType.Tick)
                    self.api.logout()
                except Exception:
                    pass
            on_state("api_connected", False)
