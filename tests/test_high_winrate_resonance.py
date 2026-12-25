import json
import math
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import download_stock_data as dsd  # noqa: E402
from app import backtester, ob_radar_backtester, smc_detector  # noqa: E402


def _create_isolated_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS wish_list (
            code TEXT PRIMARY KEY,
            name TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'active',
            last_sync_ts TIMESTAMP
        )
        """
    )
    for tbl in ("stock5k", "stock15k", "stock60k", "stock1d"):
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {tbl} (
                code TEXT,
                ts TIMESTAMP,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume INTEGER,
                PRIMARY KEY (code, ts)
            )
            """
        )
    conn.commit()
    return conn


def _insert_bars(conn: sqlite3.Connection, table: str, code: str, bars: list[tuple]) -> None:
    conn.executemany(
        f"INSERT OR REPLACE INTO {table} (code, ts, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(code, ts, o, h, l, c, v) for ts, o, h, l, c, v in bars],
    )
    conn.commit()


def _assert_strict_json_native(testcase: unittest.TestCase, obj, path: str = "root") -> None:
    """Recursively verifies strict JSON serializability and native Python scalar types."""
    if obj is None or isinstance(obj, (str, bool, int)):
        return
    if isinstance(obj, float):
        testcase.assertTrue(math.isfinite(obj), f"Non-finite float at {path}: {obj}")
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            testcase.assertIsInstance(k, str, f"Non-str key at {path}: {type(k)}")
            _assert_strict_json_native(testcase, v, f"{path}.{k}")
        return
    if isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_strict_json_native(testcase, item, f"{path}[{idx}]")
        return
    testcase.fail(f"Non-native JSON type at {path}: {type(obj).__name__} ({obj!r})")


def _gen_trading_timestamps_60k(start_date: str, count: int) -> list[str]:
    """Generates Taiwan 60K right-labeled timestamps (10:00, 11:00, 12:00, 13:00, 13:30)."""
    slots = ["10:00:00", "11:00:00", "12:00:00", "13:00:00", "13:30:00"]
    dt = datetime.strptime(start_date, "%Y-%m-%d")
    out = []
    while len(out) < count:
        if dt.weekday() < 5:
            d_str = dt.strftime("%Y-%m-%d")
            for s in slots:
                out.append(f"{d_str} {s}")
                if len(out) >= count:
                    break
        dt += timedelta(days=1)
    return out


def _build_uptrend_60k_bars(
    start_date: str = "2026-11-02",
    n_trend: int = 50,
    slope_up: bool = True,
    inverted_dr: bool = False,
) -> list[tuple]:
    """
    Builds >= 58 60K bars with:
    - Uptrending (or flat/falling) EMA20 vs EMA50
    - Valid swing low -> swing high Dealing Range (or inverted DR when inverted_dr=True)
    """
    total = n_trend + (10 if inverted_dr else 9)
    ts_list = _gen_trading_timestamps_60k(start_date, total)
    bars = []

    if slope_up:
        for i in range(n_trend):
            base = 80.0 + i * 0.45  # ends at ~102.05
            bars.append((ts_list[i], base - 0.3, base + 0.5, base - 0.5, base, 500))
    else:
        # Initially high then gently declining so EMA20 slope is negative,
        # while final bar jumps above EMA20 so is_htf_bullish can still be True.
        for i in range(n_trend):
            base = 115.0 - i * 0.35  # ends at ~97.85
            bars.append((ts_list[i], base + 0.3, base + 0.5, base - 0.5, base, 500))

    tail_ts = ts_list[n_trend:]
    if not inverted_dr:
        # Swing low = 96.0 at idx +2, then Swing high = 112.0 at idx +6 (dr_mid = 104.0), then pullbacks at 101.0-102.2
        tail_ohlc = [
            (102.0, 102.5, 99.0, 100.0, 500),
            (100.0, 100.5, 98.0, 99.0, 500),
            (99.0, 100.0, 96.0, 98.5, 600),   # Swing Low = 96.0
            (98.5, 101.0, 98.0, 100.5, 500),
            (100.5, 105.0, 100.0, 104.5, 500),
            (104.5, 107.0, 104.0, 106.5, 500),
            (106.5, 112.0, 105.5, 107.0, 700), # Swing High = 112.0 (DR mid = 104.0)
            (107.0, 107.2, 101.5, 102.0, 500),
            (102.0, 103.0, 101.0, 102.2, 500),
        ]
    else:
        # Swing High = 106.0 at idx +2, followed by strictly rising highs from +5..+9 (so no later SH)
        # and a higher Swing Low = 107.0 at idx +7 -> sh (106.0) <= sl (107.0)!
        tail_ohlc = [
            (102.0, 103.0, 101.5, 102.5, 500),
            (102.5, 104.0, 102.0, 103.5, 500),
            (103.5, 106.0, 103.0, 104.0, 600), # Swing High = 106.0
            (104.0, 105.0, 103.5, 104.5, 500),
            (104.5, 105.5, 104.0, 105.0, 500),
            (107.5, 108.0, 107.5, 107.8, 500),
            (107.8, 108.5, 107.3, 108.0, 500),
            (108.0, 108.8, 107.0, 108.2, 600), # Swing Low = 107.0 (> 106.0!)
            (108.2, 109.0, 107.2, 108.5, 500),
            (108.5, 109.5, 107.5, 109.0, 500),
        ]

    for ts, (o, h, l, c, v) in zip(tail_ts, tail_ohlc):
        bars.append((ts, o, h, l, c, v))
    return bars


def _gen_15k_timestamps_day(date_str: str, start_hm: str = "09:15", count: int = 18) -> list[str]:
    h, m = map(int, start_hm.split(":"))
    cur = datetime.strptime(f"{date_str} {h:02d}:{m:02d}:00", "%Y-%m-%d %H:%M:%S")
    out = []
    for _ in range(count):
        out.append(cur.strftime("%Y-%m-%d %H:%M:%S"))
        cur += timedelta(minutes=15)
    return out


