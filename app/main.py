import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

import os
import re
import math
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import requests
from bs4 import BeautifulSoup

import download_stock_data as dsd
import scheduler_manager as sm
import pandas as pd
import numpy as np
from fastapi.encoders import ENCODERS_BY_TYPE
from typing import Optional
from app import backtester
from app import ob_radar_backtester
from app import smc_detector
from app import chip_fundamental_fetcher

# FastAPI 序列化相容性防護：支援 NumPy 2.x 純量型別 (numpy.bool_, numpy.int64, numpy.float64 等)
try:
    ENCODERS_BY_TYPE[np.bool_] = bool
    for _int_type in [np.int8, np.int16, np.int32, np.int64, np.uint8, np.uint16, np.uint32, np.uint64]:
        ENCODERS_BY_TYPE[_int_type] = int
    for _float_type in [np.float16, np.float32, np.float64]:
        ENCODERS_BY_TYPE[_float_type] = float
    ENCODERS_BY_TYPE[np.ndarray] = lambda x: x.tolist()
except Exception as _enc_err:
    pass

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

# Yahoo Import Settings
YAHOO_IMPORT_MAX_PRICE = int(os.getenv("YAHOO_IMPORT_MAX_PRICE", "100"))
YAHOO_IMPORT_LIMIT = int(os.getenv("YAHOO_IMPORT_LIMIT", "20"))


# Lifespan for Shioaji Init & Scheduler
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Initialize Database
    dsd.init_db()
    
    # 2. Login to Shioaji
    api = dsd.get_shioaji_client()
    app.state.api = api
    if api:
        logger.info("Shioaji API logged in successfully during startup.")
    else:
        logger.warning("FastAPI failed to log in to Shioaji. Operating in offline or Yahoo Finance mode.")
        
    # 3. Start Scheduler (allow starting even if api is None, since Yahoo mode does not need Shioaji)
    sm.start_scheduler(api)
        
    yield
    # 4. Cleanup
    sm.stop_scheduler()
    if hasattr(app.state, 'api') and app.state.api:
        logger.info("Logging out from Shioaji API during shutdown...")
        try:
            app.state.api.logout()
        except Exception as e:
            logger.warning(f"Error logging out from Shioaji API: {e}")


app = FastAPI(title="Shioaji Stock Wish List Updater", lifespan=lifespan)

# Setup frontend static directory
frontend_path = Path("frontend")
frontend_path.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory="frontend"), name="static")

class WishlistRequest(BaseModel):
    code: str

class ExcludeStockRequest(BaseModel):
    code: str
    name: str = ""
    reason: str = ""

class ExcludeWishlistRequest(BaseModel):
    reason: str = ""

class YahooSettingsRequest(BaseModel):
    max_price: int
    limit: int

class BacktestRequest(BaseModel):
    code: str
    start_date: str
    end_date: str
    initial_balance: float = 1001000.0
    risk_pct: float = 0.01
    rr_ratio: float = 2.0
    htf_window: int = 20
    entry_mode: str = "fvg_top"
    sl_buffer_pct: float = 0.2
    fee_discount: float = 0.6
    enable_short: bool = False
    holding_mode: str = "day_trade"
    htf_timeframe: str = "1d"
    ltf_timeframe: str = "5k"
    strategy_name: str = "smc"
    breakeven_rr: float = 0.0

class OBRadarBacktestRequest(BaseModel):
    code: Optional[str] = None
    codes: Optional[list[str]] = None
    start_date: str
    end_date: str
    strategy_mode: str = "resonance"
    ob_timeframe: str = "60k"
    grade_filter: str = "S+"
    pa_filter: str = "all"
    use_momentum_filter: bool = False
    exit_mode: str = "split_tp"
    tp1_rr: Optional[float] = None
    tp2_rr: Optional[float] = None
    breakeven_rr: float = 0.0
    sl_atr_mult: float = 0.8
    direction: str = "long"
    holding_mode: str = "swing"
    max_hold_days: int = 5
    initial_balance: float = 2000000.0
    risk_pct: float = 0.02
    fee_discount: float = 0.6

def update_env_file(key: str, value: str):
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        logger.error(f".env file not found at {env_path}")
        return
    try:
        content = env_path.read_text(encoding="utf-8")
        lines = content.splitlines()
        updated = False
        for i, line in enumerate(lines):
            # 支援可能帶有空白的等號
            if line.strip().startswith(f"{key}=") or line.strip().startswith(f"{key} ="):
                lines[i] = f"{key}={value}"
                updated = True
                break
        if not updated:
            lines.append(f"{key}={value}")
        env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        logger.info(f"Successfully updated {key}={value} in .env")
    except Exception as e:
        logger.error(f"Error writing to .env: {e}")
        raise e

@app.get("/", response_class=HTMLResponse)
async def get_index():
    """Serves the main Dashboard HTML."""
    html_file = frontend_path / "index.html"
    if html_file.exists():
        return html_file.read_text(encoding="utf-8")
    return "<h1>Frontend index.html not found. Place it in frontend/index.html</h1>"

class SourceConfigRequest(BaseModel):
    source: str

@app.get("/api/status")
def get_status():
    """Returns the system status, login status and active source."""
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    active_source = dsd.get_active_source()
    
    # In Yahoo mode, system is Online if it has network, regardless of Shioaji login
    system_status = "Online"
    if active_source == "shioaji" and not is_online:
        system_status = "Offline"
        
    return {
        "status": system_status,
        "api_login": is_online,
        "active_source": active_source
    }

@app.get("/api/config/source")
def get_source_config():
    """Gets the active data source configuration."""
    return {"active_source": dsd.get_active_source()}

@app.post("/api/config/source")
def update_source_config(req: SourceConfigRequest):
    """Updates the active data source configuration and initializes the target database."""
    if req.source not in ["shioaji", "yahoo"]:
        raise HTTPException(status_code=400, detail="Invalid source. Must be 'shioaji' or 'yahoo'.")
    
    dsd.set_active_source(req.source)
    try:
        dsd.init_db()
    except Exception as e:
        logger.error(f"Failed to initialize database for source {req.source}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to initialize database: {e}")
        
    return {"active_source": req.source}


