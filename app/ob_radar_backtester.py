"""
OB 觸及即時雷達專用回測引擎 (OB Live Radar Strategy Backtester)

與首頁 OB 觸及即時雷達 (`app/smc_detector.py` + `app/main.py`) 100% 對齊，支援三大實戰模式：
1. resonance     : ⭐ 高勝率共振 (60K EMA20 順勢 + Dealing Range 折價區/SSL掃蕩/OB觸及 + 5K Galen Woods PA)
2. left_poi      : 🛡️ 左側 OB POI 掛單 (5M/15M/60M/1D 未緩解 OB 中軸限價進場)
3. right_confirm : ⚡ 右側 OB 突破確認 (觸及 OB 後等待確認突破進場)

核心原則：
- 嚴格零未來函數 (No-Lookahead Bias)：Swing 延遲 w 根確認、1D 動能與 1D OB 僅引用前一日已收盤資料、5K OB 延遲一根確認。
- 嚴格台股實盤整張 (1,000 股) 下單與保守撮合（同棒 SL 優先、跳空以開盤價成交）。
- 支援兩段分批停利 (TP1 減碼 50% + 移損保本，剩餘拚 TP2) 與單一目標全出。
- 索引友善 SQL 查詢 (`ts >= ? AND ts <= ?`) 與 O(N) NumPy 預計算，支援單檔精測與全體自選股極速掃描。
"""

from __future__ import annotations

import logging
import math
import sqlite3
from typing import Any, Optional

import numpy as np
import pandas as pd

import download_stock_data as dsd

