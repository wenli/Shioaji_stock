# Shioaji Stock Wish List Updater

**台股多週期行情自動同步、SMC 高勝率共振即時雷達與極速量化回測系統**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Shioaji](https://img.shields.io/badge/Shioaji-1.3.0-1e40af)](https://sinotrade.github.io/)
[![Lightweight Charts](https://img.shields.io/badge/Lightweight%20Charts-4.2.3-2962FF)](https://tradingview.github.io/lightweight-charts/)
[![Zero AI Token](https://img.shields.io/badge/AI%20Token-0%20Cost%20Local-10b981)](#核心特色)

專為台灣股市設計的一體式本機量化看盤與回測平台：**100% 本機確定性運算（0 AI Token、無外部 LLM 費用）**，結合 **Shioaji / Yahoo Finance 雙資料源**、**TWSE / TPEX 官方真實基本面與三大法人籌碼**、**Lightweight Charts 滿版四宮格看盤終端**，以及提速百倍的 **`FastStockSimulator` 極速向量化回測引擎**。

📖 **操作手冊**：[系統使用與操作手冊 (User Guide)](docs/user_guide.md) ｜ 📜 **完整更新歷史**：[CHANGELOG.md](CHANGELOG.md)

> [!WARNING]
> **免責聲明**：本軟體僅供教育與量化研究用途，不構成任何投資建議。金融交易具有高度風險，使用風險自負，詳見文末 [完整免責聲明](#免責聲明-disclaimer)。

---

## 📑 目錄
- [核心特色](#核心特色)
- [系統架構](#系統架構)
- [快速啟動與安裝](#快速啟動與安裝)
- [專案目錄結構](#專案目錄結構)
- [核心 API 端點](#核心-api-端點)
- [台股量化實證摘要](#台股量化實證摘要)
- [近期重點更新](#近期重點更新)

---

## 🌟 核心特色

### 1. 雙資料來源同步與多週期精準聚合
* **雙來源獨立隔離**：透過網頁開關即時切換 **Shioaji API (`data/Shioaji.db`)** 與 **Yahoo Finance (`data/Y.db`)**，兩邊自選股、排除清單與 K 線資料完全隔離。
* **智慧斷點續傳與防限速**：自動突破 Shioaji 30 天查詢上限（29 天自動切塊 + 冷卻延遲）；Yahoo 模式自動實施 55 天短週期安全邊界。
* **台灣券商慣例時間戳**：原生 1K 自動聚合為 `5K / 15K / 30K / 60K / 1D`（分 K 收盤時間標記，13:00~13:30 畸零棒修剪為 `13:30:00`），並支援離線一鍵重聚合。
* **自動化排程 (`APScheduler`)**：平日 **13:40** 自動同步收盤 K 線，平日 **15:30** 自動抓取當日三大法人籌碼與最新財報估值。

### 2. OB 即時雷達、S+/A 級高勝率共振與雙軌交易計畫
* **多週期 SMC 引擎 ([app/smc_detector.py](app/smc_detector.py))**：自動識別 `5M / 15M / 60M / 1D` 未緩解多空 Order Block 與 20MA/60MA 動能濾網。
* **⭐ S+/A 級黃金高勝率共振**：整合「60K EMA20 順勢 + 60K Dealing Range 折價/SSL 掃蕩 + 5K Galen Woods PA 反轉確認」，即時輸出實證最優風控計畫（計畫 A `1:1.5 RR` / 計畫 B `1:2.0 RR`）。
* **雙軌執行、戰略分析與一鍵回測**：每張雷達卡支援 `[左側 POI | 右側突破]` 即時切換與「**戰略分析**」彈窗（三維指標、風控矩陣、Mermaid 流程圖與一鍵複製計畫），並內建「**歷史回測**」按鈕一鍵帶入標的與模式開啟 `/backtest` 自動回測。

### 3. TWSE / TPEX 官方真實基本面與三大法人籌碼
* **零造假官方全市場 API ([app/chip_fundamental_fetcher.py](app/chip_fundamental_fetcher.py))**：
  * **估值與月營收**：直連 `TWSE BWIBBU_ALL`、`t187ap05_L` 與 `TPEX` 官方公開 API（本益比、殖利率、股價淨值比、月營收 YoY 與資料年月），輔以 `yfinance` 備援。
  * **三大法人籌碼**：直連 `TWSE T86` 與 `TPEX dailyTrade` 回溯近 8 個交易日，精算外資/投信近 5 日買賣超張數與外資連續買賣天數。
* **非阻塞快取與防造假降級**：首頁讀 SQLite 快取不卡畫面、過期（>12h）背景自動刷新，並支援手動刷新按鈕；ETF（如 `0050`）或無財報數據嚴格顯示 `N/A`。

### 4. 滿版多週期 K 線終端與入場價位線 (`/chart/{code}`)
* **100vw × 100vh 四宮格看盤 ([frontend/chart.html](frontend/chart.html))**：同時展示 `5M / 15M / 60M / 日K`，支援台北時間 (UTC+8) 保護、單圖一鍵放大（`Escape` 還原）、自適應預設聚焦縮放（100/120 根 K 棒）與「重置視角」按鈕。
* **台股紅綠彩色 OHLCV 浮動列**：等寬數字 (`tabular-nums`) 防抖動，顯示漲跌點數與漲跌幅 %，游標移出自動還原最新 K 棒。
* **圖表直接繪製入場點位**：工具列提供「`入場點位`」開關與劇本選單（`左側 POI` / `右側突破` / `共振計畫`），以 LightweightCharts `PriceLine` 直接在畫布標出 **Entry、SL、TP1、TP2** 水平價位線與損益 %。

### 5. OB 觸及即時雷達策略專用回測與批次掃描 (`/backtest`)
* **雷達三大實戰模式 ([app/ob_radar_backtester.py](app/ob_radar_backtester.py))**：100% 對齊首頁 OB 即時雷達邏輯，支援 `⭐ 高勝率共振 (S+/A 級)`、`🛡️ 左側 OB POI 掛單`、`⚡ 右側 OB 突破確認` 與 `🔥 動能推薦濾網`（前一日收盤 ≥ 20MA ≥ 60MA 且 20日均量 ≥ 2,000 張），嚴守零未來函數與保守撮合（同棒 SL 優先、跳空開盤成交）。
* **台股整張實盤與兩段分批停利**：嚴格以 **整張（1,000 股）** 下單並回報資金/風控不足略過次數；支援切換「**兩段分批停利**（TP1 減碼 50%＋移損保本，剩餘拚 TP2；單張則於 TP1 自動保本續抱）」與「單一目標全出」，預設自動對齊各模式 R:R（共振 `1:1.5 / 1:2.0`、雙軌 `1:2.0 / 1:3.0`）。
* **單檔精測 & 全體自選股掃描 ([frontend/backtest.html](frontend/backtest.html))**：支援單檔深入診斷（TP1/TP2 達標率、PA 型態與週期績效拆解、淨值曲線與點擊跳轉 `/chart/{code}` 覆盤）以及全體自選股批次排行掃描（點擊排行榜列即可下鑽明細）。
* **向量化引擎支援 ([app/fast_stock_simulator.py](app/fast_stock_simulator.py)) & 傳統回測 ([app/backtester.py](app/backtester.py))**：保留極速向量化網格研究引擎與既有 `/api/backtest` 介面相容性。

---

## 🏗️ 系統架構

```mermaid
flowchart LR
    subgraph Sources["外部資料來源 (0 AI Token)"]
        SJ["Shioaji API - 1K 歷史與即時快照"]
        YF["Yahoo Finance - 多週期 K 線與備援"]
        TWSE["TWSE / TPEX OpenAPI - 本益比 / 月營收 / T86 法人"]
    end

    subgraph Storage["本機持久化與排程"]
        DB["SQLite 資料庫 (Shioaji.db / Y.db)"]
        SCH["APScheduler 排程 (13:40 K線 / 15:30 籌碼)"]
    end

    subgraph Engine["FastAPI 核心運算引擎"]
        SMC["SMC 偵測與共振引擎 (smc_detector.py)"]
        CHIP["真實籌碼與財報快取 (chip_fundamental_fetcher.py)"]
        BT["OB 雷達回測與向量化引擎 (ob_radar_backtester / fast_simulator)"]
    end

    subgraph UI["Web 交易終端 (Port 8001)"]
        DASH["首頁儀表板與 OB 雷達 (/)"]
        CHART["四宮格 K 線與入場線 (/chart/code)"]
        BTUI["OB 雷達專用回測與排行 (/backtest)"]
    end

    SJ --> DB
    YF --> DB
    TWSE --> CHIP
    SCH --> DB
    SCH --> CHIP
    DB <--> SMC
    DB <--> CHIP
    DB --> BT
    SMC --> DASH
    CHIP --> DASH
    SMC --> CHART
    BT --> BTUI
```

---

## 🚀 快速啟動與安裝

### 1. 環境安裝（Python 3.10+）
```bash
# 建立並啟用虛擬環境
python -m venv .venv
.venv\Scripts\activate   # Windows

# 安裝相依套件
pip install -r requirements.txt
```

### 2. 設定 `.env` 環境變數
於專案根目錄建立 `.env`（若僅使用 Yahoo Finance 模式可免填 Shioaji 金鑰）：
```env
# Shioaji API 金鑰（使用 Shioaji 模式時必填）
SHIOAJI_API_KEY=your_api_key
SHIOAJI_SECRET_KEY=your_secret_key
SHIOAJI_ENV=simulation

# 資料庫存放目錄（預設為專案內 data/）
DB_DIR=data

# Yahoo 熱門股一鍵匯入篩選門檻
YAHOO_IMPORT_MAX_PRICE=100
YAHOO_IMPORT_LIMIT=20
```

### 3. 啟動系統
* **Windows 一鍵啟動（推薦）**：直接雙擊根目錄的 `start_app.bat`（自動啟用 `.venv`、防護 Port 8001 衝突並自動開啟 `http://127.0.0.1:8001`）；關閉請執行 `stop_app.bat`。
* **終端手動啟動**：
  ```bash
  .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
  ```

---

## 📁 專案目錄結構

```text
Shioaji_stock/
├── start_app.bat / stop_app.bat       # Windows 一鍵啟動與關閉腳本
├── download_stock_data.py             # K 線下載、多週期 Resample 聚合與 DB 管理
├── scheduler_manager.py               # APScheduler 排程 (13:40 K線同步 / 15:30 籌碼財報)
├── app/
│   ├── main.py                        # FastAPI 主入口、Web APIs 與排程生命週期
│   ├── smc_detector.py                # SMC OB 識別、S+/A 共振與雙軌 Trade Setup 引擎
│   ├── chip_fundamental_fetcher.py    # TWSE/TPEX 官方基本面與三大法人籌碼快取模組
│   ├── ob_radar_backtester.py         # OB 觸及即時雷達專用回測引擎 (單檔/批次、嚴格整張與分批TP)
│   ├── backtester.py                  # 既有通用多策略回測引擎 (保留 API 相容)
│   └── fast_stock_simulator.py        # 極速向量化回測模擬引擎 (~70ms/檔)
├── frontend/
│   ├── index.html                     # 分段式儀表板 (追蹤清單 / OB 雷達 / 排除清單 / 設定)
│   ├── chart.html                     # 滿版四宮格 K 線看盤與入場價位線終端
│   └── backtest.html                  # OB 觸及即時雷達專用回測與全體自選股掃描頁面
├── docs/                              # 操作手冊、系統規格書與量化實證研究報告
├── data/                              # SQLite 資料庫目錄 (Shioaji.db / Y.db，受 .gitignore 保護)
├── CHANGELOG.md                       # 完整版本更新歷史
└── requirements.txt                   # Python 套件依賴
```

---

## 📡 核心 API 端點

| 類別 | 方法與路徑 | 說明 |
| :--- | :--- | :--- |
| **前端頁面** | `GET /` · `/chart/{code}` · `/backtest` | 儀表板首頁、四宮格看盤終端、量化回測頁面 |
| **清單管理** | `GET / POST /api/wishlist` · `DELETE /api/wishlist/{code}` | 自選股 CRUD、即時報價、OB 燈號與 S+/A 共振訊號 |
| **排除清單** | `GET / POST /api/excluded_list` · `POST /api/excluded_list/restore/{code}` | 黑名單管理（保留歷史 K 線、防 Yahoo 重複匯入） |
| **行情同步** | `POST /api/sync` · `POST /api/sync/{code}` · `POST /api/reaggregate/{code}` | 全清單/單股 K 線同步與離線 1K 重聚合 |
| **籌碼財報** | `POST /api/chips-fundamentals/refresh` | 立即從 TWSE/TPEX 官方 API 批次刷新全清單基本面與三大法人籌碼 |
| **雷達分析** | `GET /api/ob-radar` · `GET /api/stock-analysis-report/{code}` | OB POI 觸及雷達、三維複合分析報告、雙軌計畫與 Mermaid 流程圖 |
| **圖表資料** | `GET /api/kbars/multi/{code}` | 一次回傳四週期 K 線、標準 OB、`trade_setups` 雙軌點位與共振計畫 |
| **量化回測** | `POST /api/ob-radar/backtest` · `POST /api/ob-radar/backtest/batch` · `POST /api/backtest` | OB 雷達專用單檔精測（含診斷拆解與淨值曲線）、全自選股批次掃描排行與既有通用回測 |
| **系統狀態** | `GET /api/status` · `GET /api/system/db-info` · `POST /api/config/source` | 連線狀態、SQLite 容量監控與 Shioaji/Yahoo 來源切換 |

---

## 🔬 台股量化實證摘要

針對台股單次來回約 **0.47%** 的交易摩擦成本（手續費 6 折 + 證交稅 0.3%），高頻均線／指標策略（年交易 200~389 次）極易陷入摩擦成本破產陷阱。

透過 [FastStockSimulator](app/fast_stock_simulator.py) 實作**嚴格無未來偏誤（60K Swing 延遲確認 + 真實跳空開盤撮合）**，針對台股 15 檔代表股橫跨一年逾 25 萬根高頻 K 線執行 **12,960 次網格實證**：

| 策略組合 | 核心條件 | 持倉模式 | 樣本交易數 | 實測勝率 | 定位 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **🏆 投組勝率冠軍** | `60K EMA20 順勢` + `DR 折價` + `5K TBF` | 波段 (Swing) | 595 筆 | **58.82%** | 大樣本穩健順勢首選 |
| **🚀 清掃爆發首選** | `60K EMA20 順勢` + `SSL 掃蕩` + `TBF/Pinbar` | 波段 (Swing) | 134 筆 | **57.46%** | 誘空洗盤後反擊爆發 |
| **💎 穩健泛用組合** | `60K EMA20 順勢` + `DR 折價` + `TBF/Pinbar` | 波段 (Swing) | 1,087 筆 | **57.22%** | 全市場日常輪動泛用 |

> 核心代表股（如 `2454`、`5351`、`0050`、`2317`）在順勢折價/清掃共振下的實測勝率可達 **80% ~ 90%**。
> 完整數據與消融實驗請參閱：[高勝率策略 12,960 次實證報告](docs/high_winrate_smc_results_report.md) ｜ [SMC 50 檔優化報告](docs/smc_strategy_report.md) ｜ [四大策略評比報告](docs/best_taiwan_strategy_report.md)

---

## 🛠️ 近期重點更新

* **#29 🛰️ OB 觸及即時雷達策略專用回測系統**：新增 [ob_radar_backtester.py](app/ob_radar_backtester.py) 與全面改版 [frontend/backtest.html](frontend/backtest.html)，專注三大雷達實戰模式（S+/A 共振、左側 POI、右側突破）、動能濾網、嚴格整張分批停利與全體自選股排行下鑽，並於首頁雷達卡新增一鍵「歷史回測」。
* **#28 🎯 圖表入場點位價位線**：[frontend/chart.html](frontend/chart.html) 新增 `入場點位` 開關與 `左側 POI / 右側突破 / 共振計畫` 切換，直接繪製 Entry / SL / TP1 / TP2 水平線。
* **#27 📈 圖表視覺與預設縮放升級**：預設聚焦 100/120 根 K 棒與重置視角按鈕、台股紅綠彩色 OHLCV 浮動列（含漲跌幅 % 與 `tabular-nums`）。
* **#26 📊 官方真實基本面與法人籌碼**：全面改接 TWSE/TPEX 全市場批次 API、客觀量化標籤、`N/A` 防造假、手動刷新與平日 `15:30` 排程。
* **#25 ⚡ 高勝率共振回測與極速批次排行**：[frontend/backtest.html](frontend/backtest.html) 整合 S+/A 共振策略與全自選股極速掃描天梯榜。

> 歷史變更紀錄請參閱 [CHANGELOG.md](CHANGELOG.md)。

---

## ⚠️ 免責聲明 (Disclaimer)

> [!CAUTION]
> **本軟體僅供教育和研究用途。**
>
> 期貨／股票交易具有高度風險，可能導致重大損失。歷史績效（含回測）不代表未來表現。使用風險自負，作者不承擔任何財務損失責任。