def format_file_size(size_bytes: int) -> str:
    """Formats file size bytes into human readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.2f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


@app.get("/api/system/db-info")
def get_database_info():
    """Gets detailed database directory and storage file information."""
    db_dir = dsd.get_db_dir()
    active_source = dsd.get_active_source()
    active_db_path = Path(dsd.get_db_name())
    
    db_files = [
        {"name": "Shioaji.db", "source": "shioaji", "label": "Shioaji 證券行情庫"},
        {"name": "Y.db", "source": "yahoo", "label": "Yahoo Finance 行情庫"}
    ]
    
    databases_info = []
    for item in db_files:
        file_path = db_dir / item["name"]
        exists = file_path.exists()
        size_bytes = file_path.stat().st_size if exists else 0
        is_active = (item["source"] == active_source)
        
        databases_info.append({
            "name": item["name"],
            "source": item["source"],
            "label": item["label"],
            "is_active": is_active,
            "exists": exists,
            "path_relative": str(file_path),
            "path_absolute": str(file_path.resolve()),
            "size_bytes": size_bytes,
            "size_formatted": format_file_size(size_bytes) if exists else "未建立"
        })
    
    active_size_bytes = active_db_path.stat().st_size if active_db_path.exists() else 0
    
    return {
        "db_dir_relative": str(db_dir),
        "db_dir_absolute": str(db_dir.resolve()),
        "active_source": active_source,
        "active_db_name": active_db_path.name,
        "active_db_relative": str(active_db_path),
        "active_db_absolute": str(active_db_path.resolve()),
        "active_db_size_bytes": active_size_bytes,
        "active_db_size_formatted": format_file_size(active_size_bytes) if active_db_path.exists() else "未建立",
        "databases": databases_info
    }


@app.get("/api/wishlist")
def get_wishlist():
    """Gets all stocks in the wish list, with optional live quotes and db stats."""
    wish_stocks = dsd.get_wish_list()
    if not wish_stocks:
        return []

    active_source = dsd.get_active_source()
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    snapshots_dict = {}

    # Try to fetch live quotes (snapshots)
    if active_source == "shioaji" and is_online:
        try:
            api = app.state.api
            contracts = []
            for s in wish_stocks:
                code = s['code']
                try:
                    contract = api.Contracts.Stocks[code]
                    if contract:
                        contracts.append(contract)
                except Exception:
                    pass
            
            if contracts:
                snapshots = api.snapshots(contracts)
                for snap in snapshots:
                    snapshots_dict[snap.code] = {
                        "close": getattr(snap, 'close', None),
                        "change_price": getattr(snap, 'change_price', None),
                        "change_rate": getattr(snap, 'change_rate', None),
                        "open": getattr(snap, 'open', None),
                        "high": getattr(snap, 'high', None),
                        "low": getattr(snap, 'low', None),
                        "volume": getattr(snap, 'volume', None),
                    }
        except Exception as e:
            logger.error(f"Failed to fetch stock snapshots from Shioaji: {e}")

    conn = dsd.get_db_connection()
    result = []
    try:
        for s in wish_stocks:
            code = s['code']
            # Fetch last ts from DB
            last_1k = dsd.get_last_ts("stock1k", code)
            last_5k = dsd.get_last_ts("stock5k", code)
            last_1d = dsd.get_last_ts("stock1d", code)

            # Merge live snapshot info
            snap = snapshots_dict.get(code, {})
            
            # If offline or market closed, fallback to db's last close price
            close_price = snap.get("close")
            if close_price is None or close_price == 0:
                try:
                    row = conn.execute("SELECT close FROM stock1d WHERE code = ? ORDER BY ts DESC LIMIT 1", (code,)).fetchone()
                    if row:
                        close_price = row['close']
                    else:
                        row = conn.execute("SELECT close FROM stock1k WHERE code = ? ORDER BY ts DESC LIMIT 1", (code,)).fetchone()
                        if row:
                            close_price = row['close']
                except Exception:
                    pass

            # Fetch or compute OBs
            obs_by_tf = smc_detector.get_stock_obs_from_db(conn, code)
            # If completely empty for this stock, compute once
            if not any(obs_by_tf[tf] for tf in ["5k", "15k", "60k", "1d"]):
                smc_detector.compute_and_save_obs_for_stock(conn, code)
                obs_by_tf = smc_detector.get_stock_obs_from_db(conn, code)

            # Evaluate touch status
            active_touches = []
            ob_status = {}
            for tf in ["5k", "15k", "60k", "1d"]:
                tf_obs = obs_by_tf.get(tf, {})
                bullish = tf_obs.get("bullish")
                bearish = tf_obs.get("bearish")

                bullish_touch = False
                bearish_touch = False
                if close_price is not None and close_price != "N/A":
                    try:
                        p = float(close_price)
                        if bullish and bullish['bottom'] <= p <= bullish['top']:
                            bullish_touch = True
                        if bearish and bearish['bottom'] <= p <= bearish['top']:
                            bearish_touch = True
                    except Exception:
                        pass

                touch_type = None
                if bullish_touch and bearish_touch:
                    touch_type = "BOTH"
                    active_touches.append(tf)
                elif bullish_touch:
                    touch_type = "BULLISH"
                    active_touches.append(tf)
                elif bearish_touch:
                    touch_type = "BEARISH"
                    active_touches.append(tf)

                bullish_setup = smc_detector.calculate_trade_setup("BULLISH", bullish['top'], bullish['bottom']) if bullish else None
                bearish_setup = smc_detector.calculate_trade_setup("BEARISH", bearish['top'], bearish['bottom']) if bearish else None

                ob_status[tf] = {
                    "bullish": {**bullish, "is_touching": bullish_touch, "trade_setup": bullish_setup} if bullish else None,
                    "bearish": {**bearish, "is_touching": bearish_touch, "trade_setup": bearish_setup} if bearish else None,
                    "touch_type": touch_type
                }

            # Fetch sync status from memory tracker
            tracker_status = dsd.sync_tracker.get_status(code)

            # 計算動能指標 (20MA, 60MA, 20日均量)
            is_momentum = False
            momentum_tag = "⚠️ 盤整/低量"
            avg_vol_20d = 0
            ma20_val = None
            ma60_val = None
            try:
                rows_d = conn.execute(
                    "SELECT close, volume FROM stock1d WHERE code = ? ORDER BY ts DESC LIMIT 60",
                    (code,)
                ).fetchall()
                if rows_d:
                    closes_d = [r['close'] for r in rows_d]
                    vols_d = [r['volume'] for r in rows_d]
                    if len(closes_d) >= 20:
                        ma20_val = round(float(np.mean(closes_d[:20])), 2)
                        avg_vol_20d = int(np.mean(vols_d[:20]))
                        if len(closes_d) >= 60:
                            ma60_val = round(float(np.mean(closes_d[:60])), 2)

                        cur_p = float(close_price) if (close_price is not None and close_price != "N/A") else float(closes_d[0])
                        if ma60_val is not None:
                            if cur_p >= ma20_val and ma20_val >= ma60_val and avg_vol_20d >= 2000:
                                is_momentum = True
                                momentum_tag = "🚀 高動能標的 (推薦)"
                            elif cur_p >= ma20_val:
                                momentum_tag = "📈 多頭結構"
                            elif cur_p < ma20_val and ma20_val < ma60_val:
                                momentum_tag = "📉 空頭走勢"
                            else:
                                momentum_tag = "⚠️ 盤整整理"
                        else:
                            if cur_p >= ma20_val and avg_vol_20d >= 2000:
                                is_momentum = True
                                momentum_tag = "🚀 高動能標的 (推薦)"
                            elif cur_p >= ma20_val:
                                momentum_tag = "📈 多頭結構"
                            else:
                                momentum_tag = "⚠️ 盤整整理"
            except Exception as e:
                logger.error(f"Error calculating momentum for {code}: {e}")

            # 計算高勝率共振 (SMC + Dealing Range + Galen Woods PA + 60K EMA20)
            high_winrate_setup = smc_detector.calculate_high_winrate_confluence(
                conn=conn,
                code=code,
                live_price=close_price,
                ob_status=ob_status
            )

            # Fetch Chips & Fundamental profile (Foreign/Trust chips, Revenue YoY, PE)
            chips_fund = chip_fundamental_fetcher.get_chips_and_fundamentals(conn, code)

            result.append({
                "code": code,
                "name": s['name'],
                "status": s['status'],
                "created_at": s['created_at'],
                "last_sync_ts": s['last_sync_ts'] or "Never Sync",
                "last_1k": last_1k or "No Data",
                "last_5k": last_5k or "No Data",
                "last_1d": last_1d or "No Data",
                "live_price": close_price if close_price is not None else "N/A",
                "change_rate": snap.get("change_rate", 0) if snap.get("change_rate") is not None else 0,
                "change_price": snap.get("change_price", 0) if snap.get("change_price") is not None else 0,
                "sync_status": tracker_status.get("status", "idle"),
                "sync_error": tracker_status.get("error", ""),
                "active_touches": active_touches,
                "ob_status": ob_status,
                "is_momentum": is_momentum,
                "momentum_tag": momentum_tag,
                "avg_vol_20d": avg_vol_20d,
                "ma20": ma20_val,
                "ma60": ma60_val,
                "chips": chips_fund,
                "chip_tag": chips_fund.get("chip_tag", ""),
                "fund_tag": chips_fund.get("fund_tag", ""),
                "revenue_yoy": chips_fund.get("revenue_yoy"),
                "pe_ratio": chips_fund.get("pe_ratio"),
                "dividend_yield": chips_fund.get("dividend_yield"),
                "revenue_month": chips_fund.get("revenue_month"),
                "chips_date": chips_fund.get("chips_date"),
                "high_winrate_setup": high_winrate_setup
            })
    finally:
        conn.close()
        
    return result

@app.get("/api/ob-radar")
def get_ob_radar():
    """Returns all stocks that are actively touching any 5M, 15M, 60M, or 1D Order Block with high-winrate confluence."""
    all_stocks = get_wishlist()
    touching_stocks = [s for s in all_stocks if s.get("active_touches") and len(s["active_touches"]) > 0]
    momentum_touching = [s for s in touching_stocks if s.get("is_momentum")]
    high_wr_touching = [s for s in touching_stocks if s.get("high_winrate_setup", {}).get("grade") in ["S+", "A"]]
    return {
        "count": len(touching_stocks),
        "momentum_count": len(momentum_touching),
        "high_winrate_count": len(high_wr_touching),
        "stocks": touching_stocks,
        "all_monitored_count": len(all_stocks)
    }

def _finite_float(val) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _sanitize_json_value(val):
    if val is None or isinstance(val, (bool, str)):
        return val
    if isinstance(val, (int, np.integer)):
        return int(val)
    if isinstance(val, (float, np.floating)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, dict):
        return {k: _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_sanitize_json_value(v) for v in val]
    if isinstance(val, np.ndarray):
        return [_sanitize_json_value(v) for v in val.tolist()]
    return val


def _sanitize_mermaid_text(val) -> str:
    if val is None:
        return ""
    text = str(val)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = text.replace("\\", "/")
    text = text.replace('"', "'")
    text = text.replace("`", "'")
    text = text.replace("|", "/")
    text = text.replace("<", "‹").replace(">", "›")
    text = text.replace("#", " ")
    text = text.replace(";", ",")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _format_price(val) -> str:
    num = _finite_float(val)
    return f"{num:.2f}" if num is not None else "N/A"


def _format_price_with_pct(price_val, pct_val, pct_sign: str) -> str:
    price = _finite_float(price_val)
    if price is None:
        return "N/A"
    pct = _finite_float(pct_val)
    if pct is None:
        return f"{price:.2f} 元"
    return f"{price:.2f} 元 ({pct_sign}{abs(pct):.2f}%)"


def _has_track_levels(setup) -> bool:
    if not isinstance(setup, dict) or not setup:
        return False
    return (
        _finite_float(setup.get("stop_loss")) is not None
        or _finite_float(setup.get("tp1")) is not None
        or _finite_float(setup.get("tp2")) is not None
        or bool(_sanitize_mermaid_text(setup.get("entry_trigger")))
    )


@app.get("/api/stock-analysis-report/{code}")
def get_stock_analysis_report(code: str):
    """
    Generates a structured, zero-latency composite analysis report following tw-stock-analysis.md.
    Returns Tri-factor analysis, Dual Trade Setup (Left POI vs Right Breakout), Mermaid chart, and Risk metrics.
    """
    all_stocks = get_wishlist()
    stock = next((s for s in all_stocks if s["code"] == code), None)
    if not stock:
        raise HTTPException(status_code=404, detail=f"Stock {code} not found in monitored list.")

    # Find the most relevant active OB (Priority: 1d > 60k > 15k > 5k, touching first)
    ob_status = stock.get("ob_status") or {}
    if not isinstance(ob_status, dict):
        ob_status = {}
    active_ob = None
    active_tf = None
    ob_direction = "NEUTRAL"

    for tf in ["1d", "60k", "15k", "5k"]:
        item = ob_status.get(tf) or {}
        if not isinstance(item, dict):
            continue
        bullish_ob = item.get("bullish")
        bearish_ob = item.get("bearish")
        if isinstance(bullish_ob, dict) and bullish_ob.get("is_touching"):
            active_ob = bullish_ob
            active_tf = tf
            ob_direction = "BULLISH"
            break
        elif isinstance(bearish_ob, dict) and bearish_ob.get("is_touching"):
            active_ob = bearish_ob
            active_tf = tf
            ob_direction = "BEARISH"
            break

    # If no active touch, fallback to any available OB by timeframe priority
    if not active_ob:
        for tf in ["1d", "60k", "15k", "5k"]:
            item = ob_status.get(tf) or {}
            if not isinstance(item, dict):
                continue
            bullish_ob = item.get("bullish")
            bearish_ob = item.get("bearish")
            if isinstance(bullish_ob, dict) and bullish_ob:
                active_ob = bullish_ob
                active_tf = tf
                ob_direction = "BULLISH"
                break
            elif isinstance(bearish_ob, dict) and bearish_ob:
                active_ob = bearish_ob
                active_tf = tf
                ob_direction = "BEARISH"
                break

    if not active_ob:
        active_tf = None
        ob_direction = "NEUTRAL"

    name = stock.get("name") or code
    live_p = stock.get("live_price", "N/A")
    live_price_val = _finite_float(live_p) if live_p != "N/A" else None

    chips = stock.get("chips") or {}
    if not isinstance(chips, dict):
        chips = {}

    trade_setup = (active_ob or {}).get("trade_setup") or {}
    if not isinstance(trade_setup, dict):
        trade_setup = {}
    dual_setup = trade_setup.get("dual_setup") or {}
    if not isinstance(dual_setup, dict):
        dual_setup = {}
    if not active_ob:
        dual_setup = {}

    left_setup = dual_setup.get("left") if isinstance(dual_setup.get("left"), dict) else {}
    right_setup = dual_setup.get("right") if isinstance(dual_setup.get("right"), dict) else {}

    has_left = _has_track_levels(left_setup)
    has_right = _has_track_levels(right_setup)

    tf_labels = {"5k": "5分K", "15k": "15分K", "60k": "60分K (1小時)", "1d": "日線 (1D)"}
    tf_str = tf_labels.get(active_tf, "尚無週期") if active_tf else "尚無週期"

    p_str = f"{live_price_val:.2f} 元" if (live_price_val is not None and live_price_val > 0) else "尚無即時報價"

    ob_bottom = _finite_float(active_ob.get("bottom")) if isinstance(active_ob, dict) else None
    ob_top = _finite_float(active_ob.get("top")) if isinstance(active_ob, dict) else None
    has_ob_bounds = ob_bottom is not None and ob_top is not None
    if has_ob_bounds and ob_bottom > ob_top:
        ob_bottom, ob_top = ob_top, ob_bottom

    safe_code = _sanitize_mermaid_text(code) or "N/A"
    safe_name = _sanitize_mermaid_text(name) or safe_code
    safe_p_str = _sanitize_mermaid_text(p_str) or "尚無即時報價"

    mermaid_lines = [
        "flowchart TD",
        f'    P["{safe_code} {safe_name}<br/>現價: {safe_p_str}"]',
    ]
    node_classes = ["    class P rootNode;"]

    if active_ob and has_ob_bounds:
        dir_label = "多頭" if ob_direction == "BULLISH" else ("空頭" if ob_direction == "BEARISH" else "中性")
        touch_label = "觸及中" if active_ob.get("is_touching") else "觀察中"
        safe_tf_str = _sanitize_mermaid_text(tf_str)
        mermaid_lines.append(
            f'    OB["{safe_tf_str} {dir_label} Order Block ({touch_label})<br/>區間: {ob_bottom:.2f} ~ {ob_top:.2f} 元"]'
        )
        mermaid_lines.append("    P --> OB")
        node_classes.append("    class OB obNode;")
        parent_node = "OB"
    else:
        parent_node = "P"

    if ob_direction == "NEUTRAL" or not (has_left or has_right):
        mermaid_lines.append('    NO_SETUP["暫無有效策略點位<br/>建議等待 K 線同步或結構形成後再規劃"]')
        mermaid_lines.append(f"    {parent_node} --> NO_SETUP")
        node_classes.append("    class NO_SETUP neutralNode;")
    else:
        dir_action_label = "做多劇本" if ob_direction == "BULLISH" else "做空劇本"
        mermaid_lines.append(f'    D{{"雙軌策略抉擇 ({dir_action_label})"}}')
        mermaid_lines.append(f"    {parent_node} --> D")
        node_classes.append("    class D decisionNode;")

        if has_left:
            left_title = "【左側限價掛多】" if ob_direction == "BULLISH" else "【左側限價掛空】"
            left_entry_mermaid = _sanitize_mermaid_text(left_setup.get("entry_trigger")) or "N/A"
            left_sl_mermaid = _sanitize_mermaid_text(
                _format_price_with_pct(left_setup.get("stop_loss"), left_setup.get("risk_pct"), "-")
            )
            left_tp1_mermaid = _sanitize_mermaid_text(
                _format_price_with_pct(left_setup.get("tp1"), left_setup.get("tp1_gain_pct"), "+")
            )
            left_tp2_mermaid = _sanitize_mermaid_text(
                _format_price_with_pct(left_setup.get("tp2"), left_setup.get("tp2_gain_pct"), "+")
            )
            mermaid_lines.append(
                f'    D -->|"劇本 A: 左側 POI"| L["{left_title}<br/>進場: {left_entry_mermaid}<br/>SL 停損: {left_sl_mermaid}"]'
            )
            mermaid_lines.append(f'    L_TP1["左側 TP1: {left_tp1_mermaid}<br/>(減碼 50% / 停損移至成本)"]')
            mermaid_lines.append(f'    L_TP2["左側 TP2: {left_tp2_mermaid}<br/>(波段滿足全出)"]')
            mermaid_lines.append("    L --> L_TP1 --> L_TP2")
            node_classes.append("    class L leftNode;")
            node_classes.append("    class L_TP1,L_TP2 tpNode;")
        else:
            mermaid_lines.append('    D -->|"劇本 A: 左側 POI"| L_NA["【左側限價掛單】<br/>暫無有效點位資料"]')
            node_classes.append("    class L_NA neutralNode;")

        if has_right:
            right_title = "【右側結構翻多確認】" if ob_direction == "BULLISH" else "【右側結構跌破確認】"
            right_trigger_mermaid = _sanitize_mermaid_text(right_setup.get("entry_trigger")) or "N/A"
            right_sl_mermaid = _sanitize_mermaid_text(
                _format_price_with_pct(right_setup.get("stop_loss"), right_setup.get("risk_pct"), "-")
            )
            right_tp1_mermaid = _sanitize_mermaid_text(
                _format_price_with_pct(right_setup.get("tp1"), right_setup.get("tp1_gain_pct"), "+")
            )
            right_tp2_mermaid = _sanitize_mermaid_text(
                _format_price_with_pct(right_setup.get("tp2"), right_setup.get("tp2_gain_pct"), "+")
            )
            mermaid_lines.append(
                f'    D -->|"劇本 B: 右側確認"| R["{right_title}<br/>觸發: {right_trigger_mermaid}<br/>SL 停損: {right_sl_mermaid}"]'
            )
            mermaid_lines.append(f'    R_TP1["右側 TP1: {right_tp1_mermaid}<br/>(減碼 50% / 停損移至成本)"]')
            mermaid_lines.append(f'    R_TP2["右側 TP2: {right_tp2_mermaid}<br/>(波段滿足全出)"]')
            mermaid_lines.append("    R --> R_TP1 --> R_TP2")
            node_classes.append("    class R rightNode;")
            node_classes.append("    class R_TP1,R_TP2 tpNode;")
        else:
            mermaid_lines.append('    D -->|"劇本 B: 右側確認"| R_NA["【右側確認進場】<br/>暫無有效點位資料"]')
            node_classes.append("    class R_NA neutralNode;")

    mermaid_lines.extend([
        "    classDef rootNode fill:#162033,stroke:#38bdf8,stroke-width:1.5px,color:#f1f5f9;",
        "    classDef obNode fill:#172554,stroke:#60a5fa,stroke-width:1.5px,color:#e2e8f0;",
        "    classDef decisionNode fill:#1e293b,stroke:#f59e0b,stroke-width:1.5px,color:#fef3c7;",
        "    classDef leftNode fill:#0f2922,stroke:#00e676,stroke-width:1.5px,color:#ecfdf5;",
        "    classDef rightNode fill:#172554,stroke:#38bdf8,stroke-width:1.5px,color:#eff6ff;",
        "    classDef tpNode fill:#111827,stroke:#34d399,stroke-width:1.2px,color:#d1fae5;",
        "    classDef neutralNode fill:#1e293b,stroke:#64748b,stroke-width:1.2px,color:#cbd5e1;",
    ])
    mermaid_lines.extend(node_classes)
    mermaid_code = "\n".join(mermaid_lines)

    # Consistent markdown_report formatting
    left_entry_md = (
        str(left_setup.get("entry_trigger")).strip()
        if has_left and left_setup.get("entry_trigger") is not None and str(left_setup.get("entry_trigger")).strip()
        else "N/A"
    )
    left_sl_md = _format_price_with_pct(left_setup.get("stop_loss"), left_setup.get("risk_pct"), "-") if has_left else "N/A"
    left_tp1_md = _format_price_with_pct(left_setup.get("tp1"), left_setup.get("tp1_gain_pct"), "+") if has_left else "N/A"
    left_tp2_md = _format_price_with_pct(left_setup.get("tp2"), left_setup.get("tp2_gain_pct"), "+") if has_left else "N/A"
    left_sl_tbl = _format_price(left_setup.get("stop_loss")) if has_left else "N/A"
    left_tp1_tbl = _format_price(left_setup.get("tp1")) if has_left else "N/A"
    left_tp2_tbl = _format_price(left_setup.get("tp2")) if has_left else "N/A"

    right_trigger_md = (
        str(right_setup.get("entry_trigger")).strip()
        if has_right and right_setup.get("entry_trigger") is not None and str(right_setup.get("entry_trigger")).strip()
        else "N/A"
    )
    right_sl_md = _format_price_with_pct(right_setup.get("stop_loss"), right_setup.get("risk_pct"), "-") if has_right else "N/A"
    right_tp1_md = _format_price_with_pct(right_setup.get("tp1"), right_setup.get("tp1_gain_pct"), "+") if has_right else "N/A"
    right_tp2_md = _format_price_with_pct(right_setup.get("tp2"), right_setup.get("tp2_gain_pct"), "+") if has_right else "N/A"
    right_sl_tbl = _format_price(right_setup.get("stop_loss")) if has_right else "N/A"
    right_tp1_tbl = _format_price(right_setup.get("tp1")) if has_right else "N/A"
    right_tp2_tbl = _format_price(right_setup.get("tp2")) if has_right else "N/A"

    if ob_direction == "NEUTRAL" or not active_ob:
        smc_summary = "尚無有效 Order Block 結構，建議等待 K 線同步或結構形成後再規劃。"
    else:
        dir_text = "多頭" if ob_direction == "BULLISH" else "空頭"
        touch_text = "觸及中" if active_ob.get("is_touching") else "觀察中"
        zone_text = "關鍵折價反應區" if ob_direction == "BULLISH" else "關鍵溢價壓力區"
        if has_ob_bounds:
            smc_summary = (
                f"{tf_str} 關鍵 {dir_text} Order Block {touch_text}。"
                f"結構區間落於 **{ob_bottom:.2f} ~ {ob_top:.2f} 元**，目前價格處於{zone_text}。"
            )
        else:
            smc_summary = f"{tf_str} 關鍵 {dir_text} Order Block {touch_text}。結構區間暫無有效數值（N/A）。"

    if ob_direction == "BULLISH":
        right_plan_heading = "右側結構翻多確認"
        right_trigger_hint = "（需配合盤中量能放大或 15M 線實體收過）"
        left_trait = "最佳盈虧比、不追高"
    elif ob_direction == "BEARISH":
        right_plan_heading = "右側結構跌破確認"
        right_trigger_hint = "（需配合盤中量能放大或 15M 線實體跌破）"
        left_trait = "最佳盈虧比、不追空"
    else:
        right_plan_heading = "右側結構確認"
        right_trigger_hint = ""
        left_trait = "最佳盈虧比、限價佈局"

    f_net_val = _finite_float(chips.get("foreign_net_5d"))
    t_net_val = _finite_float(chips.get("trust_net_5d"))
    rev_yoy_val = _finite_float(chips.get("revenue_yoy"))
    pe_val = _finite_float(chips.get("pe_ratio"))
    dy_val = _finite_float(chips.get("dividend_yield"))
    pb_val = _finite_float(chips.get("pb_ratio"))
    rev_month = chips.get("revenue_month")
    chips_date = chips.get("chips_date")

    f_net_str = f"{int(round(f_net_val)):+,} 張" if f_net_val is not None else "N/A"
    t_net_str = f"{int(round(t_net_val)):+,} 張" if t_net_val is not None else "N/A"
    rev_yoy_str = f"{rev_yoy_val:+.2f}%" if rev_yoy_val is not None else "N/A"
    rev_month_label = f" ({rev_month} 月營收)" if rev_month else ""
    pe_str = f"{pe_val:.2f} 倍" if pe_val is not None else "N/A"
    dy_str = f"{dy_val:.2f}%" if dy_val is not None else "N/A"
    chips_date_label = f" (截至 {chips_date})" if chips_date else ""

    markdown_report = f"""# {code} {name} 複合式波段交易計畫

