import os
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from taiex_copilot import EULA_VERSION, __version__
from taiex_copilot.health import classify_health
from taiex_copilot.models import Position
from taiex_copilot.settings import (
    DEFAULT_DB_PATH,
    settings_from_dict,
    validate_settings,
)
from taiex_copilot.storage import Database
from taiex_copilot.trial import trial_status


st.set_page_config(
    page_title="台指期極速決策助手",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.5rem; max-width: 1500px;}
    div[data-testid="stMetric"] {
      background: #111827; border: 1px solid #263244; padding: 16px;
      border-radius: 12px;
    }
    div[data-testid="stMetric"] label, div[data-testid="stMetricValue"] {
      color: #f8fafc;
    }
    .status {
      padding: 12px 16px; border-radius: 10px; font-weight: 700; margin-bottom: 12px;
    }
    .green {background: #063c2d; color: #6ee7b7;}
    .yellow {background: #44370a; color: #fde68a;}
    .red {background: #4c1117; color: #fca5a5;}
    .gray {background: #263244; color: #cbd5e1;}
    .simulation {
      background: #4c1d95; color: white; padding: 8px 14px;
      border-radius: 8px; text-align: center; font-weight: 800;
    }
    .risk-alert {
      background: #7f1d1d; color: white; padding: 20px;
      border: 2px solid #ef4444; border-radius: 12px; font-weight: 700;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def database() -> Database:
    return Database(Path(os.getenv("TAIEX_DB_PATH", str(DEFAULT_DB_PATH))))


db = database()
raw_settings = db.get_settings()
settings = settings_from_dict(raw_settings)
zone = ZoneInfo(settings.timezone)
now = datetime.now(zone)


EULA_TEXT = """
本系統只提供行情整理、條件事件通知與手動部位點數顯示。資料可能延遲、
缺漏或中斷；本系統不提供任何投資建議，也不保證訊號或資料能產生收益。
所有交易決策與下單均由使用者自行完成；行情衝突時應以券商與交易所正式
資訊為準。使用者不得擅自轉售、公開轉播或重分發本系統取得的行情資料。
"""


def render_gate() -> bool:
    if not db.has_consent(EULA_VERSION):
        st.title("⚡ 台指期極速決策助手")
        st.subheader("使用前免責聲明")
        st.info(EULA_TEXT)
        user_name = st.text_input("使用者識別名稱")
        accepted = st.checkbox("我已閱讀並同意上述內容")
        if st.button("同意並啟用 14 天試用", type="primary"):
            if not user_name.strip() or not accepted:
                st.error("請填寫識別名稱並勾選同意。")
                return False
            db.accept_eula(EULA_VERSION, user_name.strip(), __version__)
            db.activate_trial(now)
            st.rerun()
        return False

    started = db.trial_started_at()
    if started is None:
        db.activate_trial(now)
        started = db.trial_started_at()
    status = trial_status(started, now, settings.timezone)
    if not status.active:
        st.title("試用期已結束")
        st.warning(
            f"14 天試用已於 {status.expires_at.strftime('%Y-%m-%d %H:%M:%S')} 到期。"
        )
        st.caption("既有設定與事件紀錄仍保留在本機資料庫中。")
        return False
    st.sidebar.caption(
        f"試用剩餘 {status.days_remaining} 天｜到期："
        f"{status.expires_at.strftime('%Y-%m-%d %H:%M')}"
    )
    return True


if not render_gate():
    st.stop()


st.title("⚡ 台指期極速決策助手")
st.caption("盤中行情監控與資訊視覺化工具｜不提供投資建議或自動下單")

page = st.sidebar.radio("功能", ["即時儀表板", "部位風險", "參數設定", "事件紀錄"])


def state_value(state, key, default=None):
    return state.get(key, {}).get("value", default)


def fmt_time(value):
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value).astimezone(zone).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return str(value)


if page == "即時儀表板":
    state = db.get_state()
    health = classify_health(now, settings, state)
    mode = state_value(state, "mode", "idle")
    if mode == "simulate":
        st.markdown(
            '<div class="simulation">SIMULATION｜歷史行情模擬模式</div>',
            unsafe_allow_html=True,
        )
    st.markdown(
        f'<div class="status {health["level"]}">● {health["label"]}</div>',
        unsafe_allow_html=True,
    )

    latest_price = state_value(state, "last_price")
    floating = state_value(state, "floating_points")
    columns = st.columns(4)
    columns[0].metric("最新價格", f"{Decimal(latest_price):,.0f}" if latest_price else "—")
    columns[1].metric("實際合約", state_value(state, "contract", "—"))
    columns[2].metric("執行模式", "正式" if mode == "live" else "模擬" if mode == "simulate" else "未啟動")
    columns[3].metric("浮動點數", f"{Decimal(floating):+,.0f}" if floating else "—")

    info = st.columns(3)
    info[0].write(f"API：{'已連線' if state_value(state, 'api_connected', False) else '未連線'}")
    info[0].write(f"訂閱：{'正常' if state_value(state, 'subscribed', False) else '未訂閱'}")
    info[1].write(f"最後 heartbeat：{fmt_time(state_value(state, 'heartbeat_at'))}")
    info[1].write(f"最後 Tick：{fmt_time(state_value(state, 'last_tick_at'))}")
    telegram_ready = bool(settings.telegram_chat_id)
    info[2].write(f"Telegram Chat ID：{'已設定' if telegram_ready else '未設定'}")
    info[2].write("Bot Token：由環境變數提供，介面不顯示")

    if health["level"] == "red" and latest_price:
        st.error("目前顯示的是過期資料，系統已停止產生新事件。")

    st.subheader("最近事件")
    recent = db.recent_events(20)
    if recent:
        frame = pd.DataFrame(recent)
        st.dataframe(
            frame[
                [
                    "occurred_at",
                    "kind",
                    "contract",
                    "price",
                    "value",
                    "threshold",
                    "notification_status",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("尚無事件紀錄。請在終端機啟動正式 Worker 或模擬回放。")
    st.caption("畫面每次重新整理會讀取最新狀態；行情 Worker 為獨立程序。")

elif page == "部位風險":
    st.subheader("單一部位浮動點數")
    st.caption("只計算點數，不代表帳戶損益，也不是當日最大回撤。")
    current = db.get_position()
    with st.form("position_form"):
        enabled = st.checkbox("啟用部位監控", value=current.enabled if current else False)
        side_label = st.selectbox(
            "方向",
            ["多單", "空單"],
            index=0 if not current or current.side == "long" else 1,
        )
        cost = st.number_input(
            "成本價",
            min_value=0.0,
            value=float(current.cost_price) if current else 0.0,
            step=1.0,
        )
        loss = st.number_input(
            "虧損警示門檻（點）",
            min_value=1.0,
            value=float(current.loss_threshold) if current else 60.0,
            step=1.0,
        )
        save = st.form_submit_button("儲存部位", type="primary")
        if save:
            if enabled and cost <= 0:
                st.error("啟用監控時，成本價必須大於 0。")
            else:
                db.save_position(
                    Position(
                        enabled=enabled,
                        side="long" if side_label == "多單" else "short",
                        cost_price=Decimal(str(cost)),
                        loss_threshold=Decimal(str(loss)),
                        notified=False,
                    )
                )
                st.success("部位已儲存，警示狀態已重設。")

    if st.button("清除部位"):
        db.clear_position()
        st.rerun()

    state = db.get_state()
    latest = state_value(state, "last_price")
    current = db.get_position()
    if current and current.enabled and latest:
        points = current.floating_points(Decimal(latest))
        if points <= -current.loss_threshold:
            st.markdown(
                '<div class="risk-alert">⚠️ 部位虧損已達自訂警示門檻。<br>'
                "請自行確認部位與風險，本系統不會代為停損或下單。</div>",
                unsafe_allow_html=True,
            )
        st.metric("目前浮動點數", f"{points:+,.0f}")

elif page == "參數設定":
    st.subheader("監控參數")
    with st.form("settings_form"):
        col1, col2 = st.columns(2)
        with col1:
            day_volume = st.number_input("日盤 60 秒爆量門檻", 1, value=settings.day_volume_threshold)
            day_price = st.number_input("日盤 5 分鐘價格門檻", 1, value=settings.day_price_threshold)
            yellow = st.number_input("黃色資料過期秒數", 1, value=settings.yellow_stale_seconds)
            cooldown = st.number_input("警報冷卻秒數", 1, value=settings.cooldown_seconds)
        with col2:
            night_volume = st.number_input("夜盤 60 秒爆量門檻", 1, value=settings.night_volume_threshold)
            night_price = st.number_input("夜盤 5 分鐘價格門檻", 1, value=settings.night_price_threshold)
            red = st.number_input("紅色資料過期秒數", 2, value=settings.red_stale_seconds)
            chat_id = st.text_input("Telegram Chat ID", value=settings.telegram_chat_id)
        simulation_notifications = st.checkbox(
            "允許模擬模式推播", value=settings.simulation_notifications
        )
        risk_notifications = st.checkbox(
            "啟用部位風險 Telegram 通知", value=settings.risk_notifications
        )
        if st.form_submit_button("儲存設定", type="primary"):
            changes = {
                "day_volume_threshold": int(day_volume),
                "night_volume_threshold": int(night_volume),
                "day_price_threshold": int(day_price),
                "night_price_threshold": int(night_price),
                "cooldown_seconds": int(cooldown),
                "yellow_stale_seconds": int(yellow),
                "red_stale_seconds": int(red),
                "telegram_chat_id": chat_id.strip(),
                "simulation_notifications": simulation_notifications,
                "risk_notifications": risk_notifications,
            }
            candidate = dict(raw_settings)
            candidate.update(changes)
            try:
                validate_settings(candidate)
            except ValueError as exc:
                st.error(str(exc))
            else:
                db.update_settings(changes)
                st.success("設定已儲存，下一筆 Tick 起生效。")
                st.rerun()
    st.warning("Telegram Bot Token 與 Shioaji 憑證只能設定於本機 .env。")

else:
    st.subheader("事件紀錄")
    rows = db.recent_events(500)
    if not rows:
        st.info("尚無事件紀錄。")
    else:
        frame = pd.DataFrame(rows)
        st.dataframe(frame, use_container_width=True, hide_index=True)
        st.download_button(
            "下載 CSV",
            frame.to_csv(index=False).encode("utf-8-sig"),
            "taiex_events.csv",
            "text/csv",
        )
