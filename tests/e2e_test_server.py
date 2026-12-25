import argparse
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def seed_isolated_db(db_dir: str) -> None:
    os.environ["DB_DIR"] = db_dir
    os.chdir(str(ROOT_DIR))
    if str(ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(ROOT_DIR))

    import download_stock_data as dsd
    import scheduler_manager as sm
    import app.chip_fundamental_fetcher as cff

    # Stub external Shioaji, scheduler, and background network fetchers
    dsd.get_active_source = lambda: "shioaji"
    dsd.get_shioaji_client = lambda: None
    sm.start_scheduler = lambda api: None
    sm.stop_scheduler = lambda: None
    cff.trigger_background_refresh = lambda *args, **kwargs: None

    dsd.init_db()
    conn = dsd.get_db_connection()
    try:
        cff.init_chips_table(conn)
        cur = conn.cursor()

        stocks = [
            ("2330", "台積電"),
            ("2454", "聯發科"),
            ("2317", "鴻海"),
            ("9999", "無結構測試股"),
            ("8888", '測試"股\\名稱(A)[B]<C>&|換行\n次行'),
        ]
        for code, name in stocks:
            cur.execute(
                "INSERT OR REPLACE INTO wish_list (code, name, status) VALUES (?, ?, 'active')",
                (code, name),
            )
            cur.execute(
                """
                INSERT OR REPLACE INTO stock_chips_fundamentals
                (code, foreign_net_5d, foreign_streak, trust_net_5d, chip_tag,
                 revenue_yoy, eps_q3, pe_ratio, dividend_yield, pb_ratio,
                 revenue_month, chips_date, fund_tag, data_source, updated_at)
                VALUES (?, 1200, 2, 300, '🔥 法人買超', 18.5, 10.2, 20.5, 2.1, 4.2,
                        '2026/11', '2026-12-24', '💎 成長穩健', 'test_seed', CURRENT_TIMESTAMP)
                """,
                (code,),
            )

        # Seed K-line closes for live_price fallback (leave 9999 empty so live_price is N/A and no OB exists)
        bars_1d = [
            ("2330", "2026-12-24", 998.0, 1005.0, 995.0, 1000.0, 25000),
            ("2454", "2026-12-24", 1355.0, 1360.0, 1345.0, 1350.0, 12000),
            ("2317", "2026-12-24", 179.0, 181.5, 178.5, 180.0, 45000),
            ("8888", "2026-12-24", 121.0, 123.0, 120.5, 122.0, 5000),
        ]
        for code, ts, o, h, l, c, v in bars_1d:
            cur.execute(
                """
                INSERT OR REPLACE INTO stock1d (code, ts, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (code, ts, o, h, l, c, v),
            )

        # Seed Order Blocks directly so get_wishlist() does not recompute from sparse bars
        obs = [
            ("2330", "1d", "BULLISH", 1010.0, 990.0, "2026-12-20"),
            ("2454", "60k", "BEARISH", 1365.0, 1340.0, "2026-12-24 10:00:00"),
            ("2317", "1d", "BULLISH", 184.0, 176.0, "2026-12-21"),
            ("8888", "1d", "BULLISH", 125.0, 120.0, "2026-12-22"),
        ]
        for code, tf, ob_type, top_p, bot_p, ob_t in obs:
            cur.execute(
                """
                INSERT OR REPLACE INTO stock_order_blocks
                (code, timeframe, ob_type, top_price, bottom_price, ob_time, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (code, tf, ob_type, top_p, bot_p, ob_t),
            )

        conn.commit()
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Isolated E2E FastAPI server")
    parser.add_argument("--db-dir", required=True, help="Isolated temporary DB directory")
    parser.add_argument("--port", type=int, default=18001, help="Listening port")
    args = parser.parse_args()

    seed_isolated_db(args.db_dir)

    import uvicorn
    import app.main as app_main

    uvicorn.run(app_main.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
