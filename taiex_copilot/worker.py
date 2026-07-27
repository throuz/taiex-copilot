import logging
import signal as os_signal
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from .models import Position, Signal, Tick
from .notifier import TelegramNotifier, format_signal
from .settings import settings_from_dict
from .signals import SignalEngine
from .storage import Database


LOGGER = logging.getLogger(__name__)
RISK_MESSAGE = (
    "⚠️ 部位虧損已達自訂警示門檻。\n"
    "請自行確認部位與風險，本系統不會代為停損或下單。"
)


class MarketWorker:
    def __init__(self, database: Database, provider, mode: str):
        self.database = database
        self.provider = provider
        self.mode = mode
        self.stop_event = threading.Event()
        self.settings = settings_from_dict(database.get_settings())
        self.engine = SignalEngine(self.settings)
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify")
        self._settings_snapshot = database.get_settings()

    def run(self) -> None:
        self.database.set_state("mode", self.mode)
        self.database.set_state("worker_running", True)
        self.database.audit("system_started", {"mode": self.mode})
        self._install_signal_handlers()
        try:
            retry_delay = 2
            while not self.stop_event.is_set():
                try:
                    self.provider.run(self.on_tick, self.on_state, self.stop_event)
                    break
                except Exception as exc:
                    LOGGER.exception("provider failed")
                    self.database.set_state("api_connected", False)
                    self.database.set_state("subscribed", False)
                    self.database.set_state("last_error", str(exc)[:500])
                    self.database.audit(
                        "provider_error",
                        {"error": str(exc)[:500], "retry_seconds": retry_delay},
                    )
                    self.engine.reset()
                    if self.mode != "live":
                        raise
                    self.database.audit("reconnect_scheduled", {"seconds": retry_delay})
                    if self.stop_event.wait(retry_delay):
                        break
                    retry_delay = min(retry_delay * 2, 60)
        finally:
            self.executor.shutdown(wait=False)
            self.database.set_state("worker_running", False)
            self.database.set_state("mode", "idle")
            self.database.audit("system_stopped", {"mode": self.mode})

    def _install_signal_handlers(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            return
        for sig in (os_signal.SIGINT, os_signal.SIGTERM):
            os_signal.signal(sig, lambda *_: self.stop_event.set())

    def on_state(self, key: str, value: object) -> None:
        self.database.set_state(key, value)
        if key in {"api_connected", "subscribed", "contract"}:
            self.database.audit(f"runtime_{key}", {"value": value})

    def on_tick(self, tick: Tick) -> None:
        latest_settings = self.database.get_settings()
        if latest_settings != self._settings_snapshot:
            self.settings = settings_from_dict(latest_settings)
            self.engine.update_settings(self.settings)
            self._settings_snapshot = latest_settings

        self.database.set_state("last_tick_at", tick.timestamp.isoformat())
        self.database.set_state("last_price", str(tick.price))
        self.database.set_state("contract", tick.contract)
        self.database.set_state("source", tick.source)

        # A received callback is healthy. Staleness prevents future callbacks from
        # entering this method, so no stale alert can be produced.
        signals = self.engine.ingest(tick, healthy=True)
        for market_signal in signals:
            self._persist_and_notify(market_signal)
        self._check_position(tick)

    def _persist_and_notify(self, market_signal: Signal) -> None:
        event_id = self.database.add_event(market_signal)
        should_send = market_signal.source == "live" or self.settings.simulation_notifications
        if not should_send:
            self.database.set_notification(event_id, "disabled")
            return
        notifier = TelegramNotifier(self.settings.telegram_chat_id)
        self.executor.submit(self._send_event, notifier, event_id, format_signal(market_signal))

    def _send_event(
        self, notifier: TelegramNotifier, event_id: int, message: str
    ) -> None:
        result = notifier.send(message)
        self.database.set_notification(event_id, result.status, result.error)
        self.database.audit(
            "notification_result",
            {"event_id": event_id, "status": result.status, "error": result.error},
        )

    def _check_position(self, tick: Tick) -> None:
        position = self.database.get_position()
        if not position or not position.enabled or position.notified:
            return
        points = position.floating_points(tick.price)
        self.database.set_state("floating_points", str(points))
        if points > -position.loss_threshold:
            return
        self.database.mark_position_notified()
        self.database.audit(
            "position_loss_warning",
            {"floating_points": str(points), "threshold": str(position.loss_threshold)},
        )
        if self.settings.risk_notifications:
            notifier = TelegramNotifier(self.settings.telegram_chat_id)
            prefix = "[SIMULATION] " if tick.source == "simulation" else ""
            self.executor.submit(notifier.send, prefix + RISK_MESSAGE)