> **分析規範依據**：遵照 `tw-stock-analysis.md` 三維複合標準（SMC 結構 ＋ 法人籌碼 ＋ 基本面營收），結合雙軌進場執行計畫。

---

### 一、 三維複合分析現況
* **SMC 價格結構**：{smc_summary}
* **法人籌碼動態**：{chips.get('chip_tag', '📊 無籌碼數據')}{chips_date_label}，外資近 5 日買賣超 **{f_net_str}**，投信近 5 日買賣超 **{t_net_str}**。
* **基本面與估值**：{chips.get('fund_tag', '📊 無財報數據')}{rev_month_label}，營收 YoY **{rev_yoy_str}**，本益比 **{pe_str}**，殖利率 **{dy_str}**。

---

### 二、 雙軌進場計畫 (Dual Execution)
* **【劇本 A：左側 POI 限價掛單】（追求極佳損益比）**
  * **進場條件**：{left_entry_md}
  * **風控停損 (SL)**：{left_sl_md}
  * **目標一 (TP1)**：{left_tp1_md}（達標平倉 50%，停損上調至成本）
  * **目標二 (TP2)**：{left_tp2_md}（波段滿足出清）
  * **預期損益比 (R:R)**：1:2 / 1:3
* **【劇本 B：{right_plan_heading}】（追求資金週轉效率）**
  * **觸發進場**：{right_trigger_md}{right_trigger_hint}
  * **風控停損 (SL)**：{right_sl_md}
  * **目標一 (TP1)**：{right_tp1_md}
  * **目標二 (TP2)**：{right_tp2_md}