class TestCalculateHighWinrateConfluence(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="shioaji_res_smc_")
        self.db_path = Path(self.tmp_dir.name) / "test_smc.db"
        self.conn = _create_isolated_db(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp_dir.cleanup()

    def _setup_15k_history_base(self, code: str, prev_day: str = "2026-12-23", cur_day: str = "2026-12-24"):
        # 18 bars on prev_day (09:15 .. 13:30)
        ts_prev = _gen_15k_timestamps_day(prev_day, "09:15", 18)
        bars = [(ts, 102.0, 102.4, 101.6, 102.0, 100) for ts in ts_prev]
        # 4 bars on cur_day (09:15, 09:30, 09:45, 10:00)
        ts_cur = _gen_15k_timestamps_day(cur_day, "09:15", 4)
        for ts in ts_cur[:2]:
            bars.append((ts, 102.0, 102.4, 101.6, 102.0, 100))
        return bars, ts_cur

    def test_s_plus_tbf_pinbar_engulfing_and_15k_sl_plan(self):
        # Test S+ TBF, Pinbar, and Strong Engulfing
        cases = [
            (
                "TBF",
                (103.0, 103.2, 100.5, 101.0, 100),  # prev bear body 2.0 / rng 2.7 >= 0.35
                (101.0, 103.6, 100.8, 103.5, 250),  # c > o, c >= ph (103.2), quality 0.96 >= 0.55, vol 250 >= sma20
                "TBF",
            ),
            (
                "PIN",
                (101.2, 102.0, 101.0, 101.6, 100),  # prev bull -> not TBF
                (101.5, 102.2, 99.0, 102.0, 250),   # lower_wick 2.5 / rng 3.2 = 0.78 >= 0.52, quality 0.94 >= 0.55
                "Pinbar",
            ),
            (
                "ENG",
                (101.0, 102.0, 100.5, 101.5, 100),  # prev bull -> not TBF
                (100.3, 102.6, 100.0, 102.5, 250),  # l < pl, c > ph, c > o; lower_wick 0.3 / 2.6 < 0.52
                "吞噬",
            ),
        ]

        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=False)
        for suffix, prev_ohlc, cur_ohlc, expected_substr in cases:
            with self.subTest(pattern=suffix):
                code = f"2330_{suffix}"
                _insert_bars(self.conn, "stock60k", code, bars_60k)
                bars_15k, ts_cur = self._setup_15k_history_base(code)
                bars_15k.append((ts_cur[2], *prev_ohlc))  # 09:45
                bars_15k.append((ts_cur[3], *cur_ohlc))   # 10:00 (>= 09:30:00)
                _insert_bars(self.conn, "stock15k", code, bars_15k)

                live_p = float(cur_ohlc[3])
                res = smc_detector.calculate_high_winrate_confluence(self.conn, code, live_p)

                self.assertEqual(res["grade"], "S+")
                self.assertTrue(res["has_pa_trigger"])
                self.assertIn(expected_substr, res["pa_pattern"])
                self.assertTrue(res["is_htf_bullish"])
                self.assertGreater(res["dr_high"], res["dr_low"])
                self.assertIsNotNone(res["trade_plan"])

                # Verify 15K-anchored SL trade plan calculation
                plan = res["trade_plan"]
                self.assertEqual(plan["entry_price"], live_p)
                expected_base_low = min(prev_ohlc[2], cur_ohlc[2])
                self.assertLessEqual(plan["stop_loss"], round(min(expected_base_low, live_p), 2))
                self.assertLessEqual(plan["stop_loss"], round(live_p * 0.985, 2))
                expected_risk = round(live_p - plan["stop_loss"], 2)
                self.assertAlmostEqual(plan["risk"], expected_risk, places=2)
                self.assertAlmostEqual(plan["tp_1_5"], round(live_p + 1.5 * expected_risk, 2), places=2)
                self.assertAlmostEqual(plan["tp_2_0"], round(live_p + 2.0 * expected_risk, 2), places=2)

                # Strict JSON serializability & native Python types
                _assert_strict_json_native(self, res)
                json.dumps(res, allow_nan=False)

    def test_s_plus_blocked_by_low_volume_or_poor_bar_quality(self):
        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=False)
        for reason, cur_ohlc in [
            ("low_vol", (101.0, 103.6, 100.8, 103.5, 50)),      # vol 50 < sma20 (100)
            ("poor_close", (101.0, 105.0, 100.8, 102.0, 250)),  # (c-l)/rng = 1.2/4.2 = 0.28 < 0.55
        ]:
            with self.subTest(reason=reason):
                code = f"2330_BLK_{reason}"
                _insert_bars(self.conn, "stock60k", code, bars_60k)
                bars_15k, ts_cur = self._setup_15k_history_base(code)
                bars_15k.append((ts_cur[2], 103.0, 103.2, 100.5, 101.0, 100))
                bars_15k.append((ts_cur[3], *cur_ohlc))
                _insert_bars(self.conn, "stock15k", code, bars_15k)

                res = smc_detector.calculate_high_winrate_confluence(self.conn, code, float(cur_ohlc[3]))
                self.assertNotEqual(res["grade"], "S+")
                self.assertFalse(res["has_pa_trigger"])

    def test_a_grade_ema20_pullback_reclaim(self):
        code = "2330_A"
        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=False)
        _insert_bars(self.conn, "stock60k", code, bars_60k)

        bars_15k, ts_cur = self._setup_15k_history_base(code)
        # EMA20_15k is ~102.0. prev_bar bullish so TBF is False; cur_bar dips <= 102.0 and closes > 102.0
        # without being Pinbar or Engulfing (h < ph, lower_wick < 0.52 * rng)
        bars_15k.append((ts_cur[2], 101.2, 102.8, 101.1, 101.8, 100))
        bars_15k.append((ts_cur[3], 101.7, 102.6, 101.6, 102.4, 250))
        _insert_bars(self.conn, "stock15k", code, bars_15k)

        res = smc_detector.calculate_high_winrate_confluence(self.conn, code, 102.4)
        self.assertEqual(res["grade"], "A")
        self.assertFalse(res["has_pa_trigger"])
        self.assertIsNotNone(res["trade_plan"])
        _assert_strict_json_native(self, res)
        json.dumps(res, allow_nan=False)

    def test_falling_60k_ema20_slope_blocks_s_plus_and_a_but_keeps_htf_bullish(self):
        code = "2330_FALL"
        # Monotonically declining 60K closes (120 -> 100) so ema20[-1] < ema20[-4],
        # while live_price=103.5 is >= ema20[-1] (~102.x) -> is_htf_bullish=True, slope=False -> Grade B.
        ts_list = _gen_trading_timestamps_60k("2026-11-02", 58)
        bars_60k = []
        for idx, ts in enumerate(ts_list):
            c = 120.0 - idx * 0.35
            bars_60k.append((ts, c + 0.2, c + 0.4, c - 0.4, c, 500))
        _insert_bars(self.conn, "stock60k", code, bars_60k)

        bars_15k, ts_cur = self._setup_15k_history_base(code)
        # Strong TBF setup on 15K, with live_price=103.5 above 60K EMA20 (~102.x)
        bars_15k.append((ts_cur[2], 103.0, 103.2, 100.5, 101.0, 100))
        bars_15k.append((ts_cur[3], 101.0, 103.6, 100.8, 103.5, 250))
        _insert_bars(self.conn, "stock15k", code, bars_15k)

        res = smc_detector.calculate_high_winrate_confluence(self.conn, code, 103.5)
        self.assertTrue(res["is_htf_bullish"])
        self.assertEqual(res["grade"], "B")
        self.assertIsNone(res["trade_plan"])

    def test_none_grade_when_bearish_and_no_ob(self):
        code = "2330_NONE"
        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=False)
        _insert_bars(self.conn, "stock60k", code, bars_60k)
        # live_price well below 60K EMA20 (~101.5) and no OB touch
        res = smc_detector.calculate_high_winrate_confluence(self.conn, code, 85.0)
        self.assertFalse(res["is_htf_bullish"])
        self.assertEqual(res["grade"], "NONE")
        self.assertIsNone(res["trade_plan"])

    def test_same_session_cross_day_guard_blocks_prev_bar_patterns(self):
        """
        Missing 09:15:00 on day 2 means prev_bar for day 2 09:30:00 is day 1 13:30:00.
        Even if day 1 13:30:00 + day 2 09:30:00 form TBF / Engulfing / A-reclaim,
        same_session == False must block them.
        """
        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=False)

        # Case 1: Cross-day TBF (non-Pinbar: lower_wick = 0.2 / 2.7 < 0.52)
        code_tbf = "2330_CROSS_TBF"
        _insert_bars(self.conn, "stock60k", code_tbf, bars_60k)
        ts_day1 = _gen_15k_timestamps_day("2026-12-23", "09:15", 18)
        bars_tbf = [(ts, 102.0, 102.4, 101.6, 102.0, 100) for ts in ts_day1[:-1]]
        bars_tbf.append((ts_day1[-1], 103.0, 103.2, 100.5, 101.0, 100))  # Day 1 13:30 bear
        # Day 2 skips 09:15:00 -> directly 09:30:00!
        bars_tbf.append(("2026-12-24 09:30:00", 101.0, 103.5, 100.8, 103.4, 250))
        _insert_bars(self.conn, "stock15k", code_tbf, bars_tbf)

        res_tbf = smc_detector.calculate_high_winrate_confluence(self.conn, code_tbf, 102.8)
        self.assertNotEqual(res_tbf["grade"], "S+")
        self.assertFalse(res_tbf["has_pa_trigger"])

        # Case 2: Cross-day Grade A pullback-reclaim
        code_a = "2330_CROSS_A"
        _insert_bars(self.conn, "stock60k", code_a, bars_60k)
        bars_a = [(ts, 102.0, 102.4, 101.6, 102.0, 100) for ts in ts_day1[:-1]]
        bars_a.append((ts_day1[-1], 101.2, 102.8, 101.1, 101.8, 100))  # Day 1 13:30
        bars_a.append(("2026-12-24 09:30:00", 101.7, 102.6, 101.6, 102.4, 250))  # Day 2 09:30
        _insert_bars(self.conn, "stock15k", code_a, bars_a)

        res_a = smc_detector.calculate_high_winrate_confluence(self.conn, code_a, 102.4)
        self.assertNotIn(res_a["grade"], ("S+", "A"))
        self.assertEqual(res_a["grade"], "B")

    def test_inverted_dr_safety(self):
        code = "2330_INV_DR"
        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=True)
        _insert_bars(self.conn, "stock60k", code, bars_60k)

        res = smc_detector.calculate_high_winrate_confluence(self.conn, code, 105.0)
        self.assertLessEqual(res["dr_high"], res["dr_low"])
        self.assertFalse(res["is_in_discount"])
        self.assertFalse(res["is_dr_sweep"])
        self.assertEqual(res["dr_mid"], 0.0)
        self.assertEqual(res["dr_status"], "未形成 DR")
        _assert_strict_json_native(self, res)
        json.dumps(res, allow_nan=False)

    def test_sparse_empty_15k_and_invalid_live_price_fallbacks(self):
        code = "2330_SPARSE"
        bars_60k = _build_uptrend_60k_bars(slope_up=True, inverted_dr=False)
        _insert_bars(self.conn, "stock60k", code, bars_60k)

        # Only 10 bars in 15K (< 20 required for SMA20)
        ts_15k = _gen_15k_timestamps_day("2026-12-24", "09:15", 10)
        bars_15k = [(ts, 101.5, 102.5, 101.0, 102.0, 150) for ts in ts_15k]
        _insert_bars(self.conn, "stock15k", code, bars_15k)

        # With ob_touch=True, sparse 15K must gracefully fall back to cur_p * 0.985 SL floor
        ob_touch_status = {"60k": {"bullish": {"is_touching": True}}}

        for bad_price in [float("nan"), float("inf"), float("-inf"), -10.0, 0.0, "N/A", True, False, None]:
            with self.subTest(live_price=bad_price):
                res = smc_detector.calculate_high_winrate_confluence(
                    self.conn, code, bad_price, ob_status=ob_touch_status
                )
                self.assertEqual(res["grade"], "B")
                self.assertFalse(res["has_pa_trigger"])
                self.assertEqual(res["pa_pattern"], "無")
                # Fallback live_price uses last finite df_60k close = 102.2
                self.assertIsNotNone(res["trade_plan"])
                self.assertEqual(res["trade_plan"]["entry_price"], 102.2)
                self.assertLessEqual(res["trade_plan"]["stop_loss"], round(102.2 * 0.985, 2))
                _assert_strict_json_native(self, res)
                json.dumps(res, allow_nan=False)

        # Completely empty 15K + non-touching OB -> grade B, no crash
        code_empty15 = "2330_EMPTY15"
        _insert_bars(self.conn, "stock60k", code_empty15, bars_60k)
        res_empty15 = smc_detector.calculate_high_winrate_confluence(self.conn, code_empty15, 102.2)
        self.assertEqual(res_empty15["grade"], "B")
        self.assertEqual(res_empty15["pa_pattern"], "無")
        _assert_strict_json_native(self, res_empty15)
        json.dumps(res_empty15, allow_nan=False)


