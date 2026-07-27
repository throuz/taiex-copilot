from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional


Source = Literal["live", "simulation"]
SessionName = Literal["day", "night"]


@dataclass(frozen=True)
class Tick:
    timestamp: datetime
    contract: str
    price: Decimal
    volume: int
    source: Source
    received_at: datetime
    tick_id: Optional[str] = None

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None or self.received_at.tzinfo is None:
            raise ValueError("Tick timestamps must be timezone-aware")
        if self.price <= 0:
            raise ValueError("price must be positive")
        if self.volume < 0:
            raise ValueError("volume cannot be negative")


@dataclass(frozen=True)
class Signal:
    kind: Literal["volume", "price_up", "price_down"]
    timestamp: datetime
    contract: str
    price: Decimal
    session: SessionName
    value: Decimal
    threshold: Decimal
    volume_60s: int
    source: Source


@dataclass(frozen=True)
class Position:
    enabled: bool
    side: Literal["long", "short"]
    cost_price: Decimal
    loss_threshold: Decimal
    notified: bool = False

    def floating_points(self, latest_price: Decimal) -> Decimal:
        if self.side == "long":
            return latest_price - self.cost_price
        return self.cost_price - latest_price

