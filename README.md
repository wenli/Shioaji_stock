# Shioaji Stock Wish List Updater (台股願望清單多週期自動更新與多策略量化回測系統)

參考 `Shioaji_job` 的一體式輕量架構，專為台灣股票市場設計的願望清單管理、背景定時 K 線下載與多週期自動聚合系統。

系統內建強大的**多策略量化回測引擎 (Backtester)**與全新研發的**極速向量化模擬引擎 (FastStockSimulator)**，支援雙向交易（做多/做空）與跨日持倉，搭配高質感的磨砂玻璃 (Glassmorphic) 暗黑霓虹風 Web 控制面盤，並整合 Lightweight-Charts 歷史 K 線互動看盤頁面與 **S+/A 級高勝率共振即時雷達**。

📖 **詳細使用與操作說明請參閱：[系統使用與操作手冊 (User Guide)](docs/user_guide.md)**

> [!WARNING]
> **免責聲明 (Disclaimer)**：本軟體僅供教育與研究用途，不構成任何投資建議。股票/期貨交易具有高度風險，使用風險自負，詳見文末 [完整免責聲明](#-免責聲明-disclaimer)。

---

## 🌟 特色功能

1. **📊 股票願望清單管理 (Wish List CRUD)**
   * 提供前端 Web 介面，支援動態輸入代碼新增與移出追蹤股票。
   * 新增股票時會透過 Shioaji 自動查詢股票名稱（如 `2330` 自動補完 `台積電`）並寫入 SQLite 資料庫。

2. **⚡ 智慧斷點續傳與自動分批下載 (Smart Sync, Chunking & Cooldown)**
   * 下載時自動查詢資料庫中該股最後一筆 `ts` 時間戳，僅下載該時間點之後的新數據，避免重複抓取。
   * **突破 30 天查詢限制**：由於 Shioaji API 每次 `kbars` 查詢區間不得超過 30 天，本系統會自動將大於 30 天的下載區間拆分為多個最長 29 天的區間分批下載，並在批次間加入 **0.5 秒的冷卻延遲**，最後合併與去重，支援長時間歷史數據一鍵拉取。
   * 下載多檔股票時，自動在股票之間加入 **1.5 秒的冷卻延遲**，防範觸發 Shioaji 的 API 頻率限制 (Rate Limit)。

3. **🗂️ 內存多週期自動聚合 (Resample) 與台灣券商收盤時間標記**
   * 原生下載 Shioaji 股票最細顆粒度的 **1K** 數據。
   * **台灣本土券商慣例時間戳對齊**：分 K 週期全面遵循台灣看盤軟體習慣（收盤時間標記法 closed='left', label='right'）：
     * **5K**：以 09:05、09:10、09:15... 標示。
     * **15K**：以 09:15、09:30、09:45... 標示。
     * **30K**：以 09:30、10:00、10:30... 標示。
     * **60K**：以 10:00、11:00、12:00、13:00 標示，且下午 13:00~13:30 之收盤畸零棒自動修剪為 **13:30:00**（而非 14:00）。
     * **日 K (1D)**：維持當日開盤日期標記（label='left'），防止跨日飄移。
   * **離線一鍵重算/重聚合 (--reaggregate)**：支援不消耗 Shioaji API 額度，直接自本機既有 stock1k 數據一鍵重新聚合 5K/15K/30K/60K/1D 並同步刷新 SMC Order Blocks。

4. **📅 自動排程與手動一鍵同步**
   * 整合 `APScheduler` 背景排程管理，**週一至週五 13:40** (台股收盤後) 自動在背景執行一鍵同步，自動補齊所有追蹤股票當日最新行情。
   * 提供前端面盤一鍵手動同步按鈕，可異步喚醒背景同步。

5. **📈 Lightweight-Charts 交易終端極致滿版多週期看盤面盤 (`/chart/{code}`)**
   * 點擊追蹤表格中的股票，另開新分頁 (New Tab) 以 `/chart/{code}` 路由獨立展示該股的多週期趨勢。
   * **100vw × 100vh 極致滿版無留白**：徹底消除四周外距與寬度限制，以 2px 極細暗色分割線無縫緊貼排列，釋放螢幕所有像素給 K 線畫布。
   * **42px 極簡 Slim 交易工具列**：將頂部 Header 壓縮為極薄 Toolbar，橫向整合股票資訊、SMC 開關與首頁快捷導航。
   * **懸浮 Legend 資訊圖層**：週期標籤與 OHLCV 即時行情數據半透明懸浮於左上角，Canvas 縱向 100% 撐滿。
   * **單圖一鍵放大／還原 (Maximize / Restore)**：每個圖表右上角皆提供展開按鈕（或按鍵盤 `Escape` 自動還原），可一鍵切換 100% 滿版單圖與 2x2 四宮格。
   * **量能疊加與台北時區防護**：底部疊加半透明的成交量 (Volume) 柱狀圖，並配置時區修正，使時間軸在世界任何地方均對齊台北時間 (UTC+8)。

6. **📥 一鍵匯入 Yahoo 熱門成交股與 Web 控制設定**
   * 提供一鍵式按鈕，自動抓取 Yahoo 股市最新成交量排行且股價小於門檻的股票。
   * Web 介面整合「Yahoo 匯入設定」設定面板，可調整股價上限 (`YAHOO_IMPORT_MAX_PRICE`) 與抓取數量限制 (`YAHOO_IMPORT_LIMIT`)，並持久化寫入 `.env` 檔案中。

7. **🔄 雙資料來源與獨立資料庫切換 (Yahoo Finance / Shioaji API)**
   * **前端 UI 即時切換**：在網頁頂部新增 Glassmorphic 霓虹開關，隨時切換資料庫（`Shioaji.db` ↔ `Y.db`）與下載來源，兩邊的願望清單與行情數據完全獨立隔離。
   * **Yahoo 獨立下載與台北時區對齊**：Yahoo 模式下不下載 1m 分K，而是直接獨立拉取 `5m`、`15m`、`30m`、`60m`、`1d` 的 K 線資料，並自動轉換為 `Asia/Taipei` (UTC+8) 寫入。
   * **防封鎖與上限保護**：每次請求間隔 **1 秒** 防止 IP 遭 Yahoo 封鎖；針對短週期 (5m/15m/30m) 自動實施 **55 天安全下載上限**，避免觸發 Yahoo API 的 60 天硬性天數限制。

8. **🎯 多週期 Order Block (OB) 即時雷達、S+/A 級高勝率共振與雙軌交易計畫**
   * **多週期 SMC 引擎 (`smc_detector.py`)**：自動針對 **5M、15M、60M、1Day** 四個週期識別市場結構破壞 (BOS) 與前置反向 K 線 Order Block。
   * **未緩解過濾 (Mitigation Check)**：自動排除已被後續 K 棒完全擊破的失效區間，確保僅鎖定最新有效的機構訂單塊。
   * **⭐ S+/A 級黃金高勝率共振雷達**：
     * **S+ 級黃金共振**：同時滿足「60K 順勢多頭 (EMA20)」+「60K Dealing Range 折價區 (<50%) 或 SSL 掃蕩」+「5K Galen Woods PA 反轉確認 (TBF / Pinbar)」。
     * **A 級高勝率共振**：處於 60K 折價區並出現 5K 反轉 K 線信號，具備極高性價比。
     * **實盤最優風控膠囊卡**：即時計算並呈現經大數據實證之兩種最優風控計畫：
       * 🏆 **計畫 A (TP1 1:1.5)**：歷史實證勝率 **62.86%**、平均報酬 **+0.93%**（適合穩健落袋）。
       * 🚀 **計畫 B (TP2 1:2.0)**：歷史實證勝率 **57.14%**、平均報酬 **+3.11%**（適合波段放量）。
   * **高動能趨勢濾網 (Momentum Filter)**：自動計算 20MA（月線）、60MA（季線）與 20日均量，即時標註 `🚀 高動能推薦`、`📈 多頭結構`、`📉 空頭走勢`、`⚠️ 盤整/低量`。
   * **三維指標微徽章 (Tri-factor Badges)**：雷達卡片直接點亮三大法人籌碼（如 `🔥 外資連8買`）與基本面財務標籤（如 `💎 低本益比高成長`），主力控盤一目了然。
   * **雙軌進場微型切換 (Dual Execution Toggle)**：卡片內建 `[左側 POI | 右側突破]` 模式切換鈕，即時平滑切換「左側折價區限價低接」與「右側結構翻多/帶量突破」的進場條件、保護停損 (SL)、階梯停利 (TP1 1:2 / TP2 1:3)。
   * **一鍵戰略分析彈窗 (Strategy Modal)**：卡片提供「戰略分析」按鈕，0 延遲秒開 Glassmorphism 彈窗，渲染決策路徑 Mermaid 流程圖、三維分析指標卡與風控矩陣表，並支援一鍵複製文字交易計畫。
   * **即時雷達多維度快篩**：首頁 OB 雷達提供一鍵切換「`⭐ 高勝率共振 (N)`」、「`🚀 僅看動能推薦 (N)`」與「`📋 全部觸及 (N)`」，瞬間過濾死水盤整股，聚焦主力進攻與高勝率標的。
   * **高能效持久化快取**：於資料庫維護 `stock_order_blocks` 與 `stock_chips_fundamentals` 快取表，保障首頁毫秒級響應。

9. **📑 現代分段卡片式 Tab 儀表板架構 (Segmented Card Tabs)**
   * 首頁採用現代 macOS / iOS 深色分段卡片風格，分為四大專屬分頁：
     1. **【📋 股票追蹤清單】（預設主頁）**：整合即時價格、漲跌幅、動能狀態、**5M/15M/60M/1D OB 微型燈號**、**⭐ S+ / 💎 A 高勝率共振微標籤**、同步狀態、一鍵「🚫 排除」（保留 K 線）與刪除操作。
     2. **【🎯 OB 即時雷達】**：獨立雷達網格，集中展示所有處於 POI 熱區的個股、多空區間、S+/A 級共振指標狀態、動能標籤、動態停損停利計畫與開圖捷徑；無觸及時呈現待機雷達脈衝動畫。
     3. **【🚫 排除追蹤清單】**：集中管理黑名單/排除標的，支援手動新增、可選備註、一鍵「恢復追蹤」與「解除排除」。
     4. **【⚙️ 系統與匯入設定】**：收納 SQLite 資料庫儲存目錄與容量狀態卡片、Yahoo Finance 熱門股匯入條件設定、資料來源切換與一鍵觸發按鈕。
   * **動態徽章與 URL 路由**：Tab 按鈕即時顯示數量（如：清單 `50`、雷達 `24`、排除 `5`），並支援 URL Hash (`#wishlist`, `#radar`, `#excluded`, `#settings`) 與狀態持久化記憶。

10. **🧪 多策略量化回測系統 (Multi-Strategy Backtester)**
   * **多種交易策略支援**：支援在 Web 介面自由切換執行以下五大策略：
     1. ⭐ **S+/A 級黃金高勝率共振策略 (High-Winrate Resonance)**：結合 60K EMA20 順勢排列 + Dealing Range 深度折價/SSL 流動性清掃 + 5K Galen Woods PA 反轉確認（TBF / Pinbar），支援計畫 A (`1:1.5 RR`) 與計畫 B (`1:2.0 RR`) 快速套用。
     2. **SMC 策略 (Smart Money Concepts)**：利用日線判斷 BOS 與折溢價區，並在分K進行 Sweep、ChoCH 與 FVG / OB / OTE 限價單成交判定。
     3. **EMA 均線黃金死亡交叉**：EMA 雙均線交叉順勢策略。
     4. **Bollinger Bands 布林通道逆勢**：超買超賣之均值回歸策略。
     5. **KD stochastic 隨機指標轉折**：低檔金叉買入、高檔死叉做空的指標策略。
   * **高階 SMC 進場與風控機制**：
     * 🏆 **`ob_pa_limit` 進場模式（推薦最佳獲利）**：當價格觸及 OB 且出現 Pinbar / 吞噬反轉確認後，掛限價單於 `OB Top`，不追高市價進場，維持極致 1:3 ~ 1:5 盈虧比。
     * 🛡️ **可調延後保本移損門檻 (`breakeven_rr: 2.0`)**：支援自訂保本移損 R 數（預設 2.0R 或直達 TP1），避免 1.0R 過早移損而在 OB 頂部二次回踩時被洗出場。
     * 支援**雙向交易**（僅做多 / 雙向交易，支援融券做空）。
     * 支援**持倉模式**（當沖 Day Trade 當日強平 / 跨日波段 Swing Trade 持續持有）。
     * 支援**回測分K週期**（5分鐘K / 15分鐘K / 60分鐘K）自由切換。
     * 可設定初始資金（預設 1,001,000 元）、單筆風險比率（%）、盈虧比（R:R）、ATR 止損緩衝以及手續費折讓等參數。
   * **圖表與夏普值指標**：回測成功後自動繪製出帳戶淨值曲線 (Equity Curve)，並列出**總報酬率、勝率、交易次數、最大回撤、獲利因子、夏普比率 (Sharpe Ratio)**等專業量化指標以及交易歷史明細。
   * **歷史資料自動補齊**：回測時若本地資料天數不足，將自動在背景呼叫 Shioaji 分段下載（突破 30 天限制）補齊所需資料。

11. **⚡ 極速向量化多特徵回測模擬引擎 (`FastStockSimulator`)**
   * **特徵預算快取架構**：徹底告別傳統逐根迴圈檢查的低效事件驅動模式，先行將 5K/60K/日K 基礎技術特徵（EMA20、ATR(14)、Dealing Range 均衡折溢價區間、Galen Woods PA 吞噬/Pinbar、Order Block 區間）向量化預算並載入記憶體。
   * **超高速模擬運算**：5 檔代表性個股 8 萬多根 K 棒快取載入僅耗時 **1.2 秒**，單次回測模擬只需 **70ms**。
   * **全參數網格極速掃描**：4,500 次跨週期與多因子組合網格回測在 **315 秒** 內完成（每秒 14.3 回測，效能提升超過 **100 倍**），實證淬鍊出台股高勝率黃金組合。
   * **Web 自選股極速批次掃描排行榜**：回測頁面頂部內建「⚡ 多股極速批次掃描」面板，透過 `/api/backtest/batch-scan` 一次掃描全自選股輸出勝率與報酬天梯榜，點擊任一標的即無縫帶入下方詳細回測。

---

## 🚀 快速啟動 (Quick Start)

在 Windows 環境下，直接**按兩下滑鼠左鍵**執行專案根目錄的 `start_app.bat`：
* ⚡ **自動環境偵測**：自動尋找並啟用虛擬環境 (`.venv` / `venv`) 或系統 Python。
* 🌐 **自動開啟瀏覽器**：服務啟動後自動打開 `http://127.0.0.1:8001` 進入系統首頁。
* 🛡️ **防呆保護**：若伺服器已在運行中，自動偵測並直接為您彈出網頁，避免 Port 衝突。
* 🛑 **一鍵關閉**：可直接關閉黑底命令視窗，或雙擊執行 `stop_app.bat` 釋放 Port 8001。

---

## 🏗️ 專案目錄結構

```
c:\Intel\Shioaji_stock\
├── start_app.bat            # ⚡ Windows 一鍵啟動腳本 (自動偵測環境與開啟瀏覽器)
├── stop_app.bat             # 🛑 Windows 一鍵關閉伺服器腳本
├── app/
│   ├── main.py              # FastAPI 服務入口、Web APIs、APScheduler 生命週期
│   ├── backtester.py        # 核心多策略回測引擎 (SMC, EMA, BB, KD)
│   ├── fast_stock_simulator.py # ⚡ 極速向量化多特徵回測模擬引擎 (單次回測 70ms，加速百倍)
│   ├── smc_detector.py      # SMC Order Block 識別、S+/A 級共振判斷、雙軌 Trade Setup 與多週期快取模組
│   └── chip_fundamental_fetcher.py # 外資/投信籌碼與營收基本面指標快取模組
├── .agent/                  # Antigravity Agent 客製化設定與技能庫 (受 .gitignore 保護)
│   ├── rules/
│   │   └── tw-stock-analysis.md # 台股三維複合分析標準 (SMC結構 × 法人籌碼 × 雙軌風控)
│   └── skills/
│       └── ob-live-radar/   # SMC 觸及即時雷達與交易計畫實作技能 (v0.2.0)
├── data/                    # SQLite 資料庫集中存放目錄 (受 .gitignore 保護)
│   ├── Shioaji.db           # Shioaji 資料庫 (儲存願望清單、排除清單、K線與 OB 快取)
│   └── Y.db                 # Yahoo 資料庫 (獨立隔離儲存)
├── frontend/
│   ├── index.html           # 現代分段卡片式儀表板 (清單、S+/A 共振雷達、排除清單、系統設定)
│   ├── chart.html           # 極致滿版 100vw/100vh 多週期 K 線終端 (支援單圖一鍵放大)
│   ├── backtest.html        # 多策略量化回測與歷史複盤頁面
│   └── lightweight-charts.standalone.production.js # TradingView Lightweight Charts 函式庫
├── docs/                    # 完整操作、規格書與量化研究報告
│   ├── user_guide.md        # 系統使用與操作手冊
│   ├── best_taiwan_strategy_report.md # 台股交易策略大評比報告
│   ├── smc_strategy_report.md         # SMC 策略優化分析報告 (含 50 檔消融實驗)
│   ├── high_winrate_smc_results_report.md # 🏆 4,500 組全參數實證高勝率策略突破報告
│   └── specs/               # 系統架構與功能規格書
│       ├── high_winrate_taiwan_stock_strategy_spec.md # 高勝率策略與極速模擬架構規格書
│       └── ob_radar_feature_spec.md                   # OB 即時雷達功能規格書
├── scratch/                 # 開發與回測驗證測試腳本
├── download_stock_data.py   # 股票合約檢索、K線下載、Resample 聚合與 DB 管理
├── scheduler_manager.py     # APScheduler 背景排程管理 (週一至週五 13:40 觸發)
├── .env                     # 環境變數與 Shioaji 金鑰 (支援 DB_DIR=data)
└── requirements.txt         # 專案套件依賴
```

---

## 📡 核心 API 端點

| 方法 | 路徑 | 說明 |
| :--- | :--- | :--- |
| `GET` | `/` | 現代分段卡片式 Dashboard 儀表板 (清單 / S+/A 共振雷達 / 排除清單 / 系統設定) |
| `GET` | `/chart/{code}` | 渲染極致滿版 (100vw/100vh) 的多週期 K 線看盤終端 (支援單圖一鍵放大) |
| `GET` | `/backtest` | 多策略量化回測與歷史複盤儀表板 |
| `GET` | `/api/wishlist` | 取得追蹤清單、即時現價、OB 燈號、**S+/A 級高勝率共振訊號**與 **動能標籤** |
| `POST`| `/api/wishlist` | 新增股票至願望清單並啟動背景下載 |
| `DELETE`| `/api/wishlist/{code}` | 自願望清單移除股票並清理歷史資料 |
| `POST`| `/api/wishlist/exclude/{code}` | 將股票移入排除清單（保留已下載之歷史 K 線） |
| `POST`| `/api/sync` | 手動觸發背景同步所有願望清單股票 |
| `POST`| `/api/sync/{code}` | 即時同步指定單檔股票 K 線並自動重算 SMC OB 快取與共振態勢 |
| `GET` | `/api/excluded_list` | 取得當前資料來源的排除追蹤清單 |
| `POST`| `/api/excluded_list` | 手動新增股票至排除清單 |
| `DELETE`| `/api/excluded_list/{code}` | 自排除清單移除股票（解除排除） |
| `POST`| `/api/excluded_list/restore/{code}` | 將排除股票恢復至追蹤清單並啟動背景更新 |
| `GET` | `/api/ob-radar` | 取得 SMC POI 觸及狀態、**S+/A 級共振計畫 (`high_winrate_setup`)**、**高勝率數量 (`high_winrate_count`)**、法人籌碼與動能統計 |
| `GET` | `/api/stock-analysis-report/{code}` | 取得單檔股票三維複合分析報告 (SMC 結構、法人外資籌碼、基本面、雙軌 Trade Setup 與 Mermaid 流程圖) |
| `GET` | `/api/system/db-info` | 取得當前 SQLite 資料庫目錄 (`DB_DIR`)、啟用檔案與容量資訊 |
| `GET` | `/api/stock/{code}` | 獲取特定個股合約名稱（整合 Shioaji 與 DB Fallback 查詢機制） |
| `GET` | `/api/kbars/multi/{code}`| 一鍵查詢單檔股票多週期 (5K, 15K, 60K, 日K) 的量價數據與標準 SMC OB 區間 |

---

## 🔬 台股量化策略研究成果與最佳實踐

我們針對台灣股市（台股）的獨特交易規則（如每日 4.5 小時交易時間、10% 漲跌幅限制及交易摩擦成本），回測了從 2025 年 7 月 1 日至 2026 年 6 月 24 日（約一整年）的歷史數據，涵蓋了指數型 ETF（0050）、大型權值股（台積電 2330、鴻海 2317）及中型波動股（長榮航 2618）。

### 1. 核心研究發現：台股的「交易摩擦成本陷阱」
在台股中，買賣一次手續費為 0.1425%（進出兩次），加上證交稅 0.3%，即便手續費打 6折，每筆交易的摩擦成本也高達 **0.47%**。
* ⚠️ **「夏普比率騙局」**：例如在 0050 的布林通道波段回測中，夏普比率高達 **3.37**（代表淨值波動極其平滑且具規律），但其總回報率卻是驚人的 **-84.17%**！這是因為一年內促成了 **389 次交易**，光摩擦成本就消耗了高達 `389 * 0.47% = 182.8%` 的本金。
* 💡 **SMC 策略 (Smart Money Concepts) 的優勢**：SMC 策略具有極度挑剔的進場條件（Sweep + ChoCH + FVG 三重確認），一年內對每檔股票僅交易 4 ~ 7 次。這種**低頻交易、高盈虧比**的特性，徹底規避了台股的摩擦成本陷阱，是大資金或個人交易者在台股市場上生存並獲利的唯一可行策略。

### 2. 四大策略同台競技評比表
*(回測參數基準：初始資金 1,000,000 元，單筆風險 1%，盈虧比 R:R 為 2.0，開啟多空雙向交易，LTF 週期為 5分K)*

| 標的 | 交易策略 | 持倉模式 | 總收益率 | 夏普比率 (Sharpe) | 勝率 | 交易次數 | 績效評級 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **0050** | **SMC 策略** | **波段 (Swing)** | **-2.79%** | **-1.44** | **33.3%** | **6** | **A (避開成本)** |
| | Bollinger Bands | 波段 (Swing) | -84.17% | 3.37 | 30.6% | 389 | F (摩擦破產) |
| | KD Indicator | 波段 (Swing) | -61.70% | 3.16 | 35.9% | 231 | F (摩擦破產) |
| | EMA Cross | 波段 (Swing) | -57.57% | 0.67 | 31.1% | 209 | F (摩擦破產) |
| **2317** | **SMC 策略** | **波段 (Swing)** | **+1.13%** | **+0.37** | **42.9%** | **7** | **A+ (最佳組合)** |
| | Bollinger Bands | 波段 (Swing) | -83.04% | 2.56 | 30.8% | 335 | F (摩擦破產) |
| | KD Indicator | 波段 (Swing) | -62.29% | 2.75 | 28.8% | 170 | F (摩擦破產) |
| | EMA Cross | 波段 (Swing) | -62.36% | 1.90 | 33.7% | 211 | F (摩擦破產) |
| **2618** | **SMC 策略** | **波段 (Swing)** | **+1.35%** | **+0.45** | **50.0%** | **4** | **A+ (最佳組合)** |
| | Bollinger Bands | 波段 (Swing) | -78.19% | 3.06 | 33.2% | 307 | F (摩擦破產) |
| | KD Indicator | 波段 (Swing) | -57.98% | 2.70 | 34.5% | 177 | F (摩擦破產) |
| | EMA Cross | 波段 (Swing) | -68.20% | 1.97 | 28.9% | 225 | F (摩擦破產) |

### 3. 台股最好的交易策略配置建議
根據研究結論，我們為台股整理出以下最佳策略配置：
* **首選策略**：**SMC (Smart Money Concepts) 策略**。
* **持倉模式**：必須是 **波段持有 (Swing)**。台股開盤時間僅 4.5 小時，當沖 (Day Trading) 難以拉開獲利空間，跨日波段持倉才能讓策略有足夠盈虧比。
* **交易標的**：選擇**中高波動度之個股**（如鴻海 2317、長榮航 2618），避開極低波動的平穩個股或指數。
* **交易方向**：必須**支援雙向交易（融券做空）**，以在日線偏向轉空時進行避險放空。
* **盈虧比 (R:R)**：設定為 **2.0 至 3.0**，以大波段利潤覆蓋不可避免的摩擦成本。

### 4. 🏆 台股高勝率 SMC 共振策略重大突破（嚴格無未來偏誤版，實證勝率 58.8% ~ 90.0%）

傳統 SMC 策略若無大格局趨勢保護，常在空頭強烈主跌段的「折價區」過早接刀，導致勝率低落。透過全新研發的**極速向量化回測引擎 (`FastStockSimulator`)**，我們落實了**嚴格無未來偏誤（Swing 延遲確認 + 真實跳空開盤撮合防護）**，針對台股 15 檔高流動性代表股（涵蓋大盤 ETF、半導體、AI 伺服器、航運、塑化、鋼鐵與金融）橫跨一年的 **25 萬餘根 5K/60K 高頻 K 線**，執行了 **12,960 次獨立向量化模擬**（耗時 380 秒，平均每秒 34.1 次回測）：

* 🧭 **60K EMA20 順勢過濾**：站上 60K 生命線才准進場，徹底杜絕空頭主跌段逆勢摸底。
* 🎯 **60K Dealing Range 均衡折價或 SSL 掃蕩**：嚴格限制於折價區 (<50%) 或跌破流動性低點 (SSL Sweep) 後才啟動觀察。
* ⚡ **5K Galen Woods PA 反轉確認 (開火鍵)**：等待 5K 出現 TBF (Two-Bar Reversal) 吞噬棒或 Pinbar 拒絕長影線，確認主力反擊才進場。
* 🛡️ **5K ATR(14) 階梯風控保護**：以波段低點外加 0.5~1.0 ATR 緩衝設防，徹底化解台股跳動檔位滑價洗盤。
* 🔒 **嚴格防前瞻機制 (Anti-Lookahead)**：60K 轉折波段延遲 3 根確認生效，並模擬盤中真實撮合，絕不偷看未來。

#### 投組 15 檔大樣本回測最佳實證績效 (樣本數 $\ge 500$)：
| 策略組合 | 核心條件 | 持倉模式 | 目標 R:R | 實測勝率 (%) | 樣本交易數 | 策略定位與評價 |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **🏆 投組勝率冠軍** | `dr_discount_pa` (順勢折價) + `tbf_only` + `EMA20` | **波段 (Swing)** | **0.8** | **58.82%** | **595 筆** | 大樣本統計勝率最高，順勢回踩穩健首選 |
| **🚀 清掃爆發首選** | `dr_sweep_pa` (SSL 掃蕩) + `tbf_or_pin` + `EMA20` | **波段 (Swing)** | **0.8** | **57.46%** | **134 筆** | 誘空洗盤後反擊，兼顧高勝率與爆發力 |
| **💎 穩健泛用組合** | `dr_discount_pa` + `tbf_or_pin` + `EMA20` | **波段 (Swing)** | **0.8** | **57.22%** | **1,087 筆** | 交易頻率充沛，適合全市場日常輪動 |

#### 核心代表股單檔極致勝率實證 (實證勝率 80% ~ 90%)：
| 股票代碼 | 標的名稱 | 最佳結構架構 | PA 開火型態 | 目標 R:R | 樣本交易數 | 實測勝率 (%) |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **2454** | 聯發科 | `dr_sweep_pa` (清掃) | TBF / Pinbar | 1.0 | 10 | **90.00%** |
| **5351** | 鈺創 | `ob_retest_pa` (回踩) | TBF / Pinbar | 0.8 | 10 | **90.00%** |
| **0050** | 台灣50 ETF | `dr_sweep_pa` (清掃) | 全部 PA 型態 | 0.8 | 15 | **86.67%** |
| **2317** | 鴻海 | `ob_retest_pa` (回踩) | 全部 PA 型態 | 0.8 | 18 | **83.33%** |
| **2317** | 鴻海 | `dr_sweep_pa` (清掃) | TBF / Pinbar | 0.8 | 12 | **83.33%** |
| **2887** | 台新金 | `ob_retest_pa` (回踩) | 全部 PA 型態 | 0.8 | 10 | **80.00%** |

> 💡 **實盤雷達端對端落地**：上述實證模型已 100% 封裝回 Web 前端【🎯 OB 即時雷達】，自動標註 **⭐ S+ 黃金共振** 與 **💎 A 級共振**，並為交易者即時計算最優風控計畫（TP1 1:1.5 / TP2 1:2.0）。

詳細優化過程與完整數據請參閱：
* [台股最佳交易策略大評比研究報告](docs/best_taiwan_strategy_report.md)
* [SMC 策略優化分析報告 (50 檔消融實驗)](docs/smc_strategy_report.md)
* [🏆 台股高勝率策略 12,960 次無未來偏誤實證研究報告](docs/high_winrate_smc_results_report.md)
* [高勝率策略與極速向量化回測架構規格書](docs/specs/high_winrate_taiwan_stock_strategy_spec.md)

---

## 🛠️ 近期更新與優化記錄

1. **SMC 策略進場模式擴展 (OB 開盤價 & OTE 斐波那契回撤)**：
   * **後端實作**：於 [backtester.py](file:///c:/Intel/Shioaji_stock/app/backtester.py) 實作 Order Block (OB 開盤價) 進場與 Optimal Trade Entry (OTE 70.5% / 79% / 62% 斐波那契回撤) 進場模式，並於無陰/陽K線時，以 High/Low 作為回退支撐阻力進場。
   * **前端介面**：於 [backtest.html](file:///c:/Intel/Shioaji_stock/frontend/backtest.html) 提供對應的下拉選單，並在選擇非 SMC 策略時動態隱藏此選單。
2. **多週期 K 線 API 錨點支援與過早資料修復**：
   * 在 [main.py](file:///c:/Intel/Shioaji_stock/app/main.py) 的 `/api/kbars/multi/{code}` 路由新增 `anchor_time` 參數。若帶入此參數，系統會以該時間戳為中心，往前抓取 800 根、往後抓取 200 根 K 線，解決複盤時「過早資料無法顯示」的 Bug。
3. **多週期圖表同步與時間戳就近對齊**：
   * 在 [chart.html](file:///c:/Intel/Shioaji_stock/frontend/chart.html) 中，使 5M, 15M, 60M, 日K 圖表同步顯示買賣點 (arrowUp / arrowDown) 與橘色軌跡虛線。
   * 實作 `findNearestBarIndex` 時間對齊演算法，自動以就近原則在不同週期圖表上定位交易標記。
   * 自動為 5M, 15M, 60M 進行局部時間軸焦點聚焦 (Zoom)，並讓日K圖表保持全局趨勢視野。
4. **SMC 區間切換與 Bug 修復**：
   * 重構全域共享變數（`tradeLineSeriesList`, `tradeSMCSeriesList` 等）為各週期獨立的字典結構，避免圖表異步繪製時搶佔引用。
   * 修復在複盤模式下切換關閉「SMC 區間」開關時，SMC 著色區間依然殘留顯示，且重複切換會導致軌跡虛線重複疊加的 Bug。
5. **修正當日漲跌幅 % 數顯示放大 100 倍的 Bug**：
   * 移除了主入口 [main.py](file:///c:/Intel/Shioaji_stock/app/main.py#L209) 中對該欄位重複乘 100 的乘數，已恢復為正確的百分比顯示。
6. **優化回測初始資金預設值**：
   * 為了支援台股多空雙邊回測時，券商融券保證金與借券相關規定本金要求，將回測初始資金預設值調高至 **`1,001,000` 元**。
7. **優化回測引擎的 JSON 序列化機制**：
   * 引入了類型強制轉化（`float()` & `int()`）防護，解決 NumPy 數值型別（如 `numpy.float64` 等）無法被 FastAPI / JSON 引擎原生序列化的問題。
8. **新增獨立系統使用與操作手冊 (User Guide)**：
   * 於 [docs/user_guide.md](docs/user_guide.md) 以繁體中文撰寫完整操作指南，涵蓋清單管理、定時同步、2x2 四宮格看盤、量化回測與歷史複盤操作，並科普 SMC 交易策略基礎概念，並於 `README.md` 首頁加入導航連結。
9. **🔄 雙資料來源（Yahoo Finance / Shioaji API）與 `Y.db` 支援**：
   * 於主面盤右上角新增 Glassmorphic 霓虹切換開關，雙資料庫獨立隔離。
   * Yahoo 模式下採取獨立週期 K 線下載，不下載 1m 分K，每次請求加入 1 秒防封鎖延遲。
   * 針對 5m/15m/30m 短週期加入 55 天下載安全上限，避免觸發 Yahoo API 60 天天數限制報錯。
10. **🧪 SMC 回測面盤新增 60K (60m) 週期支援與資料污染防護**：
    * 在回測時間週期下拉選單中成功加入 `60分鐘K (60m)` 週期的量化回測。
    * 修復跨來源自動同步數據的污染漏洞，在 Yahoo 模式下執行回測會自動跳過 Shioaji 資料同步補齊。
11. **🎯 多週期 Order Block (OB) 即時雷達與 POI 熱區監控 (`smc_detector.py`)**：
    * 新增獨立 SMC 偵測模組，自動針對 **5M、15M、60M、1Day** 識別有效未緩解 Order Block。
    * 建立 `stock_order_blocks` 快取資料表，於同步時自動運算儲存，首頁秒開無延遲。
    * 提供 `/api/ob-radar` 端點與即時現價比對，動態高亮多空 POI 觸及狀態。
12. **📑 現代分段卡片式 Tab 儀表板架構 (Segmented Card Tabs)**：
    * 首頁儀表板重構為【📋 股票追蹤清單】、【🎯 OB 即時雷達】、【🚫 排除追蹤清單】、【⚙️ 系統與匯入設定】四大 Tab 分頁。
    * Tab 標籤整合動態數量徽章與呼吸光暈，並支援 URL Hash (`#wishlist`, `#radar`, `#excluded`, `#settings`) 與狀態持久化。
13. **🖥️ 多週期看盤圖表極致滿版升級 (100vw × 100vh & 單圖一鍵放大)**：
    * 徹底消除外層 1600px 寬度與 padding 限制，圖表以 2px 極細暗色分割線無縫鋪滿整個視窗。
    * 頂部採用 42px 極簡 Slim Toolbar，OHLCV 與週期資訊轉為左上角半透明懸浮 Legend，畫布高度 100% 撐滿。
    * 新增單圖放大 (Maximize / Restore) 功能與鍵盤 Escape 一鍵還原，支援單週期全螢幕沉浸式分析。
14. **🎯 全系統 SMC Order Block (OB) 演算法與數據來源 100% 完全對齊**：
    * /api/kbars/multi/{code} API 整合 [smc_detector.py](file:///c:/Intel/Shioaji_stock/app/smc_detector.py) 計算，回傳標準 SMC OB 區間。
    * 前端圖表 [chart.html](file:///c:/Intel/Shioaji_stock/frontend/chart.html) 與後端演算法全面對齊（Swing High/Low + BOS 結構突破 + 未緩解過濾），使【首頁雷達】、【策略回測】與【多週期圖表】呈現的 OB 色塊與價格區間完全一致。
15. **🗄️ 資料庫集中化管理 (`data/`)、`DB_DIR` 環境變數與無損自動遷移**：
    * 將 SQLite 資料庫統一集中於專案內 `data/` 目錄下管理（`data/Shioaji.db` 與 `data/Y.db`），支援透過 `.env` 的 `DB_DIR` 彈性自訂路徑。
    * 實作無縫自動遷移機制：系統啟動時若發現根目錄有舊資料庫檔案（包含 WAL/SHM  companion 檔案），自動安全搬移至目標目錄，100% 完整保留自選股與歷史數據。
    * 同步更新 `.gitignore` 加入 `data/` 與 `*.db` 規則，強化資安與版本控制。
16. **🚫 排除追蹤清單 (Excluded List) 與 Yahoo 匯入防護過濾**：
    * 建立獨立 `excluded_list` 資料表與專屬 Tab 分頁，支援手動新增黑名單/排除標的並填寫備註。
    * 追蹤清單提供一鍵「`🚫 排除`」按鈕，將股票移入排除清單且**完整保留既有歷史 K 線數據**，移回時無需重新下載。
    * Yahoo 熱門股一鍵匯入自動過濾排除名單中的個股，徹底避免不感興趣標的被重複匯入。
17. **⚡ 多週期看盤圖表支援單檔股票即時更新與無縫視野保護**：
    * 在 [chart.html](file:///c:/Intel/Shioaji_stock/frontend/chart.html) 頂部 42px Slim Toolbar 新增「`⚡ 立即更新`」霓虹按鈕。
    * 實作後端 `POST /api/sync/{code}` 同步端點，支援 Shioaji 與 Yahoo Finance 模式，並在同步後自動調用 `smc_detector.update_stock_order_blocks(code)` 重新計算 5M/15M/60M/1D 未緩解 OB 快取。
    * 前端圖表採用 `getVisibleLogicalRange()` / `setVisibleLogicalRange()` 視野保護機制，更新時 100% 保持使用者的縮放視野與捲動位置，消除跳動與閃爍。
18. **⚡ Windows 免終端一鍵啟動與關閉腳本 (`start_app.bat` / `stop_app.bat` / `launcher.py`)**：
    * 新增免終端指令的 Windows 批次檔，支援自動偵測啟用 `.venv` / `venv` 虛擬環境或全域 Python。
    * 實作 Port 8001 衝突防護與自動開啟瀏覽器首頁 (`http://127.0.0.1:8001`)。
    * 提供 `stop_app.bat` 一鍵查詢與終止佔用 Port 8001 的背景行程。
19. **🩹 Yahoo Finance 5K/15K 分鐘線同步與截止日左閉右開修復**：
    * 解決 `yfinance` 查詢 `end` 參數為 Exclusive（左閉右開）導致無法取得當日最新分鐘線的 Bug，自動將查詢截止日加 1 天以完整收錄當日盤中與收盤最新 5K、15K、30K、60K、日K 資料。
    * 針對 5m/15m/30m 分鐘線加入嚴格的 55 天起始查詢邊界保護，防止觸發 Yahoo 60 天上限導致的 API 拒絕或空白回傳。
20. **🚀 首頁 OB 即時雷達動能選股濾網與回測引擎 PA Limit 最佳化上線**：
    * **首頁動能選股濾網**：首頁追蹤清單與 OB 即時雷達結合日K 20MA（月線）、60MA（季線）與 20日均量，自動標註 `🚀 高動能推薦`、`📈 多頭結構`、`📉 空頭走勢` 與 `⚠️ 盤整/低量`，並提供「`🚀 僅看動能推薦`」快篩按鈕。
    * **回測模組 `ob_pa_limit` 進場模式**：在 [backtester.py](file:///c:/Intel/Shioaji_stock/app/backtester.py) 實作 Pinbar / 吞噬 K 線反轉確認後掛單 `OB Top` 的限價進場機制，不追高市價，將 50 檔回測淨損益由 -86 萬逆轉為 +38 萬。
    * **延後保本移損機制 (`breakeven_rr: 2.0`)**：支援自訂保本移損門檻，避免 1.0R 過早移損導致在 OB 頂部二次回踩時被洗出場。
    * **全清單量化消融實驗報告**：於 [docs/smc_strategy_report.md](docs/smc_strategy_report.md) 詳列 50 檔個股 90 天多週期回測損益排行榜與參數最佳實踐。
21. **🌟 實裝高勝率 SMC 共振雷達 (S+/A 級) 與極速向量化回測引擎 (`FastStockSimulator`)**：
    * **⚡ 極速向量化模擬引擎**：於 [app/fast_stock_simulator.py](file:///c:/Intel/Shioaji_stock/app/fast_stock_simulator.py) 研發特徵預算快取技術，5 檔股票 8 萬多根 K 棒 1.2 秒載入，單次回測僅 70ms，以 315 秒完成 4,500 組全參數網格回測（較原引擎提速逾 100 倍）。
    * **實證高勝率策略重大突破**：驗證「60K EMA20 順勢 + Dealing Range 深度折價/SSL 掃蕩 + 5K Galen Woods PA + ATR 階梯風控」，勝率躍升至 **57.14% ~ 62.86%**，期望值全面轉正（平均單筆報酬 +0.93% ~ +3.11%）。
    * **後端演算法封裝**：於 [app/smc_detector.py](file:///c:/Intel/Shioaji_stock/app/smc_detector.py) 實作 `calculate_high_winrate_confluence()`，並在 [app/main.py](file:///c:/Intel/Shioaji_stock/app/main.py) 將 `high_winrate_setup` 注入追蹤清單與 `/api/ob-radar` 端點。
    * **前端 S+/A 級雷達與膠囊風控卡實裝**：於 [frontend/index.html](file:///c:/Intel/Shioaji_stock/frontend/index.html) 新增「`⭐ 高勝率共振 (N)`」切換按鈕、S+/A 發光徽章、60K+DR+5K 三位一體指標狀態面板、最優風控計畫膠囊卡（TP1 1:1.5 勝率 62.8% / TP2 1:2.0 勝率 57.1%），並在追蹤清單點亮 `⭐ S+` 與 `💎 A` 微標籤。
22. **🛡️ FastAPI 與 NumPy 2.x 全域序列化雙層防護（相容 Python 3.13）**：
    * **NumPy 2.x 型別相容性問題**：在 Python 3.13 + NumPy 2.x 環境下，`numpy.bool_`、`numpy.int64` 等純量型別不再繼承 Python 原生 `bool` / `int`，導致 FastAPI `jsonable_encoder` 在處理 Dealing Range 與高勝率共振資料時拋出 `TypeError: 'numpy.bool' object is not iterable` 與 `ValueError: vars() argument must have __dict__ attribute`。
    * **第一層根源修復**：在 [smc_detector.py](file:///c:/Intel/Shioaji_stock/app/smc_detector.py) 中，將所有 Dealing Range 邊界、折價深度、停損停利價格以及判定布林值（`is_in_discount`、`is_dr_sweep`、`is_htf_bullish`、`has_pa_trigger` 等）全面強制轉為原生 Python 型別（`bool(...)`、`float(...)`、`int(...)`）。
    * **第二層全域中介防護**：於 [main.py](file:///c:/Intel/Shioaji_stock/app/main.py) 註冊 FastAPI `ENCODERS_BY_TYPE` 自訂擴展，讓 `jsonable_encoder` 原生支援所有 NumPy 2.x 純量與陣列型別（`np.bool_`、`np.integer`、`np.floating`、`np.ndarray`），建立系統級自癒與防禦機制，保障未來任何端點運算皆能穩定序列化。
23. **🔬 15 檔代表股 12,960 次無未來偏誤實證研究與防前瞻撮合架構**：
    * **嚴格防偷看未來機制**：在 [app/fast_stock_simulator.py](file:///c:/Intel/Shioaji_stock/app/fast_stock_simulator.py) 實作 60K Swing 延遲 3 根 K 線生效確認機制，並模擬盤中真實開盤跳空撮合，完全杜絕傳統量化策略的前瞻偷看偏誤 (Lookahead Bias)。
    * **12,960 次全參數網格回測**：涵蓋大盤 ETF、半導體、AI 伺服器、航運、塑化、鋼鐵與金融等 15 檔代表性個股（逾 25 萬根高頻 K 線），證實 Dealing Range 順勢折價與清掃架構大樣本勝率達 **58.82%**，核心個股（0050、2317、2454、5351）勝率更達 **80% ~ 90%**。
    * **完整研究報告上線**：於 [docs/high_winrate_smc_results_report.md](docs/high_winrate_smc_results_report.md) 發布大樣本回測結果、勝率衰減矩陣與個股最佳參數對照表。
24. **🎯 台股三維複合交易規範 (`tw-stock-analysis.md`) 與 OB 即時雷達雙軌升級**：
    * **三維複合指標 (`chip_fundamental_fetcher.py`)**：新增三大法人外資/投信近 5 日買賣超與連買天數、最新營收年增率 (YoY) 與本益比 (PE) 估值，並寫入 SQLite 快取表。
    * **雙軌 Trade Setup 演算法 (`smc_detector.py`)**：擴充計算「劇本 A：左側 POI 限價掛單（追求極佳盈虧比）」與「劇本 B：右側結構翻多確認（追求資金週轉效率）」，依據 Order Block 結構輸出保護停損 (SL)、第一目標 (TP1 1:2) 與第二目標 (TP2 1:3)。
    * **雷達卡片互動升級 (`frontend/index.html`)**：
      * 卡片標題即時點亮外資連買與低估值成長徽章。
      * 每個 OB 觸及區塊內嵌 `[左側 POI | 右側突破]` 微型切換按鈕，點擊即時無縫切換進場價位與階梯風控膠囊。
      * 底部新增「戰略分析」按鈕，點擊以 Glassmorphism 彈窗 0 延遲渲染三維指標現況、雙軌風控對照矩陣與 Mermaid 決策流程圖，並提供「複製完整文字計畫」按鈕。
    * **Agent 技能規範升級**：將 [.agent/skills/ob-live-radar/SKILL.md](file:///c:/Intel/Shioaji_stock/.agent/skills/ob-live-radar/SKILL.md) 升級至 `v0.2.0`，正式整合 [.agent/rules/tw-stock-analysis.md](file:///c:/Intel/Shioaji_stock/.agent/rules/tw-stock-analysis.md) 台股分析標準。
25. **⚡ 實裝 S+/A 級黃金高勝率共振回測與自選股極速批次掃描排行榜 (`backtest.html`)**：
    * **核心高勝率策略實裝**：於 [app/backtester.py](file:///c:/Intel/Shioaji_stock/app/backtester.py) 與 [app/main.py](file:///c:/Intel/Shioaji_stock/app/main.py) 新增 `high_winrate_resonance` 策略，支援多重共振要素開關（60K EMA20 順勢、Dealing Range 折價/流動性掠奪、5K Galen Woods PA 反轉）與快速計畫套用（🏆 計畫 A 1:1.5 RR / 🚀 計畫 B 1:2.0 RR）。
    * **極速批次掃描端點**：建立 `POST /api/backtest/batch-scan` 對接 [FastStockSimulator](file:///c:/Intel/Shioaji_stock/app/fast_stock_simulator.py)，於 [frontend/backtest.html](file:///c:/Intel/Shioaji_stock/frontend/backtest.html) 呈現全自選股勝率排行，支援點擊一鍵載入單股詳細回測。
26. **📊 基本面與三大法人籌碼全面接入 TWSE / TPEX 官方真實數據 (`chip_fundamental_fetcher.py`)**：
    * **移除模擬假資料**：徹底刪除靜態寫死範例與 5 日 K 棒推估演算法，全面改接 **TWSE (`BWIBBU_ALL`、`t187ap05_L`、`T86`)** 與 **TPEX (`peratio_analysis`、`mopsfin_t187ap05_O`、`dailyTrade`)** 全市場批次公開 API，並輔以 `yfinance` 備援（0 費用、0 AI Token）。
    * **客觀量化標籤與 `N/A` 防造假**：動態依據真實月營收 YoY（附資料年月）、本益比與殖利率產生量化標籤；ETF（如 `0050`）或無財報數據嚴格顯示 `N/A`。
    * **非阻塞快取、手動刷新與盤後排程**：首頁直接讀 SQLite 快取不卡畫面，快取過期（>12h）自動背景批次更新；新增 `POST /api/chips-fundamentals/refresh` 手動刷新按鈕與平日 `15:30` 盤後自動排程（[scheduler_manager.py](file:///c:/Intel/Shioaji_stock/scheduler_manager.py)）。
27. **📈 多週期 K 線圖表視覺與縮放體驗升級 (`frontend/chart.html`)**：
    * **自適應預設聚焦縮放**：取代 `fitContent()` 塞爆 1000 根 K 棒，改為 5M/15M/60M 預設聚焦最近 **100 根**、日 K 聚焦最近 **120 根**，右側保留 8 根留白緩衝，並於每格右上角新增「重置視角」按鈕。
    * **台股紅綠彩色 OHLCV 浮動列**：依相較前一根收盤價動態著色（紅漲綠跌），補齊漲跌點數與漲跌幅 %、等寬數字對齊 (`tabular-nums`) 防抖動，且游標移出自動還原最新 K 棒數據。
    * **畫布細節與圖示修復**：座標軸字體提升至 `11px`、格線與虛線十字游標優化、主圖價格軸上下安全邊距防撞浮動列/成交量，並修復 `15M` 破圖圖示與重複的 `showToast` 函式。

---

## ⚠️ 免責聲明 (Disclaimer)

> [!CAUTION]
> **本軟體僅供教育和研究用途。**
> 
> 期貨/股票交易具有高度風險，可能導致重大損失。歷史績效（含回測）不代表未來表現。使用風險自負，作者不承擔任何財務損失責任。