class TestObRadarBacktestAndLegacyAdapter(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="shioaji_res_bt_")
        self.db_path = Path(self.tmp_dir.name) / "test_bt.db"
        self.conn = _create_isolated_db(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp_dir.cleanup()

    def _get_test_conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.db_path))
        c.row_factory = sqlite3.Row
        return c

    def _build_multi_day_resonance_fixture(self, code: str = "2330") -> None:
        """
        Builds a deterministic multi-day 60K + 15K + 5K fixture containing:
        - Day S+ signal (2026-12-10 10:00:00 15K TBF) -> enters at 10:05:00 -> rallies to TP1 & TP2
        - Day A signal (2026-12-14 10:00:00 15K EMA20 pullback-reclaim) -> enters at 10:05:00 -> hits TP1 then BE
        All timestamps have exact 5K, 15K, and 60K alignment.
        """
        self.conn.execute("INSERT OR REPLACE INTO wish_list (code, name) VALUES (?, ?)", (code, "台積電測試"))
        self.conn.commit()

        # 60K: 55 uptrend bars starting 2026-11-16 (ends around 2026-12-01) + Dec 02..Dec 18 bars
        bars_60k = _build_uptrend_60k_bars(start_date="2026-11-16", n_trend=50, slope_up=True)
        # Ensure we cover 2026-12-07 through 2026-12-18 cleanly at 10:00..13:30
        # Build explicit 60K bars for 2026-12-01 .. 2026-12-18 with a clear Swing Low 96.0 and Swing High 112.0
        dec_dates = [
            "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
            "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10",
            "2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16",
        ]
        # Replace bars_60k with clean monotonically rising base up to 2026-11-30 (55 bars) + Dec structure
        pre_ts = _gen_trading_timestamps_60k("2026-11-10", 55)
        clean_60k = []
        for idx, ts in enumerate(pre_ts):
            base = 75.0 + idx * 0.45  # ends at ~99.3, so EMA50 ~ 92, EMA20 ~ 97..101
            clean_60k.append((ts, base - 0.2, base + 0.4, base - 0.4, base, 500))

        # Dec 01..Dec 08 form Swing Low (96.0 on Dec 02 11:00) and Swing High (112.0 on Dec 07 11:00),
        # so by Dec 09 DR = [96.0, 112.0], dr_mid = 104.0!
        dec_slots = ["10:00:00", "11:00:00", "12:00:00", "13:00:00", "13:30:00"]
        dec_60k_bars = []
        bar_seq = 0
        for d in dec_dates:
            for s in dec_slots:
                ts = f"{d} {s}"
                if d == "2026-12-02" and s == "11:00:00":
                    ohlc = (99.0, 100.0, 96.0, 98.5, 600)  # Swing Low 96.0
                elif d in ("2026-12-01", "2026-12-02", "2026-12-03"):
                    ohlc = (99.5, 100.5, 98.5, 99.8, 500)
                elif d == "2026-12-07" and s == "11:00:00":
                    ohlc = (103.0, 112.0, 102.5, 104.0, 700)  # Swing High 112.0 (mid=104.0)
                elif d in ("2026-12-04", "2026-12-07", "2026-12-08"):
                    ohlc = (100.5, 102.0, 99.5, 101.2, 500)
                else:
                    # Gently rising 101.0 -> 102.2 (<= dr_mid 104.0, >= EMA20 ~101.1, and 60K EMA20 slope > 0!)
                    c_val = round(101.0 + bar_seq * 0.04, 2)
                    ohlc = (c_val - 0.3, c_val + 0.4, c_val - 0.4, c_val, 550)
                    bar_seq += 1
                dec_60k_bars.append((ts, *ohlc))
        _insert_bars(self.conn, "stock60k", code, clean_60k + dec_60k_bars)

        # Build 5K and 15K bars for Dec 08, Dec 09, Dec 10, Dec 11, Dec 14, Dec 15, Dec 16
        # Taiwan trading session: 09:05 .. 13:30 -> 54 5K bars per day, 18 15K bars per day (09:15..13:30)
        bt_dates = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16"]
        bars_5k = []
        bars_15k = []

        for d in bt_dates:
            cur_dt = datetime.strptime(f"{d} 09:05:00", "%Y-%m-%d %H:%M:%S")
            end_dt = datetime.strptime(f"{d} 13:30:00", "%Y-%m-%d %H:%M:%S")
            day_5k = []
            while cur_dt <= end_dt:
                ts_s = cur_dt.strftime("%Y-%m-%d %H:%M:%S")
                hm = cur_dt.strftime("%H:%M")

                # Default flat bar around 102.0 (non-triggering)
                o, h, l, c, v = 102.0, 102.2, 101.8, 102.0, 100

                if d == "2026-12-10":
                    # 09:45 15K bar (09:35, 09:40, 09:45): bear bar for TBF setup (open 103.0 -> close 101.0)
                    if hm == "09:35":
                        o, h, l, c, v = 103.0, 103.2, 102.0, 102.2, 40
                    elif hm == "09:40":
                        o, h, l, c, v = 102.2, 102.4, 100.5, 101.4, 30
                    elif hm == "09:45":
                        o, h, l, c, v = 101.4, 101.6, 100.8, 101.0, 30
                    # 10:00 15K bar (09:50, 09:55, 10:00): S+ TBF trigger bar!
                    # Aggregated 15K: O=101.0, H=103.6, L=100.8, C=103.5, V=300
                    elif hm == "09:50":
                        o, h, l, c, v = 101.0, 102.0, 100.8, 101.8, 100
                    elif hm == "09:55":
                        o, h, l, c, v = 101.8, 102.8, 101.7, 102.6, 100
                    elif hm == "10:00":
                        o, h, l, c, v = 102.6, 103.6, 102.5, 103.5, 100
                    # Next bar 10:05 enters at Open=103.5; SL ~ 100.8 - 0.8*ATR <= 103.5*0.985 (~101.9)
                    # Let's make 10:15 rally to 112.0 so both TP1 (1.5R) and TP2 (2.0R) hit cleanly!
                    elif hm == "10:05":
                        o, h, l, c, v = 103.5, 104.2, 103.4, 104.0, 100
                    elif hm in ("10:10", "10:15"):
                        o, h, l, c, v = 104.0, 112.5, 103.9, 111.0, 150

                elif d == "2026-12-14":
                    # 09:45 15K bar: slightly bullish (101.2 -> 101.8, high 102.8) so TBF=False
                    if hm == "09:35":
                        o, h, l, c, v = 101.2, 102.8, 101.1, 101.5, 35
                    elif hm == "09:40":
                        o, h, l, c, v = 101.5, 102.0, 101.3, 101.7, 35
                    elif hm == "09:45":
                        o, h, l, c, v = 101.7, 102.1, 101.5, 101.8, 30
                    # 10:00 15K bar: A-grade EMA20 pullback-reclaim (O=101.7, H=102.6, L=101.6, C=102.4, V=300)
                    # Note: 15K EMA20 is ~102.0, so L=101.6 <= EMA20 < C=102.4, C > prev_C (101.8),
                    # and H=102.6 < prev_H=102.8 (not Engulfing) and lower_wick=0.1 (not Pinbar)!
                    elif hm == "09:50":
                        o, h, l, c, v = 101.7, 102.0, 101.6, 101.8, 100
                    elif hm == "09:55":
                        o, h, l, c, v = 101.8, 102.3, 101.7, 102.1, 100
                    elif hm == "10:00":
                        o, h, l, c, v = 102.1, 102.6, 102.0, 102.4, 100
                    # Next bar 10:05 enters at Open=102.4
                    elif hm == "10:05":
                        o, h, l, c, v = 102.4, 103.0, 102.3, 102.8, 100
                    # 10:15 hits TP1 (105.00), misses TP2 (105.86)
                    elif hm == "10:15":
                        o, h, l, c, v = 102.8, 105.2, 102.7, 104.8, 120
                    # 10:20 stays above BE (103.01)
                    elif hm == "10:20":
                        o, h, l, c, v = 104.8, 104.9, 104.0, 104.2, 100
                    # 10:25 opens above BE and dips to trigger exact BE (1.006 * 102.4 = 103.01)!
                    elif hm == "10:25":
                        o, h, l, c, v = 104.2, 104.3, 102.9, 103.0, 100

                day_5k.append((ts_s, o, h, l, c, v))
                cur_dt += timedelta(minutes=5)

            bars_5k.extend(day_5k)
            # Aggregate every 3 5K bars into exact right-labeled 15K bars
            for j in range(0, len(day_5k), 3):
                chunk = day_5k[j : j + 3]
                bars_15k.append((
                    chunk[-1][0],
                    chunk[0][1],
                    max(x[2] for x in chunk),
                    min(x[3] for x in chunk),
                    chunk[-1][4],
                    sum(x[5] for x in chunk),
                ))

        _insert_bars(self.conn, "stock5k", code, bars_5k)
        _insert_bars(self.conn, "stock15k", code, bars_15k)

    def test_grade_filters_and_15k_boundary_zero_lookahead(self):
        self._build_multi_day_resonance_fixture("2330")

        # 1. grade_filter="S+" -> only S+ trade on Dec 10
        res_s = ob_radar_backtester.run_ob_radar_backtest(
            code="2330",
            start_date="2026-12-08",
            end_date="2026-12-16",
            strategy_mode="resonance",
            grade_filter="S+",
            exit_mode="split_tp",
            tp1_rr=1.5,
            tp2_rr=2.0,
            holding_mode="swing",
            initial_balance=2000000.0,
            risk_pct=0.02,
            conn=self.conn,
        )
        self.assertTrue(res_s["success"], res_s)
        self.assertEqual(res_s["summary"]["total_trades"], 1)
        t_s = res_s["trades"][0]
        self.assertEqual(t_s["signal_grade"], "S+")
        # Signal fired at 10:00:00 completed 15K bar -> entered at 10:05:00 open (zero lookahead)
        self.assertEqual(t_s["entry_time"], "2026-12-10 10:05:00")
        self.assertEqual(t_s["exit_reason"], "TP1+TP2")
        _assert_strict_json_native(self, res_s)
        json.dumps(res_s, allow_nan=False)

        # 2. grade_filter="A" -> only A trade on Dec 14, with fee-safe BE 1.006*ep
        res_a = ob_radar_backtester.run_ob_radar_backtest(
            code="2330",
            start_date="2026-12-08",
            end_date="2026-12-16",
            strategy_mode="resonance",
            grade_filter="A",
            exit_mode="split_tp",
            tp1_rr=1.5,
            tp2_rr=2.0,
            holding_mode="swing",
            initial_balance=2000000.0,
            risk_pct=0.02,
            conn=self.conn,
        )
        self.assertTrue(res_a["success"], res_a)
        self.assertEqual(res_a["summary"]["total_trades"], 1)
        t_a = res_a["trades"][0]
        self.assertEqual(t_a["signal_grade"], "A")
        self.assertEqual(t_a["entry_time"], "2026-12-14 10:05:00")
        self.assertEqual(t_a["exit_reason"], "TP1+BE")
        # Verify average exit price reflects TP1 on half_shares and round(1.006 * ep, 2) on remaining shares
        ep_a = t_a["entry_price"]
        tp1_a = t_a["tp1_price"]
        be_lvl_a = round(ep_a * 1.006, 2)
        half_lots = t_a["lots"] // 2
        rem_lots = t_a["lots"] - half_lots
        expected_avg_exit = round((half_lots * tp1_a + rem_lots * be_lvl_a) / t_a["lots"], 2)
        self.assertAlmostEqual(t_a["exit_price"], expected_avg_exit, places=2)
        self.assertGreater(t_a["pnl"], 0.0)
        _assert_strict_json_native(self, res_a)
        json.dumps(res_a, allow_nan=False)

        # 3. grade_filter="S+_A" -> both S+ and A trades
        res_both = ob_radar_backtester.run_ob_radar_backtest(
            code="2330",
            start_date="2026-12-08",
            end_date="2026-12-16",
            strategy_mode="resonance",
            grade_filter="S+_A",
            exit_mode="split_tp",
            tp1_rr=1.5,
            tp2_rr=2.0,
            holding_mode="swing",
            initial_balance=2000000.0,
            risk_pct=0.02,
            conn=self.conn,
        )
        self.assertTrue(res_both["success"])
        self.assertEqual(res_both["summary"]["total_trades"], 2)
        self.assertEqual([t["signal_grade"] for t in res_both["trades"]], ["S+", "A"])
        json.dumps(res_both, allow_nan=False)

    def test_empty_and_sparse_15k_handling_across_modes(self):
        code = "2330_NO15"
        bars_60k = _build_uptrend_60k_bars(start_date="2026-11-10", n_trend=50, slope_up=True)
        _insert_bars(self.conn, "stock60k", code, bars_60k)

        # Insert 30 5K bars across 2 days, ZERO 15K bars
        bars_5k = []
        for d in ("2026-12-10", "2026-12-11"):
            cur_dt = datetime.strptime(f"{d} 09:05:00", "%Y-%m-%d %H:%M:%S")
            for k in range(20):
                bars_5k.append((cur_dt.strftime("%Y-%m-%d %H:%M:%S"), 102.0, 102.5, 101.5, 102.2, 100))
                cur_dt += timedelta(minutes=5)
        _insert_bars(self.conn, "stock5k", code, bars_5k)

        # Resonance requires >= 20 15K bars -> clean failure dict
        res_res = ob_radar_backtester.run_ob_radar_backtest(
            code=code, start_date="2026-12-10", end_date="2026-12-11",
            strategy_mode="resonance", conn=self.conn,
        )
        self.assertFalse(res_res["success"])
        self.assertIn("15分K", res_res["error"])

        # left_poi and right_confirm must NOT raise KeyError when df_15k.empty
        for mode in ("left_poi", "right_confirm"):
            with self.subTest(mode=mode):
                res_m = ob_radar_backtester.run_ob_radar_backtest(
                    code=code, start_date="2026-12-10", end_date="2026-12-11",
                    strategy_mode=mode, ob_timeframe="60k", conn=self.conn,
                )
                self.assertTrue(res_m["success"], res_m)
                json.dumps(res_m, allow_nan=False)

    def test_single_lot_split_tp_exits_full_at_tp1(self):
        self._build_multi_day_resonance_fixture("2330")
        # Entry ep=103.5, base_low=100.5, atr_15 ~ 0.9 -> sl ~ 99.8, risk ~ 3.7 -> TP1 ~ 109.05, TP2 ~ 110.90.
        # Set 10:15 high=109.8 (hits TP1, misses TP2), then 10:20 drops to 103.6 (would hit BE if not exited in full!)
        self.conn.execute(
            "UPDATE stock5k SET high = 109.8, close = 109.4 WHERE code = '2330' AND ts IN ('2026-12-10 10:10:00', '2026-12-10 10:15:00')"
        )
        self.conn.execute(
            "UPDATE stock5k SET low = 103.6, close = 103.7 WHERE code = '2330' AND ts >= '2026-12-10 10:20:00' AND ts <= '2026-12-10 13:30:00'"
        )
        self.conn.commit()

        # Choose initial_balance=180000, risk_pct=0.02 -> cash buys 1 lot (1000 shares < 180000/103.5=1739)
        res = ob_radar_backtester.run_ob_radar_backtest(
            code="2330",
            start_date="2026-12-08",
            end_date="2026-12-11",
            strategy_mode="resonance",
            grade_filter="S+",
            exit_mode="split_tp",
            tp1_rr=1.5,
            tp2_rr=2.0,
            initial_balance=180000.0,
            risk_pct=0.02,
            conn=self.conn,
        )
        self.assertTrue(res["success"], res)
        self.assertEqual(res["summary"]["total_trades"], 1)
        t = res["trades"][0]
        self.assertEqual(t["shares"], 1000)
        self.assertEqual(t["lots"], 1)
        self.assertEqual(t["exit_reason"], "TP1")
        self.assertTrue(t["tp1_hit"])
        self.assertFalse(t["tp2_hit"])
        self.assertEqual(t["exit_price"], t["tp1_price"])

    def test_tight_tp1_rr_be_guard_does_not_exceed_tp1(self):
        """
        Tests guarded BE stop in left_poi with tight custom tp1_rr=0.5:
        When tp1_p <= ep * 1.006 (LONG) or tp1_p >= ep * 0.994 (SHORT),
        BE must NOT exceed tp1_p (falls back to 1.002/0.998 if favorable, else stays at SL).
        """
        code = "2330_TIGHT"
        bars_5k = []
        cur_dt = datetime.strptime("2026-12-10 09:05:00", "%Y-%m-%d %H:%M:%S")
        # Construct an active 5K Bullish OB around bars 2..6:
        # Swing High at bar 2 = 100.5, down candle at bar 4 (O=100.1, H=100.2, L=99.8, C=99.9), BOS at bar 6 (C=101.0 > 100.5)
        # -> OB mid = 100.0, SL = 99.8 - 0.5 = 99.3, risk = 0.7 -> with tp1_rr=0.5, tp1_p = 100.35 (< 1.006*100 = 100.60, > 1.002*100 = 100.20!)
        seq = [
            (100.0, 100.2, 99.9, 100.1, 100),
            (100.1, 100.3, 100.0, 100.2, 100),
            (100.2, 100.5, 100.1, 100.3, 100),  # Swing high 100.5
            (100.3, 100.4, 100.0, 100.1, 100),
            (100.1, 100.2, 99.8, 99.9, 100),   # Bearish OB candle: [99.8, 100.2], mid=100.0
            (99.9, 100.4, 99.9, 100.3, 100),
            (100.3, 101.2, 100.2, 101.0, 200),  # BOS > 100.5 (OB confirmed from bar 7 onwards)
            (101.0, 101.1, 100.8, 100.9, 100),  # bar 7 (OB shifted by 1 becomes visible at bar 7!)
            # bar 8: Limit entry at mid=100.0 (low=99.95 <= 100.0, open=100.8 > sl=99.3)
            (100.8, 100.9, 99.95, 100.2, 100),
            # bar 9: Hits TP1=100.35 (high=100.40), does NOT hit TP2=100.70 (1.0R)
            (100.2, 100.40, 100.15, 100.30, 100),
            # bar 10: Dips to 100.25 -> must NOT stop out at 100.60 (> tp1_p)! Only 100.20 fallback BE is active.
            (100.30, 100.35, 100.25, 100.30, 100),
            # bar 11: Rallies to TP2=100.70
            (100.30, 100.80, 100.28, 100.75, 100),
        ]
        # Pad remaining bars in day
        for k in range(25):
            ohlc = seq[k] if k < len(seq) else (100.7, 100.8, 100.6, 100.7, 100)
            bars_5k.append((cur_dt.strftime("%Y-%m-%d %H:%M:%S"), *ohlc))
            cur_dt += timedelta(minutes=5)
        _insert_bars(self.conn, "stock5k", code, bars_5k)

        res = ob_radar_backtester.run_ob_radar_backtest(
            code=code,
            start_date="2026-12-10",
            end_date="2026-12-10",
            strategy_mode="left_poi",
            ob_timeframe="5k",
            exit_mode="split_tp",
            tp1_rr=0.5,
            tp2_rr=1.0,
            initial_balance=2000000.0,
            risk_pct=0.02,
            conn=self.conn,
        )
        self.assertTrue(res["success"], res)
        self.assertGreaterEqual(res["summary"]["total_trades"], 1)
        t0 = res["trades"][0]
        # Since BE was guarded (fell back to 100.20 <= 100.25, NOT 100.60), bar 10 didn't falsely stop out, and bar 11 hit TP2!
        self.assertEqual(t0["exit_reason"], "TP1+TP2")
        self.assertTrue(t0["tp2_hit"])

    def test_backtester_run_backtest_resonance_contract_and_parity(self):
        self._build_multi_day_resonance_fixture("2330")

        with patch.object(dsd, "get_db_connection", side_effect=self._get_test_conn):
            # Direct ob_radar_backtester call with canonical resonance parameters
            direct = ob_radar_backtester.run_ob_radar_backtest(
                code="2330",
                start_date="2026-12-08",
                end_date="2026-12-16",
                strategy_mode="resonance",
                grade_filter="S+_A",
                tp1_rr=1.5,
                tp2_rr=2.0,
                sl_atr_mult=0.8,
                holding_mode="swing",
                initial_balance=2000000.0,
                risk_pct=0.02,
                fee_discount=0.6,
                breakeven_rr=0.0,
            )

            # Legacy adapter call with default sl_buffer_pct=0.2 and perturbed sl_buffer_pct=5.0
            legacy_def = backtester.run_backtest(
                code="2330",
                start_date="2026-12-08",
                end_date="2026-12-16",
                initial_balance=2000000.0,
                risk_pct=0.02,
                rr_ratio=2.0,
                sl_buffer_pct=0.2,
                fee_discount=0.6,
                holding_mode="swing",
                strategy_name="high_winrate_resonance",
            )
            legacy_distort = backtester.run_backtest(
                code="2330",
                start_date="2026-12-08",
                end_date="2026-12-16",
                initial_balance=2000000.0,
                risk_pct=0.02,
                rr_ratio=2.0,
                sl_buffer_pct=5.0,
                fee_discount=0.6,
                holding_mode="swing",
                strategy_name="high_winrate_resonance",
            )

        self.assertTrue(legacy_def["success"], legacy_def)
        self.assertEqual(set(legacy_def.keys()), {"success", "summary", "equity_curve", "trades"})
        expected_summary_keys = {
            "initial_balance", "final_balance", "total_return_pct", "win_rate_pct",
            "total_trades", "winning_trades", "losing_trades", "max_drawdown_pct",
            "profit_factor", "sharpe_ratio",
        }
        self.assertEqual(set(legacy_def["summary"].keys()), expected_summary_keys)
        for k in expected_summary_keys:
            self.assertEqual(legacy_def["summary"][k], direct["summary"][k])

        # sl_buffer_pct must NOT distort sl_atr_mult=0.8
        self.assertEqual(legacy_distort["summary"], legacy_def["summary"])
        self.assertEqual(legacy_distort["trades"], legacy_def["trades"])

        self.assertEqual(len(legacy_def["trades"]), 2)
        for tr in legacy_def["trades"]:
            self.assertTrue(
                {
                    "trade_no", "direction", "entry_time", "entry_price",
                    "exit_time", "exit_price", "shares", "type", "pnl", "pnl_pct", "fee_tax",
                    "signal_grade", "signal_label", "exit_reason",
                }.issubset(tr.keys())
            )
            self.assertEqual(tr["type"], "TP")
        json.dumps(legacy_def, allow_nan=False)

    def test_backtester_rr_clamping_and_exit_type_mapping(self):
        # 1. Verify rr_ratio mapping & clamping passed to ob_radar_backtester
        captured = []

        def _fake_ob_bt(**kwargs):
            captured.append(kwargs)
            return {
                "success": True,
                "summary": {
                    "initial_balance": 1000000.0,
                    "final_balance": 1010000.0,
                    "total_return_pct": 1.0,
                    "win_rate_pct": 50.0,
                    "total_trades": 8,
                    "winning_trades": 4,
                    "losing_trades": 4,
                    "max_drawdown_pct": 1.0,
                    "profit_factor": 1.2,
                    "sharpe_ratio": 0.5,
                },
                "equity_curve": [],
                "trades": [
                    {"trade_no": 1, "exit_reason": "SL", "entry_price": 100, "exit_price": 98, "shares": 1000, "pnl": -2000, "pnl_pct": -2.0, "fee_tax": 100},
                    {"trade_no": 2, "exit_reason": "BE", "entry_price": 100, "exit_price": 100.6, "shares": 1000, "pnl": 100, "pnl_pct": 0.1, "fee_tax": 100},
                    {"trade_no": 3, "exit_reason": "TP1", "entry_price": 100, "exit_price": 103, "shares": 1000, "pnl": 2800, "pnl_pct": 2.8, "fee_tax": 100},
                    {"trade_no": 4, "exit_reason": "TP2", "entry_price": 100, "exit_price": 104, "shares": 2000, "pnl": 7800, "pnl_pct": 3.9, "fee_tax": 200},
                    {"trade_no": 5, "exit_reason": "TP1+TP2", "entry_price": 100, "exit_price": 103.5, "shares": 2000, "pnl": 6800, "pnl_pct": 3.4, "fee_tax": 200},
                    {"trade_no": 6, "exit_reason": "TP1+BE", "entry_price": 100, "exit_price": 101.8, "shares": 2000, "pnl": 3400, "pnl_pct": 1.7, "fee_tax": 200},
                    {"trade_no": 7, "exit_reason": "EOD", "entry_price": 100, "exit_price": 100.2, "shares": 1000, "pnl": -200, "pnl_pct": -0.2, "fee_tax": 100},
                    {"trade_no": 8, "exit_reason": "TP1+EOD", "entry_price": 100, "exit_price": 101.0, "shares": 2000, "pnl": 1800, "pnl_pct": 0.9, "fee_tax": 200},
                    {"trade_no": 9, "exit_reason": "EOF", "entry_price": 100, "exit_price": 99.5, "shares": 1000, "pnl": -700, "pnl_pct": -0.7, "fee_tax": 100},
                    {"trade_no": 10, "exit_reason": "TP1+EOF", "entry_price": 100, "exit_price": 101.2, "shares": 2000, "pnl": 2200, "pnl_pct": 1.1, "fee_tax": 200},
                    {"trade_no": 11, "exit_reason": "TIME", "entry_price": 100, "exit_price": 99.8, "shares": 1000, "pnl": -400, "pnl_pct": -0.4, "fee_tax": 100},
                    {"trade_no": 12, "exit_reason": "TP1+TIME", "entry_price": 100, "exit_price": 101.4, "shares": 2000, "pnl": 2600, "pnl_pct": 1.3, "fee_tax": 200},
                ],
            }

        with patch.object(ob_radar_backtester, "run_ob_radar_backtest", side_effect=_fake_ob_bt):
            out_2 = backtester.run_backtest("2330", "2026-12-01", "2026-12-10", rr_ratio=2.0, strategy_name="high_winrate_resonance")
            backtester.run_backtest("2330", "2026-12-01", "2026-12-10", rr_ratio=1.0, strategy_name="high_winrate_resonance")
            backtester.run_backtest("2330", "2026-12-01", "2026-12-10", rr_ratio=0.1, strategy_name="high_winrate_resonance")

        self.assertEqual((captured[0]["tp1_rr"], captured[0]["tp2_rr"], captured[0]["sl_atr_mult"]), (1.5, 2.0, 0.8))
        self.assertEqual((captured[1]["tp1_rr"], captured[1]["tp2_rr"]), (0.75, 1.0))
        self.assertEqual((captured[2]["tp1_rr"], captured[2]["tp2_rr"]), (0.3, 0.3))

        mapped_types = [t["type"] for t in out_2["trades"]]
        self.assertEqual(
            mapped_types,
            ["SL", "SL", "TP", "TP", "TP", "TP", "EOD", "EOD", "EOF", "EOF", "EOF", "EOF"],
        )

        # 2. Error propagation check
        with patch.object(ob_radar_backtester, "run_ob_radar_backtest", return_value={"success": False, "error": "測試錯誤"}):
            err_res = backtester.run_backtest("2330", "2026-12-01", "2026-12-10", strategy_name="high_winrate_resonance")
        self.assertEqual(err_res, {"success": False, "error": "測試錯誤"})


if __name__ == "__main__":
    unittest.main()
