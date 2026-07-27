from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Set, Tuple

from .models import Signal, Tick
from .sessions import Session, SessionResolver
from .settings import AppSettings


class SignalEngine:
    def __init__(self, settings: AppSettings):
        self.settings = settings
        self.resolver = SessionResolver(settings)
        self._ticks: List[Tick] = []
        self._timestamps: List[datetime] = []
        self._seen: Set[str] = set()
        self._session: Optional[Session] = None
        self._session_started_at: Optional[datetime] = None
        self._last_alert: Dict[str, datetime] = {}
        self._contract: Optional[str] = None

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self.resolver = SessionResolver(settings)

    def reset(self) -> None:
        self._ticks.clear()
        self._timestamps.clear()
        self._seen.clear()
        self._session = None
        self._session_started_at = None
        self._last_alert.clear()
        self._contract = None

    @staticmethod
    def _fingerprint(tick: Tick) -> str:
        if tick.tick_id:
            return tick.tick_id
        return "|".join(
            (
                tick.timestamp.isoformat(),
                tick.contract,
                str(tick.price),
                str(tick.volume),
                tick.source,
            )
        )

    def ingest(self, tick: Tick, healthy: bool = True) -> List[Signal]:
        session = self.resolver.resolve(tick.timestamp)
        if session is None:
            return []
        if (tick.received_at - tick.timestamp).total_seconds() > (
            self.settings.max_tick_lateness_seconds
        ):
            return []
        fingerprint = self._fingerprint(tick)
        if fingerprint in self._seen:
            return []

        if (
            self._session is None
            or self._session.key != session.key
            or self._contract != tick.contract
        ):
            self.reset()
            self._session = session
            self._session_started_at = tick.timestamp
            self._contract = tick.contract

        self._seen.add(fingerprint)
        index = bisect_right(self._timestamps, tick.timestamp)
        self._timestamps.insert(index, tick.timestamp)
        self._ticks.insert(index, tick)
        self._prune(tick.timestamp)

        if not healthy:
            return []

        thresholds = self.settings.threshold_for(session.name)
        signals: List[Signal] = []
        volume = self.volume_60s(tick.timestamp)
        elapsed = (
            tick.timestamp - self._session_started_at
            if self._session_started_at is not None
            else timedelta(0)
        )
        if (
            elapsed >= timedelta(seconds=60)
            and volume >= thresholds["volume"]
            and self._cooldown_ready("volume", tick.timestamp)
        ):
            signals.append(
                Signal(
                    "volume",
                    tick.timestamp,
                    tick.contract,
                    tick.price,
                    session.name,
                    Decimal(volume),
                    Decimal(thresholds["volume"]),
                    volume,
                    tick.source,
                )
            )
            self._last_alert["volume"] = tick.timestamp

        reference = self._price_at_or_before(tick.timestamp - timedelta(seconds=300))
        if reference is not None:
            change = tick.price - reference.price
            if change >= thresholds["price"]:
                key = "price_up"
                threshold = Decimal(thresholds["price"])
            elif change <= -thresholds["price"]:
                key = "price_down"
                threshold = Decimal(-thresholds["price"])
            else:
                key = ""
                threshold = Decimal(0)
            if key and self._cooldown_ready(key, tick.timestamp):
                signals.append(
                    Signal(
                        key,
                        tick.timestamp,
                        tick.contract,
                        tick.price,
                        session.name,
                        change,
                        threshold,
                        volume,
                        tick.source,
                    )
                )
                self._last_alert[key] = tick.timestamp
        return signals

    def _prune(self, now: datetime) -> None:
        cutoff = now - timedelta(seconds=310)
        index = bisect_left(self._timestamps, cutoff)
        if index:
            removed = self._ticks[:index]
            self._ticks = self._ticks[index:]
            self._timestamps = self._timestamps[index:]
            for tick in removed:
                self._seen.discard(self._fingerprint(tick))

    def volume_60s(self, now: datetime) -> int:
        start = bisect_left(self._timestamps, now - timedelta(seconds=60))
        end = bisect_right(self._timestamps, now)
        return sum(tick.volume for tick in self._ticks[start:end])

    def _price_at_or_before(self, target: datetime) -> Optional[Tick]:
        index = bisect_right(self._timestamps, target) - 1
        return self._ticks[index] if index >= 0 else None

    def _cooldown_ready(self, key: str, now: datetime) -> bool:
        previous = self._last_alert.get(key)
        return previous is None or (now - previous).total_seconds() >= (
            self.settings.cooldown_seconds
        )

