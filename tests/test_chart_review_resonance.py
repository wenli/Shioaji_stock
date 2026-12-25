import json
import math
import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import ob_radar_backtester
from app.main import app


def _make_memory_kbars_db(code: str = "2330") -> sqlite3.Connection:
    """Creates an isolated in-memory SQLite DB covering 2025-11-01 ~ 2026-07-05."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE wish_list (code TEXT PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO wish_list VALUES (?, ?)", (code, "台積電"))
    for tf in ("5k", "15k", "60k", "1d"):
        conn.execute(
            f"""
            CREATE TABLE stock{tf} (
                code TEXT,
                ts TEXT,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume REAL
            )
            """
        )

    day = datetime(2025, 11, 1)
    end_day = datetime(2026, 7, 5)
    base_price = 100.0
    step = 0
    rows_5k, rows_15k, rows_60k, rows_1d = [], [], [], []

    while day <= end_day:
        if day.weekday() < 5:
            d_str = day.strftime("%Y-%m-%d")
            # Gentle uptrend with wave swings so 60K EMA20 > EMA50 and DR forms cleanly
            wave = math.sin(step / 4.0) * 3.0
            day_open = round(base_price + step * 0.15 + wave, 2)
            day_close = round(day_open + 0.8, 2)
            day_high = round(max(day_open, day_close) + 1.2, 2)
            day_low = round(min(day_open, day_close) - 1.2, 2)
            rows_1d.append((code, f"{d_str} 00:00:00", day_open, day_high, day_low, day_close, 15000.0))

            # 60k bars (5 bars/day)
            for idx, hm in enumerate(("10:00:00", "11:00:00", "12:00:00", "13:00:00", "13:30:00")):
                p = round(day_open + idx * 0.15, 2)
                rows_60k.append((code, f"{d_str} {hm}", p, p + 0.6, p - 0.6, p + 0.2, 3000.0))

            # 15k bars (18 bars/day)
            t_cur = datetime.combine(day.date(), datetime.strptime("09:15:00", "%H:%M:%S").time())
            t_end = datetime.combine(day.date(), datetime.strptime("13:30:00", "%H:%M:%S").time())
            b_idx = 0
            while t_cur <= t_end:
                ts_s = t_cur.strftime("%Y-%m-%d %H:%M:%S")
                p = round(day_open + b_idx * 0.04, 2)
                rows_15k.append((code, ts_s, p, p + 0.5, p - 0.5, p + 0.1, 800.0))
                t_cur += timedelta(minutes=15)
                b_idx += 1

            # 5k bars (subset: 18 bars/day aligned near 09:30..13:30 for fast testing)
            t_cur = datetime.combine(day.date(), datetime.strptime("09:05:00", "%H:%M:%S").time())
            while t_cur <= t_end:
                ts_s = t_cur.strftime("%Y-%m-%d %H:%M:%S")
                p = round(day_open + (t_cur.hour - 9) * 0.15, 2)
                rows_5k.append((code, ts_s, p, p + 0.3, p - 0.3, p + 0.1, 300.0))
                t_cur += timedelta(minutes=15)
            step += 1
        day += timedelta(days=1)

    conn.executemany("INSERT INTO stock1d VALUES (?,?,?,?,?,?,?)", rows_1d)
    conn.executemany("INSERT INTO stock60k VALUES (?,?,?,?,?,?,?)", rows_60k)
    conn.executemany("INSERT INTO stock15k VALUES (?,?,?,?,?,?,?)", rows_15k)
    conn.executemany("INSERT INTO stock5k VALUES (?,?,?,?,?,?,?)", rows_5k)
    conn.commit()
    return conn


class TestChartReviewResonance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.db = _make_memory_kbars_db("2330")

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_multi_kbars_date_range_and_backward_compat(self):
        class _NoCloseConn:
            def __init__(self, real):
                self._real = real

            def execute(self, *args, **kwargs):
                return self._real.execute(*args, **kwargs)

            def close(self):
                pass

        with patch("app.main.dsd.get_db_connection", return_value=_NoCloseConn(self.db)):
            # 1. Backward compatible call (no start_date / end_date)
            r_compat = self.client.get("/api/kbars/multi/2330?limit=200")
            self.assertEqual(r_compat.status_code, 200, r_compat.text)
            j_compat = r_compat.json()
            self.assertTrue(j_compat.get("success"))
            for tf in ("5k", "15k", "60k", "1d"):
                self.assertIn(tf, j_compat["data"])
                self.assertLessEqual(len(j_compat["data"][tf]), 200)

            # 2. Full-range overview call with start_date / end_date + anchor_time
            r_range = self.client.get(
                "/api/kbars/multi/2330?limit=1000&start_date=2026-01-01&end_date=2026-06-30&anchor_time=2026-04-15%2010:00:00"
            )
            self.assertEqual(r_range.status_code, 200, r_range.text)
            j_range = r_range.json()
            self.assertTrue(j_range.get("success"))
            json.dumps(j_range, allow_nan=False)

            data_15k = j_range["data"]["15k"]
            data_60k = j_range["data"]["60k"]
            data_1d = j_range["data"]["1d"]
            data_5k = j_range["data"]["5k"]

            self.assertGreater(len(data_15k), 1500, "15k should include full 6-month range + warm-up")
            self.assertLessEqual(data_15k[0]["time"], "2025-12-31 23:59:59", "15k should include warm-up bars before start_date")
            self.assertGreaterEqual(data_15k[-1]["time"], "2026-06-30 09:00:00", "15k should cover end_date")
            self.assertGreater(len(data_60k), 100)
            self.assertGreater(len(data_1d), 100)
            self.assertLessEqual(len(data_5k), 1000, "5k should remain bounded by limit around anchor_time")

            # 3. Invalid dates fall back gracefully instead of HTTP 500
            r_bad = self.client.get("/api/kbars/multi/2330?limit=100&start_date=bad&end_date=date")
            self.assertEqual(r_bad.status_code, 200, r_bad.text)
            self.assertTrue(r_bad.json().get("success"))

    def test_backtest_emits_tp1_time_and_resonance_ctx_schema(self):
        # Verify schema + strict JSON safety on deterministic DB
        res = ob_radar_backtester.run_ob_radar_backtest(
            code="2330",
            start_date="2026-01-01",
            end_date="2026-06-30",
            strategy_mode="resonance",
            grade_filter="S+_A",
            exit_mode="split_tp",
            tp1_rr=1.5,
            tp2_rr=2.0,
            holding_mode="swing",
            max_hold_days=5,
            use_momentum_filter=False,
            conn=self.db,
        )
        self.assertTrue(res.get("success"), res)
        json.dumps(res, allow_nan=False)
        required_ctx_keys = {
            "ema20_60k",
            "ema50_60k",
            "dr_high",
            "dr_mid",
            "dr_low",
            "ema20_15k",
            "is_in_discount",
            "is_dr_sweep",
            "is_ob_touch",
        }
        for t in res.get("trades", []):
            self.assertIn("tp1_time", t)
            self.assertIn("resonance_ctx", t)
            self.assertEqual(set(t["resonance_ctx"].keys()), required_ctx_keys)


if __name__ == "__main__":
    unittest.main()