---

### 三、 綜合風控評估矩陣
| 執行劇本 | 進場條件 | 硬停損 SL | 目標 TP1 (1:2) | 目標 TP2 (1:3) | 策略特質 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **劇本 A (左側)** | {left_entry_md} | {left_sl_tbl} | {left_tp1_tbl} | {left_tp2_tbl} | {left_trait} |
| **劇本 B (右側)** | {right_trigger_md} | {right_sl_tbl} | {right_tp1_tbl} | {right_tp2_tbl} | 確認動能、勝率優先 |
"""

    safe_live_price = live_price_val if live_price_val is not None else "N/A"
    change_rate_val = _finite_float(stock.get("change_rate"))
    change_price_val = _finite_float(stock.get("change_price"))
    sanitized_chips = _sanitize_json_value(chips)
    sanitized_dual_setup = _sanitize_json_value(dual_setup)

    return {
        "code": code,
        "name": name,
        "live_price": safe_live_price,
        "change_rate": change_rate_val if change_rate_val is not None else 0.0,
        "change_price": change_price_val if change_price_val is not None else 0.0,
        "active_tf": active_tf,
        "ob_direction": ob_direction,
        "chips": sanitized_chips,
        "fundamentals": {
            "revenue_yoy": rev_yoy_val,
            "pe_ratio": pe_val,
            "dividend_yield": dy_val,
            "pb_ratio": pb_val,
            "revenue_month": _sanitize_json_value(rev_month),
            "fund_tag": chips.get("fund_tag", "") if isinstance(chips.get("fund_tag"), str) else "",
            "data_source": _sanitize_json_value(chips.get("data_source"))
        },
        "dual_setup": sanitized_dual_setup,
        "mermaid_chart": mermaid_code,
        "markdown_report": markdown_report
    }

@app.post("/api/chips-fundamentals/refresh")
def refresh_chips_fundamentals_endpoint():
    """Manually refreshes real TWSE/TPEX fundamentals and institutional chips for all wishlist stocks."""
    result = chip_fundamental_fetcher.refresh_all_chips_fundamentals()
    if not result.get("success"):
        raise HTTPException(status_code=409 if "執行中" in result.get("message", "") else 500, detail=result.get("message", "更新失敗"))
    return result

@app.post("/api/wishlist")
def add_stock(req: WishlistRequest, background_tasks: BackgroundTasks):
    """Adds a stock to the wish list and triggers background sync."""
    code = req.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="Stock code cannot be empty.")

    active_source = dsd.get_active_source()
    is_online = hasattr(app.state, 'api') and app.state.api is not None

    if active_source == "shioaji":
        if not is_online:
            raise HTTPException(status_code=503, detail="Shioaji API is not logged in. Operation unavailable.")

        api = app.state.api
        # 1. Lookup stock contract in Shioaji
        try:
            contract = api.Contracts.Stocks[code]
            if not contract:
                raise HTTPException(status_code=400, detail=f"Stock code {code} does not exist in Taiwan market.")
        except Exception as e:
            logger.error(f"Error checking stock code {code}: {e}")
            raise HTTPException(status_code=400, detail=f"Stock code {code} lookup failed. Invalid code.")

        # 2. Add stock to Database wishlist
        stock_name = contract.name or "Unknown"
        success = dsd.add_to_wish_list(code, stock_name)
        if not success:
             raise HTTPException(status_code=500, detail="Failed to write stock to database wish_list.")

        # 3. Trigger initial sync in the background
        dsd.sync_tracker.set_status(code, "pending")
        background_tasks.add_task(dsd.sync_to_latest, api, code)
        return {"message": f"Successfully added {code} ({stock_name}) to wish list. Background sync initiated."}

    else:
        # Yahoo mode - check yfinance ticker availability
        import yfinance as yf
        import time
        tickers_to_try = [f"{code}.TW", f"{code}.TWO"]
        selected_ticker = None
        stock_name = f"Yahoo {code}"
        
        for ticker in tickers_to_try:
            try:
                df_test = yf.download(tickers=ticker, period="1d", progress=False)
                if df_test is not None and not df_test.empty:
                    selected_ticker = ticker
                    break
            except Exception:
                pass
            time.sleep(0.5)

        if not selected_ticker:
            raise HTTPException(status_code=400, detail=f"Stock code {code} not found on Yahoo Finance (.TW or .TWO)")

        # Add to wish list
        success = dsd.add_to_wish_list(code, stock_name)
        if not success:
             raise HTTPException(status_code=500, detail="Failed to write stock to database wish_list.")

        # Trigger sync
        dsd.sync_tracker.set_status(code, "pending")
        background_tasks.add_task(dsd.sync_to_latest, None, code)
        return {"message": f"Successfully added {code} ({stock_name}) to wish list. Background sync initiated."}


@app.delete("/api/wishlist/{code}")
def delete_stock(code: str):
    """Removes a stock from the wish list and deletes its K-line history."""
    success = dsd.remove_from_wish_list(code, delete_data=True)
    if not success:
        raise HTTPException(status_code=500, detail=f"Failed to delete {code} from database.")
    dsd.sync_tracker.remove(code)
    return {"message": f"Successfully removed stock {code} and cleared its historical data."}

@app.post("/api/wishlist/exclude/{code}")
def exclude_wishlist_stock(code: str, req: ExcludeWishlistRequest = None):
    """Moves a stock from wish list to excluded list without deleting K-line data."""
    reason = req.reason.strip() if req and req.reason else ""
    success = dsd.add_to_excluded_list(code, reason=reason)
    if not success:
        raise HTTPException(status_code=500, detail=f"Failed to exclude {code}.")
    dsd.sync_tracker.remove(code)
    return {"message": f"已成功將 {code} 移至排除追蹤清單（歷史 K 線數據已完整保留）"}

@app.get("/api/excluded_list")
def get_excluded_list():
    """Gets all stocks in the excluded list."""
    return dsd.get_excluded_list()

@app.post("/api/excluded_list")
def add_excluded_stock(req: ExcludeStockRequest):
    """Manually adds a stock to the excluded list."""
    code = req.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="Stock code cannot be empty.")
    
    name = req.name.strip()
    if not name:
        api = getattr(app.state, 'api', None)
        if api:
            try:
                contract = api.Contracts.Stocks[code]
                if contract and contract.name:
                    name = contract.name
            except Exception:
                pass
    
    success = dsd.add_to_excluded_list(code, name, req.reason.strip())
    if not success:
        raise HTTPException(status_code=500, detail=f"Failed to add {code} to excluded list.")
    
    dsd.sync_tracker.remove(code)
    return {"message": f"已成功將 {code} ({name or '個股'}) 加入排除追蹤清單"}

@app.delete("/api/excluded_list/{code}")
def delete_excluded_stock(code: str):
    """Removes a stock from the excluded list (un-exclude)."""
    success = dsd.remove_from_excluded_list(code)
    if not success:
        raise HTTPException(status_code=500, detail=f"Failed to remove {code} from excluded list.")
    return {"message": f"已成功將 {code} 從排除追蹤清單中移除"}

@app.post("/api/excluded_list/restore/{code}")
def restore_excluded_stock(code: str, background_tasks: BackgroundTasks):
    """Restores a stock from excluded list back to wish list."""
    success = dsd.restore_from_excluded_list(code)
    if not success:
        raise HTTPException(status_code=500, detail=f"Failed to restore {code} to wish list.")
    
    active_source = dsd.get_active_source()
    api = getattr(app.state, 'api', None) if active_source == "shioaji" else None
    dsd.sync_tracker.set_status(code, "pending")
    background_tasks.add_task(dsd.sync_to_latest, api, code)
    
    return {"message": f"已成功將 {code} 恢復至股票追蹤清單，並啟動背景更新"}

@app.post("/api/sync")
def trigger_all_sync(background_tasks: BackgroundTasks):
    """Manually triggers background sync for all stocks in the wish list."""
    active_source = dsd.get_active_source()
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    
    if active_source == "shioaji" and not is_online:
        raise HTTPException(status_code=503, detail="Shioaji API is not logged in.")
        
    api = getattr(app.state, 'api', None)
    background_tasks.add_task(sm.sync_all_wish_stocks, api)
    return {"message": "Manual sync triggered in the background for all active stocks."}

@app.post("/api/sync/{code}")
def trigger_single_stock_sync(code: str):
    """Synchronously triggers sync for a single stock code from the active data source and updates SMC OBs."""
    active_source = dsd.get_active_source()
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    
    if active_source == "shioaji" and not is_online:
        raise HTTPException(status_code=503, detail="Shioaji API 未登入，無法同步資料。")
        
    api = getattr(app.state, 'api', None) if active_source == "shioaji" else None
    
    try:
        stats = dsd.sync_to_latest(api, code)
        status_info = dsd.sync_tracker.get_status(code)
        if status_info.get("status") == "failed":
            raise HTTPException(status_code=500, detail=status_info.get("error", "同步失敗"))
        
        # 重新計算並更新該檔股票的 SMC Order Blocks 快取
        try:
            smc_detector.update_stock_order_blocks(code)
        except Exception as e:
            logger.warning(f"Failed to update SMC OB for {code} after sync: {e}")
            
        return {
            "success": True,
            "code": code,
            "message": f"股票 {code} K 線數據已成功同步至最新！",
            "stats": stats
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error syncing single stock {code}: {e}")
        raise HTTPException(status_code=500, detail=f"同步股票 {code} 時發生錯誤: {str(e)}")


@app.get("/api/settings/yahoo")
def get_yahoo_settings():
    """Gets current Yahoo Import Settings (max price, limit)."""
    return {
        "max_price": YAHOO_IMPORT_MAX_PRICE,
        "limit": YAHOO_IMPORT_LIMIT
    }

@app.post("/api/settings/yahoo")
def update_yahoo_settings(req: YahooSettingsRequest):
    """Updates Yahoo Import Settings in memory and persists them to .env."""
    global YAHOO_IMPORT_MAX_PRICE, YAHOO_IMPORT_LIMIT
    if req.max_price <= 0 or req.limit <= 0:
        raise HTTPException(status_code=400, detail="價格與數量限制必須大於 0")
    
    try:
        update_env_file("YAHOO_IMPORT_MAX_PRICE", str(req.max_price))
        update_env_file("YAHOO_IMPORT_LIMIT", str(req.limit))
        
        YAHOO_IMPORT_MAX_PRICE = req.max_price
        YAHOO_IMPORT_LIMIT = req.limit
        
        return {"message": "設定儲存成功，已寫入 .env 檔案"}
    except Exception as e:
        logger.error(f"Failed to update settings: {e}")
        raise HTTPException(status_code=500, detail=f"儲存設定失敗: {str(e)}")

@app.post("/api/import_yahoo")
def import_yahoo_stock(background_tasks: BackgroundTasks):
    """匯入 Yahoo 成交量排行前 YAHOO_IMPORT_LIMIT 且股價 <= YAHOO_IMPORT_MAX_PRICE 的股票"""
    active_source = dsd.get_active_source()
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    
    if active_source == "shioaji" and not is_online:
        raise HTTPException(status_code=503, detail="Shioaji API is not logged in. Operation unavailable.")
        
    api = getattr(app.state, 'api', None)
    
    try:
        url = "https://tw.stock.yahoo.com/rank/volume"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        r = requests.get(url, headers=headers, timeout=10)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        
        rows = soup.select('li div[class*="table-row"]')
        
        wish_stocks = dsd.get_wish_list()
        existing_codes = {s['code'] for s in wish_stocks}
        excluded_stocks = dsd.get_excluded_list()
        excluded_codes = {s['code'] for s in excluded_stocks}
        
        added_count = 0
        imported_stocks = []
        
        for row in rows[:YAHOO_IMPORT_LIMIT]:
            try:
                # 尋找連結與代碼
                link = row.select_one('a[href*="/quote/"]')
                if not link:
                    continue
                
                href = str(link["href"])
                parts = href.split("/quote/")
                if len(parts) < 2:
                    continue
                
                code_with_market = parts[1].split("?")[0].split("#")[0]
                if "." in code_with_market:
                    code_raw = code_with_market.split(".")[0]
                else:
                    code_raw = code_with_market

                # 若在排除名單中則直接跳過
                if code_raw in excluded_codes:
                    logger.info(f"Skipping excluded stock: {code_raw}")
                    continue
                
                # 尋找名稱
                name_div = row.select_one('div[class*="Lh(20px)"]')
                if name_div:
                    stock_name = name_div.get_text(strip=True)
                else:
                    stock_name = link.get_text(strip=True)
                    if code_raw in stock_name:
                        stock_name = stock_name.replace(code_raw, "")
                
                # 尋找價格 Price
                cells = row.find_all("div", recursive=False)
                price = None
                found_link_cell = False
                for cell in cells:
                    if link in cell.find_all("a"):
                        found_link_cell = True
                        continue
                    
                    if found_link_cell:
                        txt = cell.get_text(strip=True).replace(",", "")
                        try:
                            val = float(txt)
                            price = val
                            break
                        except ValueError:
                            continue
                
                if price is not None and price <= YAHOO_IMPORT_MAX_PRICE:
                    if code_raw not in existing_codes:
                        if active_source == "shioaji":
                            # 驗證該股票在 Shioaji 中是否存在合約
                            try:
                                contract = api.Contracts.Stocks[code_raw]
                                if contract:
                                    real_name = contract.name or stock_name
                                    success = dsd.add_to_wish_list(code_raw, real_name)
                                    if success:
                                        # 觸發背景同步
                                        dsd.sync_tracker.set_status(code_raw, "pending")
                                        background_tasks.add_task(dsd.sync_to_latest, api, code_raw)
                                        
                                        imported_stocks.append(f"{real_name}({code_raw})")
                                        added_count += 1
                                        existing_codes.add(code_raw)
                            except Exception as e:
                                logger.error(f"Failed to verify stock {code_raw} via Shioaji: {e}")
                        else:
                            # Yahoo mode - 直接加入並背景同步
                            # 因是在 Yahoo 熱門榜，必定存在，不另外做慢速的 yfinance 請求
                            success = dsd.add_to_wish_list(code_raw, stock_name)
                            if success:
                                dsd.sync_tracker.set_status(code_raw, "pending")
                                background_tasks.add_task(dsd.sync_to_latest, None, code_raw)
                                
                                imported_stocks.append(f"{stock_name}({code_raw})")
                                added_count += 1
                                existing_codes.add(code_raw)
            except Exception as e:
                logger.error(f"Error processing Yahoo stock row: {e}")
                continue
                
        return {
            "success": True,
            "message": f"成功匯入 {added_count} 檔股價 <= {YAHOO_IMPORT_MAX_PRICE} 的熱門股: {', '.join(imported_stocks)}" if added_count > 0 else f"抓取排行前 {YAHOO_IMPORT_LIMIT} 檔，但沒有新增任何股票 (可能均已在清單中，或股價均高於 {YAHOO_IMPORT_MAX_PRICE} 元)",
            "imported": imported_stocks
        }
    except Exception as e:
        logger.error(f"Failed to import Yahoo stocks: {e}")
        raise HTTPException(status_code=500, detail=f"匯入 Yahoo 股票失敗: {str(e)}")

@app.get("/api/kbars/{code}")
def get_kbars(code: str, timeframe: str = "1k", limit: int = 500):
    """Gets historical K-bars for a specific stock and timeframe, sorted chronologically."""
    allowed_timeframes = ["1k", "5k", "15k", "30k", "60k", "1d"]
    tf = timeframe.lower()
    if tf not in allowed_timeframes:
        raise HTTPException(status_code=400, detail=f"Invalid timeframe: {timeframe}. Allowed: {allowed_timeframes}")
        
    table_name = f"stock{tf}"
    conn = dsd.get_db_connection()
    try:
        # Use nested query to select the LATEST N bars and sort them ASC for lightweight-charts
        query = f"""
            SELECT ts as time, open, high, low, close, volume
            FROM (
                SELECT ts, open, high, low, close, volume
                FROM {table_name}
                WHERE code = ?
                ORDER BY ts DESC
                LIMIT ?
            )
            ORDER BY ts ASC
        """
        rows = conn.execute(query, (code, limit)).fetchall()
        kbars = [dict(row) for row in rows]
        
        # Format date for lightweight-charts:
        # If daily '1d', keep YYYY-MM-DD or Unix timestamp.
        # Otherwise, keep ISO string or Unix timestamp.
        # Lightweight charts accepts ISO strings for datetime.
        return {
            "success": True,
            "code": code,
            "timeframe": tf,
            "kbars": kbars
        }
    except Exception as e:
        logger.error(f"Failed to query kbars for {code} ({tf}): {e}")
        raise HTTPException(status_code=500, detail="Database query failed.")
    finally:
        conn.close()

@app.get("/api/kbars/multi/{code}")
def get_multi_kbars(
    code: str,
    limit: int = 1000,
    anchor_time: str = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Gets historical K-bars for multiple timeframes (5k, 15k, 60k, 1d) in one call, optionally centered at anchor_time or spanning start_date..end_date."""
    timeframes = ["5k", "15k", "60k", "1d"]
    conn = dsd.get_db_connection()
    result = {}

    limit_before = int(limit * 0.8)
    limit_after = limit - limit_before

    range_start_dt = None
    range_end_dt = None
    if start_date and end_date:
        try:
            s_dt = pd.to_datetime(start_date)
            e_dt = pd.to_datetime(end_date)
            if pd.notna(s_dt) and pd.notna(e_dt) and s_dt <= e_dt:
                range_start_dt = s_dt
                range_end_dt = e_dt
        except Exception:
            range_start_dt = None
            range_end_dt = None

    range_cfg = {
        "15k": (45, 6000),
        "60k": (90, 2500),
        "1d": (180, 1500),
    }

    try:
        for tf in timeframes:
            table_name = f"stock{tf}"
            if range_start_dt is not None and range_end_dt is not None and tf in range_cfg:
                warmup_days, max_rows = range_cfg[tf]
                start_buf_str = (range_start_dt - pd.Timedelta(days=warmup_days)).strftime("%Y-%m-%d")
                end_buf_str = (range_end_dt + pd.Timedelta(days=10)).strftime("%Y-%m-%d") + " 23:59:59"
                query_range = f"""
                    SELECT ts as time, open, high, low, close, volume
                    FROM {table_name}
                    WHERE code = ? AND ts >= ? AND ts <= ?
                    ORDER BY ts ASC
                    LIMIT ?
                """
                rows = conn.execute(query_range, (code, start_buf_str, end_buf_str, max_rows)).fetchall()
            elif anchor_time:
                # 取得 anchor_time 之前的數據 (時間 DESC，需反轉為 ASC)
                query_before = f"""
                    SELECT ts as time, open, high, low, close, volume
                    FROM {table_name}
                    WHERE code = ? AND ts <= ?
                    ORDER BY ts DESC
                    LIMIT ?
                """
                rows_before = conn.execute(query_before, (code, anchor_time, limit_before)).fetchall()
                rows_before = list(reversed(rows_before))
                
                # 取得 anchor_time 之後的數據 (時間 ASC)
                query_after = f"""
                    SELECT ts as time, open, high, low, close, volume
                    FROM {table_name}
                    WHERE code = ? AND ts > ?
                    ORDER BY ts ASC
                    LIMIT ?
                """
                rows_after = conn.execute(query_after, (code, anchor_time, limit_after)).fetchall()
                
                rows = rows_before + rows_after
            elif range_end_dt is not None:
                end_buf_str = (range_end_dt + pd.Timedelta(days=10)).strftime("%Y-%m-%d") + " 23:59:59"
                query = f"""
                    SELECT ts as time, open, high, low, close, volume
                    FROM (
                        SELECT ts, open, high, low, close, volume
                        FROM {table_name}
                        WHERE code = ? AND ts <= ?
                        ORDER BY ts DESC
                        LIMIT ?
                    )
                    ORDER BY ts ASC
                """
                rows = conn.execute(query, (code, end_buf_str, limit)).fetchall()
            else:
                query = f"""
                    SELECT ts as time, open, high, low, close, volume
                    FROM (
                        SELECT ts, open, high, low, close, volume
                        FROM {table_name}
                        WHERE code = ?
                        ORDER BY ts DESC
                        LIMIT ?
                    )
                    ORDER BY ts ASC
                """
                rows = conn.execute(query, (code, limit)).fetchall()
                
            result[tf] = [dict(row) for row in rows]
            
        # 計算各週期的標準 SMC Order Blocks 與進場/停損/停利雙軌交易計畫
        obs_result = {}
        trade_setups = {}
        ob_status_for_hw = {}
        latest_price = None

        for tf in ["5k", "15k", "60k", "1d"]:
            bars = result.get(tf, [])
            if bars:
                latest_price = float(bars[-1]["close"])
                break

        for tf in timeframes:
            kbars = result.get(tf, [])
            if len(kbars) >= 10:
                df_tf = pd.DataFrame(kbars)
                if 'time' in df_tf.columns and 'ts' not in df_tf.columns:
                    df_tf['ts'] = df_tf['time']
                ob_data = smc_detector.detect_order_blocks(df_tf, timeframe=tf)
                bull_ob = ob_data.get("bullish_ob")
                bear_ob = ob_data.get("bearish_ob")
                obs_result[tf] = {
                    "bullish": bull_ob,
                    "bearish": bear_ob
                }

                tf_close = float(kbars[-1]["close"])
                bull_touch = bool(bull_ob and bull_ob["bottom"] <= tf_close <= bull_ob["top"])
                bear_touch = bool(bear_ob and bear_ob["bottom"] <= tf_close <= bear_ob["top"])

                ob_status_for_hw[tf] = {
                    "bullish": {**bull_ob, "is_touching": bull_touch} if bull_ob else None,
                    "bearish": {**bear_ob, "is_touching": bear_touch} if bear_ob else None,
                }

                # 挑選本週期主要 OB：觸及優先 > 多頭優先（或距離現價較近）
                chosen_type = None
                chosen_ob = None
                if bull_touch:
                    chosen_type, chosen_ob = "BULLISH", bull_ob
                elif bear_touch:
                    chosen_type, chosen_ob = "BEARISH", bear_ob
                elif bull_ob and bear_ob:
                    bull_mid = (bull_ob["top"] + bull_ob["bottom"]) / 2.0
                    bear_mid = (bear_ob["top"] + bear_ob["bottom"]) / 2.0
                    if abs(tf_close - bull_mid) <= abs(tf_close - bear_mid) * 1.2:
                        chosen_type, chosen_ob = "BULLISH", bull_ob
                    else:
                        chosen_type, chosen_ob = "BEARISH", bear_ob
                elif bull_ob:
                    chosen_type, chosen_ob = "BULLISH", bull_ob
                elif bear_ob:
                    chosen_type, chosen_ob = "BEARISH", bear_ob

                if chosen_ob and chosen_type:
                    setup = smc_detector.calculate_trade_setup(
                        chosen_type, chosen_ob["top"], chosen_ob["bottom"]
                    )
                    if setup:
                        setup["ob_type"] = chosen_type
                        setup["is_touching"] = bull_touch if chosen_type == "BULLISH" else bear_touch
                        trade_setups[tf] = setup
                    else:
                        trade_setups[tf] = None
                else:
                    trade_setups[tf] = None
            else:
                obs_result[tf] = {"bullish": None, "bearish": None}
                trade_setups[tf] = None

        # 計算 S+/A 級高勝率共振計畫
        high_winrate_setup = smc_detector.calculate_high_winrate_confluence(
            conn, code, latest_price, ob_status_for_hw
        )
            
        return {
            "success": True,
            "code": code,
            "data": result,
            "obs": obs_result,
            "trade_setups": trade_setups,
            "high_winrate_setup": high_winrate_setup
        }
    except Exception as e:
        logger.error(f"Failed to query multi kbars for {code} with anchor_time={anchor_time}: {e}")
        raise HTTPException(status_code=500, detail="Database query failed.")
    finally:
        conn.close()

