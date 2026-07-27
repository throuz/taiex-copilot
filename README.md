# 台指期極速決策助手

單人、單機使用的台指期近月行情監控 MVP。它只整理行情、偵測條件事件與
顯示手動部位點數，不會下單，也不提供投資建議。

## 安裝

建議使用 Python 3.11；最低支援 Python 3.9。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
cp .env.example .env
```

正式行情另安裝：

```bash
pip install -e ".[live,test]"
```

敏感資料只填入 `.env`。正式行情使用 `SHIOAJI_API_KEY`、
`SHIOAJI_SECRET_KEY`；Telegram 使用 `TELEGRAM_BOT_TOKEN`。
Chat ID 在儀表板的「參數設定」頁輸入。
如需改變資料庫位置，可設定 `TAIEX_DB_PATH`。

## 啟動

先啟動獨立行情 Worker，再啟動 Streamlit。兩者共用 SQLite，但瀏覽器
重新整理或關閉不會中止 Worker。

模擬模式：

```bash
taiex-worker simulate data/sample_ticks.csv --speed 20
streamlit run app.py
```

正式行情：

```bash
taiex-worker live
streamlit run app.py
```

第一次進入需接受免責聲明，接受時開始計算 14 天試用。預設資料庫位於
`data/taiex_copilot.db`。

## 運行注意事項

- Worker 需在監控期間持續運行；正式環境建議交由 launchd 或 systemd 管理。
- `TXFR1` 由 Shioaji 解析為實際近月合約，畫面顯示 callback 收到的代碼。
- 行情只在設定的日／夜盤時段計算，假日可在 `config/default.json` 初始化；
  初始化後請直接更新 SQLite 設定或重建資料庫。
- 範例 CSV 會依序觸發爆量、快速上漲與快速下跌事件；模擬推播預設關閉。
- 本機 14 天限制只防止一般誤用，不是防破解授權系統。

## 測試

```bash
pytest
```

測試不需要 Shioaji 帳號或 Telegram Token。
