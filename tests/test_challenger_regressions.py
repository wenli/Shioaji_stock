import math
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

os.environ.setdefault("DB_DIR", tempfile.mkdtemp(prefix="shioaji_challenger_test_"))

import app.main as app_main


class TestAnalysisReportChallengerRegressions(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app_main.app, raise_server_exceptions=False)

    def _base_stock(self, code="2330", live_price=1000.0, dual_setup=None, chips=None):
        if dual_setup is None:
            dual_setup = {
                "left": {
                    "entry_trigger": "990.0 ~ 1010.0",
                    "stop_loss": 980.0,
                    "risk_pct": 2.0,
                    "tp1": 1040.0,
                    "tp1_gain_pct": 4.0,
                    "tp2": 1060.0,
                    "tp2_gain_pct": 6.0,
                },
                "right": {
                    "entry_trigger": "站上 1010.0",
                    "stop_loss": 995.0,
                    "risk_pct": 1.5,
                    "tp1": 1045.0,
                    "tp1_gain_pct": 3.5,
                    "tp2": 1075.0,
                    "tp2_gain_pct": 6.4,
                },
            }
        if chips is None:
            chips = {
                "foreign_net_5d": 1200,
                "trust_net_5d": 300,
                "chip_tag": "🔥 法人買超",
                "revenue_yoy": 18.5,
                "pe_ratio": 20.5,
                "dividend_yield": 2.1,
                "pb_ratio": 4.2,
                "revenue_month": "2026/11",
                "chips_date": "2026-12-24",
                "fund_tag": "💎 成長穩健",
                "data_source": "test",
            }
        return {
            "code": code,
            "name": "台積電",
            "live_price": live_price,
            "change_rate": 1.5,
            "change_price": 15.0,
            "ob_status": {
                "1d": {
                    "bullish": {
                        "top": 1010.0,
                        "bottom": 990.0,
                        "is_touching": True,
                        "trade_setup": {"dual_setup": dual_setup},
                    }
                }
            },
            "chips": chips,
        }

    def test_nan_live_price_does_not_crash_json_response(self):
        stock = self._base_stock(code="9001", live_price=float("nan"))
        with patch("app.main.get_wishlist", return_value=[stock]):
            resp = self.client.get("/api/stock-analysis-report/9001")
        self.assertEqual(resp.status_code, 200, f"Expected 200, got {resp.status_code}: {resp.text}")
        data = resp.json()
        self.assertEqual(data["live_price"], "N/A")
        self.assertIn("尚無即時報價", data["mermaid_chart"])

    def test_inf_live_price_does_not_crash_json_response(self):
        stock = self._base_stock(code="9002", live_price=float("inf"))
        with patch("app.main.get_wishlist", return_value=[stock]):
            resp = self.client.get("/api/stock-analysis-report/9002")
        self.assertEqual(resp.status_code, 200, f"Expected 200, got {resp.status_code}: {resp.text}")
        data = resp.json()
        self.assertEqual(data["live_price"], "N/A")
        self.assertIn("尚無即時報價", data["mermaid_chart"])

    def test_nan_inf_in_dual_setup_does_not_crash_json_response(self):
        dual_setup = {
            "left": {
                "entry_trigger": "990.0 ~ 1010.0",
                "stop_loss": float("nan"),
                "risk_pct": 2.0,
                "tp1": float("inf"),
                "tp1_gain_pct": 4.0,
                "tp2": 1060.0,
                "tp2_gain_pct": 6.0,
            },
            "right": {
                "entry_trigger": "站上 1010.0",
                "stop_loss": 995.0,
                "risk_pct": float("nan"),
                "tp1": 1045.0,
                "tp1_gain_pct": 3.5,
                "tp2": 1075.0,
                "tp2_gain_pct": 6.4,
            },
        }
        stock = self._base_stock(code="9003", dual_setup=dual_setup)
        with patch("app.main.get_wishlist", return_value=[stock]):
            resp = self.client.get("/api/stock-analysis-report/9003")
        self.assertEqual(resp.status_code, 200, f"Expected 200, got {resp.status_code}: {resp.text}")
        data = resp.json()
        self.assertIsNone(data["dual_setup"]["left"]["stop_loss"])
        self.assertIsNone(data["dual_setup"]["left"]["tp1"])
        self.assertIsNone(data["dual_setup"]["right"]["risk_pct"])
        self.assertIn("SL 停損: N/A", data["mermaid_chart"])

    def test_nan_inf_in_chips_does_not_crash_json_response(self):
        chips = {
            "foreign_net_5d": float("nan"),
            "trust_net_5d": float("inf"),
            "revenue_yoy": float("nan"),
            "pe_ratio": None,
            "dividend_yield": None,
            "pb_ratio": None,
        }
        stock = self._base_stock(code="9004", chips=chips)
        with patch("app.main.get_wishlist", return_value=[stock]):
            resp = self.client.get("/api/stock-analysis-report/9004")
        self.assertEqual(resp.status_code, 200, f"Expected 200, got {resp.status_code}: {resp.text}")
        data = resp.json()
        self.assertIsNone(data["chips"]["foreign_net_5d"])
        self.assertIsNone(data["chips"]["trust_net_5d"])


if __name__ == "__main__":
    unittest.main()