@app.post("/api/reaggregate/{code}")
def api_reaggregate_stock(code: str, background_tasks: BackgroundTasks):
    """Re-aggregates 5k/15k/30k/60k/1d from existing stock1k data in SQLite."""
    target = None if code.lower() == "all" else code
    background_tasks.add_task(dsd.reaggregate_all_from_1k, target)
    return {
        "success": True,
        "message": f"Re-aggregation started in background for {target or 'all stocks'}"
    }

@app.get("/chart/{code}", response_class=HTMLResponse)
async def get_chart_page(code: str):
    """Serves the multi-timeframe chart page."""
    html_file = frontend_path / "chart.html"
    logger.info(f"DEBUG: Serving chart page for {code} from absolute path: {html_file.resolve().absolute()}")
    if html_file.exists():
        return html_file.read_text(encoding="utf-8")
    return "<h1>chart.html not found. Place it in frontend/chart.html</h1>"

@app.get("/backtest", response_class=HTMLResponse)
async def get_backtest_page():
    """Serves the SMC Backtest page."""
    html_file = frontend_path / "backtest.html"
    if html_file.exists():
        return html_file.read_text(encoding="utf-8")
    return "<h1>backtest.html not found. Place it in frontend/backtest.html</h1>"

@app.get("/api/stock/{code}")
def get_stock_info(code: str):
    """Gets stock code and name (from Shioaji contract or Database wish_list fallback)."""
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    name = "Unknown"
    
    if is_online:
        try:
            contract = app.state.api.Contracts.Stocks[code]
            if contract:
                return {"code": code, "name": contract.name or "Unknown"}
        except Exception:
            pass
            
    try:
        conn = dsd.get_db_connection()
        row = conn.execute("SELECT name FROM wish_list WHERE code = ?", (code,)).fetchone()
        if row:
            name = row['name']
    except Exception:
        pass
    finally:
        conn.close()
        
