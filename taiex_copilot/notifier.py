import json
import os
from dataclasses import dataclass
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .models import Signal


@dataclass(frozen=True)
class NotificationResult:
    status: str
    error: Optional[str] = None


def format_signal(signal: Signal) -> str:
    simulation = "[SIMULATION] " if signal.source == "simulation" else ""
    timestamp = signal.timestamp.strftime("%H:%M:%S")
    price = f"{signal.price:,.0f}"
    if signal.kind == "volume":
        return (
            f"{simulation}🚨 台指期成交量事件\n"
            f"時間：{timestamp}\n合約：{signal.contract}\n目前價格：{price}\n"
            f"近 60 秒成交量：{signal.volume_60s:,} 口\n"
            f"門檻：{signal.threshold:,.0f} 口\n資料狀態：正常"
        )
    return (
        f"{simulation}⚠️ 台指期價格快速變動\n"
        f"時間：{timestamp}\n合約：{signal.contract}\n目前價格：{price}\n"
        f"近 5 分鐘變動：{signal.value:+,.0f} 點\n"
        f"門檻：{signal.threshold:+,.0f} 點\n"
        f"近 60 秒成交量：{signal.volume_60s:,} 口"
    )


class TelegramNotifier:
    def __init__(self, chat_id: str, token: Optional[str] = None, timeout: int = 5):
        self.chat_id = chat_id
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.chat_id and self.token)

    def send(self, message: str) -> NotificationResult:
        if not self.configured:
            return NotificationResult("disabled")
        url = f"https://api.telegram.org/bot{quote(self.token, safe='')}/sendMessage"
        body = json.dumps(
            {"chat_id": self.chat_id, "text": message, "disable_web_page_preview": True}
        ).encode("utf-8")
        request = Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("ok"):
                return NotificationResult("sent")
            return NotificationResult("failed", "Telegram API returned ok=false")
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            return NotificationResult("failed", str(exc))