logger = logging.getLogger(__name__)


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Converts numeric values to JSON-safe Python float."""
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _precompute_ob_and_dr(df: pd.DataFrame, swing_window: int = 3) -> pd.DataFrame:
    """
    Single O(N) pass to compute strictly causal (no-lookahead):
    - ema_20
    - dr_high, dr_low, dr_mid (confirmed only after swing_window bars elapse)
    - Active unmitigated bull_ob (bull_top, bull_bot, bull_id)
    - Active unmitigated bear_ob (bear_top, bear_bot, bear_id)
    """
    out = df.copy().reset_index(drop=True)
    n = len(out)
    if n == 0:
        for col in [
            "ema_20", "dr_high", "dr_low", "dr_mid",
            "bull_top", "bull_bot", "bull_id",
            "bear_top", "bear_bot", "bear_id",
        ]:
            out[col] = np.nan
        return out

    opens = out["open"].to_numpy(dtype=float)
    highs = out["high"].to_numpy(dtype=float)
    lows = out["low"].to_numpy(dtype=float)
    closes = out["close"].to_numpy(dtype=float)

    out["ema_20"] = out["close"].ewm(span=20, adjust=False).mean()

    w = max(1, int(swing_window))
    swing_highs = np.full(n, np.nan)
    swing_lows = np.full(n, np.nan)

    if n > 2 * w:
        is_sh = np.ones(n - 2 * w, dtype=bool)
        is_sl = np.ones(n - 2 * w, dtype=bool)
        mid_h = highs[w : n - w]
        mid_l = lows[w : n - w]
        for k in range(1, w + 1):
            is_sh &= (mid_h > highs[w - k : n - w - k]) & (mid_h >= highs[w + k : n - w + k])
            is_sl &= (mid_l < lows[w - k : n - w - k]) & (mid_l <= lows[w + k : n - w + k])
        swing_highs[w : n - w] = np.where(is_sh, mid_h, np.nan)
        swing_lows[w : n - w] = np.where(is_sl, mid_l, np.nan)

    dr_high = np.full(n, np.nan)
    dr_low = np.full(n, np.nan)
    dr_mid = np.full(n, np.nan)

    bull_top = np.full(n, np.nan)
    bull_bot = np.full(n, np.nan)
    bull_id = np.full(n, -1, dtype=int)

    bear_top = np.full(n, np.nan)
    bear_bot = np.full(n, np.nan)
    bear_id = np.full(n, -1, dtype=int)

    # Convert to Python lists for fast scalar indexing inside the causal state machine loop
    opens_l = opens.tolist()
    highs_l = highs.tolist()
    lows_l = lows.tolist()
    closes_l = closes.tolist()
    sh_l = swing_highs.tolist()
    sl_l = swing_lows.tolist()

    last_sh = math.nan
    last_sl = math.nan
    active_bull_top = math.nan
    active_bull_bot = math.nan
    active_bull_id = -1

    active_bear_top = math.nan
    active_bear_bot = math.nan
    active_bear_id = -1

    next_ob_id = 1

    for i in range(n):
        # Strictly causal swing confirmation: candidate at (i - w) is known only at bar i
        if i >= w:
            cand = i - w
            sh_c = sh_l[cand]
            if not math.isnan(sh_c):
                last_sh = sh_c
            sl_c = sl_l[cand]
            if not math.isnan(sl_c):
                last_sl = sl_c

        dr_high[i] = last_sh
        dr_low[i] = last_sl
        if math.isfinite(last_sh) and math.isfinite(last_sl) and last_sh > last_sl:
            dr_mid[i] = (last_sh + last_sl) / 2.0

        l_i = lows_l[i]
        h_i = highs_l[i]
        c_i = closes_l[i]

        # Check invalidation of existing active OBs on current bar before assigning new BOS OBs
        if not math.isnan(active_bull_bot) and l_i < active_bull_bot:
            active_bull_top = math.nan
            active_bull_bot = math.nan
            active_bull_id = -1

        if not math.isnan(active_bear_top) and h_i > active_bear_top:
            active_bear_top = math.nan
            active_bear_bot = math.nan
            active_bear_id = -1

        # Bullish BOS -> locate lowest bearish candle in lookback window
        if i >= 2 and not math.isnan(last_sh) and c_i > last_sh and closes_l[i - 1] <= last_sh:
            best_j = -1
            best_low = math.inf
            for j in range(i - 1, max(-1, i - 11), -1):
                if closes_l[j] < opens_l[j] and lows_l[j] < best_low:
                    best_low = lows_l[j]
                    best_j = j
            if best_j >= 0:
                active_bull_top = highs_l[best_j]
                active_bull_bot = lows_l[best_j]
                active_bull_id = next_ob_id
                next_ob_id += 1

        # Bearish BOS -> locate highest bullish candle in lookback window
        if i >= 2 and not math.isnan(last_sl) and c_i < last_sl and closes_l[i - 1] >= last_sl:
            best_j = -1
            best_high = -math.inf
            for j in range(i - 1, max(-1, i - 11), -1):
                if closes_l[j] > opens_l[j] and highs_l[j] > best_high:
                    best_high = highs_l[j]
                    best_j = j
            if best_j >= 0:
                active_bear_top = highs_l[best_j]
                active_bear_bot = lows_l[best_j]
                active_bear_id = next_ob_id
                next_ob_id += 1

        # Also check if newly formed OB was already invalidated by bar i itself
        if not math.isnan(active_bull_bot) and l_i < active_bull_bot:
            active_bull_top = math.nan
            active_bull_bot = math.nan
            active_bull_id = -1
        if not math.isnan(active_bear_top) and h_i > active_bear_top:
            active_bear_top = math.nan
            active_bear_bot = math.nan
            active_bear_id = -1

        bull_top[i] = active_bull_top
        bull_bot[i] = active_bull_bot
        bull_id[i] = active_bull_id

        bear_top[i] = active_bear_top
        bear_bot[i] = active_bear_bot
        bear_id[i] = active_bear_id

    out["dr_high"] = dr_high
    out["dr_low"] = dr_low
    out["dr_mid"] = dr_mid
    out["bull_top"] = bull_top
    out["bull_bot"] = bull_bot
    out["bull_id"] = bull_id
    out["bear_top"] = bear_top
    out["bear_bot"] = bear_bot
    out["bear_id"] = bear_id
    return out


def _compute_5k_features(df_5k: pd.DataFrame) -> pd.DataFrame:
    """Vectorized ATR(14), rolling_low_5, and Galen Woods PA signals matching app/smc_detector.py."""
    df = df_5k.copy().reset_index(drop=True)
    n = len(df)
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)

    prev_closes = np.roll(closes, 1)
    prev_closes[0] = closes[0]
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_closes), np.abs(lows - prev_closes)),
    )
    df["atr"] = pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy(dtype=float)
    df["rolling_low_5"] = pd.Series(lows).rolling(5, min_periods=1).min().to_numpy(dtype=float)

    pa_tbf = np.zeros(n, dtype=bool)
    pa_pin = np.zeros(n, dtype=bool)
    pa_rev = np.zeros(n, dtype=bool)

    if n > 1:
        o, h, l, c = opens[1:], highs[1:], lows[1:], closes[1:]
        po, ph, pl, pc = opens[:-1], highs[:-1], lows[:-1], closes[:-1]
        rng = h - l
        prng = ph - pl
        valid = (rng > 0) & (prng > 0)

        is_prev_bear = (pc < po) & (np.abs(pc - po) >= 0.35 * prng)
        pa_tbf[1:] = valid & is_prev_bear & (c > o) & (c >= ph)

        lower_wick = np.minimum(o, c) - l
        pa_pin[1:] = valid & (lower_wick >= 0.52 * rng) & (c >= o)

        pa_rev[1:] = valid & (l < pl) & (c > pc) & (c > o)

    df["pa_tbf"] = pa_tbf
    df["pa_pin"] = pa_pin
    df["pa_rev"] = pa_rev
    return df


def _compute_15k_features(df_15k: pd.DataFrame) -> pd.DataFrame:
    """
    Computes strictly causal 15K features (OB/DR, EMA20, ATR14, Volume SMA20 ratio,
    intra-session guard, and Galen Woods 15K PA signals).
    """
    df = _precompute_ob_and_dr(df_15k, swing_window=3)
    n = len(df)
    if n == 0:
        for col in [
            "atr", "vol_ma20", "vol_ratio",
            "prev_low", "prev_close",
        ]:
            df[col] = np.nan
        df["ts_bar"] = pd.NaT
        for bcol in ["same_session", "pa_tbf", "pa_pin", "pa_engulf"]:
            df[bcol] = False
        return df

    df["ts_bar"] = df["ts"]
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    volumes = df["volume"].fillna(0.0).to_numpy(dtype=float)

    prev_closes = np.roll(closes, 1)
    prev_closes[0] = closes[0]
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_closes), np.abs(lows - prev_closes)),
    )
    df["atr"] = pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy(dtype=float)

    vol_s = pd.Series(volumes, dtype=float)
    vol_ma20 = vol_s.rolling(20, min_periods=20).mean().to_numpy(dtype=float)
    vol_ratio = np.full(n, np.nan, dtype=float)
    valid_vol = np.isfinite(vol_ma20) & (vol_ma20 > 0) & np.isfinite(volumes)
    vol_ratio[valid_vol] = volumes[valid_vol] / vol_ma20[valid_vol]
    df["vol_ma20"] = vol_ma20
    df["vol_ratio"] = vol_ratio

    dates_15k = df["ts"].dt.normalize()
    same_sess = (dates_15k == dates_15k.shift(1)).fillna(False).to_numpy(dtype=bool)
    df["prev_low"] = df["low"].shift(1)
    df["prev_close"] = df["close"].shift(1)
    df["same_session"] = same_sess

    pa_tbf = np.zeros(n, dtype=bool)
    pa_pin = np.zeros(n, dtype=bool)
    pa_engulf = np.zeros(n, dtype=bool)

    rng_all = highs - lows
    valid_cur = (
        np.isfinite(opens)
        & np.isfinite(highs)
        & np.isfinite(lows)
        & np.isfinite(closes)
        & (rng_all > 0)
    )
    lower_wick_all = np.minimum(opens, closes) - lows
    pa_pin = valid_cur & (lower_wick_all >= 0.52 * rng_all) & (closes >= opens)

    if n > 1:
        o, h, l, c = opens[1:], highs[1:], lows[1:], closes[1:]
        po, ph, pl, pc = opens[:-1], highs[:-1], lows[:-1], closes[:-1]
        ss = same_sess[1:]
        rng = h - l
        prng = ph - pl
        valid = (
            ss
            & valid_cur[1:]
            & np.isfinite(po)
            & np.isfinite(ph)
            & np.isfinite(pl)
            & np.isfinite(pc)
            & (rng > 0)
            & (prng > 0)
        )
        is_prev_bear = (pc < po) & (np.abs(pc - po) >= 0.35 * prng)
        pa_tbf[1:] = valid & is_prev_bear & (c > o) & (c >= ph)
        pa_engulf[1:] = valid & (l < pl) & (c > ph) & (c > o)

    df["pa_tbf"] = pa_tbf
    df["pa_pin"] = pa_pin
    df["pa_engulf"] = pa_engulf
    return df


def _load_kbars_indexed(
    conn: sqlite3.Connection,
    table: str,
    code: str,
    start_ts: str,
    end_ts: str,
) -> pd.DataFrame:
    """Loads K-bars using indexed `code` + `ts` range filter."""
    query = f"""
        SELECT ts, open, high, low, close, volume
        FROM {table}
        WHERE code = ? AND ts >= ? AND ts <= ?
        ORDER BY ts ASC
    """
    df = pd.read_sql_query(query, conn, params=[code, start_ts, end_ts])
    if df.empty:
        return df
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).copy()
    df["ts_str"] = df["ts"].astype(str)
    df["ts"] = pd.to_datetime(df["ts"])
    return df.sort_values("ts").reset_index(drop=True)


def _align_htf_to_5k(df_5k: pd.DataFrame, df_htf_feat: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """Aligns closed HTF features (15k / 60k) onto 5k bars via backward merge_asof."""
    base_cols = [
        "ts", "ema_20", "dr_high", "dr_low", "dr_mid",
        "bull_top", "bull_bot", "bull_id",
        "bear_top", "bear_bot", "bear_id",
    ]
    extra_cols = [
        c for c in [
            "ema_50", "ema20_slope",
            "ts_bar", "atr", "vol_ma20", "vol_ratio",
            "open", "high", "low", "close",
            "prev_low", "prev_close", "same_session",
            "pa_tbf", "pa_pin", "pa_engulf",
        ]
        if c in df_htf_feat.columns
    ]
    cols = base_cols + extra_cols
    sub = df_htf_feat[cols].rename(columns={c: f"{prefix}_{c}" for c in cols if c != "ts"})
    return pd.merge_asof(
        df_5k.sort_values("ts"),
        sub.sort_values("ts"),
        on="ts",
        direction="backward",
    )


def _align_1d_to_5k(df_5k: pd.DataFrame, df_1d: pd.DataFrame) -> pd.DataFrame:
    """
    Maps previous completed daily bar's OB and momentum filter strictly before the 5K bar's date.
    Zero lookahead: day D's 5K bars only see daily features completed at or before day D-1.
    """
    if df_1d.empty:
        df_5k["is_momentum"] = False
        df_5k["1d_bull_top"] = np.nan
        df_5k["1d_bull_bot"] = np.nan
        df_5k["1d_bull_id"] = -1
        df_5k["1d_bear_top"] = np.nan
        df_5k["1d_bear_bot"] = np.nan
        df_5k["1d_bear_id"] = -1
        return df_5k

    d1 = _precompute_ob_and_dr(df_1d, swing_window=3)
    d1["ma20"] = d1["close"].rolling(20, min_periods=20).mean()
    d1["ma60"] = d1["close"].rolling(60, min_periods=60).mean()
    d1["avg_vol_20d"] = d1["volume"].rolling(20, min_periods=20).mean()

    mom = np.zeros(len(d1), dtype=bool)
    c_arr = d1["close"].to_numpy(dtype=float)
    ma20_arr = d1["ma20"].to_numpy(dtype=float)
    ma60_arr = d1["ma60"].to_numpy(dtype=float)
    vol_arr = d1["avg_vol_20d"].to_numpy(dtype=float)

    for i in range(len(d1)):
        if np.isnan(ma20_arr[i]) or np.isnan(vol_arr[i]):
            continue
        if not np.isnan(ma60_arr[i]):
            mom[i] = (c_arr[i] >= ma20_arr[i]) and (ma20_arr[i] >= ma60_arr[i]) and (vol_arr[i] >= 2000.0)
        else:
            mom[i] = (c_arr[i] >= ma20_arr[i]) and (vol_arr[i] >= 2000.0)

    d1["is_momentum"] = mom
    # Shift by 1 trading day so date D matches yesterday's closed daily state
    d1["date_norm"] = d1["ts"].dt.normalize()
    feat_cols = [
        "is_momentum", "bull_top", "bull_bot", "bull_id",
        "bear_top", "bear_bot", "bear_id",
    ]
    shifted = d1[feat_cols].shift(1)
    shifted["date_norm"] = d1["date_norm"]
    shifted["is_momentum"] = shifted["is_momentum"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    shifted["bull_id"] = shifted["bull_id"].fillna(-1).astype(int)
    shifted["bear_id"] = shifted["bear_id"].fillna(-1).astype(int)
    shifted = shifted.rename(columns={
        "bull_top": "1d_bull_top",
        "bull_bot": "1d_bull_bot",
        "bull_id": "1d_bull_id",
        "bear_top": "1d_bear_top",
        "bear_bot": "1d_bear_bot",
        "bear_id": "1d_bear_id",
    })

    df_out = df_5k.copy()
    df_out["date_norm"] = df_out["ts"].dt.normalize()
    merged = pd.merge_asof(
        df_out.sort_values("date_norm"),
        shifted.sort_values("date_norm"),
        on="date_norm",
        direction="backward",
    )
    merged = merged.sort_values("ts").reset_index(drop=True)
    merged["is_momentum"] = merged["is_momentum"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    merged["1d_bull_id"] = merged["1d_bull_id"].fillna(-1).astype(int)
    merged["1d_bear_id"] = merged["1d_bear_id"].fillna(-1).astype(int)
    return merged


def _empty_result(error_msg: str) -> dict[str, Any]:
    return {"success": False, "error": error_msg}


def run_ob_radar_backtest(
    code: str,
    start_date: str,
    end_date: str,
    strategy_mode: str = "resonance",
    ob_timeframe: str = "60k",
    grade_filter: str = "S+",
    pa_filter: str = "all",
    use_momentum_filter: bool = False,
    exit_mode: str = "split_tp",
    tp1_rr: Optional[float] = None,
    tp2_rr: Optional[float] = None,
    breakeven_rr: float = 0.0,
    sl_atr_mult: float = 0.8,
    direction: str = "long",
    holding_mode: str = "swing",
    max_hold_days: int = 5,
    initial_balance: float = 2000000.0,
    risk_pct: float = 0.02,
    fee_discount: float = 0.6,
    conn: Optional[sqlite3.Connection] = None,
) -> dict[str, Any]:
    """
    Runs OB Live Radar strategy backtest for a single stock.
    """
    code = str(code).strip()
    if not code:
        return _empty_result("股票代碼不可為空。")

    s_mode = (strategy_mode or "resonance").lower().strip()
    if s_mode not in ("resonance", "left_poi", "right_confirm"):
        return _empty_result(f"不支援的雷達策略模式: {strategy_mode}")

    ob_tf = (ob_timeframe or "60k").lower().strip()
    if ob_tf not in ("5k", "15k", "60k", "1d", "all"):
        ob_tf = "60k"

    e_mode = (exit_mode or "split_tp").lower().strip()
    if e_mode not in ("split_tp", "tp1_only", "tp2_only"):
        e_mode = "split_tp"

    h_mode = (holding_mode or "swing").lower().strip()
    if h_mode not in ("swing", "day_trade"):
        h_mode = "swing"

    eff_dir = "long" if s_mode == "resonance" else (direction or "long").lower().strip()
    allow_short = eff_dir == "both"

    if tp1_rr is None:
        tp1_rr = 1.5 if s_mode == "resonance" else 2.0
    if tp2_rr is None:
        tp2_rr = 2.0 if s_mode == "resonance" else 3.0
    tp1_rr = max(0.3, float(tp1_rr))
    tp2_rr = max(tp1_rr, float(tp2_rr))

    start_dt = pd.to_datetime(start_date)
    end_dt = pd.to_datetime(end_date)
    if end_dt < start_dt:
        return _empty_result("結束日期不可早於開始日期。")

    own_conn = conn is None
    if own_conn:
        conn = dsd.get_db_connection()

    try:
        start_5k_str = (start_dt - pd.Timedelta(days=14)).strftime("%Y-%m-%d 00:00:00")
        end_ts_str = end_dt.strftime("%Y-%m-%d 23:59:59")

        df_5k = _load_kbars_indexed(conn, "stock5k", code, start_5k_str, end_ts_str)
        if df_5k.empty or len(df_5k) < 20:
            return _empty_result(f"資料庫中 {code} 在 {start_date} ~ {end_date} 區間缺乏足夠的 5分K 數據，請先同步資料。")

        need_60k = (s_mode == "resonance") or (ob_tf in ("60k", "all"))
        need_15k = (s_mode == "resonance") or (ob_tf in ("15k", "all"))
        need_1d = use_momentum_filter or (ob_tf in ("1d", "all"))

        df_60k = pd.DataFrame()
        df_15k = pd.DataFrame()
        df_1d = pd.DataFrame()

        if need_60k:
            s_60k = (start_dt - pd.Timedelta(days=90)).strftime("%Y-%m-%d 00:00:00")
            df_60k = _load_kbars_indexed(conn, "stock60k", code, s_60k, end_ts_str)
            if s_mode == "resonance" and df_60k.empty:
                return _empty_result(f"資料庫中 {code} 缺乏 60分K 數據，無法執行高勝率共振回測。")

        if need_15k:
            s_15k = (start_dt - pd.Timedelta(days=30)).strftime("%Y-%m-%d 00:00:00")
            df_15k = _load_kbars_indexed(conn, "stock15k", code, s_15k, end_ts_str)
            if s_mode == "resonance" and (df_15k.empty or len(df_15k) < 20):
                return _empty_result(f"資料庫中 {code} 缺乏足夠的 15分K 數據，無法執行高勝率共振回測。")

        if need_1d:
            s_1d = (start_dt - pd.Timedelta(days=140)).strftime("%Y-%m-%d 00:00:00")
            df_1d = _load_kbars_indexed(conn, "stock1d", code, s_1d, end_ts_str)

        # Fetch stock name from wish_list if available
        row_name = conn.execute("SELECT name FROM wish_list WHERE code = ?", (code,)).fetchone()
        stock_name = row_name["name"] if row_name and row_name["name"] else code
    finally:
        if own_conn and conn is not None:
            conn.close()

    # 1. Precompute 5K features & causal 5K OBs (shifted by 1 bar so bar i only sees OBs up to i-1)
    df_feat = _compute_5k_features(df_5k)
    need_5k_ob = (s_mode == "resonance") or (ob_tf in ("5k", "all"))
    if need_5k_ob:
        df_5k_ob = _precompute_ob_and_dr(df_5k, swing_window=2)
        for col, prefix_col in [
            ("bull_top", "5k_bull_top"),
            ("bull_bot", "5k_bull_bot"),
            ("bull_id", "5k_bull_id"),
            ("bear_top", "5k_bear_top"),
            ("bear_bot", "5k_bear_bot"),
            ("bear_id", "5k_bear_id"),
        ]:
            s = df_5k_ob[col].shift(1)
            if col.endswith("_id"):
                df_feat[prefix_col] = s.fillna(-1).astype(int)
            else:
                df_feat[prefix_col] = s
    else:
        for c in ["5k_bull_top", "5k_bull_bot", "5k_bear_top", "5k_bear_bot"]:
            df_feat[c] = np.nan
        df_feat["5k_bull_id"] = -1
        df_feat["5k_bear_id"] = -1

    # 2. Align 60K / 15K / 1D causal features onto 5K timeline
    if not df_60k.empty:
        df_60k_feat = _precompute_ob_and_dr(df_60k, swing_window=2)
        df_60k_feat["ema_50"] = df_60k_feat["close"].ewm(span=50, adjust=False).mean()
        ema20_s = df_60k_feat["ema_20"]
        ema20_prev3 = ema20_s.shift(3)
        df_60k_feat["ema20_slope"] = (
            ema20_s.notna()
            & ema20_prev3.notna()
            & np.isfinite(ema20_s)
            & np.isfinite(ema20_prev3)
            & (ema20_s > ema20_prev3)
        ).to_numpy(dtype=bool)
        df_feat = _align_htf_to_5k(df_feat, df_60k_feat, "60k")
        df_feat["60k_bull_id"] = df_feat["60k_bull_id"].fillna(-1).astype(int)
        df_feat["60k_bear_id"] = df_feat["60k_bear_id"].fillna(-1).astype(int)
        df_feat["60k_ema20_slope"] = df_feat["60k_ema20_slope"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    else:
        for c in [
            "60k_ema_20", "60k_ema_50", "60k_dr_high", "60k_dr_low", "60k_dr_mid",
            "60k_bull_top", "60k_bull_bot", "60k_bear_top", "60k_bear_bot",
        ]:
            df_feat[c] = np.nan
        df_feat["60k_bull_id"] = -1
        df_feat["60k_bear_id"] = -1
        df_feat["60k_ema20_slope"] = False

    if not df_15k.empty:
        df_15k_feat = _compute_15k_features(df_15k)
        df_feat = _align_htf_to_5k(df_feat, df_15k_feat, "15k")
        df_feat["15k_bull_id"] = df_feat["15k_bull_id"].fillna(-1).astype(int)
        df_feat["15k_bear_id"] = df_feat["15k_bear_id"].fillna(-1).astype(int)
        for bcol in ["15k_same_session", "15k_pa_tbf", "15k_pa_pin", "15k_pa_engulf"]:
            df_feat[bcol] = df_feat[bcol].astype("boolean").fillna(False).to_numpy(dtype=bool)
    else:
        for c in [
            "15k_ema_20", "15k_atr", "15k_vol_ma20", "15k_vol_ratio",
            "15k_close", "15k_open", "15k_high", "15k_low",
            "15k_prev_low", "15k_prev_close",
            "15k_dr_high", "15k_dr_low", "15k_dr_mid",
            "15k_bull_top", "15k_bull_bot", "15k_bear_top", "15k_bear_bot",
        ]:
            df_feat[c] = np.nan
        df_feat["15k_ts_bar"] = pd.NaT
        df_feat["15k_bull_id"] = -1
        df_feat["15k_bear_id"] = -1
        for bcol in ["15k_same_session", "15k_pa_tbf", "15k_pa_pin", "15k_pa_engulf"]:
            df_feat[bcol] = False

    if need_1d and not df_1d.empty:
        df_feat = _align_1d_to_5k(df_feat, df_1d)
    else:
        df_feat["is_momentum"] = False
        df_feat["1d_bull_top"] = np.nan
        df_feat["1d_bull_bot"] = np.nan
        df_feat["1d_bull_id"] = -1
        df_feat["1d_bear_top"] = np.nan
        df_feat["1d_bear_bot"] = np.nan
        df_feat["1d_bear_id"] = -1

    # Filter backtest range
    df_bt = df_feat[df_feat["ts"] >= start_dt].copy().reset_index(drop=True)
    if len(df_bt) < 10:
        return _empty_result(f"{code} 在 {start_date} ~ {end_date} 區間內無足夠回測 K 線。")

    n = len(df_bt)
    ts_str_arr = df_bt["ts_str"].to_numpy()
    date_str_arr = np.array([s[:10] for s in ts_str_arr])
    hours_arr = df_bt["ts"].dt.hour.to_numpy()
    mins_arr = df_bt["ts"].dt.minute.to_numpy()

    opens = df_bt["open"].to_numpy(dtype=float)
    highs = df_bt["high"].to_numpy(dtype=float)
    lows = df_bt["low"].to_numpy(dtype=float)
    closes = df_bt["close"].to_numpy(dtype=float)
    atrs = df_bt["atr"].to_numpy(dtype=float)
    rolling_low_5 = df_bt["rolling_low_5"].to_numpy(dtype=float)

    is_mom_arr = df_bt["is_momentum"].to_numpy(dtype=bool)

    ema20_60k = df_bt["60k_ema_20"].to_numpy(dtype=float)
    ema50_60k = df_bt["60k_ema_50"].to_numpy(dtype=float)
    ema20_slope_60k = df_bt["60k_ema20_slope"].to_numpy(dtype=bool)
    dr_high_60k = df_bt["60k_dr_high"].to_numpy(dtype=float)
    dr_low_60k = df_bt["60k_dr_low"].to_numpy(dtype=float)
    dr_mid_60k = df_bt["60k_dr_mid"].to_numpy(dtype=float)

    ts_5k_ns = df_bt["ts"].to_numpy()
    ts_15k_ns = df_bt["15k_ts_bar"].to_numpy()
    ema20_15k = df_bt["15k_ema_20"].to_numpy(dtype=float)
    atr_15k = df_bt["15k_atr"].to_numpy(dtype=float)
    vol_ratio_15k = df_bt["15k_vol_ratio"].to_numpy(dtype=float)
    open_15k = df_bt["15k_open"].to_numpy(dtype=float)
    high_15k = df_bt["15k_high"].to_numpy(dtype=float)
    low_15k = df_bt["15k_low"].to_numpy(dtype=float)
    close_15k = df_bt["15k_close"].to_numpy(dtype=float)
    prev_low_15k = df_bt["15k_prev_low"].to_numpy(dtype=float)
    prev_close_15k = df_bt["15k_prev_close"].to_numpy(dtype=float)
    same_session_15k = df_bt["15k_same_session"].to_numpy(dtype=bool)
    pa_tbf_15k = df_bt["15k_pa_tbf"].to_numpy(dtype=bool)
    pa_pin_15k = df_bt["15k_pa_pin"].to_numpy(dtype=bool)
    pa_engulf_15k = df_bt["15k_pa_engulf"].to_numpy(dtype=bool)

    g_filter = (grade_filter or "S+").upper().strip()

    ob_arrays = {
        "1d": {
            "bull_top": df_bt["1d_bull_top"].to_numpy(dtype=float),
            "bull_bot": df_bt["1d_bull_bot"].to_numpy(dtype=float),
            "bull_id": df_bt["1d_bull_id"].to_numpy(dtype=int),
            "bear_top": df_bt["1d_bear_top"].to_numpy(dtype=float),
            "bear_bot": df_bt["1d_bear_bot"].to_numpy(dtype=float),
            "bear_id": df_bt["1d_bear_id"].to_numpy(dtype=int),
        },
        "60k": {
            "bull_top": df_bt["60k_bull_top"].to_numpy(dtype=float),
            "bull_bot": df_bt["60k_bull_bot"].to_numpy(dtype=float),
            "bull_id": df_bt["60k_bull_id"].to_numpy(dtype=int),
            "bear_top": df_bt["60k_bear_top"].to_numpy(dtype=float),
            "bear_bot": df_bt["60k_bear_bot"].to_numpy(dtype=float),
            "bear_id": df_bt["60k_bear_id"].to_numpy(dtype=int),
        },
        "15k": {
            "bull_top": df_bt["15k_bull_top"].to_numpy(dtype=float),
            "bull_bot": df_bt["15k_bull_bot"].to_numpy(dtype=float),
            "bull_id": df_bt["15k_bull_id"].to_numpy(dtype=int),
            "bear_top": df_bt["15k_bear_top"].to_numpy(dtype=float),
            "bear_bot": df_bt["15k_bear_bot"].to_numpy(dtype=float),
            "bear_id": df_bt["15k_bear_id"].to_numpy(dtype=int),
        },
        "5k": {
            "bull_top": df_bt["5k_bull_top"].to_numpy(dtype=float),
            "bull_bot": df_bt["5k_bull_bot"].to_numpy(dtype=float),
            "bull_id": df_bt["5k_bull_id"].to_numpy(dtype=int),
            "bear_top": df_bt["5k_bear_top"].to_numpy(dtype=float),
            "bear_bot": df_bt["5k_bear_bot"].to_numpy(dtype=float),
            "bear_id": df_bt["5k_bear_id"].to_numpy(dtype=int),
        },
    }

    candidate_tfs = ["1d", "60k", "15k", "5k"] if ob_tf == "all" else [ob_tf]

    fee_rate = 0.001425 * float(fee_discount)
    tax_rate = 0.0015 if h_mode == "day_trade" else 0.003

    balance = float(initial_balance)
    trades_log: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []

    used_ob_ids: set[tuple[str, str, int]] = set()
    armed_obs: set[tuple[str, str, int]] = set()
    skipped_ob_keys: set[tuple[str, str, int]] = set()
    skipped_signals = 0

    def _record_daily_equity(up_to_date: str, equity_val: float):
        if equity_curve and equity_curve[-1]["time"] == up_to_date:
            equity_curve[-1]["value"] = round(_safe_float(equity_val), 2)
        else:
            equity_curve.append({"time": up_to_date, "value": round(_safe_float(equity_val), 2)})

    def _calc_whole_lot_shares(entry_p: float, risk_unit: float) -> int:
        if entry_p <= 0 or risk_unit <= 0:
            return 0
        max_by_risk = (balance * float(risk_pct)) / risk_unit
        max_by_cash = balance / (entry_p * (1.0 + fee_rate))
        raw_shares = int(min(max_by_risk, max_by_cash))
        return (raw_shares // 1000) * 1000

    i = 2
    last_eq_date = None

    while i < n - 1:
        cur_date = date_str_arr[i]
        if last_eq_date != cur_date:
            _record_daily_equity(cur_date, balance)
            last_eq_date = cur_date

        # Momentum filter check
        if use_momentum_filter and not is_mom_arr[i]:
            i += 1
            continue

        # Update armed state for right_confirm even if bar isn't an entry yet
        if s_mode == "right_confirm":
            for tf in candidate_tfs:
                arrs = ob_arrays[tf]
                b_id = int(arrs["bull_id"][i])
                if b_id > 0:
                    b_top, b_bot = arrs["bull_top"][i], arrs["bull_bot"][i]
                    if not np.isnan(b_top) and not np.isnan(b_bot):
                        if lows[i] <= b_top and highs[i] >= b_bot:
                            armed_obs.add((tf, "LONG", b_id))
                if allow_short:
                    s_id = int(arrs["bear_id"][i])
                    if s_id > 0:
                        s_top, s_bot = arrs["bear_top"][i], arrs["bear_bot"][i]
                        if not np.isnan(s_top) and not np.isnan(s_bot):
                            if highs[i] >= s_bot and lows[i] <= s_top:
                                armed_obs.add((tf, "SHORT", s_id))

        # --- Signal Detection ---
        signal = None  # dict with direction, entry_idx, entry_price, sl, tp1, tp2, trigger_tf, signal_grade, signal_label, pa_type, ob_key

        if s_mode == "resonance":
            is_15k_boundary = (mins_arr[i] % 15 == 0) and (
                (hours_arr[i] > 9) or (hours_arr[i] == 9 and mins_arr[i] >= 30)
            )
            has_exact_15k = is_15k_boundary and (ts_15k_ns[i] == ts_5k_ns[i])

            if has_exact_15k:
                c_i = closes[i]
                o_15 = open_15k[i]
                h_15 = high_15k[i]
                l_15 = low_15k[i]
                c_15 = close_15k[i]
                pl_15 = prev_low_15k[i]
                pc_15 = prev_close_15k[i]
                same_sess = bool(same_session_15k[i])
                ema20_15 = ema20_15k[i]
                atr_15 = atr_15k[i]
                vol_r_15 = vol_ratio_15k[i]

                ema_20_60 = ema20_60k[i]
                ema_50_60 = ema50_60k[i]
                slope_pos_60 = bool(ema20_slope_60k[i])
                is_htf_bullish = np.isfinite(ema_20_60) and (c_i >= ema_20_60)
                htf_golden = is_htf_bullish and np.isfinite(ema_50_60) and (ema_20_60 >= ema_50_60)

                dr_h = dr_high_60k[i]
                dr_l = dr_low_60k[i]
                dr_m = dr_mid_60k[i]
                dr_valid = (
                    np.isfinite(dr_h)
                    and np.isfinite(dr_l)
                    and np.isfinite(dr_m)
                    and (dr_h > dr_l)
                )
                is_in_discount = dr_valid and (c_i <= dr_m)
                is_dr_sweep = dr_valid and (rolling_low_5[i] < dr_l) and (c_i >= dr_l)

                is_ob_touch = False
                for tf_chk in ("60k", "15k"):
                    arrs = ob_arrays[tf_chk]
                    b_top = arrs["bull_top"][i]
                    b_bot = arrs["bull_bot"][i]
                    if np.isfinite(b_top) and np.isfinite(b_bot):
                        if l_15 <= b_top and c_15 >= b_bot:
                            is_ob_touch = True
                            break

                structure_solid = (
                    is_htf_bullish
                    and slope_pos_60
                    and (is_in_discount or is_dr_sweep or is_ob_touch)
                )

                if structure_solid and np.isfinite(o_15) and np.isfinite(h_15) and np.isfinite(l_15) and np.isfinite(c_15):
                    rng_15 = h_15 - l_15
                    vol_ok = np.isfinite(vol_r_15) and (vol_r_15 >= 1.0)
                    bar_quality_ok = (
                        (rng_15 > 0)
                        and (c_15 > o_15)
                        and ((c_15 - l_15) >= 0.55 * rng_15)
                    )

                    pa_name = None
                    if bar_quality_ok and vol_ok:
                        if pa_filter == "tbf_only":
                            if pa_tbf_15k[i]:
                                pa_name = "TBF"
                        elif pa_filter == "pin_only":
                            if pa_pin_15k[i]:
                                pa_name = "Pinbar"
                        elif pa_filter == "tbf_or_pin":
                            if pa_tbf_15k[i]:
                                pa_name = "TBF"
                            elif pa_pin_15k[i]:
                                pa_name = "Pinbar"
                        else:  # "all"
                            if pa_tbf_15k[i]:
                                pa_name = "TBF"
                            elif pa_pin_15k[i]:
                                pa_name = "Pinbar"
                            elif pa_engulf_15k[i]:
                                pa_name = "破低吞噬"

                    has_pa_trigger = pa_name is not None
                    has_a_trigger = (
                        (not has_pa_trigger)
                        and htf_golden
                        and same_sess
                        and vol_ok
                        and np.isfinite(ema20_15)
                        and np.isfinite(pc_15)
                        and (l_15 <= ema20_15)
                        and (c_15 > ema20_15)
                        and (c_15 > o_15)
                        and (c_15 > pc_15)
                    )

                    grade = None
                    if has_pa_trigger:
                        grade = "S+"
                    elif has_a_trigger:
                        grade = "A"

                    grade_allowed = (
                        (grade == "S+" and g_filter in ("S+", "S+_A"))
                        or (grade == "A" and g_filter in ("A", "S+_A"))
                    )

                    if grade_allowed:
                        entry_idx = i + 1
                        if entry_idx < n:
                            ep = opens[entry_idx]
                            is_limit_up = (
                                opens[entry_idx] == highs[entry_idx] == lows[entry_idx] == closes[entry_idx]
                                and c_i > 0
                                and ((ep - c_i) / c_i) >= 0.095
                            )
                            if not is_limit_up and np.isfinite(ep) and ep > 0:
                                base_low = (
                                    min(float(l_15), float(pl_15))
                                    if (same_sess and np.isfinite(pl_15))
                                    else float(l_15)
                                )
                                atr_val = (
                                    float(atr_15)
                                    if (np.isfinite(atr_15) and atr_15 > 0)
                                    else (ep * 0.008)
                                )
                                raw_sl = min(base_low, ep) - atr_val * float(sl_atr_mult)
                                sl_p = round(max(0.1, min(raw_sl, ep * 0.985)), 2)
                                risk_u = ep - sl_p
                                if risk_u > 0:
                                    tp1_p = round(ep + tp1_rr * risk_u, 2)
                                    tp2_p = round(ep + tp2_rr * risk_u, 2)
                                    sig_label = f"{grade} {pa_name}" if pa_name else "A 回踩順勢"
                                    signal = {
                                        "direction": "LONG",
                                        "entry_idx": entry_idx,
                                        "entry_price": round(_safe_float(ep), 2),
                                        "sl": sl_p,
                                        "tp1": tp1_p,
                                        "tp2": tp2_p,
                                        "trigger_tf": "60K+15K",
                                        "signal_grade": grade,
                                        "signal_label": sig_label,
                                        "pa_type": pa_name or "EMA20回踩",
                                        "ob_key": None,
                                        "same_bar_entry": False,
                                        "resonance_ctx": {
                                            "ema20_60k": round(_safe_float(ema_20_60), 2) if np.isfinite(ema_20_60) else None,
                                            "ema50_60k": round(_safe_float(ema_50_60), 2) if np.isfinite(ema_50_60) else None,
                                            "dr_high": round(_safe_float(dr_h), 2) if dr_valid else None,
                                            "dr_mid": round(_safe_float(dr_m), 2) if dr_valid else None,
                                            "dr_low": round(_safe_float(dr_l), 2) if dr_valid else None,
                                            "ema20_15k": round(_safe_float(ema20_15), 2) if np.isfinite(ema20_15) else None,
                                            "is_in_discount": bool(is_in_discount),
                                            "is_dr_sweep": bool(is_dr_sweep),
                                            "is_ob_touch": bool(is_ob_touch),
                                        },
                                    }

        elif s_mode == "left_poi":
            for tf in candidate_tfs:
                arrs = ob_arrays[tf]
                # Check Bullish OB touch
                b_id = int(arrs["bull_id"][i])
                if b_id > 0 and (tf, "LONG", b_id) not in used_ob_ids:
                    b_top = arrs["bull_top"][i]
                    b_bot = arrs["bull_bot"][i]
                    if not np.isnan(b_top) and not np.isnan(b_bot) and b_top >= b_bot > 0:
                        mid = round((b_top + b_bot) / 2.0, 2)
                        spread = b_top - b_bot
                        buf = max(spread * 0.2, mid * 0.005, 0.1)
                        sl_p = round(max(0.1, b_bot - buf), 2)
                        if lows[i] <= mid and opens[i] > sl_p:
                            ep = round(min(opens[i], mid), 2)
                            risk_u = ep - sl_p
                            if risk_u > 0:
                                tp1_p = round(ep + tp1_rr * risk_u, 2)
                                tp2_p = round(ep + tp2_rr * risk_u, 2)
                                signal = {
                                    "direction": "LONG",
                                    "entry_idx": i,
                                    "entry_price": ep,
                                    "sl": sl_p,
                                    "tp1": tp1_p,
                                    "tp2": tp2_p,
                                    "trigger_tf": tf.upper(),
                                    "signal_grade": "POI",
                                    "signal_label": f"{tf.upper()} 左側多OB",
                                    "pa_type": "左側 POI",
                                    "ob_key": (tf, "LONG", b_id),
                                    "same_bar_entry": True,
                                }
                                break

                if allow_short:
                    s_id = int(arrs["bear_id"][i])
                    if s_id > 0 and (tf, "SHORT", s_id) not in used_ob_ids:
                        s_top = arrs["bear_top"][i]
                        s_bot = arrs["bear_bot"][i]
                        if not np.isnan(s_top) and not np.isnan(s_bot) and s_top >= s_bot > 0:
                            mid = round((s_top + s_bot) / 2.0, 2)
                            spread = s_top - s_bot
                            buf = max(spread * 0.2, mid * 0.005, 0.1)
                            sl_p = round(s_top + buf, 2)
                            if highs[i] >= mid and opens[i] < sl_p:
                                ep = round(max(opens[i], mid), 2)
                                risk_u = sl_p - ep
                                if risk_u > 0:
                                    tp1_p = round(max(0.1, ep - tp1_rr * risk_u), 2)
                                    tp2_p = round(max(0.1, ep - tp2_rr * risk_u), 2)
                                    signal = {
                                        "direction": "SHORT",
                                        "entry_idx": i,
                                        "entry_price": ep,
                                        "sl": sl_p,
                                        "tp1": tp1_p,
                                        "tp2": tp2_p,
                                        "trigger_tf": tf.upper(),
                                        "signal_grade": "POI",
                                        "signal_label": f"{tf.upper()} 左側空OB",
                                        "pa_type": "左側 POI",
                                        "ob_key": (tf, "SHORT", s_id),
                                        "same_bar_entry": True,
                                    }
                                    break

        elif s_mode == "right_confirm":
            for tf in candidate_tfs:
                arrs = ob_arrays[tf]
                b_id = int(arrs["bull_id"][i])
                if b_id > 0 and (tf, "LONG", b_id) in armed_obs and (tf, "LONG", b_id) not in used_ob_ids:
                    b_top = arrs["bull_top"][i]
                    b_bot = arrs["bull_bot"][i]
                    if not np.isnan(b_top) and not np.isnan(b_bot) and b_top >= b_bot > 0:
                        spread = b_top - b_bot
                        trig_p = round(b_top + max(spread * 0.05, 0.05), 2)
                        sl_p = round(max(0.1, b_bot), 2)
                        if closes[i] >= trig_p and (i + 1) < n:
                            ep = round(opens[i + 1], 2)
                            is_limit_up = (
                                opens[i + 1] == highs[i + 1] == lows[i + 1] == closes[i + 1]
                                and closes[i] > 0
                                and ((ep - closes[i]) / closes[i]) >= 0.095
                            )
                            if not is_limit_up and ep > sl_p:
                                risk_u = ep - sl_p
                                tp1_p = round(ep + tp1_rr * risk_u, 2)
                                tp2_p = round(ep + tp2_rr * risk_u, 2)
                                signal = {
                                    "direction": "LONG",
                                    "entry_idx": i + 1,
                                    "entry_price": ep,
                                    "sl": sl_p,
                                    "tp1": tp1_p,
                                    "tp2": tp2_p,
                                    "trigger_tf": tf.upper(),
                                    "signal_grade": "BREAKOUT",
                                    "signal_label": f"{tf.upper()} 右側突破",
                                    "pa_type": "右側突破",
                                    "ob_key": (tf, "LONG", b_id),
                                    "same_bar_entry": False,
                                }
                                break

                if allow_short:
                    s_id = int(arrs["bear_id"][i])
                    if s_id > 0 and (tf, "SHORT", s_id) in armed_obs and (tf, "SHORT", s_id) not in used_ob_ids:
                        s_top = arrs["bear_top"][i]
                        s_bot = arrs["bear_bot"][i]
                        if not np.isnan(s_top) and not np.isnan(s_bot) and s_top >= s_bot > 0:
                            spread = s_top - s_bot
                            trig_p = round(max(0.1, s_bot - max(spread * 0.05, 0.05)), 2)
                            sl_p = round(s_top, 2)
                            if closes[i] <= trig_p and (i + 1) < n:
                                ep = round(opens[i + 1], 2)
                                if ep < sl_p and ep > 0:
                                    risk_u = sl_p - ep
                                    tp1_p = round(max(0.1, ep - tp1_rr * risk_u), 2)
                                    tp2_p = round(max(0.1, ep - tp2_rr * risk_u), 2)
                                    signal = {
                                        "direction": "SHORT",
                                        "entry_idx": i + 1,
                                        "entry_price": ep,
                                        "sl": sl_p,
                                        "tp1": tp1_p,
                                        "tp2": tp2_p,
                                        "trigger_tf": tf.upper(),
                                        "signal_grade": "BREAKOUT",
                                        "signal_label": f"{tf.upper()} 右側跌破",
                                        "pa_type": "右側突破",
                                        "ob_key": (tf, "SHORT", s_id),
                                        "same_bar_entry": False,
                                    }
                                    break

        if signal is None:
            i += 1
            continue

        # --- Position Sizing (Strict Whole-Lot 1,000 shares) ---
        ep = signal["entry_price"]
        sl_p = signal["sl"]
        tp1_p = signal["tp1"]
        tp2_p = signal["tp2"]
        sig_dir = signal["direction"]
        risk_u = (ep - sl_p) if sig_dir == "LONG" else (sl_p - ep)

        shares = _calc_whole_lot_shares(ep, risk_u)
        if shares < 1000:
            ob_key = signal["ob_key"]
            if ob_key is not None:
                if ob_key not in skipped_ob_keys:
                    skipped_ob_keys.add(ob_key)
                    skipped_signals += 1
            else:
                skipped_signals += 1
            i += 1
            continue

        if signal["ob_key"] is not None:
            used_ob_ids.add(signal["ob_key"])

        entry_idx = signal["entry_idx"]
        entry_time = ts_str_arr[entry_idx]
        entry_date = date_str_arr[entry_idx]
        _record_daily_equity(entry_date, balance)

        entry_fee = ep * shares * fee_rate
        if sig_dir == "LONG":
            balance -= (ep * shares) + entry_fee
        else:
            balance += (ep * shares) - entry_fee

        remaining_shares = shares
        current_sl = sl_p
        be_active = False
        tp1_hit = False
        tp1_time = None
        tp2_hit = False
        partial_split = False

        realized_exit_value = 0.0
        total_exit_costs = 0.0
        weighted_exit_sum = 0.0

        days_held = 0
        prev_hold_date = entry_date
        exit_idx = entry_idx
        exit_reason = "EOF"

        def _apply_be_stop(dir_str: str, entry_val: float, tp1_val: float, cur_sl: float) -> tuple[float, bool]:
            if dir_str == "LONG":
                be_lvl = round(entry_val * 1.006, 2)
                fb_lvl = round(entry_val * 1.002, 2)
                target_be = be_lvl if tp1_val > be_lvl else (fb_lvl if tp1_val > fb_lvl else None)
                if target_be is not None and target_be > cur_sl:
                    return target_be, True
                return cur_sl, False
            be_lvl = round(entry_val * 0.994, 2)
            fb_lvl = round(entry_val * 0.998, 2)
            target_be = be_lvl if tp1_val < be_lvl else (fb_lvl if tp1_val < fb_lvl else None)
            if target_be is not None and target_be < cur_sl:
                return target_be, True
            return cur_sl, False

        # If entry happened intrabar via limit order (left_poi), check SL conservatively on entry bar itself,
        # otherwise start forward exit check from entry_idx.
        k = entry_idx
        while k < n:
            k_date = date_str_arr[k]
            if k_date != prev_hold_date:
                days_held += 1
                prev_hold_date = k_date

            k_open = opens[k]
            k_high = highs[k]
            k_low = lows[k]
            k_close = closes[k]
            is_entry_bar_same = signal["same_bar_entry"] and (k == entry_idx)

            # 1. Conservative SL Check FIRST
            sl_triggered = False
            if sig_dir == "LONG":
                if k_low <= current_sl:
                    sl_triggered = True
                    sl_fill = current_sl if is_entry_bar_same else min(k_open, current_sl)
            else:
                if k_high >= current_sl:
                    sl_triggered = True
                    sl_fill = current_sl if is_entry_bar_same else max(k_open, current_sl)

            if sl_triggered:
                if sig_dir == "LONG":
                    costs = sl_fill * remaining_shares * (fee_rate + tax_rate)
                    balance += (sl_fill * remaining_shares) - costs
                else:
                    tax_c = ep * remaining_shares * tax_rate
                    fee_c = sl_fill * remaining_shares * fee_rate
                    costs = fee_c + tax_c
                    balance -= (sl_fill * remaining_shares) + costs

                weighted_exit_sum += sl_fill * remaining_shares
                total_exit_costs += costs
                remaining_shares = 0
                exit_idx = k
                if tp1_hit:
                    exit_reason = "TP1+BE" if be_active else "TP1+SL"
                else:
                    exit_reason = "BE" if be_active else "SL"
                break

            # 2. Target Checks (Skip TP on same intrabar limit fill if we don't know intrabar order)
            if not is_entry_bar_same:
                if e_mode == "split_tp":
                    if not tp1_hit:
                        hit_tp1 = (k_high >= tp1_p) if sig_dir == "LONG" else (k_low <= tp1_p)
                        if hit_tp1:
                            tp1_hit = True
                            if tp1_time is None:
                                tp1_time = ts_str_arr[k]
                            lots = remaining_shares // 1000
                            if lots == 1:
                                if sig_dir == "LONG":
                                    c1 = tp1_p * remaining_shares * (fee_rate + tax_rate)
                                    balance += (tp1_p * remaining_shares) - c1
                                else:
                                    c1 = (ep * remaining_shares * tax_rate) + (tp1_p * remaining_shares * fee_rate)
                                    balance -= (tp1_p * remaining_shares) + c1
                                weighted_exit_sum += tp1_p * remaining_shares
                                total_exit_costs += c1
                                remaining_shares = 0
                                exit_idx = k
                                exit_reason = "TP1"
                                break

                            if lots >= 2:
                                half_shares = (lots // 2) * 1000
                                if sig_dir == "LONG":
                                    c1 = tp1_p * half_shares * (fee_rate + tax_rate)
                                    balance += (tp1_p * half_shares) - c1
                                else:
                                    c1 = (ep * half_shares * tax_rate) + (tp1_p * half_shares * fee_rate)
                                    balance -= (tp1_p * half_shares) + c1
                                weighted_exit_sum += tp1_p * half_shares
                                total_exit_costs += c1
                                remaining_shares -= half_shares
                                partial_split = True

                            # Move SL to fee-safe Breakeven after TP1 (guarded for tight custom tp1_rr)
                            new_sl, moved_be = _apply_be_stop(sig_dir, ep, tp1_p, current_sl)
                            current_sl = new_sl
                            if moved_be:
                                be_active = True

                            # Check if TP2 also hit on same bar (after TP1 split)
                            hit_tp2_same = (k_high >= tp2_p) if sig_dir == "LONG" else (k_low <= tp2_p)
                            if hit_tp2_same and remaining_shares > 0:
                                tp2_hit = True
                                if sig_dir == "LONG":
                                    c2 = tp2_p * remaining_shares * (fee_rate + tax_rate)
                                    balance += (tp2_p * remaining_shares) - c2
                                else:
                                    c2 = (ep * remaining_shares * tax_rate) + (tp2_p * remaining_shares * fee_rate)
                                    balance -= (tp2_p * remaining_shares) + c2
                                weighted_exit_sum += tp2_p * remaining_shares
                                total_exit_costs += c2
                                remaining_shares = 0
                                exit_idx = k
                                exit_reason = "TP1+TP2" if partial_split else "TP2"
                                break
                    else:
                        hit_tp2 = (k_high >= tp2_p) if sig_dir == "LONG" else (k_low <= tp2_p)
                        if hit_tp2:
                            tp2_hit = True
                            if sig_dir == "LONG":
                                c2 = tp2_p * remaining_shares * (fee_rate + tax_rate)
                                balance += (tp2_p * remaining_shares) - c2
                            else:
                                c2 = (ep * remaining_shares * tax_rate) + (tp2_p * remaining_shares * fee_rate)
                                balance -= (tp2_p * remaining_shares) + c2
                            weighted_exit_sum += tp2_p * remaining_shares
                            total_exit_costs += c2
                            remaining_shares = 0
                            exit_idx = k
                            exit_reason = "TP1+TP2" if partial_split else "TP2"
                            break

                elif e_mode == "tp1_only":
                    if breakeven_rr > 0 and not be_active:
                        hit_be = (k_high >= ep + breakeven_rr * risk_u) if sig_dir == "LONG" else (k_low <= ep - breakeven_rr * risk_u)
                        if hit_be:
                            new_sl, moved_be = _apply_be_stop(sig_dir, ep, tp1_p, current_sl)
                            current_sl = new_sl
                            if moved_be:
                                be_active = True

                    hit_tp1 = (k_high >= tp1_p) if sig_dir == "LONG" else (k_low <= tp1_p)
                    if hit_tp1:
                        tp1_hit = True
                        if tp1_time is None:
                            tp1_time = ts_str_arr[k]
                        if sig_dir == "LONG":
                            c1 = tp1_p * remaining_shares * (fee_rate + tax_rate)
                            balance += (tp1_p * remaining_shares) - c1
                        else:
                            c1 = (ep * remaining_shares * tax_rate) + (tp1_p * remaining_shares * fee_rate)
                            balance -= (tp1_p * remaining_shares) + c1
                        weighted_exit_sum += tp1_p * remaining_shares
                        total_exit_costs += c1
                        remaining_shares = 0
                        exit_idx = k
                        exit_reason = "TP1"
                        break

                elif e_mode == "tp2_only":
                    if not tp1_hit:
                        hit_tp1 = (k_high >= tp1_p) if sig_dir == "LONG" else (k_low <= tp1_p)
                        if hit_tp1:
                            tp1_hit = True
                            if tp1_time is None:
                                tp1_time = ts_str_arr[k]
                    if breakeven_rr > 0 and not be_active:
                        hit_be = (k_high >= ep + breakeven_rr * risk_u) if sig_dir == "LONG" else (k_low <= ep - breakeven_rr * risk_u)
                        if hit_be:
                            new_sl, moved_be = _apply_be_stop(sig_dir, ep, tp1_p, current_sl)
                            current_sl = new_sl
                            if moved_be:
                                be_active = True

                    hit_tp2 = (k_high >= tp2_p) if sig_dir == "LONG" else (k_low <= tp2_p)
                    if hit_tp2:
                        tp2_hit = True
                        if sig_dir == "LONG":
                            c2 = tp2_p * remaining_shares * (fee_rate + tax_rate)
                            balance += (tp2_p * remaining_shares) - c2
                        else:
                            c2 = (ep * remaining_shares * tax_rate) + (tp2_p * remaining_shares * fee_rate)
                            balance -= (tp2_p * remaining_shares) + c2
                        weighted_exit_sum += tp2_p * remaining_shares
                        total_exit_costs += c2
                        remaining_shares = 0
                        exit_idx = k
                        exit_reason = "TP2"
                        break

            # 3. Time-based exit (Day-trade 13:20 or Swing max_hold_days)
            is_eod_bar = (hours_arr[k] == 13 and mins_arr[k] >= 20)
            force_day_exit = (h_mode == "day_trade") and is_eod_bar
            force_swing_exit = (h_mode == "swing") and (max_hold_days > 0) and (days_held >= max_hold_days) and is_eod_bar
            is_last_bar = (k == n - 1)

            if force_day_exit or force_swing_exit or is_last_bar:
                if sig_dir == "LONG":
                    c_e = k_close * remaining_shares * (fee_rate + tax_rate)
                    balance += (k_close * remaining_shares) - c_e
                else:
                    c_e = (ep * remaining_shares * tax_rate) + (k_close * remaining_shares * fee_rate)
                    balance -= (k_close * remaining_shares) + c_e
                weighted_exit_sum += k_close * remaining_shares
                total_exit_costs += c_e
                remaining_shares = 0
                exit_idx = k
                if force_day_exit:
                    exit_reason = "TP1+EOD" if tp1_hit else "EOD"
                elif force_swing_exit:
                    exit_reason = "TP1+TIME" if tp1_hit else "TIME"
                else:
                    exit_reason = "TP1+EOF" if tp1_hit else "EOF"
                break

            k += 1

        avg_exit_price = weighted_exit_sum / shares if shares > 0 else ep
        total_costs = entry_fee + total_exit_costs
        if sig_dir == "LONG":
            pnl = (avg_exit_price - ep) * shares - total_costs
        else:
            pnl = (ep - avg_exit_price) * shares - total_costs

        pnl_pct = (pnl / (ep * shares)) * 100.0 if (ep * shares) > 0 else 0.0

        trades_log.append({
            "trade_no": len(trades_log) + 1,
            "direction": sig_dir,
            "trigger_tf": signal["trigger_tf"],
            "signal_grade": signal["signal_grade"],
            "signal_label": signal["signal_label"],
            "pa_type": signal["pa_type"],
            "entry_time": entry_time,
            "entry_price": round(_safe_float(ep), 2),
            "exit_time": ts_str_arr[exit_idx],
            "exit_price": round(_safe_float(avg_exit_price), 2),
            "sl_price": round(_safe_float(sl_p), 2),
            "tp1_price": round(_safe_float(tp1_p), 2),
            "tp2_price": round(_safe_float(tp2_p), 2),
            "shares": int(shares),
            "lots": int(shares // 1000),
            "fee_tax": round(_safe_float(total_costs), 2),
            "pnl": round(_safe_float(pnl), 2),
            "pnl_pct": round(_safe_float(pnl_pct), 2),
            "tp1_hit": bool(tp1_hit),
            "tp1_time": tp1_time,
            "tp2_hit": bool(tp2_hit),
            "exit_reason": exit_reason,
            "type": "WIN" if pnl > 0 else "LOSS",
            "resonance_ctx": signal.get("resonance_ctx"),
        })

        _record_daily_equity(date_str_arr[exit_idx], balance)
        last_eq_date = date_str_arr[exit_idx]
        i = exit_idx + 1

    # Ensure last day equity is recorded
    _record_daily_equity(date_str_arr[-1], balance)

    # --- Summary & Diagnostic Breakdowns ---
    total_trades = len(trades_log)
    if total_trades > 0:
        winning_trades = sum(1 for t in trades_log if t["pnl"] > 0)
        losing_trades = total_trades - winning_trades
        win_rate = (winning_trades / total_trades) * 100.0
        tp1_hits = sum(1 for t in trades_log if t["tp1_hit"])
        tp2_hits = sum(1 for t in trades_log if t["tp2_hit"])
        tp1_hit_rate = (tp1_hits / total_trades) * 100.0
        tp2_hit_rate = (tp2_hits / total_trades) * 100.0

        gross_profit = sum(t["pnl"] for t in trades_log if t["pnl"] > 0)
        gross_loss = abs(sum(t["pnl"] for t in trades_log if t["pnl"] <= 0))
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 1.0)

        values = [e["value"] for e in equity_curve]
        max_dd = 0.0
        if values:
            peak = values[0]
            for v in values:
                if v > peak:
                    peak = v
                if peak > 0:
                    dd = ((peak - v) / peak) * 100.0
                    if dd > max_dd:
                        max_dd = dd

        if len(equity_curve) > 1:
            eq_series = pd.Series([e["value"] for e in equity_curve], dtype=float)
            rets = eq_series.pct_change().dropna()
            daily_rf = 0.015 / 244.0
            std_r = float(rets.std()) if len(rets) > 1 else 0.0
            if std_r > 0 and not math.isnan(std_r):
                sharpe = ((float(rets.mean()) - daily_rf) / std_r) * math.sqrt(244.0)
            else:
                sharpe = 0.0
        else:
            sharpe = 0.0
    else:
        winning_trades = 0
        losing_trades = 0
        win_rate = 0.0
        tp1_hit_rate = 0.0
        tp2_hit_rate = 0.0
        profit_factor = 0.0
        max_dd = 0.0
        sharpe = 0.0

    total_return_pct = ((balance - float(initial_balance)) / float(initial_balance)) * 100.0 if initial_balance > 0 else 0.0

    def _build_breakdown(key_field: str) -> list[dict[str, Any]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for t in trades_log:
            k_val = str(t.get(key_field) or "未知")
            groups.setdefault(k_val, []).append(t)
        rows = []
        for k_val, items in groups.items():
            cnt = len(items)
            wins = sum(1 for x in items if x["pnl"] > 0)
            tp1_c = sum(1 for x in items if x["tp1_hit"])
            total_p = sum(x["pnl"] for x in items)
            avg_pct = sum(x["pnl_pct"] for x in items) / cnt
            rows.append({
                "key": k_val,
                "trades": cnt,
                "wins": wins,
                "win_rate_pct": round((wins / cnt) * 100.0, 2),
                "tp1_hit_rate_pct": round((tp1_c / cnt) * 100.0, 2),
                "total_pnl": round(_safe_float(total_p), 2),
                "avg_pnl_pct": round(_safe_float(avg_pct), 2),
            })
        rows.sort(key=lambda r: r["trades"], reverse=True)
        return rows

    exit_reason_counts: dict[str, int] = {}
    for t in trades_log:
        r_key = t["exit_reason"]
        exit_reason_counts[r_key] = exit_reason_counts.get(r_key, 0) + 1

    return {
        "success": True,
        "code": code,
        "name": stock_name,
        "config": {
            "strategy_mode": s_mode,
            "ob_timeframe": ob_tf,
            "grade_filter": grade_filter,
            "pa_filter": pa_filter,
            "use_momentum_filter": bool(use_momentum_filter),
            "exit_mode": e_mode,
            "tp1_rr": round(_safe_float(tp1_rr), 2),
            "tp2_rr": round(_safe_float(tp2_rr), 2),
            "direction": eff_dir,
            "holding_mode": h_mode,
            "max_hold_days": int(max_hold_days),
        },
        "summary": {
            "initial_balance": round(_safe_float(initial_balance), 2),
            "final_balance": round(_safe_float(balance), 2),
            "total_return_pct": round(_safe_float(total_return_pct), 2),
            "win_rate_pct": round(_safe_float(win_rate), 2),
            "tp1_hit_rate_pct": round(_safe_float(tp1_hit_rate), 2),
            "tp2_hit_rate_pct": round(_safe_float(tp2_hit_rate), 2),
            "total_trades": int(total_trades),
            "winning_trades": int(winning_trades),
            "losing_trades": int(losing_trades),
            "max_drawdown_pct": round(_safe_float(max_dd), 2),
            "profit_factor": round(_safe_float(profit_factor), 2),
            "sharpe_ratio": round(_safe_float(sharpe), 2),
            "skipped_signals": int(skipped_signals),
        },
        "breakdowns": {
            "by_pa_or_signal": _build_breakdown("signal_label"),
            "by_timeframe": _build_breakdown("trigger_tf"),
            "by_exit_reason": [
                {"reason": k, "count": v, "pct": round((v / total_trades) * 100.0, 1) if total_trades > 0 else 0.0}
                for k, v in sorted(exit_reason_counts.items(), key=lambda item: item[1], reverse=True)
            ],
        },
        "equity_curve": equity_curve,
        "trades": trades_log,
    }


def run_ob_radar_batch_backtest(
    codes: Optional[list[str]] = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """
    Scans all wishlist stocks (or specified codes) with the OB Live Radar strategy
    and returns aggregated metrics + ranked per-stock summaries.
    """
    wishlist = dsd.get_wish_list()
    name_map = {w["code"]: w.get("name") or w["code"] for w in wishlist}

    if codes:
        target_codes = [str(c).strip() for c in codes if str(c).strip()]
    else:
        target_codes = [w["code"] for w in wishlist]

    if not target_codes:
        return {"success": False, "error": "自選股清單為空，無法進行全體掃描。"}

    conn = dsd.get_db_connection()
    stock_rows: list[dict[str, Any]] = []

    try:
        for code in target_codes:
            res = run_ob_radar_backtest(code=code, conn=conn, **kwargs)
            stock_name = res.get("name") or name_map.get(code, code)
            if res.get("success"):
                s = res["summary"]
                stock_rows.append({
                    "code": code,
                    "name": stock_name,
                    "has_data": True,
                    "error": None,
                    "summary": s,
                })
            else:
                stock_rows.append({
                    "code": code,
                    "name": stock_name,
                    "has_data": False,
                    "error": res.get("error", "資料不足"),
                    "summary": {
                        "total_return_pct": 0.0,
                        "win_rate_pct": 0.0,
                        "tp1_hit_rate_pct": 0.0,
                        "tp2_hit_rate_pct": 0.0,
                        "total_trades": 0,
                        "winning_trades": 0,
                        "losing_trades": 0,
                        "max_drawdown_pct": 0.0,
                        "profit_factor": 0.0,
                        "sharpe_ratio": 0.0,
                        "skipped_signals": 0,
                    },
                })
    finally:
        conn.close()

    # Sort: stocks with trades ranked by total_return_pct desc, then no-trade / no-data at bottom
    stock_rows.sort(
        key=lambda r: (
            1 if (r["has_data"] and r["summary"]["total_trades"] > 0) else 0,
            r["summary"]["total_return_pct"],
            r["summary"]["win_rate_pct"],
        ),
        reverse=True,
    )

    with_trades = [r for r in stock_rows if r["has_data"] and r["summary"]["total_trades"] > 0]
    no_data_cnt = sum(1 for r in stock_rows if not r["has_data"])
    profitable_cnt = sum(1 for r in with_trades if r["summary"]["total_return_pct"] > 0)

    total_trades_all = sum(r["summary"]["total_trades"] for r in with_trades)
    total_wins_all = sum(r["summary"]["winning_trades"] for r in with_trades)
    total_tp1_all = sum(
        round((r["summary"]["tp1_hit_rate_pct"] / 100.0) * r["summary"]["total_trades"])
        for r in with_trades
    )
    total_tp2_all = sum(
        round((r["summary"]["tp2_hit_rate_pct"] / 100.0) * r["summary"]["total_trades"])
        for r in with_trades
    )
    total_skipped_all = sum(r["summary"]["skipped_signals"] for r in stock_rows)

    agg_win_rate = (total_wins_all / total_trades_all) * 100.0 if total_trades_all > 0 else 0.0
    agg_tp1_rate = (total_tp1_all / total_trades_all) * 100.0 if total_trades_all > 0 else 0.0
    agg_tp2_rate = (total_tp2_all / total_trades_all) * 100.0 if total_trades_all > 0 else 0.0
    avg_ret = (
        sum(r["summary"]["total_return_pct"] for r in with_trades) / len(with_trades)
        if with_trades else 0.0
    )
    prof_pct = (profitable_cnt / len(with_trades)) * 100.0 if with_trades else 0.0

    return {
        "success": True,
        "summary": {
            "total_scanned": len(stock_rows),
            "stocks_with_trades": len(with_trades),
            "no_data_count": no_data_cnt,
            "profitable_stocks": profitable_cnt,
            "profitable_stock_pct": round(_safe_float(prof_pct), 2),
            "total_trades": int(total_trades_all),
            "win_rate_pct": round(_safe_float(agg_win_rate), 2),
            "tp1_hit_rate_pct": round(_safe_float(agg_tp1_rate), 2),
            "tp2_hit_rate_pct": round(_safe_float(agg_tp2_rate), 2),
            "avg_return_pct": round(_safe_float(avg_ret), 2),
            "total_skipped_signals": int(total_skipped_all),
        },
        "stocks": stock_rows,
    }