@app.post("/api/backtest")
def run_backtest_endpoint(req: BacktestRequest):
    """Runs the SMC backtest, automatically syncing historical data if incomplete."""
    
    # 檢查並補齊本地 SQLite 的歷史 K 線數據
    conn = dsd.get_db_connection()
    row = None
    try:
        row = conn.execute("SELECT MIN(ts) as min_ts, MAX(ts) as max_ts FROM stock1d WHERE code = ?", (req.code,)).fetchone()
    except Exception as e:
        logger.error(f"Error querying stock1d min/max for backtest: {e}")
    finally:
        conn.close()

    # 檢查 Shioaji 在線狀態以決定是否能下載，且只在 active_source 為 shioaji 時才自動補齊
    active_source = dsd.get_active_source()
    is_online = hasattr(app.state, 'api') and app.state.api is not None
    
    if is_online and active_source == "shioaji":
        api = app.state.api
        try:
            # 我們需要回測起點往前推 3 天，確保 5分K 有足夠歷史資料計算 PDL (前一日最低點)
            start_dt_sync = (pd.to_datetime(req.start_date) - pd.Timedelta(days=3)).strftime('%Y-%m-%d')
            end_dt_sync = req.end_date
            
            need_download = False
            if not row or not row['min_ts'] or not row['max_ts']:
                need_download = True
            else:
                db_min = pd.to_datetime(row['min_ts']).strftime('%Y-%m-%d')
                db_max = pd.to_datetime(row['max_ts']).strftime('%Y-%m-%d')
                if start_dt_sync < db_min or end_dt_sync > db_max:
                    need_download = True
                    
            if need_download:
                contract = api.Contracts.Stocks[req.code]
                if not contract:
                    raise HTTPException(status_code=400, detail=f"Stock code {req.code} not found in Shioaji Contracts.")
                
                logger.info(f"Backtest data incomplete for {req.code}. Syncing from Shioaji: {start_dt_sync} to {end_dt_sync}...")
                dsd.download_stock_kbars(api, contract, start_dt_sync, end_dt_sync)
        except Exception as e:
            logger.error(f"Failed to automatically sync backtest data: {e}")
            # 即使失敗，後面還是會嘗試使用本地已有資料進行回測

            
    # 執行回測
    try:
        result = backtester.run_backtest(
            code=req.code,
            start_date=req.start_date,
            end_date=req.end_date,
            initial_balance=req.initial_balance,
            risk_pct=req.risk_pct,
            rr_ratio=req.rr_ratio,
            htf_window=req.htf_window,
            entry_mode=req.entry_mode,
            sl_buffer_pct=req.sl_buffer_pct,
            fee_discount=req.fee_discount,
            enable_short=req.enable_short,
            holding_mode=req.holding_mode,
            htf_timeframe=req.htf_timeframe,
            ltf_timeframe=req.ltf_timeframe,
            strategy_name=req.strategy_name,
            breakeven_rr=req.breakeven_rr
        )
        if not result.get("success", False):
            raise HTTPException(status_code=400, detail=result.get("error", "回測執行失敗"))
        return result
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Backtest execution failed: {e}")
        raise HTTPException(status_code=500, detail=f"回測執行錯誤: {str(e)}")


