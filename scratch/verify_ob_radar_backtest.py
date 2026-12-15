import json
import time
from fastapi.testclient import TestClient
from app import ob_radar_backtester as orb
from app.main import app


def main():
    cases = [
        dict(code="0050", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="resonance", exit_mode="split_tp", use_momentum_filter=False),
        dict(code="0050", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="resonance", exit_mode="tp1_only", use_momentum_filter=True),
        dict(code="2330", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="resonance", exit_mode="split_tp", grade_filter="S+_A"),
        dict(code="2330", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="left_poi", ob_timeframe="60k", direction="long"),
        dict(code="2330", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="left_poi", ob_timeframe="all", direction="both"),
        dict(code="2330", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="right_confirm", ob_timeframe="60k", direction="long"),
        dict(code="0050", start_date="2026-01-01", end_date="2026-12-15", strategy_mode="right_confirm", ob_timeframe="all", direction="long"),
    ]

    for idx, c in enumerate(cases, 1):
        res = orb.run_ob_radar_backtest(**c)
        assert res["success"] is True, f"Case {idx} failed: {res}"
        json.dumps(res, allow_nan=False)
        for t in res["trades"]:
            assert t["shares"] >= 1000 and t["shares"] % 1000 == 0, f"Invalid shares: {t}"
        s = res["summary"]
        print(
            f"Case {idx} ({c['code']} {c['strategy_mode']}): "
            f"trades={s['total_trades']}, wr={s['win_rate_pct']}%, "
            f"tp1={s['tp1_hit_rate_pct']}%, tp2={s['tp2_hit_rate_pct']}%, "
            f"ret={s['total_return_pct']}%, skipped={s['skipped_signals']}"
        )

    t0 = time.time()
    batch = orb.run_ob_radar_batch_backtest(
        start_date="2026-01-01",
        end_date="2026-12-15",
        strategy_mode="resonance",
    )
    dt = time.time() - t0
    assert batch["success"] is True
    json.dumps(batch, allow_nan=False)
    bs = batch["summary"]
    print(
        f"Batch resonance ({bs['total_scanned']} stocks, with_trades={bs['stocks_with_trades']}) "
        f"finished in {dt:.2f}s -> trades={bs['total_trades']}, "
        f"wr={bs['win_rate_pct']}%, tp1={bs['tp1_hit_rate_pct']}%, avg_ret={bs['avg_return_pct']}%"
    )

    # FastAPI endpoint verification (without entering lifespan context)
    client = TestClient(app)

    r_html = client.get("/backtest")
    assert r_html.status_code == 200
    assert "OB 觸及即時雷達" in r_html.text
    assert "/api/ob-radar/backtest" in r_html.text

    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "openRadarBacktest" in r_idx.text

    r_single = client.post(
        "/api/ob-radar/backtest",
        json={
            "code": "0050",
            "start_date": "2026-01-01",
            "end_date": "2026-12-15",
            "strategy_mode": "resonance",
            "exit_mode": "split_tp",
        },
    )
    assert r_single.status_code == 200, r_single.text
    d_single = r_single.json()
    assert d_single["success"] is True and "breakdowns" in d_single

    r_batch = client.post(
        "/api/ob-radar/backtest/batch",
        json={
            "codes": ["0050", "2330", "2317"],
            "start_date": "2026-01-01",
            "end_date": "2026-12-15",
            "strategy_mode": "left_poi",
            "ob_timeframe": "60k",
        },
    )
    assert r_batch.status_code == 200, r_batch.text
    d_batch = r_batch.json()
    assert d_batch["success"] is True and len(d_batch["stocks"]) == 3

    print("ALL VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    main()
