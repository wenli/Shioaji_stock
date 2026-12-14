# 更新日誌 (Changelog)

本文件記錄 **Shioaji Stock Wish List Updater** 歷次功能開發、演算法優化與問題修復紀錄（依最新至最舊排列）。

---

## 近期重大更新

### 28. 🎯 多週期 K 線圖表實裝入場點位與雙軌風控價位線
* **後端雙軌點位擴充 (`app/main.py`)**：於 `/api/kbars/multi/{code}` 同步回傳各週期主要 Order Block 的「左側 POI 限價」與「右側突破確認」完整計畫（`trade_setups`），以及 S+/A 級高勝率共振計畫（`high_winrate_setup`）。
* **圖表價位線與劇本切換 (`frontend/chart.html`)**：頂部工具列新增「`入場點位`」開關與劇本切換選單（`左側 POI` / `右側突破` / `共振計畫`），在四宮格畫布以 LightweightCharts `PriceLine` 直接繪製 **Entry 進場、SL 停損、TP1、TP2** 水平價位線與潛在損益百分比標籤，並於回測複盤模式自動避讓。

### 27. 📈 多週期 K 線圖表視覺與縮放體驗升級
* **自適應預設聚焦縮放 (`frontend/chart.html`)**：取代 `fitContent()` 塞爆 1000 根 K 棒，改為 5M/15M/60M 預設聚焦最近 **100 根**、日 K 聚焦最近 **120 根**，右側保留 8 根留白緩衝，並於每格右上角新增「重置視角」按鈕。
* **台股紅綠彩色 OHLCV 浮動列**：依相較前一根收盤價動態著色（紅漲綠跌），補齊漲跌點數與漲跌幅 %、等寬數字對齊 (`tabular-nums`) 防抖動，且游標移出自動還原最新 K 棒數據。
* **畫布細節與圖示修復**：座標軸字體提升至 `11px`、格線與虛線十字游標優化、主圖價格軸上下安全邊距防撞浮動列/成交量，並修復 `15M` 破圖圖示與重複的 `showToast` 函式。

### 26. 📊 基本面與三大法人籌碼全面接入 TWSE / TPEX 官方真實數據
* **移除模擬假資料 (`app/chip_fundamental_fetcher.py`)**：徹底刪除靜態寫死範例與 5 日 K 棒推估演算法，全面改接 **TWSE (`BWIBBU_ALL`、`t187ap05_L`、`T86`)** 與 **TPEX (`peratio_analysis`、`mopsfin_t187ap05_O`、`dailyTrade`)** 全市場批次公開 API，並輔以 `yfinance` 備援（0 費用、0 AI Token）。
* **客觀量化標籤與 `N/A` 防造假**：動態依據真實月營收 YoY（附資料年月）、本益比與殖利率產生量化標籤；ETF（如 `0050`）或無財報數據嚴格顯示 `N/A`。
* **非阻塞快取、手動刷新與盤後排程**：首頁直接讀 SQLite 快取不卡畫面，快取過期（>12h）自動背景批次更新；新增 `POST /api/chips-fundamentals/refresh` 手動刷新按鈕與平日 `15:30` 盤後自動排程（[scheduler_manager.py](scheduler_manager.py)）。

### 25. ⚡ 實裝 S+/A 級黃金高勝率共振回測與自選股極速批次掃描排行榜
* **核心高勝率策略實裝 (`app/backtester.py`, `app/main.py`)**：新增 `high_winrate_resonance` 策略，支援多重共振要素開關（60K EMA20 順勢、Dealing Range 折價/流動性掠奪、5K Galen Woods PA 反轉）與快速計畫套用（🏆 計畫 A `1:1.5 RR` / 🚀 計畫 B `1:2.0 RR`）。
* **極速批次掃描端點**：建立 `POST /api/backtest/batch-scan` 對接 [app/fast_stock_simulator.py](app/fast_stock_simulator.py)，於 [frontend/backtest.html](frontend/backtest.html) 呈現全自選股勝率排行，支援點擊一鍵載入單股詳細回測。

### 24. 🎯 台股三維複合交易規範與 OB 即時雷達雙軌升級
* **三維複合指標 (`app/chip_fundamental_fetcher.py`)**：建立 `stock_chips_fundamentals` SQLite 快取表，整合法人籌碼與基本面估值指標。
* **雙軌 Trade Setup 演算法 (`app/smc_detector.py`)**：擴充計算「劇本 A：左側 POI 限價掛單」與「劇本 B：右側結構翻多確認」，依據 Order Block 結構輸出保護停損 (SL)、TP1 (`1:2`) 與 TP2 (`1:3`)。
* **雷達卡片互動升級 (`frontend/index.html`)**：卡片內嵌 `[左側 POI | 右側突破]` 微型切換按鈕，底部新增「戰略分析」彈窗（含三維指標、雙軌矩陣、Mermaid 決策流程圖與一鍵複製計畫）。