@app.post("/api/ob-radar/backtest")
def run_ob_radar_backtest_endpoint(req: OBRadarBacktestRequest):
    """Runs dedicated OB Live Radar backtest for a single stock."""
    if not req.code or not req.code.strip():
        raise HTTPException(status_code=400, detail="請選擇要回測的股票代碼。")
    try:
        result = ob_radar_backtester.run_ob_radar_backtest(
            code=req.code.strip(),
            start_date=req.start_date,
            end_date=req.end_date,
            strategy_mode=req.strategy_mode,
            ob_timeframe=req.ob_timeframe,
            grade_filter=req.grade_filter,
            pa_filter=req.pa_filter,
            use_momentum_filter=req.use_momentum_filter,
            exit_mode=req.exit_mode,
            tp1_rr=req.tp1_rr,
            tp2_rr=req.tp2_rr,
            breakeven_rr=req.breakeven_rr,
            sl_atr_mult=req.sl_atr_mult,
            direction=req.direction,
            holding_mode=req.holding_mode,
            max_hold_days=req.max_hold_days,
            initial_balance=req.initial_balance,
            risk_pct=req.risk_pct,
            fee_discount=req.fee_discount,
        )
        if not result.get("success", False):
            raise HTTPException(status_code=400, detail=result.get("error", "回測執行失敗"))
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"OB Radar single backtest failed: {e}")
        raise HTTPException(status_code=500, detail=f"OB 雷達回測執行錯誤: {str(e)}")


