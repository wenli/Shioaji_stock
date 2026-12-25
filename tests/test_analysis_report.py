import math
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Isolate DB_DIR before importing app.main / download_stock_data
_TEST_TMP_DIR = tempfile.mkdtemp(prefix="shioaji_test_unit_")
os.environ["DB_DIR"] = _TEST_TMP_DIR

import download_stock_data as dsd  # noqa: E402
import scheduler_manager as sm  # noqa: E402
import app.main as app_main  # noqa: E402


def _make_bullish_stock():
    return {
        "code": "2330",
        "name": "台積電",
        "live_price": 1005.0,
        "change_rate": 1.52,
        "change_price": 15.0,
        "ob_status": {
            "1d": {
                "bullish": {
                    "type": "BULLISH",
                    "top": 1010.0,
                    "bottom": 990.0,
                    "time": "2026-12-20",
                    "is_touching": True,
                    "trade_setup": {
                        "direction": "LONG",
                        "dual_setup": {
                            "left": {
                                "entry_trigger": "990.00 ~ 1010.00 逢低分批",
                                "stop_loss": 985.00,
                                "risk_pct": 1.50,
                                "tp1": 1030.00,
                                "tp1_gain_pct": 3.00,
                                "tp2": 1045.00,
                                "tp2_gain_pct": 4.50,
                            },
                            "right": {
                                "entry_trigger": "帶量突破 1011.00",
                                "stop_loss": 990.00,
                                "risk_pct": 2.08,
                                "tp1": 1053.00,
                                "tp1_gain_pct": 4.15,
                                "tp2": 1074.00,
                                "tp2_gain_pct": 6.23,
                            },
                        },
                    },
                },
                "bearish": None,
                "touch_type": "BULLISH",
            }
        },
        "chips": {
            "foreign_net_5d": 12500,
            "trust_net_5d": 3200,
            "chip_tag": "🔥 法人同步買超",
            "revenue_yoy": 28.45,
            "pe_ratio": 21.30,
            "dividend_yield": 1.85,
            "pb_ratio": 5.4,
            "revenue_month": "2026/11",
            "chips_date": "2026-12-24",
            "fund_tag": "💎 成長動能強",
            "data_source": "test_mock",
        },
    }


def _make_bearish_stock():
    return {
        "code": "2454",
        "name": "聯發科",
        "live_price": 1350.0,
        "change_rate": -1.82,
        "change_price": -25.0,
        "ob_status": {
            "60k": {
                "bullish": None,
                "bearish": {
                    "type": "BEARISH",
                    "top": 1365.0,
                    "bottom": 1340.0,
                    "time": "2026-12-24 10:00:00",
                    "is_touching": True,
                    "trade_setup": {
                        "direction": "SHORT",
                        "dual_setup": {
                            "left": {
                                "entry_trigger": "1340.00 ~ 1365.00 逢高反彈空",
                                "stop_loss": 1372.00,
                                "risk_pct": 1.44,
                                "tp1": 1313.00,
                                "tp1_gain_pct": 2.88,
                                "tp2": 1293.50,
                                "tp2_gain_pct": 4.32,
                            },
                            "right": {
                                "entry_trigger": "跌破 1338.75 確認",
                                "stop_loss": 1365.00,
                                "risk_pct": 1.96,
                                "tp1": 1286.25,
                                "tp1_gain_pct": 3.92,
                                "tp2": 1260.00,
                                "tp2_gain_pct": 5.88,
                            },
                        },
                    },
                },
                "touch_type": "BEARISH",
            }
        },
        "chips": {
            "foreign_net_5d": -4200,
            "trust_net_5d": -800,
            "chip_tag": "⚠️ 外資調節",
            "revenue_yoy": -5.12,
            "pe_ratio": 18.50,
            "dividend_yield": 3.10,
            "pb_ratio": 4.1,
            "revenue_month": "2026/11",
            "chips_date": "2026-12-24",
            "fund_tag": "📊 營收平緩",
            "data_source": "test_mock",
        },
    }


def _find_node_line(mermaid_chart: str, node_id: str) -> str:
    pattern = re.compile(rf"(?:^|\|\s*|\s)({re.escape(node_id)}\s*(?:\[.*\]|\{{\{{.*?\}}\}}|\{{.*?\}}))\s*$")
    for line in mermaid_chart.splitlines():
        m = pattern.search(line)
        if m:
            return m.group(1).strip()
    return ""