### 23. 🔬 15 檔代表股 12,960 次無未來偏誤實證研究與防前瞻撮合架構
* **嚴格防偷看未來機制 (`app/fast_stock_simulator.py`)**：實作 60K Swing 延遲 3 根 K 線生效確認機制，並模擬盤中真實開盤跳空撮合，杜絕 Lookahead Bias。
* **完整研究報告上線**：於 [docs/high_winrate_smc_results_report.md](docs/high_winrate_smc_results_report.md) 發布 15 檔代表股 12,960 次全參數網格回測結果與最佳參數對照表。

### 22. 🛡️ FastAPI 與 NumPy 2.x 全域序列化雙層防護（相容 Python 3.13）
* **第一層根源修復 (`app/smc_detector.py`)**：將所有 Dealing Range 與共振判定數值強制轉為原生 Python `bool` / `float` / `int`。
* **第二層全域中介防護 (`app/main.py`)**：註冊 FastAPI `ENCODERS_BY_TYPE` 擴展，原生支援所有 NumPy 2.x 純量與陣列型別序列化。

### 21. 🌟 實裝高勝率 SMC 共振雷達 (S+/A 級) 與極速向量化回測引擎
* **極速向量化模擬引擎 (`app/fast_stock_simulator.py`)**：特徵預算快取技術使單次回測僅需 70ms，較原引擎提速逾 100 倍。
* **S+/A 級共振演算法與前端實裝 (`app/smc_detector.py`, `frontend/index.html`)**：實作 `calculate_high_winrate_confluence()`，於首頁新增「`⭐ 高勝率共振`」快篩與最優風控計畫膠囊卡。

---

## 早期版本演進紀錄

20. **🚀 首頁 OB 即時雷達動能選股濾網與回測引擎 `ob_pa_limit` 最佳化**：整合日 K 20MA/60MA/20日均量動能標註；於 [app/backtester.py](app/backtester.py) 實作 PA 反轉確認後掛限價單於 OB Top 與可調延後保本移損（`breakeven_rr: 2.0`）。
19. **🩹 Yahoo Finance 5K/15K 同步與截止日修復**：修正 `yfinance` `end` 參數左閉右開問題，加入 55 天安全查詢邊界。
18. **⚡ Windows 免終端一鍵啟動與關閉腳本**：新增 `start_app.bat` / `stop_app.bat`，支援自動偵測虛擬環境與 Port 8001 防呆。
17. **⚡ 多週期看盤圖表單檔即時更新與視野保護**：新增 `POST /api/sync/{code}` 與圖表 `getVisibleLogicalRange()` 視野保護機制。
16. **🚫 排除追蹤清單 (Excluded List) 與 Yahoo 匯入過濾**：新增 `excluded_list` 資料表與專屬 Tab，移入排除時保留歷史 K 線且避免重複匯入。
15. **🗄️ 資料庫集中化管理 (`data/`) 與無損自動遷移**：統一集中於 `data/` 目錄並支援 `.env` `DB_DIR` 自訂與舊檔自動搬移。
14. **🎯 全系統 SMC Order Block 演算法 100% 對齊**：`/api/kbars/multi/{code}` 與前端圖表統一對齊 [app/smc_detector.py](app/smc_detector.py) 邏輯。
13. **🖥️ 多週期看盤圖表 100vw × 100vh 滿版升級**：改為 42px Slim Toolbar、左上懸浮 Legend 與單圖放大 (`Escape` 還原)。
12. **📑 現代分段卡片式 Tab 儀表板架構**：首頁重構為清單、OB 雷達、排除清單、系統設定四大 Tab，支援 URL Hash 路由。
11. **🎯 多週期 Order Block 即時雷達與 POI 熱區監控**：新增 [app/smc_detector.py](app/smc_detector.py)、`stock_order_blocks` 快取表與 `/api/ob-radar`。
10. **🧪 SMC 回測面盤新增 60K 週期支援與資料污染防護**：Yahoo 模式下執行回測自動跳過 Shioaji 自動補齊。
9. **🔄 雙資料來源（Yahoo Finance / Shioaji API）與 `Y.db` 支援**：前端霓虹開關即時切換雙資料庫，完全隔離。
8. **📖 新增獨立系統使用與操作手冊**：建立 [docs/user_guide.md](docs/user_guide.md)。
7. **🔧 回測引擎 JSON 序列化優化**：加入 `float()` / `int()` 型別轉換防護。
6. **💰 優化回測初始資金預設值**：調高至 `1,001,000` 元以符合多空雙邊回測需求。
5. **🩹 修正當日漲跌幅 % 放大 100 倍 Bug**：移除 [app/main.py](app/main.py) 重複乘 100 的錯誤。
4. **🔧 SMC 區間切換與複盤 Bug 修復**：重構各週期獨立變數結構，避免重複疊加與殘留。
3. **📈 多週期圖表同步與時間戳就近對齊**：實作 `findNearestBarIndex`，同步顯示買賣箭頭與橘色軌跡線。
2. **🔍 多週期 K 線 API 錨點支援 (`anchor_time`)**：解決歷史複盤時過早資料無法顯示的問題。
1. **🧪 SMC 策略進場模式擴展**：新增 OB 開盤價與 OTE (61.8% / 70.5% / 78.6%) 進場模式。