@app.post("/api/ob-radar/backtest/batch")
def run_ob_radar_batch_backtest_endpoint(req: OBRadarBacktestRequest):
    """Runs dedicated OB Live Radar batch backtest across all wishlist stocks."""
    try:
        result = ob_radar_backtester.run_ob_radar_batch_backtest(
            codes=req.codes,
            start_date=req.start_date,
            end_date=req.end_date,
            strategy_mode=req.strategy_mode,
            ob_timeframe=req.ob_timeframe,
            grade_filter=req.grade_filter,
            pa_filter=req.pa_filter,
            use_momentum_filter=req.use_momentum_filter,
            exit_mode=req.exit_mode,
            tp1_rr=req.tp1_rr,
            tp2_rr=req.tp2_rr,
            breakeven_rr=req.breakeven_rr,
            sl_atr_mult=req.sl_atr_mult,
            direction=req.direction,
            holding_mode=req.holding_mode,
            max_hold_days=req.max_hold_days,
            initial_balance=req.initial_balance,
            risk_pct=req.risk_pct,
            fee_discount=req.fee_discount,
        )
        if not result.get("success", False):
            raise HTTPException(status_code=400, detail=result.get("error", "批次掃描失敗"))
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"OB Radar batch backtest failed: {e}")
        raise HTTPException(status_code=500, detail=f"OB 雷達批次掃描錯誤: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, reload=True)