def _assert_no_zero_placeholder_price(test_case: unittest.TestCase, text: str) -> None:
    test_case.assertIsNone(
        re.search(r"(?<!\d)0\.00\b", text),
        f"Found unexpected standalone 0.00 placeholder in:\n{text}",
    )


class TestStockAnalysisReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._patches = [
            patch.object(dsd, "init_db", return_value=None),
            patch.object(dsd, "get_shioaji_client", return_value=None),
            patch.object(sm, "start_scheduler", return_value=None),
            patch.object(sm, "stop_scheduler", return_value=None),
        ]
        for p in cls._patches:
            p.start()
        cls.client_ctx = TestClient(app_main.app)
        cls.client = cls.client_ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)
        for p in reversed(cls._patches):
            p.stop()
        shutil.rmtree(_TEST_TMP_DIR, ignore_errors=True)

    def _get_report(self, code: str, wishlist_data: list):
        with patch.object(app_main, "get_wishlist", return_value=wishlist_data):
            return self.client.get(f"/api/stock-analysis-report/{code}")

    def test_bullish_ob_contract_and_strict_track_isolation(self):
        bullish_stock = _make_bullish_stock()
        res = self._get_report("2330", [bullish_stock])
        self.assertEqual(res.status_code, 200)
        data = res.json()

        # Shared API contract keys (SPEC §3)
        expected_keys = {
            "code", "name", "live_price", "change_rate", "change_price",
            "active_tf", "ob_direction", "chips", "fundamentals",
            "dual_setup", "mermaid_chart", "markdown_report",
        }
        self.assertTrue(expected_keys.issubset(data.keys()))
        self.assertTrue(
            {"revenue_yoy", "pe_ratio", "dividend_yield", "pb_ratio", "revenue_month", "fund_tag", "data_source"}
            .issubset(data["fundamentals"].keys())
        )
        self.assertEqual(data["code"], "2330")
        self.assertEqual(data["active_tf"], "1d")
        self.assertEqual(data["ob_direction"], "BULLISH")

        chart = data["mermaid_chart"]
        self.assertTrue(chart.startswith("flowchart TD"))

        # Verify Left and Right tracks have isolated SL / TP1 / TP2 nodes
        l_line = _find_node_line(chart, "L")
        l_tp1_line = _find_node_line(chart, "L_TP1")
        l_tp2_line = _find_node_line(chart, "L_TP2")
        r_line = _find_node_line(chart, "R")
        r_tp1_line = _find_node_line(chart, "R_TP1")
        r_tp2_line = _find_node_line(chart, "R_TP2")

        for label, line in [
            ("L", l_line), ("L_TP1", l_tp1_line), ("L_TP2", l_tp2_line),
            ("R", r_line), ("R_TP1", r_tp1_line), ("R_TP2", r_tp2_line),
        ]:
            self.assertTrue(line, f"Missing expected Mermaid node {label} in:\n{chart}")

        # Track A (Left) exact values & no bleed from Right
        self.assertIn("985.00", l_line)
        self.assertNotIn("990.00 元", l_line)  # Right SL 990.00 must not be L's SL
        self.assertIn("1030.00", l_tp1_line)
        self.assertNotIn("1053.00", l_tp1_line)
        self.assertIn("1045.00", l_tp2_line)
        self.assertNotIn("1074.00", l_tp2_line)

        # Track B (Right) exact values & no bleed from Left
        self.assertIn("帶量突破 1011.00", r_line)
        self.assertIn("990.00", r_line)
        self.assertNotIn("985.00", r_line)
        self.assertIn("1053.00", r_tp1_line)
        self.assertNotIn("1030.00", r_tp1_line)
        self.assertIn("1074.00", r_tp2_line)
        self.assertNotIn("1045.00", r_tp2_line)

        # Ensure edges connect L -> L_TP1 -> L_TP2 and R -> R_TP1 -> R_TP2 separately
        self.assertIn("L --> L_TP1", chart)
        self.assertIn("L_TP1 --> L_TP2", chart)
        self.assertIn("R --> R_TP1", chart)
        self.assertIn("R_TP1 --> R_TP2", chart)

        # markdown_report consistency
        md = data["markdown_report"]
        self.assertIn("990.00 ~ 1010.00 元", md)
        self.assertIn("折價反應區", md)
        self.assertIn("觸及中", md)
        for val in ["985.00", "1030.00", "1045.00", "990.00", "1053.00", "1074.00"]:
            self.assertIn(val, md)

    def test_bearish_ob_direction_wording_and_isolation(self):
        bearish_stock = _make_bearish_stock()
        res = self._get_report("2454", [bearish_stock])
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertEqual(data["ob_direction"], "BEARISH")
        self.assertEqual(data["active_tf"], "60k")

        chart = data["mermaid_chart"]
        self.assertTrue(chart.startswith("flowchart TD"))
        self.assertIn("左側限價掛空", chart)
        self.assertIn("右側結構跌破確認", chart)
        self.assertNotIn("翻多", chart)

        l_line = _find_node_line(chart, "L")
        l_tp1_line = _find_node_line(chart, "L_TP1")
        l_tp2_line = _find_node_line(chart, "L_TP2")
        r_line = _find_node_line(chart, "R")
        r_tp1_line = _find_node_line(chart, "R_TP1")
        r_tp2_line = _find_node_line(chart, "R_TP2")

        self.assertIn("1372.00", l_line)
        self.assertIn("1313.00", l_tp1_line)
        self.assertNotIn("1286.25", l_tp1_line)
        self.assertIn("1293.50", l_tp2_line)
        self.assertNotIn("1260.00", l_tp2_line)

        self.assertIn("1365.00", r_line)
        self.assertIn("1286.25", r_tp1_line)
        self.assertNotIn("1313.00", r_tp1_line)
        self.assertIn("1260.00", r_tp2_line)
        self.assertNotIn("1293.50", r_tp2_line)

        md = data["markdown_report"]
        self.assertIn("溢價壓力區", md)
        self.assertIn("跌破確認", md)
        self.assertNotIn("翻多", md)
        self.assertNotIn("折價反應區", md)
        for val in ["1372.00", "1313.00", "1293.50", "1365.00", "1286.25", "1260.00"]:
            self.assertIn(val, md)

    def test_missing_ob_neutral_fallback_without_500_or_zero_prices(self):
        no_ob_stock = {
            "code": "9999",
            "name": "無結構股",
            "live_price": 52.3,
            "change_rate": 0.0,
            "change_price": 0.0,
            "ob_status": {},
            "chips": {},
        }
        res = self._get_report("9999", [no_ob_stock])
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertIsNone(data["active_tf"])
        self.assertEqual(data["ob_direction"], "NEUTRAL")
        self.assertEqual(data["dual_setup"], {})

        chart = data["mermaid_chart"]
        self.assertTrue(chart.startswith("flowchart TD"))
        self.assertIn("NO_SETUP", chart)
        self.assertNotIn("雙軌策略抉擇", chart)
        _assert_no_zero_placeholder_price(self, chart)

        md = data["markdown_report"]
        self.assertIn("尚無有效 Order Block 結構", md)
        _assert_no_zero_placeholder_price(self, md)

    def test_partial_and_missing_numeric_fields_graceful_handling(self):
        # 1) N/A live_price + trade_setup is None
        stock_none_setup = {
            "code": "1101",
            "name": "台泥",
            "live_price": "N/A",
            "change_rate": 0.0,
            "change_price": 0.0,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 34.5,
                        "bottom": 33.2,
                        "is_touching": False,
                        "trade_setup": None,
                    },
                    "bearish": None,
                }
            },
            "chips": {},
        }
        res1 = self._get_report("1101", [stock_none_setup])
        self.assertEqual(res1.status_code, 200)
        d1 = res1.json()
        self.assertTrue(d1["mermaid_chart"].startswith("flowchart TD"))
        self.assertIn("尚無即時報價", d1["mermaid_chart"])
        self.assertIn("NO_SETUP", d1["mermaid_chart"])
        _assert_no_zero_placeholder_price(self, d1["mermaid_chart"])
        self.assertNotIn("NaN", d1["mermaid_chart"])

        # 2) Only Left track present (Right empty)
        stock_left_only = {
            "code": "2881",
            "name": "富邦金",
            "live_price": 90.0,
            "change_rate": 0.5,
            "change_price": 0.45,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 91.0,
                        "bottom": 88.0,
                        "is_touching": True,
                        "trade_setup": {
                            "dual_setup": {
                                "left": {
                                    "entry_trigger": "88.00 ~ 91.00 逢低",
                                    "stop_loss": 87.0,
                                    "risk_pct": 2.8,
                                    "tp1": 94.5,
                                    "tp1_gain_pct": 5.6,
                                    "tp2": 97.0,
                                    "tp2_gain_pct": 8.4,
                                }
                            }
                        },
                    },
                    "bearish": None,
                }
            },
            "chips": {},
        }
        res2 = self._get_report("2881", [stock_left_only])
        self.assertEqual(res2.status_code, 200)
        c2 = res2.json()["mermaid_chart"]
        self.assertIn("L[", c2)
        self.assertIn("L_TP1[", c2)
        self.assertIn("L_TP2[", c2)
        self.assertIn("R_NA[", c2)
        _assert_no_zero_placeholder_price(self, c2)

        # 3) Only Right track present (Left empty)
        stock_right_only = {
            "code": "2882",
            "name": "國泰金",
            "live_price": 68.0,
            "change_rate": 0.3,
            "change_price": 0.2,
            "ob_status": {
                "15k": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 69.0,
                        "bottom": 67.0,
                        "is_touching": True,
                        "trade_setup": {
                            "dual_setup": {
                                "right": {
                                    "entry_trigger": "帶量突破 69.10",
                                    "stop_loss": 67.0,
                                    "risk_pct": 3.04,
                                    "tp1": 73.3,
                                    "tp1_gain_pct": 6.08,
                                    "tp2": 75.4,
                                    "tp2_gain_pct": 9.12,
                                }
                            }
                        },
                    },
                    "bearish": None,
                }
            },
            "chips": {},
        }
        res3 = self._get_report("2882", [stock_right_only])
        self.assertEqual(res3.status_code, 200)
        c3 = res3.json()["mermaid_chart"]
        self.assertIn("L_NA[", c3)
        self.assertIn("R[", c3)
        self.assertIn("R_TP1[", c3)
        self.assertIn("R_TP2[", c3)
        _assert_no_zero_placeholder_price(self, c3)

        # 4) NaN / inf / None / bool numeric fields (JSON-safe string representations + None/bool)
        stock_non_finite = {
            "code": "3008",
            "name": "大立光",
            "live_price": "NaN",
            "change_rate": 0.0,
            "change_price": 0.0,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 2500.0,
                        "bottom": 2450.0,
                        "is_touching": True,
                        "trade_setup": {
                            "dual_setup": {
                                "left": {
                                    "entry_trigger": "2450 ~ 2500",
                                    "stop_loss": "NaN",
                                    "risk_pct": "inf",
                                    "tp1": 2600.0,
                                    "tp1_gain_pct": None,
                                    "tp2": True,
                                    "tp2_gain_pct": "nan",
                                }
                            }
                        },
                    },
                    "bearish": None,
                }
            },
            "chips": {},
        }
        res4 = self._get_report("3008", [stock_non_finite])
        self.assertEqual(res4.status_code, 200)
        d4 = res4.json()
        c4 = d4["mermaid_chart"]
        md4 = d4["markdown_report"]
        self.assertNotIn("nan", c4.lower())
        self.assertNotIn("inf", c4.lower())
        _assert_no_zero_placeholder_price(self, c4)
        self.assertNotIn("(%)", c4)
        self.assertIn("2600.00 元", c4)
        self.assertIn("N/A", c4)
        self.assertNotIn("nan", md4.lower())
        _assert_no_zero_placeholder_price(self, md4)

    def test_special_characters_sanitized_in_mermaid_labels(self):
        special_stock = {
            "code": "8888",
            "name": '測試"股\\名稱(A)[B]<script>&|換行\n次行',
            "live_price": 123.45,
            "change_rate": 1.0,
            "change_price": 1.2,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 125.0,
                        "bottom": 120.0,
                        "is_touching": True,
                        "trade_setup": {
                            "dual_setup": {
                                "left": {
                                    "entry_trigger": '120" ~ 125\\區間 (POI) [買點] <1> & | \n第二行',
                                    "stop_loss": 118.0,
                                    "risk_pct": 3.67,
                                    "tp1": 131.5,
                                    "tp1_gain_pct": 7.35,
                                    "tp2": 136.0,
                                    "tp2_gain_pct": 11.02,
                                },
                                "right": {
                                    "entry_trigger": '突破 "125.5" | 量增\n<確認>',
                                    "stop_loss": 120.0,
                                    "risk_pct": 4.38,
                                    "tp1": 136.5,
                                    "tp1_gain_pct": 8.76,
                                    "tp2": 142.0,
                                    "tp2_gain_pct": 13.15,
                                },
                            }
                        },
                    },
                    "bearish": None,
                }
            },
            "chips": {},
        }
        res = self._get_report("8888", [special_stock])
        self.assertEqual(res.status_code, 200)
        chart = res.json()["mermaid_chart"]
        self.assertTrue(chart.startswith("flowchart TD"))

        # Check every node label line has exactly balanced double-quotes for its outer ["..."]
        for node_id in ["P", "OB", "L", "R"]:
            line = _find_node_line(chart, node_id)
            self.assertTrue(line, f"Missing node {node_id}")
            # Outer ["..."] should only contain the 2 delimiter quotes (not raw unescaped quotes from input)
            self.assertEqual(line.count('"'), 2, f"Unescaped quote in {node_id}: {line}")
            self.assertNotIn("\\", line, f"Raw backslash in {node_id}: {line}")
            self.assertNotIn("<script>", line)
            # Only pipe allowed on a node/edge line is not inside node label text
            label_match = re.search(r'\["(.*)"\]', line)
            self.assertIsNotNone(label_match, f"Expected label brackets in {node_id}: {line}")
            inner = label_match.group(1)
            self.assertNotIn("|", inner, f"Raw pipe inside label {node_id}: {inner}")
            self.assertNotIn("\n", inner)

    def test_missing_stock_code_returns_404(self):
        res = self._get_report("0000", [_make_bullish_stock()])
        self.assertEqual(res.status_code, 404)

    def test_ob_priority_and_non_touching_status_wording(self):
        # Touching 60k should win over non-touching 1d; non-touching only should say 觀察中
        stock_touch_60k = {
            "code": "2317",
            "name": "鴻海",
            "live_price": 180.0,
            "change_rate": 0.5,
            "change_price": 1.0,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 170.0,
                        "bottom": 165.0,
                        "is_touching": False,
                        "trade_setup": {"dual_setup": {}},
                    },
                    "bearish": None,
                },
                "60k": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 182.0,
                        "bottom": 178.0,
                        "is_touching": True,
                        "trade_setup": {
                            "dual_setup": {
                                "left": {
                                    "entry_trigger": "178.00 ~ 182.00",
                                    "stop_loss": 176.0,
                                    "risk_pct": 2.22,
                                    "tp1": 188.0,
                                    "tp1_gain_pct": 4.44,
                                    "tp2": 192.0,
                                    "tp2_gain_pct": 6.67,
                                }
                            }
                        },
                    },
                    "bearish": None,
                },
            },
            "chips": {},
        }
        res_touch = self._get_report("2317", [stock_touch_60k])
        self.assertEqual(res_touch.status_code, 200)
        self.assertEqual(res_touch.json()["active_tf"], "60k")
        self.assertIn("觸及中", res_touch.json()["mermaid_chart"])

        # Remove touching 60k -> falls back to non-touching 1d -> 觀察中
        stock_non_touch = {
            **stock_touch_60k,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "type": "BULLISH",
                        "top": 170.0,
                        "bottom": 165.0,
                        "is_touching": False,
                        "trade_setup": stock_touch_60k["ob_status"]["60k"]["bullish"]["trade_setup"],
                    },
                    "bearish": None,
                }
            },
        }
        res_watch = self._get_report("2317", [stock_non_touch])
        self.assertEqual(res_watch.status_code, 200)
        self.assertEqual(res_watch.json()["active_tf"], "1d")
        self.assertIn("觀察中", res_watch.json()["mermaid_chart"])
        self.assertIn("觀察中", res_watch.json()["markdown_report"])


if __name__ == "__main__":
    unittest.main()
