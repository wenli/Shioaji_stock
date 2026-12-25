<div align="center">

# Shioaji Stock Wish List Updater

**台股多週期看盤、OB 觸及即時雷達與策略專用量化回測工作站**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Shioaji](https://img.shields.io/badge/Shioaji-1.3.0-1e40af)](https://sinotrade.github.io/)
[![Lightweight Charts](https://img.shields.io/badge/Lightweight%20Charts-4.2.3-2962FF)](https://tradingview.github.io/lightweight-charts/)
[![Zero AI Token](https://img.shields.io/badge/AI%20Token-0%20Cost%20Local-10b981)](#-核心亮點)

**100% 本機確定性運算（0 AI Token）** · **Shioaji / Yahoo 雙庫隔離** · **TWSE/TPEX 官方籌碼財報** · **嚴格台股整張零未來函數回測**

[📖 完整操作手冊 (SOP & FAQ)](docs/user_guide.md) ｜ [🚀 3 步快速啟動](#-快速啟動) ｜ [🔬 量化實證摘要](#-台股量化實證摘要) ｜ [📜 更新歷史](CHANGELOG.md)

</div>

> [!WARNING]
> **免責聲明**：本軟體僅供教育與量化研究用途，不構成任何投資建議。金融交易具有高度風險，使用風險自負，詳見文末 [完整免責聲明](#️-免責聲明-disclaimer)。

---

## ✨ 核心亮點

| 模組 | 核心能力 | 實戰價值 |
| :--- | :--- | :--- |
| **🛰️ OB 觸及即時雷達** | 監控 `5M / 15M / 60M / 1D` 未緩解 Order Block，整合 **⭐ S+/A 級高勝率共振** 與 **🔥 動能推薦濾網** | 開盤即掌握高勝率進場熱區，支援 `[左側 POI \| 右側突破]` 切換、戰略分析彈窗與**一鍵歷史回測** |
| **🧪 OB 雷達專用回測** | 100% 對齊雷達三大實戰模式（共振 / 左側 POI / 右側突破），支援 **單檔精測** 與 **全體自選股排行下鑽** | 嚴守**零未來函數**、**台股整張 (1,000股)**、**兩段分批停利 (TP1/TP2)**、預設 200 萬＋快捷鈕、2.8 折費率與 `localStorage` 自動記憶 |
| **📈 滿版四宮格看盤** | `100vw × 100vh` 同步呈現 `5M / 15M / 60M / 日K`，內建台北時區 (UTC+8) 與紅綠 OHLCV 浮動列 | 支援單圖放大 (`Escape` 還原)、重置視角，並直接於畫布繪製 **Entry / SL / TP1 / TP2 水平價位線** |
| **📊 官方籌碼與財報** | 直連 `TWSE / TPEX` 官方公開 API 抓取本益比、殖利率、月營收 YoY 與近 5 日三大法人買賣超 | 平日 **13:40** 自動同步 K 線、**15:30** 自動更新籌碼財報；無財報標的（如 ETF）嚴格顯示 `N/A` 防造假 |
| **🔄 雙資料源隔離** | 網頁即時切換 **Shioaji API (`Shioaji.db`)** 與 **Yahoo Finance (`Y.db`)**，免券商帳號亦可免費體驗 | 兩庫清單、排除名單與 K 線完全隔離；自動防限速切塊、Yahoo 55 天短週期防護與離線 1K 重聚合 |

---

## 🖥️ 三大終端介面一覽

| 介面路徑 | 定位 | 核心功能 | 操作詳解 |
| :--- | :--- | :--- | :--- |
| **`/`** | 儀表板 & OB 即時雷達 | 追蹤清單管理、Yahoo 熱門股匯入、排除名單、**OB 觸及即時雷達**、三維戰略分析彈窗、雷達卡一鍵「歷史回測」 | [模組一 & 二](docs/user_guide.md#-模組一追蹤清單雙資料源排除清單與官方籌碼財報) |
| **`/chart/{code}`** | 滿版四宮格看盤終端 | `5M / 15M / 60M / 1D` 同步看盤、SMC OB 區間開關、**Entry/SL/TP1/TP2 入場價位線**、回測交易點擊覆盤 | [模組三](docs/user_guide.md#-模組三滿版-2x2-多週期-k-線終端與入場價位線) |
| **`/backtest`** | OB 雷達專用回測系統 | 單檔精測 / 全體自選股批次排行下鑽、三大雷達模式、動能濾網、TP1/TP2 達標率、PA/週期/出場原因拆解表 | [模組四](docs/user_guide.md#-模組四ob-觸及即時雷達策略專用回測系統) |

---

## 🗺️ 30 秒快速體驗路線

```mermaid
flowchart LR
    S1["1️⃣ 雙擊 start_app.bat<br/>自動開啟儀表板 (Port 8001)"] --> S2["2️⃣ 新增標的或匯入熱門股<br/>無 Shioaji 金鑰可切 Yahoo 模式"]
    S2 --> S3["3️⃣ 切換「OB 觸及即時雷達」<br/>篩選 ⭐ S/A 共振與 🔥 動能推薦"]
    S3 --> S4["4️⃣ 點卡片「歷史回測」或「進入圖表」<br/>驗證勝率、看入場價位線與覆盤"]
```

> 完整的盤前／盤中／盤後日常使用流程，請參閱：[實戰日常 SOP](docs/user_guide.md#-實戰日常-sop盤前盤中盤後) ｜ [常見問題 FAQ](docs/user_guide.md#-常見問題排解-faq)

---

## 🚀 快速啟動

### 方式一：Windows 一鍵安裝與啟動（推薦）
1. **首次安裝**：直接雙擊根目錄的 **`install.bat`**，系統會自動完成：
   * 偵測 `uv` / Python 3.10+（若未安裝 Python，會詢問是否透過 Windows 內建 `winget` 自動安裝 Python 3.11）。
   * 建立獨立虛擬環境 `.venv` 並安裝 `requirements.txt` 全部相依套件。
   * 互動式建立 `.env` 與預設資料來源（可選 **Yahoo Finance 免費免金鑰模式** 或 **Shioaji API 金鑰模式**；**若已有 `.env` 會自動保留不覆蓋**）。
   * 可選於 Windows 桌面建立「`Shioaji 台股量化工作站`」與「`停止 Shioaji 伺服器`」捷徑。
2. **日常啟動／自動補裝**：直接雙擊 **`start_app.bat`**（若尚未安裝 `.venv` 或日後 `git pull` 導致 `requirements.txt` 有新增套件，會自動呼叫 `install.bat --auto` 補裝後啟動，並自動開啟 `http://127.0.0.1:8001`）。
3. **停止服務**：關閉命令視窗、按 `Ctrl + C`，或雙擊 **`stop_app.bat`**。

### 方式二：手動終端安裝（進階）
```bash
# 1. 建立並啟用虛擬環境（Python 3.10+）
python -m venv .venv
.venv\Scripts\activate   # Windows

# 2. 安裝相依套件
pip install -r requirements.txt

# 3. 複製範本建立 .env（若僅使用 Yahoo 模式可免填 Shioaji 金鑰）
copy .env.example .env

# 4. 啟動服務
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

---

## 🏗️ 系統架構

```mermaid
flowchart LR
    subgraph Sources["外部資料來源 (0 AI Token)"]
        SJ["Shioaji API - 1K 歷史與即時快照"]
        YF["Yahoo Finance - 多週期 K 線與備援"]
        TWSE["TWSE / TPEX OpenAPI - 本益比 / 營收 / T86 法人"]
    end

    subgraph Storage["本機持久化與排程"]
        DB["SQLite 獨立庫 (Shioaji.db / Y.db)"]
        SCH["APScheduler (13:40 K線 / 15:30 籌碼)"]
    end

    subgraph Engine["FastAPI 核心運算引擎"]
        SMC["SMC OB 與 S+/A 共振引擎 (smc_detector.py)"]
        CHIP["官方籌碼與財報快取 (chip_fundamental_fetcher.py)"]
        BT["OB 雷達專用回測引擎 (ob_radar_backtester.py)"]
    end

    subgraph UI["Web 交易終端 (Port 8001)"]
        DASH["儀表板與 OB 雷達 (/)"]
        CHART["四宮格看盤與入場價位線 (/chart/code)"]
        BTUI["OB 雷達回測與自選股排行 (/backtest)"]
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

## 🔬 台股量化實證摘要

針對台股波段來回約 **0.47%** 的交易摩擦成本（手續費 6 折 + 證交稅 0.3%），高頻均線／指標策略極易被摩擦成本吞噬。

透過本機無未來偏誤向量化引擎（60K Swing 延遲確認 + 真實跳空開盤撮合），針對台股 15 檔代表股橫跨一年逾 25 萬根高頻 K 線執行 **12,960 次網格實證**：

| 策略組合 | 核心條件 | 持倉模式 | 樣本交易數 | 實測勝率 | 定位 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **🏆 投組勝率冠軍** | `60K EMA20 順勢` + `DR 折價` + `5K TBF` | 波段 (Swing) | 595 筆 | **58.82%** | 大樣本穩健順勢首選 |
| **🚀 清掃爆發首選** | `60K EMA20 順勢` + `SSL 掃蕩` + `TBF/Pinbar` | 波段 (Swing) | 134 筆 | **57.46%** | 誘空洗盤後反擊爆發 |
| **💎 穩健泛用組合** | `60K EMA20 順勢` + `DR 折價` + `TBF/Pinbar` | 波段 (Swing) | 1,087 筆 | **57.22%** | 全市場日常輪動泛用 |

> 核心代表股（如 `2454`、`5351`、`0050`、`2317`）在順勢折價／清掃共振下的實測勝率可達 **80% ~ 90%**。
> 完整實證數據：[高勝率策略 12,960 次實證報告](docs/high_winrate_smc_results_report.md) ｜ [SMC 50 檔優化報告](docs/smc_strategy_report.md) ｜ [四大策略評比報告](docs/best_taiwan_strategy_report.md)

### 最新 S+/A 高勝率共振（60K 斜率 + 15K 收盤確認）實測對比
*(全部 57 檔自選股 `Shioaji.db`、`2025-07-01` ~ `2026-12-24`、`split_tp` 1.5/2.0、跨日波段最多 5 天；樣本外 OOS 為 `2026-07-01` ~ `2026-12-24`)*

| 評級 | 全期勝率 (前 → 後) | 全期 PF (前 → 後) | 平均報酬率 | 平均最大回撤 | 樣本外 (OOS) 勝率 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **⭐ S+** | `44.04%` → **`58.98%`** | `0.79` → **`1.37`** | `-19.97%` → **`+4.06%`** | `28.08%` → **`5.49%`** | `40.44%` → **`56.36%`** |
| **💎 A** | `42.93%` → **`57.80%`** | `0.77` → **`1.35`** | **`+3.26%`** | **`5.42%`** | `40.03%` → **`59.89%`** |
| **🔥 S+_A** | `43.26%` → **`59.12%`** | `0.77` → **`1.38`** | `-26.90%` → **`+6.99%`** | `33.17%` → **`7.19%`** | `40.34%` → **`58.35%`** |

---

## 🔧 技術參考（點擊展開）

<details>
<summary><strong>📁 專案目錄結構</strong></summary>

```text
Shioaji_stock/
├── install.bat                        # Windows 一鍵安裝精靈 (建環境 / 裝套件 / 引導 .env / 桌面捷徑)
├── setup_wizard.py                    # 安裝精靈輔助腳本 (指紋比對 / 互動設定 .env / 建立捷徑)
├── start_app.bat / stop_app.bat       # Windows 智慧防呆啟動與安全關閉腳本
├── .env.example                       # 環境變數設定範本 (複製為 .env 使用)
├── download_stock_data.py             # K 線下載、多週期 Resample 聚合與 DB 管理
├── scheduler_manager.py               # APScheduler 排程 (13:40 K線同步 / 15:30 籌碼財報)
├── app/
│   ├── main.py                        # FastAPI 主入口、Web APIs 與排程生命週期
│   ├── smc_detector.py                # SMC OB 識別、S+/A 共振與雙軌 Trade Setup 引擎
│   ├── chip_fundamental_fetcher.py    # TWSE/TPEX 官方基本面與三大法人籌碼快取模組
│   ├── ob_radar_backtester.py         # OB 觸及即時雷達專用回測引擎 (單檔/批次、整張與分批TP)
│   ├── backtester.py                  # 既有通用多策略回測引擎 (保留 API 相容)
│   └── fast_stock_simulator.py        # 極速向量化網格研究引擎 (~70ms/檔)
├── frontend/
│   ├── index.html                     # 分段式儀表板 (追蹤清單 / OB 雷達 / 排除清單 / 設定)
│   ├── chart.html                     # 滿版四宮格 K 線看盤與入場價位線終端
│   └── backtest.html                  # OB 觸及即時雷達專用回測與全體自選股掃描頁面
├── docs/
│   ├── user_guide.md                  # 完整操作手冊 (含最新實戰截圖、日常 SOP、策略科普與 FAQ)
│   ├── images/                        # 系統實戰截圖 (追蹤清單 / OB 雷達 / 四宮格 / 單檔與批次排行)
│   └── *.md                           # 系統規格書與台股量化實證研究報告
├── tests/                             # 隔離自動化測試 (決策流程圖 / 高勝率共振 / Playwright E2E)
├── data/                              # SQLite 資料庫目錄 (Shioaji.db / Y.db，受 .gitignore 保護)
├── CHANGELOG.md                       # 完整版本更新歷史
└── requirements.txt                   # Python 套件依賴
```

</details>

<details>
<summary><strong>📡 核心 API 端點一覽</strong></summary>

| 類別 | 方法與路徑 | 說明 |
| :--- | :--- | :--- |
| **前端頁面** | `GET /` · `/chart/{code}` · `/backtest` | 儀表板與 OB 雷達、滿版四宮格看盤、OB 雷達專用回測頁面 |
| **清單管理** | `GET / POST /api/wishlist` · `DELETE /api/wishlist/{code}` | 自選股 CRUD、即時報價、OB 燈號與 S+/A 共振訊號 |
| **排除清單** | `GET / POST /api/excluded_list` · `POST /api/excluded_list/restore/{code}` | 黑名單管理（保留歷史 K 線、防 Yahoo 重複匯入、一鍵恢復） |
| **行情同步** | `POST /api/sync` · `POST /api/sync/{code}` · `POST /api/reaggregate/{code}` | 全清單／單股 K 線同步與離線 1K 重聚合 |
| **籌碼財報** | `POST /api/chips-fundamentals/refresh` | 立即從 TWSE/TPEX 官方 API 批次刷新全清單基本面與三大法人籌碼 |
| **雷達分析** | `GET /api/ob-radar` · `GET /api/stock-analysis-report/{code}` | OB POI 觸及雷達、三維複合分析報告、雙軌計畫與 Mermaid 流程圖 |
| **圖表資料** | `GET /api/kbars/multi/{code}` | 一次回傳四週期 K 線（支援 `start_date`/`end_date` 覆盤區間）、標準 OB、`trade_setups` 雙軌點位與共振計畫 |
| **量化回測** | `POST /api/ob-radar/backtest` · `POST /api/ob-radar/backtest/batch` · `POST /api/backtest` | OB 雷達單檔精測（含診斷拆解）、全自選股批次排行掃描與既有通用回測 |
| **系統狀態** | `GET /api/status` · `GET /api/system/db-info` · `POST /api/config/source` | 連線狀態、SQLite 容量監控與 Shioaji/Yahoo 來源切換 |

</details>

---

## 🛠️ 近期重點更新

* **#33 🗺️ 高勝率共振 (S+/A) 圖表覆盤與 UI/UX 全面升級**：[ob_radar_backtester.py](app/ob_radar_backtester.py) 補齊 `tp1_time` 與因果 `resonance_ctx`，[main.py](app/main.py) 擴充 `/api/kbars/multi/{code}` 區間載入；[backtest.html](frontend/backtest.html) 新增 `僅 A 級`、S+/A 徽章、交易快速篩選列與「全筆圖表總覽」；[chart.html](frontend/chart.html) 改採非遮擋標題列、Flex 自適應覆盤橫幅（單筆精細／全筆總覽、上下筆快捷鍵 `[` `]`、週期快速聚焦、可收合共振詳情抽屜與 `history.replaceState` 同步），附單元與多視窗 Playwright E2E 測試。
* **#32 🏆 高勝率共振 (S+/A) 升級為 60K 斜率 + 15K 收盤確認**：[smc_detector.py](app/smc_detector.py) 與 [ob_radar_backtester.py](app/ob_radar_backtester.py) 導入 60K EMA20 正斜率、15K 收盤量價確認、15K 結構止損與費後保本移損，57 檔自選股全期 **S+ 勝率躍升至 `58.98%` (+14.94 pp)、A 級 `57.80%` (+14.87 pp)、S+_A `59.12%` (+15.86 pp)**（PF `1.38`，獲利檔數 `41/57`），並新增 `tests/test_high_winrate_resonance.py` 回歸測試。
* **#31 🧭 戰略分析彈窗 Mermaid SVG 決策路徑流程圖**：[main.py](app/main.py) 完整隔離左右雙軌 TP1/TP2 價位、支援多空／無 OB 分支與 `NaN`/`Inf` 清理；[index.html](frontend/index.html) 改用 `mermaid@11.4.1` 渲染可視 SVG，支援離線降級與快速切換競態防護，附完整單元與 Playwright E2E 測試。
* **#30 🎛️ 回測參數防呆、操作手冊翻新與最新實戰截圖**：[backtest.html](frontend/backtest.html) 初始資金預設升級為 `200萬`（附 50/100/200/500 萬快捷鈕）、支援 `2.8 折` 細步進與 `localStorage` 自動記憶；[user_guide.md](docs/user_guide.md) 全面同步日常 SOP、FAQ 並嵌入 5 張最新 `1440×900` 系統實戰截圖。

> 完整歷史變更紀錄請參閱 [CHANGELOG.md](CHANGELOG.md)。

---

## ⚠️ 免責聲明 (Disclaimer)

> [!CAUTION]
> **本軟體僅供教育和研究用途。**
>
> 期貨／股票交易具有高度風險，可能導致重大損失。歷史績效（含回測）不代表未來表現。使用風險自負，作者不承擔任何財務損失責任。
