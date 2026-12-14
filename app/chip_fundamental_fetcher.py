import logging
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List, Tuple

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

_refresh_lock = threading.Lock()
_is_refreshing = False
_last_refresh_attempt = 0.0


def _parse_float(val: Any) -> Optional[float]:
    """Safely parses a numeric string (handling commas, dashes, empty strings) to float or None."""
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s in ("-", "--", "N/A", "nan", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_int(val: Any) -> int:
    """Safely parses an integer string (handling commas) to int, defaulting to 0."""
    f = _parse_float(val)
    return int(round(f)) if f is not None else 0


def _roc_ym_to_ad(roc_ym: str) -> Optional[str]:
    """Converts ROC year-month like '11511' to '2026/11'."""
    s = str(roc_ym or "").strip()
    if len(s) >= 5 and s.isdigit():
        roc_year = int(s[:-2])
        month = int(s[-2:])
        if 1 <= month <= 12:
            return f"{roc_year + 1911}/{month:02d}"
    return None


def init_chips_table(conn: sqlite3.Connection):
    """Ensures the stock_chips_fundamentals cache table exists with all required columns."""
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS stock_chips_fundamentals (
            code TEXT PRIMARY KEY,
            foreign_net_5d INTEGER DEFAULT NULL,
            foreign_streak INTEGER DEFAULT NULL,
            trust_net_5d INTEGER DEFAULT NULL,
            chip_tag TEXT DEFAULT '',
            revenue_yoy REAL DEFAULT NULL,
            eps_q3 REAL DEFAULT NULL,
            pe_ratio REAL DEFAULT NULL,
            dividend_yield REAL DEFAULT NULL,
            pb_ratio REAL DEFAULT NULL,
            revenue_month TEXT DEFAULT NULL,
            chips_date TEXT DEFAULT NULL,
            fund_tag TEXT DEFAULT '',
            data_source TEXT DEFAULT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Migrate legacy tables by adding missing columns
    existing_cols = {
        row[1] for row in cursor.execute("PRAGMA table_info(stock_chips_fundamentals)").fetchall()
    }
    migrations = [
        ("dividend_yield", "REAL DEFAULT NULL"),
        ("pb_ratio", "REAL DEFAULT NULL"),
        ("revenue_month", "TEXT DEFAULT NULL"),
        ("chips_date", "TEXT DEFAULT NULL"),
        ("data_source", "TEXT DEFAULT NULL"),
    ]
    for col_name, col_def in migrations:
        if col_name not in existing_cols:
            try:
                cursor.execute(f"ALTER TABLE stock_chips_fundamentals ADD COLUMN {col_name} {col_def}")
            except Exception as e:
                logger.warning(f"Migration skipped for {col_name}: {e}")

    # Purge legacy mock rows that have no data_source
    try:
        cursor.execute("DELETE FROM stock_chips_fundamentals WHERE data_source IS NULL")
    except Exception:
        pass

    conn.commit()


def _fetch_twse_tpex_valuation() -> Dict[str, Dict[str, Optional[float]]]:
    """Fetches PE ratio, Dividend Yield, and PB ratio for all TWSE & TPEX stocks."""
    result: Dict[str, Dict[str, Optional[float]]] = {}

    # 1. TWSE BWIBBU_ALL
    try:
        r = requests.get(
            "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL",
            headers=_HEADERS,
            timeout=15,
            verify=False,
        )
        if r.status_code == 200:
            for item in r.json():
                code = str(item.get("Code", "")).strip()
                if not code:
                    continue
                pe = _parse_float(item.get("PEratio"))
                dy = _parse_float(item.get("DividendYield"))
                pb = _parse_float(item.get("PBratio"))
                result[code] = {
                    "pe_ratio": round(pe, 2) if pe is not None and pe > 0 else None,
                    "dividend_yield": round(dy, 2) if dy is not None and dy >= 0 else None,
                    "pb_ratio": round(pb, 2) if pb is not None and pb > 0 else None,
                }
            logger.info(f"Fetched TWSE valuation for {len(result)} stocks.")
    except Exception as e:
        logger.error(f"Error fetching TWSE BWIBBU_ALL: {e}")

    # 2. TPEX peratio analysis
    try:
        r = requests.get(
            "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis",
            headers=_HEADERS,
            timeout=15,
            verify=False,
        )
        if r.status_code == 200:
            tpex_cnt = 0
            for item in r.json():
                code = str(item.get("SecuritiesCompanyCode", "")).strip()
                if not code:
                    continue
                pe = _parse_float(item.get("PriceEarningRatio"))
                dy = _parse_float(item.get("YieldRatio"))
                pb = _parse_float(item.get("PriceBookRatio"))
                result[code] = {
                    "pe_ratio": round(pe, 2) if pe is not None and pe > 0 else None,
                    "dividend_yield": round(dy, 2) if dy is not None and dy >= 0 else None,
                    "pb_ratio": round(pb, 2) if pb is not None and pb > 0 else None,
                }
                tpex_cnt += 1
            logger.info(f"Fetched TPEX valuation for {tpex_cnt} stocks.")
    except Exception as e:
        logger.error(f"Error fetching TPEX valuation: {e}")

    return result


def _fetch_twse_tpex_revenue() -> Dict[str, Dict[str, Any]]:
    """Fetches latest monthly revenue YoY (%) and reporting month for all TWSE & TPEX stocks."""
    result: Dict[str, Dict[str, Any]] = {}

    endpoints = [
        ("TWSE", "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"),
        ("TPEX", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"),
    ]

    for market, url in endpoints:
        try:
            r = requests.get(url, headers=_HEADERS, timeout=15, verify=False)
            if r.status_code == 200:
                cnt = 0
                for item in r.json():
                    code = str(item.get("公司代號", "")).strip()
                    if not code:
                        continue
                    yoy = _parse_float(item.get("營業收入-去年同月增減(%)"))
                    rev_ym = _roc_ym_to_ad(item.get("資料年月", ""))
                    result[code] = {
                        "revenue_yoy": round(yoy, 2) if yoy is not None else None,
                        "revenue_month": rev_ym,
                    }
                    cnt += 1
                logger.info(f"Fetched {market} monthly revenue for {cnt} stocks.")
        except Exception as e:
            logger.error(f"Error fetching {market} monthly revenue: {e}")

    return result


def _fetch_twse_tpex_chips(lookback_trading_days: int = 8) -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """
    Fetches daily institutional investor net buy/sell (in lots = shares/1000)
    for the most recent trading days from TWSE (T86) and TPEX.
    Computes 5-day foreign net, 5-day trust net, and consecutive foreign buy/sell streak.
    """
    # Per-code list of (foreign_net_shares, trust_net_shares) ordered from newest to oldest
    twse_history: Dict[str, List[Tuple[int, int]]] = {}
    tpex_history: Dict[str, List[Tuple[int, int]]] = {}

    twse_days_collected = 0
    tpex_days_collected = 0
    latest_date_str: Optional[str] = None

    today = datetime.now()
    for offset in range(0, 20):
        if twse_days_collected >= lookback_trading_days and tpex_days_collected >= lookback_trading_days:
            break

        dt = today - timedelta(days=offset)
        # Skip weekends
        if dt.weekday() >= 5:
            continue

        date_twse = dt.strftime("%Y%m%d")
        date_tpex = dt.strftime("%Y/%m/%d")
        date_iso = dt.strftime("%Y-%m-%d")

        # 1. TWSE T86
        if twse_days_collected < lookback_trading_days:
            try:
                url = f"https://www.twse.com.tw/rwd/zh/fund/T86?date={date_twse}&selectType=ALLBUT0999&response=json"
                r = requests.get(url, headers=_HEADERS, timeout=12, verify=False)
                if r.status_code == 200:
                    j = r.json()
                    if j.get("stat") == "OK" and j.get("data"):
                        for row in j["data"]:
                            if len(row) < 11:
                                continue
                            code = str(row[0]).strip()
                            f_net = _parse_int(row[4]) + _parse_int(row[7])
                            t_net = _parse_int(row[10])
                            twse_history.setdefault(code, []).append((f_net, t_net))
                        twse_days_collected += 1
                        if latest_date_str is None:
                            latest_date_str = date_iso
            except Exception as e:
                logger.warning(f"TWSE T86 fetch failed for {date_twse}: {e}")

        # 2. TPEX dailyTrade
        if tpex_days_collected < lookback_trading_days:
            try:
                url = f"https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={date_tpex}&response=json"
                r = requests.get(url, headers=_HEADERS, timeout=12, verify=False)
                if r.status_code == 200:
                    j = r.json()
                    tables = j.get("tables") or []
                    if tables and tables[0].get("data"):
                        for row in tables[0]["data"]:
                            if len(row) < 14:
                                continue
                            code = str(row[0]).strip()
                            # Index 10: 外資及陸資合計買賣超股數, Index 13: 投信買賣超股數
                            f_net = _parse_int(row[10])
                            t_net = _parse_int(row[13])
                            tpex_history.setdefault(code, []).append((f_net, t_net))
                        tpex_days_collected += 1
                        if latest_date_str is None:
                            latest_date_str = date_iso
            except Exception as e:
                logger.warning(f"TPEX dailyTrade fetch failed for {date_tpex}: {e}")

        # Polite brief pause to avoid rate-limiting
        time.sleep(0.2)

    combined_history = {**tpex_history, **twse_history}
    chips_map: Dict[str, Dict[str, Any]] = {}

    for code, daily_list in combined_history.items():
        if not daily_list:
            continue
        last_5 = daily_list[:5]
        foreign_net_5d = int(round(sum(x[0] for x in last_5) / 1000.0))
        trust_net_5d = int(round(sum(x[1] for x in last_5) / 1000.0))

        # Calculate consecutive foreign buy/sell streak from the most recent day
        streak = 0
        first_val = daily_list[0][0]
        if first_val > 0:
            for f_val, _ in daily_list:
                if f_val > 0:
                    streak += 1
                else:
                    break
        elif first_val < 0:
            for f_val, _ in daily_list:
                if f_val < 0:
                    streak -= 1
                else:
                    break

        chips_map[code] = {
            "foreign_net_5d": foreign_net_5d,
            "foreign_streak": streak,
            "trust_net_5d": trust_net_5d,
        }

    logger.info(
        f"Computed chips for {len(chips_map)} stocks "
        f"(TWSE {twse_days_collected}d, TPEX {tpex_days_collected}d, latest={latest_date_str})."
    )
    return chips_map, latest_date_str


def _fetch_yfinance_fallback(code: str) -> Dict[str, Any]:
    """Fallback to yfinance for a single stock if TWSE/TPEX has no valuation/revenue data."""
    if code.startswith("00"):
        return {}
    try:
        import yfinance as yf
        for suffix in (".TW", ".TWO"):
            ticker = yf.Ticker(f"{code}{suffix}")
            info = ticker.info or {}
            if info and (info.get("trailingPE") or info.get("revenueGrowth") is not None):
                pe = _parse_float(info.get("trailingPE"))
                rev_g = _parse_float(info.get("revenueGrowth"))
                dy = _parse_float(info.get("dividendYield"))
                pb = _parse_float(info.get("priceToBook"))
                eps = _parse_float(info.get("trailingEps"))
                return {
                    "pe_ratio": round(pe, 2) if pe is not None and pe > 0 else None,
                    "revenue_yoy": round(rev_g * 100.0, 2) if rev_g is not None else None,
                    "dividend_yield": round(dy * 100.0, 2) if dy is not None and dy < 1 else (round(dy, 2) if dy is not None else None),
                    "pb_ratio": round(pb, 2) if pb is not None and pb > 0 else None,
                    "eps_q3": round(eps, 2) if eps is not None else None,
                }
    except Exception as e:
        logger.debug(f"yfinance fallback failed for {code}: {e}")
    return {}


def _build_chip_tag(
    foreign_net_5d: Optional[int],
    foreign_streak: Optional[int],
    trust_net_5d: Optional[int],
) -> str:
    """Generates an objective institutional chip tag from real figures."""
    if foreign_net_5d is None and foreign_streak is None:
        return "📊 無籌碼數據"
    streak = foreign_streak or 0
    f_net = foreign_net_5d or 0
    t_net = trust_net_5d or 0

    if streak >= 3:
        return f"🔥 外資連{streak}買"
    if streak <= -3:
        return f"⚠️ 外資連{abs(streak)}賣"
    if t_net >= 500:
        return "🟢 投信積極買超"
    if f_net >= 1000:
        return "🟢 外資買超"
    if f_net <= -1000:
        return "🔻 外資賣超"
    return "⚖️ 法人中性"


def _build_fund_tag(
    code: str,
    revenue_yoy: Optional[float],
    pe_ratio: Optional[float],
    dividend_yield: Optional[float],
) -> str:
    """Generates an objective quantitative fundamental tag without fabricated narratives."""
    if code.startswith("00") and revenue_yoy is None and pe_ratio is None:
        return "📌 ETF / 無財報"

    if revenue_yoy is None and pe_ratio is None and dividend_yield is None:
        return "📊 無財報數據"

    if revenue_yoy is not None and revenue_yoy >= 20.0 and pe_ratio is not None and 0 < pe_ratio <= 15.0:
        return "💎 低本益比高成長"
    if revenue_yoy is not None and revenue_yoy >= 20.0:
        return "🚀 營收高成長"
    if pe_ratio is not None and 0 < pe_ratio <= 12.0:
        return "💎 低本益比"
    if dividend_yield is not None and dividend_yield >= 5.0:
        return "💰 高殖利率"
    if revenue_yoy is not None and revenue_yoy <= -10.0:
        return "⚠️ 營收衰退"
    if revenue_yoy is not None and revenue_yoy > 0:
        return "📈 營收穩健成長"
    if pe_ratio is not None or dividend_yield is not None:
        return "📊 估值穩定"
    return "📊 無財報數據"


def refresh_all_chips_fundamentals(target_codes: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Batch-fetches real TWSE/TPEX valuation, monthly revenue, and institutional chips,
    then updates the SQLite cache for all wishlist stocks (or specified target_codes).
    """
    global _is_refreshing, _last_refresh_attempt
    with _refresh_lock:
        if _is_refreshing:
            return {"success": False, "message": "已有更新任務正在執行中"}
        _is_refreshing = True
        _last_refresh_attempt = time.time()

    try:
        import download_stock_data as dsd

        conn = dsd.get_db_connection()
        init_chips_table(conn)

        if target_codes:
            codes = list(dict.fromkeys(str(c).strip() for c in target_codes if c))
        else:
            wish_list = dsd.get_wish_list()
            codes = [str(s["code"]).strip() for s in wish_list if s.get("code")]

        if not codes:
            conn.close()
            return {"success": True, "updated": 0, "message": "無追蹤股票需要更新"}

        logger.info(f"Starting batch real-data refresh for {len(codes)} stocks...")
        val_map = _fetch_twse_tpex_valuation()
        rev_map = _fetch_twse_tpex_revenue()
        chips_map, latest_chips_date = _fetch_twse_tpex_chips(lookback_trading_days=8)

        cursor = conn.cursor()
        updated_count = 0

        for code in codes:
            val = val_map.get(code, {})
            rev = rev_map.get(code, {})
            chp = chips_map.get(code, {})

            pe_ratio = val.get("pe_ratio")
            dividend_yield = val.get("dividend_yield")
            pb_ratio = val.get("pb_ratio")
            revenue_yoy = rev.get("revenue_yoy")
            revenue_month = rev.get("revenue_month")
            eps_q3 = None

            foreign_net_5d = chp.get("foreign_net_5d")
            foreign_streak = chp.get("foreign_streak")
            trust_net_5d = chp.get("trust_net_5d")

            source_parts = []
            if val or rev or chp:
                source_parts.append("TWSE/TPEX")

            # Use yfinance fallback only if official API returned neither PE nor Revenue (and not an ETF)
            if pe_ratio is None and revenue_yoy is None and not code.startswith("00"):
                yf_data = _fetch_yfinance_fallback(code)
                if yf_data:
                    pe_ratio = yf_data.get("pe_ratio")
                    revenue_yoy = yf_data.get("revenue_yoy")
                    if dividend_yield is None:
                        dividend_yield = yf_data.get("dividend_yield")
                    if pb_ratio is None:
                        pb_ratio = yf_data.get("pb_ratio")
                    eps_q3 = yf_data.get("eps_q3")
                    source_parts.append("yfinance")

            data_source = "+".join(source_parts) if source_parts else "none"
            chip_tag = _build_chip_tag(foreign_net_5d, foreign_streak, trust_net_5d)
            fund_tag = _build_fund_tag(code, revenue_yoy, pe_ratio, dividend_yield)

            cursor.execute(
                """
                INSERT INTO stock_chips_fundamentals (
                    code, foreign_net_5d, foreign_streak, trust_net_5d, chip_tag,
                    revenue_yoy, eps_q3, pe_ratio, dividend_yield, pb_ratio,
                    revenue_month, chips_date, fund_tag, data_source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(code) DO UPDATE SET
                    foreign_net_5d = excluded.foreign_net_5d,
                    foreign_streak = excluded.foreign_streak,
                    trust_net_5d = excluded.trust_net_5d,
                    chip_tag = excluded.chip_tag,
                    revenue_yoy = excluded.revenue_yoy,
                    eps_q3 = excluded.eps_q3,
                    pe_ratio = excluded.pe_ratio,
                    dividend_yield = excluded.dividend_yield,
                    pb_ratio = excluded.pb_ratio,
                    revenue_month = excluded.revenue_month,
                    chips_date = excluded.chips_date,
                    fund_tag = excluded.fund_tag,
                    data_source = excluded.data_source,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    code,
                    foreign_net_5d,
                    foreign_streak,
                    trust_net_5d,
                    chip_tag,
                    revenue_yoy,
                    eps_q3,
                    pe_ratio,
                    dividend_yield,
                    pb_ratio,
                    revenue_month,
                    latest_chips_date,
                    fund_tag,
                    data_source,
                ),
            )
            updated_count += 1

        conn.commit()
        conn.close()
        logger.info(f"Batch real-data refresh complete: updated {updated_count} stocks.")
        return {
            "success": True,
            "updated": updated_count,
            "chips_date": latest_chips_date,
            "message": f"已更新 {updated_count} 檔標的之真實基本面與法人籌碼",
        }
    except Exception as e:
        logger.error(f"Batch chips/fundamentals refresh error: {e}")
        return {"success": False, "updated": 0, "message": f"更新失敗: {e}"}
    finally:
        with _refresh_lock:
            _is_refreshing = False


def trigger_background_refresh(target_codes: Optional[List[str]] = None):
    """Triggers a non-blocking background refresh if one is not already running or recently attempted."""
    global _last_refresh_attempt
    with _refresh_lock:
        if _is_refreshing:
            return
        # Avoid hammering APIs repeatedly if a refresh was attempted within the last 5 minutes
        if time.time() - _last_refresh_attempt < 300:
            return

    t = threading.Thread(
        target=refresh_all_chips_fundamentals,
        kwargs={"target_codes": target_codes},
        daemon=True,
    )
    t.start()


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "foreign_net_5d": row["foreign_net_5d"],
        "foreign_streak": row["foreign_streak"],
        "trust_net_5d": row["trust_net_5d"],
        "chip_tag": row["chip_tag"] or "📊 無籌碼數據",
        "revenue_yoy": row["revenue_yoy"],
        "eps_q3": row["eps_q3"],
        "pe_ratio": row["pe_ratio"],
        "dividend_yield": row["dividend_yield"],
        "pb_ratio": row["pb_ratio"],
        "revenue_month": row["revenue_month"],
        "chips_date": row["chips_date"],
        "fund_tag": row["fund_tag"] or "📊 無財報數據",
        "data_source": row["data_source"],
    }


def get_chips_and_fundamentals(conn: sqlite3.Connection, code: str) -> Dict[str, Any]:
    """
    Retrieves cached real institutional chips & fundamental data for a given stock code.
    Never blocks the UI or fabricates fake numbers: if missing or stale (>12h),
    triggers an async background batch refresh and returns cached or empty N/A data.
    """
    init_chips_table(conn)
    cursor = conn.cursor()
    row = cursor.execute(
        "SELECT * FROM stock_chips_fundamentals WHERE code = ?", (code,)
    ).fetchone()

    needs_refresh = True
    if row and row["data_source"]:
        try:
            updated_dt = (
                datetime.fromisoformat(row["updated_at"])
                if isinstance(row["updated_at"], str)
                else None
            )
            if updated_dt and (datetime.now() - updated_dt).total_seconds() < 43200:
                needs_refresh = False
        except Exception:
            pass

    if row and row["data_source"]:
        if needs_refresh:
            trigger_background_refresh()
        return _row_to_dict(row)

    # Not in cache yet: trigger async background batch refresh and return N/A placeholder
    trigger_background_refresh()
    return {
        "foreign_net_5d": None,
        "foreign_streak": None,
        "trust_net_5d": None,
        "chip_tag": "⏳ 同步中...",
        "revenue_yoy": None,
        "eps_q3": None,
        "pe_ratio": None,
        "dividend_yield": None,
        "pb_ratio": None,
        "revenue_month": None,
        "chips_date": None,
        "fund_tag": "⏳ 同步中...",
        "data_source": None,
    }
