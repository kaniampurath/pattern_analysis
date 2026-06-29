# testv4_utils.py
# ------------------------------------------------------------
# Pattern TradingView Detector v4
# Default data source: Local MySQL database
# Optional data source: EODHD API
#
# Run:
#   pip install streamlit pandas numpy requests plotly mysql-connector-python
#   streamlit run testv4.py
#
# Optional EODHD env:
#   PowerShell: $env:EODHD_API_KEY="your_key"
#   Bash: export EODHD_API_KEY="your_key"
# ------------------------------------------------------------

import os
import re
import requests
from io import StringIO
import numpy as np
import pandas as pd
import streamlit as st
import plotly.graph_objects as go

from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
from plotly.subplots import make_subplots


def load_local_env(env_path: str = ".env") -> None:
    """Load simple KEY=VALUE pairs without requiring python-dotenv."""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


load_local_env()


EODHD_API_KEY = os.getenv("EODHD_API_KEY", "")
DEFAULT_START_DATE = "2024-01-01"
DEFAULT_REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

DEFAULT_DB = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "tradeuser"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "myts"),
    "port": int(os.getenv("DB_PORT", "3307")),
    "table": os.getenv("DB_TABLE", "rs_daily"),
    "symbol_col": os.getenv("DB_SYMBOL_COL", "stock_symbol"),
    "date_col": os.getenv("DB_DATE_COL", "sdate"),
}

MEGA_CAP_US = [
    "NVDA.US", "AAPL.US", "MSFT.US", "GOOGL.US", "AMZN.US",
    "META.US", "AVGO.US", "TSLA.US", "BRK-B.US", "LLY.US",
    "JPM.US", "V.US", "MA.US", "COST.US", "WMT.US",
]

TRADINGVIEW_LARGE_CAP_US = [
    "NVDA.US", "AAPL.US", "GOOG.US", "MSFT.US", "AMZN.US",
    "AVGO.US", "TSLA.US", "META.US", "MU.US", "LLY.US",
    "BRK-A.US", "WMT.US", "JPM.US", "AMD.US", "INTC.US",
    "V.US", "JNJ.US", "XOM.US", "AMAT.US", "LRCX.US",
    "CAT.US", "CSCO.US", "ABBV.US", "MA.US", "ORCL.US",
    "COST.US", "BAC.US", "UNH.US", "GE.US", "KO.US",
    "HD.US", "PG.US", "CVX.US", "MS.US", "KLAC.US",
    "MRK.US", "NFLX.US", "SNDK.US", "GS.US", "PM.US",
    "GEV.US", "PLTR.US", "TXN.US", "DELL.US", "WFC.US",
    "IBM.US", "RTX.US", "PANW.US", "C.US", "LIN.US",
    "MRVL.US", "AXP.US", "WDC.US", "STX.US", "APH.US",
    "QCOM.US", "ANET.US", "TMUS.US", "VZ.US", "AMGN.US",
    "PEP.US", "MCD.US", "TMO.US", "GLW.US", "ADI.US",
    "NEE.US", "CRWD.US", "TJX.US", "DIS.US", "BA.US",
    "DE.US", "ABT.US", "WELL.US", "APP.US", "UNP.US",
    "GILD.US", "T.US", "SCHW.US", "BLK.US", "ETN.US",
    "UBER.US", "IBKR.US", "SHOP.US", "HON.US", "ISRG.US",
    "SCCO.US", "BX.US", "BKNG.US", "DHR.US", "PFE.US",
    "PLD.US", "CVS.US", "CB.US", "PGR.US", "CRM.US",
    "COP.US", "SYK.US", "COF.US", "LOW.US",
]

SUPPORTED_INTERVALS = {
    "Daily": "1d",
    "1 Hour": "1h",
    "5 Minute": "5m",
}

# Local database schema for rs_daily. Change only this mapping if the table changes.
DB_SCHEMA = {
    "table": "rs_daily",
    "symbol": "stock_symbol",
    "date": "sdate",
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "adj_close": "adj_close",
    "volume": "volume",
    "rs": "rs_val",
    "rs_3m": "rs_val_3m",
    "mci": "mci",
    "sector": "sector",
    "industry": "industry",
    "ma50": "ma50",
    "avg_volume_50": "avg_volume_50",
}


@dataclass
class PatternSignal:
    symbol: str
    timeframe: str
    pattern_name: str
    direction: str
    detector: str
    lifecycle: str
    start_idx: int
    end_idx: int
    pivot_idx: int
    breakout_idx: int
    entry_price: float
    stop_price: float
    target_price: float
    confidence: float
    quality_score: float
    volume_score: float
    trend_score: float
    matrix_score: float
    expected_r: float
    notes: str = ""


# ============================================================
# Data source helpers
# ============================================================

def require_eodhd_api_key() -> str:
    if not EODHD_API_KEY:
        raise RuntimeError("Missing EODHD_API_KEY environment variable. Select Local MySQL Database or set EODHD_API_KEY.")
    return EODHD_API_KEY


def sanitize_identifier(identifier: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier or ""):
        raise ValueError(f"Unsafe SQL identifier: {identifier!r}")
    return identifier


def get_mysql_connection(host: str, user: str, password: str, database: str, port: int):
    try:
        import mysql.connector
    except ModuleNotFoundError as exc:
        raise RuntimeError("Missing MySQL driver. Install it with: pip install mysql-connector-python") from exc

    return mysql.connector.connect(
        host=host,
        user=user,
        password=password,
        database=database,
        autocommit=False,
        port=int(port),
    )


def get_redis_client(redis_url: str = DEFAULT_REDIS_URL, raise_on_error: bool = False):
    try:
        import redis
        client = redis.Redis.from_url(redis_url, decode_responses=True)
        client.ping()
        return client
    except Exception as exc:
        if raise_on_error:
            raise RuntimeError(f"Redis unavailable at {redis_url}: {exc}") from exc
        return None


def indicator_cache_key(symbol: str, timeframe: str, start_date: str, end_date: str) -> str:
    safe_symbol = symbol.replace(":", "_").replace("|", "_").upper()
    return f"pattern:v4:indicators:{safe_symbol}:{timeframe}:{start_date}:{end_date}"


def cache_indicator_frame(redis_client, key: str, df: pd.DataFrame, ttl_seconds: int = 86400) -> bool:
    if redis_client is None or df is None or df.empty:
        return False
    payload = df.to_json(orient="table", date_format="iso")
    redis_client.set(key, payload, ex=ttl_seconds)
    return True


def load_cached_indicator_frame(redis_client, key: str) -> Optional[pd.DataFrame]:
    if redis_client is None:
        return None
    payload = redis_client.get(key)
    if not payload:
        return None
    df = pd.read_json(StringIO(payload), orient="table")
    if "datetime" in df.columns:
        df["datetime"] = pd.to_datetime(df["datetime"])
    return df


def fetch_latest_backend_run(host: str, user: str, password: str, database: str, port: int) -> Dict:
    conn = get_mysql_connection(host, user, password, database, port)
    try:
        query = """
            SELECT run_id, started_at, completed_at, source, start_date, end_date,
                   universe_count, signals, patterns, status, output_dir
            FROM pattern_backend_runs
            ORDER BY completed_at DESC, started_at DESC
            LIMIT 1
        """
        rows = pd.read_sql(query, conn)
        return rows.iloc[0].to_dict() if not rows.empty else {}
    except Exception:
        return {}
    finally:
        conn.close()


def fetch_backend_symbol_performance(host: str, user: str, password: str, database: str, port: int, run_id: str = "") -> pd.DataFrame:
    conn = get_mysql_connection(host, user, password, database, port)
    try:
        if run_id:
            return pd.read_sql("SELECT * FROM pattern_symbol_performance WHERE run_id=%s ORDER BY expectancy_R DESC, trades DESC", conn, params=(run_id,))
        latest = fetch_latest_backend_run(host, user, password, database, port)
        if not latest:
            return pd.DataFrame()
        return pd.read_sql("SELECT * FROM pattern_symbol_performance WHERE run_id=%s ORDER BY expectancy_R DESC, trades DESC", conn, params=(latest["run_id"],))
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


def fetch_backend_pattern_performance(host: str, user: str, password: str, database: str, port: int, run_id: str = "") -> pd.DataFrame:
    conn = get_mysql_connection(host, user, password, database, port)
    try:
        if run_id:
            return pd.read_sql("SELECT * FROM pattern_overall_performance WHERE run_id=%s ORDER BY expectancy_R DESC, trades DESC", conn, params=(run_id,))
        latest = fetch_latest_backend_run(host, user, password, database, port)
        if not latest:
            return pd.DataFrame()
        return pd.read_sql("SELECT * FROM pattern_overall_performance WHERE run_id=%s ORDER BY expectancy_R DESC, trades DESC", conn, params=(latest["run_id"],))
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


def fetch_backend_symbol_trades(host: str, user: str, password: str, database: str, port: int, symbol: str, run_id: str = "") -> pd.DataFrame:
    conn = get_mysql_connection(host, user, password, database, port)
    try:
        latest_run_id = run_id
        if not latest_run_id:
            latest = fetch_latest_backend_run(host, user, password, database, port)
            latest_run_id = latest.get("run_id", "")
        if not latest_run_id:
            return pd.DataFrame()
        query = """
            SELECT symbol, signal_date, pattern, direction, risk_model, bt_outcome,
                   bt_exit_rule, bt_R, bt_return_pct, bt_bars, confidence,
                   minervini, entry_price, stop_price, target_price
            FROM pattern_signal_trade_log
            WHERE run_id=%s AND symbol=%s
            ORDER BY signal_date DESC
        """
        return pd.read_sql(query, conn, params=(latest_run_id, symbol))
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


def test_mysql_connection(host: str, user: str, password: str, database: str, port: int, table: str) -> Dict:
    table = sanitize_identifier(table)
    conn = get_mysql_connection(host, user, password, database, port)
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT 1 AS ok")
        cur.fetchone()
        symbol_col = sanitize_identifier(DEFAULT_DB.get("symbol_col", DB_SCHEMA["symbol"]))
        date_col = sanitize_identifier(DEFAULT_DB.get("date_col", DB_SCHEMA["date"]))
        cur.execute(f"SELECT COUNT(DISTINCT `{symbol_col}`) AS symbol_count, COUNT(*) AS bar_count, MAX(`{date_col}`) AS latest_bar FROM `{table}`")
        info = cur.fetchone() or {}
        cur.close()
        return {
            "connected": True,
            "symbol_count": int(info.get("symbol_count") or 0),
            "bar_count": int(info.get("bar_count") or 0),
            "latest_bar": info.get("latest_bar"),
        }
    finally:
        conn.close()


def fetch_ohlcv_from_mysql(
    host: str,
    user: str,
    password: str,
    database: str,
    port: int,
    table: str,
    symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    table = sanitize_identifier(table or DB_SCHEMA["table"])
    symbol_col = sanitize_identifier(DEFAULT_DB.get("symbol_col", DB_SCHEMA["symbol"]))
    date_col = sanitize_identifier(DEFAULT_DB.get("date_col", DB_SCHEMA["date"]))

    # Support both DB symbols like NVDA and API-style symbols like NVDA.US.
    base_symbol = symbol.split(".")[0] if "." in symbol else symbol

    conn = get_mysql_connection(host, user, password, database, port)
    try:
        query = f"""
            SELECT
                `{date_col}` AS datetime,
                `{symbol_col}` AS source_symbol,
                `open`,
                `high`,
                `low`,
                `close`,
                `adj_close`,
                `volume`,
                `rs_val`,
                `rs_val_3m`,
                `mci`,
                `sector`,
                `industry`,
                `ma50`,
                `avg_volume_50`
            FROM `{table}`
            WHERE `{symbol_col}` IN (%s, %s)
              AND `{date_col}` >= %s
              AND `{date_col}` <= %s
            ORDER BY `{date_col}` ASC
        """
        df = pd.read_sql(query, conn, params=(symbol, base_symbol, start_date, end_date))
    finally:
        conn.close()

    if df.empty:
        raise RuntimeError(f"No OHLCV rows found in rs_daily for {symbol} / {base_symbol} between {start_date} and {end_date}.")

    df["datetime"] = pd.to_datetime(df["datetime"])
    return clean_ohlcv(df)


def clean_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy().sort_values("datetime").reset_index(drop=True)

    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            raise RuntimeError(f"Missing column: {col}")
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # rs_daily has adj_close. Use it to create split-adjusted OHLC for pattern detection.
    # This avoids distorted historical charts after splits while preserving volume and metadata.
    if "adj_close" in df.columns:
        df["adj_close"] = pd.to_numeric(df["adj_close"], errors="coerce")
        factor = df["adj_close"] / df["close"].replace(0, np.nan)
        factor = factor.replace([np.inf, -np.inf], np.nan).fillna(1.0)
        df["raw_close"] = df["close"]
        for price_col in ["open", "high", "low", "close"]:
            df[price_col] = df[price_col] * factor

    # Optional database fields used by filters/scoring when present.
    for optional_col in ["rs_val", "rs_val_3m", "mci", "ma50", "avg_volume_50"]:
        if optional_col in df.columns:
            df[optional_col] = pd.to_numeric(df[optional_col], errors="coerce")

    df = df.dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0)
    return df.reset_index(drop=True)


def fetch_eodhd_daily(symbol: str, start_date: str) -> pd.DataFrame:
    url = f"https://eodhd.com/api/eod/{symbol}"
    params = {"api_token": require_eodhd_api_key(), "fmt": "json", "from": start_date, "period": "d"}
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list) or not data:
        raise RuntimeError(f"No daily data returned for {symbol}.")
    df = pd.DataFrame(data).rename(columns={"date": "datetime"})
    df["datetime"] = pd.to_datetime(df["datetime"])
    return clean_ohlcv(df)


def fetch_eodhd_intraday(symbol: str, interval: str, start_date: str) -> pd.DataFrame:
    start_ts = int(pd.Timestamp(start_date, tz="UTC").timestamp())
    end_ts = int(pd.Timestamp.utcnow().timestamp())
    url = f"https://eodhd.com/api/intraday/{symbol}"
    params = {"api_token": require_eodhd_api_key(), "fmt": "json", "interval": interval, "from": start_ts, "to": end_ts}
    response = requests.get(url, params=params, timeout=60)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list) or not data:
        raise RuntimeError(f"No intraday data returned for {symbol} interval={interval}.")
    df = pd.DataFrame(data)
    if "datetime" not in df.columns:
        if "timestamp" in df.columns:
            df["datetime"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
        else:
            raise RuntimeError("EODHD response missing datetime/timestamp.")
    df["datetime"] = pd.to_datetime(df["datetime"])
    return clean_ohlcv(df)


@st.cache_data(ttl=900, show_spinner=False)
def fetch_eodhd_market_data(symbol: str, timeframe_label: str, start_date: str) -> pd.DataFrame:
    interval = SUPPORTED_INTERVALS[timeframe_label]
    if interval == "1d":
        return fetch_eodhd_daily(symbol, start_date)
    return fetch_eodhd_intraday(symbol, interval, start_date)


# ============================================================
# Indicators and features
# ============================================================

def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length, min_periods=length).mean()


def atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(length).mean()


def rsi(series: pd.Series, length: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(length).mean()
    loss = (-delta.clip(upper=0)).rolling(length).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def adx(df: pd.DataFrame, length: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0.0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0.0)
    tr = atr(df, 1)
    atr_smooth = tr.rolling(length).mean()
    plus_di = 100 * plus_dm.rolling(length).mean() / atr_smooth.replace(0, np.nan)
    minus_di = 100 * minus_dm.rolling(length).mean() / atr_smooth.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.rolling(length).mean()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ema20"] = ema(df["close"], 20)
    df["ema50"] = ema(df["close"], 50)
    df["ema200"] = ema(df["close"], 200)
    df["sma50"] = sma(df["close"], 50)
    df["sma150"] = sma(df["close"], 150)
    df["sma200"] = sma(df["close"], 200)
    df["sma200_20ago"] = df["sma200"].shift(20)
    df["high_52w"] = df["high"].rolling(252, min_periods=126).max()
    df["low_52w"] = df["low"].rolling(252, min_periods=126).min()
    df["atr14"] = atr(df, 14)
    df["atr_pct"] = df["atr14"] / df["close"] * 100
    df["rsi14"] = rsi(df["close"], 14)
    df["adx14"] = adx(df, 14)
    df["vol_ma20"] = df["volume"].rolling(20).mean()

    # Reuse DB-provided 50-day average volume if present and valid.
    if "avg_volume_50" in df.columns:
        df["vol_ma50_db"] = pd.to_numeric(df["avg_volume_50"], errors="coerce")
    else:
        df["vol_ma50_db"] = np.nan

    df["vol_ratio"] = df["volume"] / df["vol_ma20"].replace(0, np.nan)
    df["vol_ratio_50"] = df["volume"] / df["vol_ma50_db"].replace(0, np.nan)
    df["vol_ratio_50"] = df["vol_ratio_50"].fillna(df["vol_ratio"])

    if "ma50" in df.columns:
        df["ma50_db"] = pd.to_numeric(df["ma50"], errors="coerce")
    else:
        df["ma50_db"] = np.nan

    return df


def minervini_template_at(df: pd.DataFrame, idx: int) -> Dict:
    if idx < 0 or idx >= len(df):
        return {"pass": False, "score": 0.0, "details": "invalid index"}

    row = df.iloc[idx]
    close = row.get("close", np.nan)
    sma50_value = row.get("sma50", np.nan)
    sma150_value = row.get("sma150", np.nan)
    sma200_value = row.get("sma200", np.nan)
    sma200_20ago = row.get("sma200_20ago", np.nan)
    high_52w = row.get("high_52w", np.nan)
    low_52w = row.get("low_52w", np.nan)
    rs_val = row.get("rs_val", np.nan)

    checks = {
        "price_above_50_150_200": pd.notna(close) and pd.notna(sma50_value) and pd.notna(sma150_value) and pd.notna(sma200_value) and close > sma50_value > sma150_value > sma200_value,
        "sma200_rising": pd.notna(sma200_value) and pd.notna(sma200_20ago) and sma200_value > sma200_20ago,
        "price_30pct_above_52w_low": pd.notna(close) and pd.notna(low_52w) and low_52w > 0 and close >= low_52w * 1.30,
        "price_within_25pct_of_52w_high": pd.notna(close) and pd.notna(high_52w) and high_52w > 0 and close >= high_52w * 0.75,
        "rs_70_plus": pd.notna(rs_val) and rs_val >= 70,
    }
    score = sum(1 for passed in checks.values() if passed) / len(checks)
    return {
        "pass": all(checks.values()),
        "score": float(score),
        "details": ", ".join(f"{name}={'Y' if passed else 'N'}" for name, passed in checks.items()),
    }


def robust_scale_to_rows(values: np.ndarray) -> np.ndarray:
    lo = np.nanpercentile(values, 5)
    hi = np.nanpercentile(values, 95)
    denom = max(hi - lo, 1e-9)
    scaled = np.clip((values - lo) / denom, 0, 1)
    return np.round(scaled * 99).astype(int)


def make_100x100_price_matrix(close_values: np.ndarray, sigma: float = 1.5) -> np.ndarray:
    if len(close_values) < 100:
        raise ValueError("Need at least 100 bars.")
    close_100 = close_values[-100:]
    rows = robust_scale_to_rows(close_100)
    matrix = np.zeros((100, 100), dtype=np.float32)
    r = np.arange(100)
    for t, row in enumerate(rows):
        matrix[:, t] = np.exp(-0.5 * ((r - row) / sigma) ** 2)
    return matrix


def matrix_compactness_score(values: np.ndarray) -> float:
    try:
        matrix = make_100x100_price_matrix(values)
        rows = matrix.argmax(axis=0)
        avg_jump = np.mean(np.abs(np.diff(rows)))
        return float(np.clip(1.0 - min(avg_jump / 20.0, 1.0), 0, 1))
    except Exception:
        return 0.5


def linear_regression_slope(y: np.ndarray) -> float:
    if len(y) < 2:
        return 0.0
    x = np.arange(len(y))
    denom = np.sum((x - x.mean()) ** 2)
    if denom == 0:
        return 0.0
    return float(np.sum((x - x.mean()) * (y - y.mean())) / denom)


def channel_score(highs: np.ndarray, lows: np.ndarray) -> Tuple[float, float]:
    upper_slope = linear_regression_slope(highs)
    lower_slope = linear_regression_slope(lows)
    avg_price = np.nanmean((highs + lows) / 2)
    width = np.nanmean(highs - lows) / max(avg_price, 1e-9)
    slope_similarity = 1.0 - min(abs(upper_slope - lower_slope) / max(avg_price * 0.002, 1e-9), 1.0)
    compactness = 1.0 - min(width / 0.06, 1.0)
    return float(np.clip(0.6 * slope_similarity + 0.4 * compactness, 0, 1)), (upper_slope + lower_slope) / 2


def trend_score_at(df: pd.DataFrame, idx: int, direction: str) -> float:
    if idx < 50:
        return 0.5
    row = df.iloc[idx]
    score = 0.0

    if direction == "LONG":
        score += 0.22 if row["close"] > row["ema50"] else 0
        score += 0.18 if row["ema20"] > row["ema50"] else 0
        score += 0.18 if row["ema50"] > row["ema200"] else 0
    else:
        score += 0.22 if row["close"] < row["ema50"] else 0
        score += 0.18 if row["ema20"] < row["ema50"] else 0
        score += 0.18 if row["ema50"] < row["ema200"] else 0

    score += 0.15 if pd.notna(row.get("adx14")) and row.get("adx14") >= 18 else 0

    # rs_daily enhancements: relative strength and market condition index, when available.
    rs_val = row.get("rs_val", np.nan)
    rs_3m = row.get("rs_val_3m", np.nan)
    mci = row.get("mci", np.nan)

    if direction == "LONG":
        score += 0.12 if pd.notna(rs_val) and rs_val >= 70 else 0
        score += 0.08 if pd.notna(rs_3m) and rs_3m >= 60 else 0
        score += 0.07 if pd.notna(mci) and mci >= 0 else 0
    else:
        # For shorts, weak RS is supportive; MCI below zero indicates weaker broad context.
        score += 0.12 if pd.notna(rs_val) and rs_val <= 40 else 0
        score += 0.08 if pd.notna(rs_3m) and rs_3m <= 45 else 0
        score += 0.07 if pd.notna(mci) and mci < 0 else 0

    return float(np.clip(score, 0, 1))

def volume_contract_score(df: pd.DataFrame, pole_slice: slice, flag_slice: slice) -> float:
    pole_vol = df.iloc[pole_slice]["volume"].mean()
    flag_vol = df.iloc[flag_slice]["volume"].mean()
    if pole_vol <= 0 or np.isnan(pole_vol) or np.isnan(flag_vol):
        return 0.5
    return float(np.clip(1.0 - min(flag_vol / pole_vol, 1.0), 0, 1))


def breakout_volume_score(df: pd.DataFrame, idx: int, min_ratio: float) -> float:
    if idx >= len(df):
        return 0.0
    ratio = df["vol_ratio_50"].iloc[idx] if "vol_ratio_50" in df.columns else df["vol_ratio"].iloc[idx]
    if pd.isna(ratio):
        return 0.5
    return float(np.clip(ratio / max(min_ratio, 1e-9), 0, 1))


def lifecycle_for_signal(df: pd.DataFrame, sig: PatternSignal, max_hold_bars: int = 30) -> Tuple[str, float]:
    start = sig.breakout_idx
    end = min(len(df) - 1, start + max_hold_bars)
    if sig.direction == "LONG":
        risk = sig.entry_price - sig.stop_price
        if risk <= 0:
            return "invalid", 0.0
        for i in range(start, end + 1):
            if df["low"].iloc[i] <= sig.stop_price:
                return "failed_stop", -1.0
            if df["high"].iloc[i] >= sig.target_price:
                return "target_hit", (sig.target_price - sig.entry_price) / risk
        return "active_or_time_open", (df["close"].iloc[end] - sig.entry_price) / risk
    risk = sig.stop_price - sig.entry_price
    if risk <= 0:
        return "invalid", 0.0
    for i in range(start, end + 1):
        if df["high"].iloc[i] >= sig.stop_price:
            return "failed_stop", -1.0
        if df["low"].iloc[i] <= sig.target_price:
            return "target_hit", (sig.entry_price - sig.target_price) / risk
    return "active_or_time_open", (sig.entry_price - df["close"].iloc[end]) / risk


def backtest_signal(
    df: pd.DataFrame,
    sig: PatternSignal,
    hold_bars: int = 30,
    risk_model: str = "Pattern target/stop",
    initial_loss_pct: float = 7.0,
    profit_target_pct: float = 20.0,
    trail_activation_pct: float = 11.0,
    raised_stop_loss_pct: float = 5.0,
    trailing_high_pct: float = 14.5,
    eight_week_hold: bool = True,
    use_50dma_heavy_volume_exit: bool = True,
    heavy_volume_ratio: float = 1.5,
) -> Dict:
    entry_idx = sig.breakout_idx + 1
    if sig.lifecycle == "forming" or entry_idx >= len(df):
        return {
            "outcome": "not_testable",
            "entry_date": pd.NaT,
            "exit_date": pd.NaT,
            "entry_fill": np.nan,
            "exit_fill": np.nan,
            "bars_held": 0,
            "return_pct": np.nan,
            "R": np.nan,
            "MFE_R": np.nan,
            "MAE_R": np.nan,
        }

    entry_fill = float(df["open"].iloc[entry_idx])
    end_idx = min(len(df) - 1, entry_idx + hold_bars)
    if risk_model == "CAN SLIM sell rules" and sig.direction == "LONG":
        return backtest_canslim_long(
            df=df,
            sig=sig,
            entry_idx=entry_idx,
            entry_fill=entry_fill,
            end_idx=end_idx,
            initial_loss_pct=initial_loss_pct,
            profit_target_pct=profit_target_pct,
            trail_activation_pct=trail_activation_pct,
            raised_stop_loss_pct=raised_stop_loss_pct,
            trailing_high_pct=trailing_high_pct,
            eight_week_hold=eight_week_hold,
            use_50dma_heavy_volume_exit=use_50dma_heavy_volume_exit,
            heavy_volume_ratio=heavy_volume_ratio,
        )

    if sig.direction == "LONG":
        risk = entry_fill - sig.stop_price
        if risk <= 0:
            return {"outcome": "invalid_risk", "entry_date": df["datetime"].iloc[entry_idx], "exit_date": pd.NaT, "entry_fill": entry_fill, "exit_fill": np.nan, "bars_held": 0, "return_pct": np.nan, "R": np.nan, "MFE_R": np.nan, "MAE_R": np.nan}
        mfe = 0.0
        mae = 0.0
        for i in range(entry_idx, end_idx + 1):
            mfe = max(mfe, float(df["high"].iloc[i]) - entry_fill)
            mae = min(mae, float(df["low"].iloc[i]) - entry_fill)
            stop_hit = df["low"].iloc[i] <= sig.stop_price
            target_hit = df["high"].iloc[i] >= sig.target_price
            if stop_hit or target_hit:
                exit_fill = float(sig.stop_price if stop_hit else sig.target_price)
                outcome = "stop" if stop_hit else "target"
                return {
                    "outcome": outcome,
                    "entry_date": df["datetime"].iloc[entry_idx],
                    "exit_date": df["datetime"].iloc[i],
                    "entry_fill": entry_fill,
                    "exit_fill": exit_fill,
                    "bars_held": i - entry_idx + 1,
                    "return_pct": (exit_fill / entry_fill - 1.0) * 100.0,
                    "R": (exit_fill - entry_fill) / risk,
                    "MFE_R": mfe / risk,
                    "MAE_R": mae / risk,
                }
        exit_fill = float(df["close"].iloc[end_idx])
        return {
            "outcome": "time_exit",
            "entry_date": df["datetime"].iloc[entry_idx],
            "exit_date": df["datetime"].iloc[end_idx],
            "entry_fill": entry_fill,
            "exit_fill": exit_fill,
            "bars_held": end_idx - entry_idx + 1,
            "return_pct": (exit_fill / entry_fill - 1.0) * 100.0,
            "R": (exit_fill - entry_fill) / risk,
            "MFE_R": mfe / risk,
            "MAE_R": mae / risk,
        }

    risk = sig.stop_price - entry_fill
    if risk <= 0:
        return {"outcome": "invalid_risk", "entry_date": df["datetime"].iloc[entry_idx], "exit_date": pd.NaT, "entry_fill": entry_fill, "exit_fill": np.nan, "bars_held": 0, "return_pct": np.nan, "R": np.nan, "MFE_R": np.nan, "MAE_R": np.nan}
    mfe = 0.0
    mae = 0.0
    for i in range(entry_idx, end_idx + 1):
        mfe = max(mfe, entry_fill - float(df["low"].iloc[i]))
        mae = min(mae, entry_fill - float(df["high"].iloc[i]))
        stop_hit = df["high"].iloc[i] >= sig.stop_price
        target_hit = df["low"].iloc[i] <= sig.target_price
        if stop_hit or target_hit:
            exit_fill = float(sig.stop_price if stop_hit else sig.target_price)
            outcome = "stop" if stop_hit else "target"
            return {
                "outcome": outcome,
                "entry_date": df["datetime"].iloc[entry_idx],
                "exit_date": df["datetime"].iloc[i],
                "entry_fill": entry_fill,
                "exit_fill": exit_fill,
                "bars_held": i - entry_idx + 1,
                "return_pct": (entry_fill / exit_fill - 1.0) * 100.0,
                "R": (entry_fill - exit_fill) / risk,
                "MFE_R": mfe / risk,
                "MAE_R": mae / risk,
            }
    exit_fill = float(df["close"].iloc[end_idx])
    return {
        "outcome": "time_exit",
        "entry_date": df["datetime"].iloc[entry_idx],
        "exit_date": df["datetime"].iloc[end_idx],
        "entry_fill": entry_fill,
        "exit_fill": exit_fill,
        "bars_held": end_idx - entry_idx + 1,
        "return_pct": (entry_fill / exit_fill - 1.0) * 100.0,
        "R": (entry_fill - exit_fill) / risk,
        "MFE_R": mfe / risk,
        "MAE_R": mae / risk,
    }


def backtest_canslim_long(
    df: pd.DataFrame,
    sig: PatternSignal,
    entry_idx: int,
    entry_fill: float,
    end_idx: int,
    initial_loss_pct: float,
    profit_target_pct: float,
    trail_activation_pct: float,
    raised_stop_loss_pct: float,
    trailing_high_pct: float,
    eight_week_hold: bool,
    use_50dma_heavy_volume_exit: bool,
    heavy_volume_ratio: float,
) -> Dict:
    initial_stop = entry_fill * (1.0 - initial_loss_pct / 100.0)
    active_stop = initial_stop
    target = entry_fill * (1.0 + profit_target_pct / 100.0)
    risk = entry_fill - initial_stop
    if risk <= 0:
        return {"outcome": "invalid_risk", "entry_date": df["datetime"].iloc[entry_idx], "exit_date": pd.NaT, "entry_fill": entry_fill, "exit_fill": np.nan, "bars_held": 0, "return_pct": np.nan, "R": np.nan, "MFE_R": np.nan, "MAE_R": np.nan, "exit_rule": "invalid_risk"}

    highest_high = entry_fill
    mfe = 0.0
    mae = 0.0
    eight_week_exception = False

    for i in range(entry_idx, end_idx + 1):
        high_i = float(df["high"].iloc[i])
        low_i = float(df["low"].iloc[i])
        close_i = float(df["close"].iloc[i])
        highest_high = max(highest_high, high_i)
        gain_from_entry = highest_high / entry_fill - 1.0

        if eight_week_hold and gain_from_entry >= 0.20 and (i - entry_idx + 1) <= 15:
            eight_week_exception = True

        if gain_from_entry >= trail_activation_pct / 100.0:
            active_stop = max(active_stop, entry_fill * (1.0 - raised_stop_loss_pct / 100.0))
            active_stop = max(active_stop, highest_high * (1.0 - trailing_high_pct / 100.0))

        mfe = max(mfe, high_i - entry_fill)
        mae = min(mae, low_i - entry_fill)

        exit_fill = np.nan
        outcome = None
        exit_rule = None

        if low_i <= active_stop:
            exit_fill = float(active_stop)
            outcome = "stop"
            exit_rule = "initial_or_trailing_stop"
        elif use_50dma_heavy_volume_exit and pd.notna(df["sma50"].iloc[i]) and close_i < float(df["sma50"].iloc[i]):
            vol_ma = df["vol_ma20"].iloc[i] if "vol_ma20" in df.columns else np.nan
            volume_i = df["volume"].iloc[i] if "volume" in df.columns else np.nan
            if pd.notna(vol_ma) and vol_ma > 0 and pd.notna(volume_i) and volume_i >= vol_ma * heavy_volume_ratio:
                exit_fill = close_i
                outcome = "support_break"
                exit_rule = "50dma_heavy_volume"
        elif high_i >= target and not eight_week_exception:
            exit_fill = float(target)
            outcome = "target"
            exit_rule = "20_25pct_profit_goal"
        elif eight_week_exception and (i - entry_idx + 1) >= 40 and close_i >= target:
            exit_fill = close_i
            outcome = "eight_week_exit"
            exit_rule = "eight_week_hold_review"

        if outcome is not None:
            return {
                "outcome": outcome,
                "entry_date": df["datetime"].iloc[entry_idx],
                "exit_date": df["datetime"].iloc[i],
                "entry_fill": entry_fill,
                "exit_fill": exit_fill,
                "bars_held": i - entry_idx + 1,
                "return_pct": (exit_fill / entry_fill - 1.0) * 100.0,
                "R": (exit_fill - entry_fill) / risk,
                "MFE_R": mfe / risk,
                "MAE_R": mae / risk,
                "exit_rule": exit_rule,
            }

    exit_fill = float(df["close"].iloc[end_idx])
    return {
        "outcome": "time_exit",
        "entry_date": df["datetime"].iloc[entry_idx],
        "exit_date": df["datetime"].iloc[end_idx],
        "entry_fill": entry_fill,
        "exit_fill": exit_fill,
        "bars_held": end_idx - entry_idx + 1,
        "return_pct": (exit_fill / entry_fill - 1.0) * 100.0,
        "R": (exit_fill - entry_fill) / risk,
        "MFE_R": mfe / risk,
        "MAE_R": mae / risk,
        "exit_rule": "time_exit",
    }


# ============================================================
# Independent pattern detectors
# ============================================================

class BasePatternDetector:
    name = "Base"
    def detect(self, df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
        raise NotImplementedError


class FlagDetector(BasePatternDetector):
    name = "FlagDetector"
    def detect(self, df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
        if not params["detect_flags"]:
            return []
        signals = []
        close = df["close"].values
        high = df["high"].values
        low = df["low"].values
        for breakout_idx in range(100, len(df)):
            for flag_len in range(params["min_flag_bars"], params["max_flag_bars"] + 1):
                flag_start = breakout_idx - flag_len
                flag_end = breakout_idx - 1
                if flag_start < 50:
                    continue
                for pole_len in range(10, 81):
                    pole_start = flag_start - pole_len
                    pole_end = flag_start - 1
                    if pole_start < 0 or close[pole_start] <= 0:
                        continue
                    pole_return = (close[pole_end] / close[pole_start] - 1.0) * 100.0
                    if abs(pole_return) < params["min_pole_return_pct"]:
                        continue
                    direction = "LONG" if pole_return > 0 else "SHORT"
                    pattern_name = "Bull Flag" if direction == "LONG" else "Bear Flag"
                    flag_high = np.max(high[flag_start:flag_end + 1])
                    flag_low = np.min(low[flag_start:flag_end + 1])
                    if direction == "LONG":
                        pole_height = close[pole_end] - close[pole_start]
                        flag_depth = (flag_high - flag_low) / max(abs(pole_height), 1e-9) * 100
                        breakout_ok = close[breakout_idx] > flag_high
                        entry, stop, target = flag_high, flag_low, flag_high + pole_height
                    else:
                        pole_height = close[pole_start] - close[pole_end]
                        flag_depth = (flag_high - flag_low) / max(abs(pole_height), 1e-9) * 100
                        breakout_ok = close[breakout_idx] < flag_low
                        entry, stop, target = flag_low, flag_high, flag_low - pole_height
                    if flag_depth > params["max_flag_depth_pct"]:
                        continue
                    ch_score, avg_slope = channel_score(high[flag_start:flag_end + 1], low[flag_start:flag_end + 1])
                    if direction == "LONG" and avg_slope > close[flag_start] * 0.006:
                        continue
                    if direction == "SHORT" and avg_slope < -close[flag_start] * 0.006:
                        continue
                    vol_contract = volume_contract_score(df, slice(pole_start, pole_end + 1), slice(flag_start, flag_end + 1))
                    vol_break = breakout_volume_score(df, breakout_idx, params["breakout_volume_min_ratio"])
                    trend = trend_score_at(df, breakout_idx, direction)
                    matrix = matrix_compactness_score(close[max(0, breakout_idx - 99):breakout_idx + 1])
                    if params["require_adx"] and trend < params["min_trend_score"]:
                        continue
                    if params.get("require_minervini_template", False) and direction == "LONG" and not minervini_template_at(df, breakout_idx)["pass"]:
                        continue
                    if breakout_ok and params["require_breakout_volume"] and vol_break < 1.0:
                        continue
                    if not breakout_ok and not params.get("include_forming_patterns", False):
                        continue
                    pole_strength = min(abs(pole_return) / 22.0, 1.0)
                    depth_score = 1.0 - min(flag_depth / params["max_flag_depth_pct"], 1.0)
                    confidence = float(np.clip(0.20 * pole_strength + 0.18 * ch_score + 0.16 * vol_contract + 0.16 * vol_break + 0.14 * depth_score + 0.10 * trend + 0.06 * matrix, 0, 1))
                    if confidence < params["min_confidence"]:
                        continue
                    sig = PatternSignal(symbol, timeframe, pattern_name, direction, self.name, "confirmed" if breakout_ok else "forming", pole_start, flag_end, flag_start, breakout_idx, float(entry), float(stop), float(target), confidence, float(ch_score), float((vol_contract + vol_break) / 2), float(trend), float(matrix), 0.0, f"pole={pole_return:.2f}%, flag_depth={flag_depth:.2f}%")
                    sig.lifecycle, sig.expected_r = lifecycle_for_signal(df, sig)
                    signals.append(sig)
                    break
        return signals


class HighTightFlagDetector(BasePatternDetector):
    name = "HighTightFlagDetector"
    def detect(self, df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
        if not params["detect_high_tight"]:
            return []
        signals = []
        close = df["close"].values
        high = df["high"].values
        low = df["low"].values
        for breakout_idx in range(100, len(df)):
            for flag_len in range(params["min_flag_bars"], params["max_flag_bars"] + 1):
                flag_start = breakout_idx - flag_len
                flag_end = breakout_idx - 1
                if flag_start < 50:
                    continue
                for pole_len in range(20, 121):
                    pole_start = flag_start - pole_len
                    pole_end = flag_start - 1
                    if pole_start < 0 or close[pole_start] <= 0:
                        continue
                    pole_return = (close[pole_end] / close[pole_start] - 1.0) * 100
                    if pole_return < params["high_tight_min_pole_pct"]:
                        continue
                    flag_high = np.max(high[flag_start:flag_end + 1])
                    flag_low = np.min(low[flag_start:flag_end + 1])
                    pole_height = close[pole_end] - close[pole_start]
                    flag_depth = (flag_high - flag_low) / max(abs(pole_height), 1e-9) * 100
                    breakout_ok = close[breakout_idx] > flag_high
                    if flag_depth > params["high_tight_max_depth_pct"]:
                        continue
                    ch_score, avg_slope = channel_score(high[flag_start:flag_end + 1], low[flag_start:flag_end + 1])
                    if avg_slope > close[flag_start] * 0.006:
                        continue
                    vol_contract = volume_contract_score(df, slice(pole_start, pole_end + 1), slice(flag_start, flag_end + 1))
                    vol_break = breakout_volume_score(df, breakout_idx, params["breakout_volume_min_ratio"])
                    trend = trend_score_at(df, breakout_idx, "LONG")
                    matrix = matrix_compactness_score(close[max(0, breakout_idx - 99):breakout_idx + 1])
                    if params["require_adx"] and trend < params["min_trend_score"]:
                        continue
                    if params.get("require_minervini_template", False) and not minervini_template_at(df, breakout_idx)["pass"]:
                        continue
                    if breakout_ok and params["require_breakout_volume"] and vol_break < 1.0:
                        continue
                    if not breakout_ok and not params.get("include_forming_patterns", False):
                        continue
                    confidence = float(np.clip(0.25 * min(pole_return / params["high_tight_min_pole_pct"], 1.0) + 0.18 * ch_score + 0.18 * vol_contract + 0.16 * vol_break + 0.13 * trend + 0.10 * matrix, 0, 1))
                    if confidence < params["min_confidence"]:
                        continue
                    entry, stop, target = flag_high, flag_low, flag_high + pole_height * 0.50
                    sig = PatternSignal(symbol, timeframe, "High Tight Flag", "LONG", self.name, "confirmed" if breakout_ok else "forming", pole_start, flag_end, flag_start, breakout_idx, float(entry), float(stop), float(target), confidence, float(ch_score), float((vol_contract + vol_break) / 2), float(trend), float(matrix), 0.0, f"pole={pole_return:.2f}%, high_tight_depth={flag_depth:.2f}%")
                    sig.lifecycle, sig.expected_r = lifecycle_for_signal(df, sig)
                    signals.append(sig)
                    break
        return signals


class CupWithHandleDetector(BasePatternDetector):
    name = "CupWithHandleDetector"
    def detect(self, df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
        if not params["detect_cups"]:
            return []
        signals = []
        close = df["close"].values
        high = df["high"].values
        low = df["low"].values
        for breakout_idx in range(140, len(df)):
            for cup_len in range(params["cup_min_bars"], params["cup_max_bars"] + 1):
                cup_start = breakout_idx - cup_len
                if cup_start < 60:
                    continue
                handle_len = min(20, max(5, cup_len // 6))
                handle_start = breakout_idx - handle_len
                cup_left = cup_start
                cup_right = handle_start - 1
                if cup_right <= cup_left + 20:
                    continue
                left_lip = high[cup_left]
                right_lip = high[cup_right]
                cup_low_idx = cup_left + int(np.argmin(low[cup_left:cup_right + 1]))
                cup_low = low[cup_low_idx]
                lip_diff = abs(left_lip - right_lip) / max((left_lip + right_lip) / 2, 1e-9) * 100
                if lip_diff > params["cup_lip_tolerance_pct"]:
                    continue
                prior_start = max(0, cup_start - 60)
                prior_return = (close[cup_start] / close[prior_start] - 1) * 100 if close[prior_start] > 0 else 0
                if prior_return < params["cup_prior_uptrend_min_pct"]:
                    continue
                cup_depth = (max(left_lip, right_lip) - cup_low) / max(max(left_lip, right_lip), 1e-9) * 100
                if cup_depth < 8 or cup_depth > 55:
                    continue
                handle_low = np.min(low[handle_start:breakout_idx])
                handle_high = np.max(high[handle_start:breakout_idx])
                midpoint = cup_low + (max(left_lip, right_lip) - cup_low) * 0.50
                if handle_low < midpoint:
                    continue
                pivot = handle_high
                breakout_ok = close[breakout_idx] > pivot
                if not breakout_ok:
                    continue
                vol_contract = volume_contract_score(df, slice(cup_start, cup_right + 1), slice(handle_start, breakout_idx))
                vol_break = breakout_volume_score(df, breakout_idx, params["breakout_volume_min_ratio"])
                trend = trend_score_at(df, breakout_idx, "LONG")
                matrix = matrix_compactness_score(close[max(0, breakout_idx - 99):breakout_idx + 1])
                if params["require_breakout_volume"] and vol_break < 1.0:
                    continue
                if params["require_adx"] and trend < params["min_trend_score"]:
                    continue
                if params.get("require_minervini_template", False) and not minervini_template_at(df, breakout_idx)["pass"]:
                    continue
                roundness = 1.0 - min(abs((cup_low_idx - cup_left) / max(cup_right - cup_left, 1) - 0.5) * 2, 1)
                confidence = float(np.clip(0.18 * min(prior_return / 30, 1) + 0.18 * (1 - min(lip_diff / params["cup_lip_tolerance_pct"], 1)) + 0.18 * roundness + 0.16 * vol_contract + 0.14 * vol_break + 0.10 * trend + 0.06 * matrix, 0, 1))
                if confidence < params["min_confidence"]:
                    continue
                entry, stop, target = pivot, handle_low, pivot + (max(left_lip, right_lip) - cup_low)
                sig = PatternSignal(symbol, timeframe, "Cup with Handle", "LONG", self.name, "confirmed", cup_start, breakout_idx, handle_start, breakout_idx, float(entry), float(stop), float(target), confidence, float(roundness), float((vol_contract + vol_break) / 2), float(trend), float(matrix), 0.0, f"prior={prior_return:.2f}%, depth={cup_depth:.2f}%, lip_diff={lip_diff:.2f}%")
                sig.lifecycle, sig.expected_r = lifecycle_for_signal(df, sig)
                signals.append(sig)
                break
        return signals


class InvertedCupWithHandleDetector(BasePatternDetector):
    name = "InvertedCupWithHandleDetector"
    def detect(self, df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
        if not params["detect_cups"]:
            return []
        signals = []
        close = df["close"].values
        high = df["high"].values
        low = df["low"].values
        for breakout_idx in range(140, len(df)):
            for cup_len in range(params["cup_min_bars"], params["cup_max_bars"] + 1):
                cup_start = breakout_idx - cup_len
                if cup_start < 60:
                    continue
                handle_len = min(20, max(5, cup_len // 6))
                handle_start = breakout_idx - handle_len
                cup_left = cup_start
                cup_right = handle_start - 1
                left_rim = low[cup_left]
                right_rim = low[cup_right]
                cup_top_idx = cup_left + int(np.argmax(high[cup_left:cup_right + 1]))
                cup_top = high[cup_top_idx]
                rim_diff = abs(left_rim - right_rim) / max((left_rim + right_rim) / 2, 1e-9) * 100
                if rim_diff > params["cup_lip_tolerance_pct"]:
                    continue
                handle_high = np.max(high[handle_start:breakout_idx])
                handle_low = np.min(low[handle_start:breakout_idx])
                if handle_high > cup_top:
                    continue
                pivot = handle_low
                breakdown_ok = close[breakout_idx] < pivot
                if not breakdown_ok:
                    continue
                vol_break = breakout_volume_score(df, breakout_idx, params["breakout_volume_min_ratio"])
                trend = trend_score_at(df, breakout_idx, "SHORT")
                matrix = matrix_compactness_score(close[max(0, breakout_idx - 99):breakout_idx + 1])
                if params["require_breakout_volume"] and vol_break < 1.0:
                    continue
                if params["require_adx"] and trend < params["min_trend_score"]:
                    continue
                dome_score = 1.0 - min(abs((cup_top_idx - cup_left) / max(cup_right - cup_left, 1) - 0.5) * 2, 1)
                confidence = float(np.clip(0.25 * dome_score + 0.20 * (1 - min(rim_diff / params["cup_lip_tolerance_pct"], 1)) + 0.20 * vol_break + 0.20 * trend + 0.15 * matrix, 0, 1))
                if confidence < params["min_confidence"]:
                    continue
                entry, stop, target = pivot, handle_high, pivot - (handle_high - right_rim)
                sig = PatternSignal(symbol, timeframe, "Inverted Cup with Handle", "SHORT", self.name, "confirmed", cup_start, breakout_idx, handle_start, breakout_idx, float(entry), float(stop), float(target), confidence, float(dome_score), float(vol_break), float(trend), float(matrix), 0.0, f"rim_diff={rim_diff:.2f}%")
                sig.lifecycle, sig.expected_r = lifecycle_for_signal(df, sig)
                signals.append(sig)
                break
        return signals




class PennantDetector(BasePatternDetector):
    """Chapter 34 Pennant detector: strong pole followed by converging compact consolidation."""
    name = "PennantDetector"

    def detect(self, df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
        if not params.get("detect_pennants", True):
            return []
        signals: List[PatternSignal] = []
        close = df["close"].values
        high = df["high"].values
        low = df["low"].values

        for breakout_idx in range(100, len(df)):
            for pennant_len in range(params.get("pennant_min_bars", 5), params.get("pennant_max_bars", 25) + 1):
                pen_start = breakout_idx - pennant_len
                pen_end = breakout_idx - 1
                if pen_start < 50:
                    continue

                for pole_len in range(10, 81):
                    pole_start = pen_start - pole_len
                    pole_end = pen_start - 1
                    if pole_start < 0 or close[pole_start] <= 0:
                        continue

                    pole_return = (close[pole_end] / close[pole_start] - 1.0) * 100.0
                    if abs(pole_return) < params.get("min_pole_return_pct", 8.0):
                        continue

                    direction = "LONG" if pole_return > 0 else "SHORT"
                    pen_high = high[pen_start:pen_end + 1]
                    pen_low = low[pen_start:pen_end + 1]
                    if len(pen_high) < 4:
                        continue

                    upper_slope = linear_regression_slope(pen_high)
                    lower_slope = linear_regression_slope(pen_low)
                    avg_price = np.nanmean((pen_high + pen_low) / 2)
                    start_width = max(high[pen_start] - low[pen_start], 1e-9)
                    end_width = max(high[pen_end] - low[pen_end], 1e-9)
                    width_ratio = end_width / start_width
                    avg_width_pct = np.nanmean(pen_high - pen_low) / max(avg_price, 1e-9)

                    # Pennant must converge: upper line slopes down and lower line slopes up.
                    converges = upper_slope < 0 and lower_slope > 0 and width_ratio <= params.get("pennant_max_width_ratio", 0.85)
                    if not converges:
                        continue
                    if avg_width_pct > params.get("pennant_max_width_pct", 0.08):
                        continue

                    pivot_high = float(np.max(pen_high))
                    pivot_low = float(np.min(pen_low))
                    if direction == "LONG":
                        breakout_ok = close[breakout_idx] > pivot_high
                        pole_height = close[pole_end] - close[pole_start]
                        entry, stop, target = pivot_high, pivot_low, pivot_high + pole_height
                    else:
                        breakout_ok = close[breakout_idx] < pivot_low
                        pole_height = close[pole_start] - close[pole_end]
                        entry, stop, target = pivot_low, pivot_high, pivot_low - pole_height

                    vol_contract = volume_contract_score(df, slice(pole_start, pole_end + 1), slice(pen_start, pen_end + 1))
                    vol_break = breakout_volume_score(df, breakout_idx, params.get("breakout_volume_min_ratio", 1.2))
                    trend = trend_score_at(df, breakout_idx, direction)
                    matrix = matrix_compactness_score(close[max(0, breakout_idx - 99):breakout_idx + 1])

                    if params.get("require_adx", False) and trend < params.get("min_trend_score", 0.55):
                        continue
                    if params.get("require_minervini_template", False) and direction == "LONG" and not minervini_template_at(df, breakout_idx)["pass"]:
                        continue
                    if breakout_ok and params.get("require_breakout_volume", False) and vol_break < 1.0:
                        continue
                    if not breakout_ok and not params.get("include_forming_patterns", False):
                        continue

                    pole_strength = min(abs(pole_return) / 22.0, 1.0)
                    convergence_score = float(np.clip((1.0 - width_ratio) / max(1.0 - params.get("pennant_max_width_ratio", 0.85), 1e-9), 0, 1))
                    compression_score = float(np.clip(1.0 - min(avg_width_pct / params.get("pennant_max_width_pct", 0.08), 1.0), 0, 1))
                    confidence = float(np.clip(
                        0.18 * pole_strength +
                        0.25 * convergence_score +
                        0.12 * compression_score +
                        0.15 * vol_contract +
                        0.14 * vol_break +
                        0.10 * trend +
                        0.06 * matrix,
                        0, 1
                    ))
                    if confidence < params.get("min_confidence", 0.55):
                        continue

                    sig = PatternSignal(
                        symbol=symbol,
                        timeframe=timeframe,
                        pattern_name="Bull Pennant" if direction == "LONG" else "Bear Pennant",
                        direction=direction,
                        detector=self.name,
                        lifecycle="confirmed" if breakout_ok else "forming",
                        start_idx=pole_start,
                        end_idx=pen_end,
                        pivot_idx=pen_start,
                        breakout_idx=breakout_idx,
                        entry_price=float(entry),
                        stop_price=float(stop),
                        target_price=float(target),
                        confidence=confidence,
                        quality_score=float((convergence_score + compression_score) / 2),
                        volume_score=float((vol_contract + vol_break) / 2),
                        trend_score=float(trend),
                        matrix_score=float(matrix),
                        expected_r=0.0,
                        notes=f"pole={pole_return:.2f}%, convergence={convergence_score:.2f}, width_ratio={width_ratio:.2f}"
                    )
                    sig.lifecycle, sig.expected_r = lifecycle_for_signal(df, sig)
                    signals.append(sig)
                    break
        return signals


def deduplicate_detector_results(signals: List[PatternSignal], min_gap_bars: int, max_patterns: int) -> List[PatternSignal]:
    if not signals:
        return []
    signals = sorted(signals, key=lambda s: s.confidence, reverse=True)
    selected = []
    for sig in signals:
        too_close = any(abs(sig.breakout_idx - chosen.breakout_idx) <= min_gap_bars and sig.pattern_name == chosen.pattern_name for chosen in selected)
        if not too_close:
            selected.append(sig)
    return sorted(selected, key=lambda s: s.breakout_idx)[:max_patterns]


def run_all_detectors(df: pd.DataFrame, symbol: str, timeframe: str, params: Dict) -> List[PatternSignal]:
    detectors = [FlagDetector(), HighTightFlagDetector(), CupWithHandleDetector(), InvertedCupWithHandleDetector(), PennantDetector()]
    all_signals = []
    for detector in detectors:
        detector_signals = detector.detect(df, symbol, timeframe, params)
        detector_signals = deduplicate_detector_results(detector_signals, params["min_gap_bars"], params["max_patterns"])
        all_signals.extend(detector_signals)
    return sorted(all_signals, key=lambda s: s.breakout_idx)


def filter_signals_for_display_period(df: pd.DataFrame, signals: List[PatternSignal], display_start: pd.Timestamp, display_end: pd.Timestamp) -> List[PatternSignal]:
    return [sig for sig in signals if display_start <= pd.Timestamp(df["datetime"].iloc[sig.breakout_idx]) <= display_end]


def summarize_signals(
    df: pd.DataFrame,
    signals: List[PatternSignal],
    backtest_hold_bars: int = 30,
    risk_model: str = "Pattern target/stop",
    initial_loss_pct: float = 7.0,
    profit_target_pct: float = 20.0,
    trail_activation_pct: float = 11.0,
    raised_stop_loss_pct: float = 5.0,
    trailing_high_pct: float = 14.5,
    eight_week_hold: bool = True,
    use_50dma_heavy_volume_exit: bool = True,
    heavy_volume_ratio: float = 1.5,
) -> pd.DataFrame:
    rows = []
    for sig in signals:
        minervini = minervini_template_at(df, sig.breakout_idx)
        bt = backtest_signal(
            df=df,
            sig=sig,
            hold_bars=backtest_hold_bars,
            risk_model=risk_model,
            initial_loss_pct=initial_loss_pct,
            profit_target_pct=profit_target_pct,
            trail_activation_pct=trail_activation_pct,
            raised_stop_loss_pct=raised_stop_loss_pct,
            trailing_high_pct=trailing_high_pct,
            eight_week_hold=eight_week_hold,
            use_50dma_heavy_volume_exit=use_50dma_heavy_volume_exit,
            heavy_volume_ratio=heavy_volume_ratio,
        )
        rows.append({
            "symbol": sig.symbol,
            "datetime": df["datetime"].iloc[sig.breakout_idx],
            "timeframe": sig.timeframe,
            "pattern": sig.pattern_name,
            "direction": sig.direction,
            "lifecycle": sig.lifecycle,
            "confidence": round(sig.confidence, 3),
            "entry": round(sig.entry_price, 4),
            "stop": round(sig.stop_price, 4),
            "target": round(sig.target_price, 4),
            "R": round(sig.expected_r, 2),
            "quality": round(sig.quality_score, 3),
            "volume": round(sig.volume_score, 3),
            "trend": round(sig.trend_score, 3),
            "minervini": "PASS" if minervini["pass"] else "FAIL",
            "minervini_score": round(minervini["score"], 3),
            "minervini_detail": minervini["details"],
            "matrix": round(sig.matrix_score, 3),
            "bt_outcome": bt["outcome"],
            "bt_entry_date": bt["entry_date"],
            "bt_exit_date": bt["exit_date"],
            "bt_entry": round(bt["entry_fill"], 4) if pd.notna(bt["entry_fill"]) else np.nan,
            "bt_exit": round(bt["exit_fill"], 4) if pd.notna(bt["exit_fill"]) else np.nan,
            "bt_bars": int(bt["bars_held"]),
            "bt_return_pct": round(bt["return_pct"], 2) if pd.notna(bt["return_pct"]) else np.nan,
            "bt_R": round(bt["R"], 2) if pd.notna(bt["R"]) else np.nan,
            "bt_MFE_R": round(bt["MFE_R"], 2) if pd.notna(bt["MFE_R"]) else np.nan,
            "bt_MAE_R": round(bt["MAE_R"], 2) if pd.notna(bt["MAE_R"]) else np.nan,
            "bt_exit_rule": bt.get("exit_rule", bt["outcome"]),
            "risk_model": risk_model,
            "detector": sig.detector,
            "notes": sig.notes,
        })
    return pd.DataFrame(rows)


def summarize_backtest_by_pattern(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty or "bt_R" not in results.columns:
        return pd.DataFrame()

    testable = results[pd.to_numeric(results["bt_R"], errors="coerce").notna()].copy()
    if testable.empty:
        return pd.DataFrame()

    grouped = testable.groupby("pattern", dropna=False)
    rows = []
    for pattern, group in grouped:
        wins = group[group["bt_R"] > 0]
        losses = group[group["bt_R"] <= 0]
        rows.append({
            "pattern": pattern,
            "trades": int(len(group)),
            "win_rate": round((len(wins) / len(group)) * 100.0, 1),
            "target_rate": round((group["bt_outcome"].eq("target").mean()) * 100.0, 1),
            "stop_rate": round((group["bt_outcome"].eq("stop").mean()) * 100.0, 1),
            "avg_R": round(group["bt_R"].mean(), 2),
            "median_R": round(group["bt_R"].median(), 2),
            "avg_return_pct": round(group["bt_return_pct"].mean(), 2),
            "avg_MFE_R": round(group["bt_MFE_R"].mean(), 2),
            "avg_MAE_R": round(group["bt_MAE_R"].mean(), 2),
            "payoff_ratio": round(wins["bt_R"].mean() / abs(losses["bt_R"].mean()), 2) if not wins.empty and not losses.empty and losses["bt_R"].mean() != 0 else np.nan,
            "minervini_pass_rate": round((group["minervini"].eq("PASS").mean()) * 100.0, 1),
        })
    return pd.DataFrame(rows).sort_values(["avg_R", "win_rate", "trades"], ascending=[False, False, False]).reset_index(drop=True)


def summarize_strategy_performance_by_pattern(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty or "bt_R" not in results.columns:
        return pd.DataFrame()

    testable = results[pd.to_numeric(results["bt_R"], errors="coerce").notna()].copy()
    if testable.empty:
        return pd.DataFrame()

    testable["datetime"] = pd.to_datetime(testable["datetime"])
    rows = []
    for pattern, group in testable.sort_values("datetime").groupby("pattern", dropna=False):
        r_values = group["bt_R"].astype(float).values
        returns = group["bt_return_pct"].astype(float).fillna(0.0).values / 100.0
        equity = np.cumprod(1.0 + returns)
        peak = np.maximum.accumulate(equity)
        drawdown = equity / np.maximum(peak, 1e-9) - 1.0
        wins = group[group["bt_R"] > 0]
        losses = group[group["bt_R"] <= 0]
        gross_win = wins["bt_R"].sum()
        gross_loss = abs(losses["bt_R"].sum())
        date_span_days = max((group["datetime"].max() - group["datetime"].min()).days, 1)
        rows.append({
            "strategy": pattern,
            "trades": int(len(group)),
            "expectancy_R": round(float(np.mean(r_values)), 2),
            "total_R": round(float(np.sum(r_values)), 2),
            "profit_factor": round(float(gross_win / gross_loss), 2) if gross_loss > 0 else np.nan,
            "win_rate": round(float((group["bt_R"] > 0).mean() * 100.0), 1),
            "avg_win_R": round(float(wins["bt_R"].mean()), 2) if not wins.empty else np.nan,
            "avg_loss_R": round(float(losses["bt_R"].mean()), 2) if not losses.empty else np.nan,
            "max_drawdown_pct": round(float(drawdown.min() * 100.0), 2),
            "compounded_return_pct": round(float((equity[-1] - 1.0) * 100.0), 2) if len(equity) else np.nan,
            "avg_bars_held": round(float(group["bt_bars"].mean()), 1),
            "trades_per_year": round(float(len(group) / date_span_days * 365.25), 1),
            "target_rate": round(float(group["bt_outcome"].eq("target").mean() * 100.0), 1),
            "stop_rate": round(float(group["bt_outcome"].eq("stop").mean() * 100.0), 1),
            "support_break_rate": round(float(group["bt_outcome"].eq("support_break").mean() * 100.0), 1),
            "minervini_pass_rate": round(float(group["minervini"].eq("PASS").mean() * 100.0), 1),
        })
    return pd.DataFrame(rows).sort_values(["expectancy_R", "profit_factor", "trades"], ascending=[False, False, False]).reset_index(drop=True)


# ============================================================
# Chart rendering
# ============================================================

def resolve_overlaps(signals: List[PatternSignal], overlap_bars: int = 3) -> Tuple[List[PatternSignal], List[PatternSignal]]:
    primary = []
    secondary = []
    for sig in sorted(signals, key=lambda x: x.confidence, reverse=True):
        overlaps = any(abs(sig.breakout_idx - p.breakout_idx) <= overlap_bars for p in primary)
        if overlaps:
            secondary.append(sig)
        else:
            primary.append(sig)
    return sorted(primary, key=lambda s: s.breakout_idx), sorted(secondary, key=lambda s: s.breakout_idx)


def get_visible_y_range(df_display: pd.DataFrame, chart_scale: str, clip_outliers: bool = True) -> Optional[list]:
    if df_display.empty:
        return None
    lows = df_display["low"].astype(float)
    highs = df_display["high"].astype(float)
    if clip_outliers and len(df_display) > 80:
        low = float(np.nanpercentile(lows, 1))
        high = float(np.nanpercentile(highs, 99))
    else:
        low = float(lows.min())
        high = float(highs.max())
    if not np.isfinite(low) or not np.isfinite(high) or low <= 0 or high <= 0:
        return None
    if chart_scale == "Logarithmic":
        pad = 0.05
        return [np.log10(low * (1 - pad)), np.log10(high * (1 + pad))]
    pad = (high - low) * 0.06
    return [low - pad, high + pad]


def is_price_visible(y: float, y_range: Optional[list], chart_scale: str) -> bool:
    if y_range is None or not np.isfinite(y) or y <= 0:
        return True
    y_val = np.log10(y) if chart_scale == "Logarithmic" else y
    return y_range[0] <= y_val <= y_range[1]


def style_for_pattern(pattern_name: str, direction: str) -> Tuple[str, str, str]:
    if pattern_name == "High Tight Flag":
        return "#ffd84d", "star", "HTF"
    if pattern_name == "Cup with Handle":
        return "#38bdf8", "circle", "CUP"
    if pattern_name == "Inverted Cup with Handle":
        return "#f97316", "x", "ICUP"
    if pattern_name == "Bull Pennant":
        return "#a78bfa", "diamond", "BPEN"
    if pattern_name == "Bear Pennant":
        return "#f472b6", "diamond", "RPEN"
    if direction == "LONG":
        return "#24d06b", "triangle-up", "BF"
    return "#ff4747", "triangle-down", "BRF"


def pattern_legend_rows() -> List[Dict]:
    rows = []
    for name, direction in [
        ("Bull Flag", "LONG"),
        ("Bear Flag", "SHORT"),
        ("High Tight Flag", "LONG"),
        ("Cup with Handle", "LONG"),
        ("Inverted Cup with Handle", "SHORT"),
        ("Bull Pennant", "LONG"),
        ("Bear Pennant", "SHORT"),
    ]:
        color, marker, label = style_for_pattern(name, direction)
        rows.append({"Pattern": name, "Code": label, "Marker": marker, "Color": color})
    return rows


def hover_card(sig: PatternSignal) -> str:
    rr_text = f"{sig.expected_r:.2f}R"
    return (
        f"<b>{sig.pattern_name}</b><br>"
        f"Status: {sig.lifecycle}<br>"
        f"Direction: {sig.direction}<br>"
        f"Confidence: {sig.confidence:.0%}<br>"
        f"Detector: {sig.detector}<br>"
        f"<br>Entry / Pivot: {sig.entry_price:.2f}<br>"
        f"Stop: {sig.stop_price:.2f}<br>"
        f"Target: {sig.target_price:.2f}<br>"
        f"Expected/Realized R: {rr_text}<br>"
        f"<br>Quality: {sig.quality_score:.2f}<br>"
        f"Volume: {sig.volume_score:.2f}<br>"
        f"Trend: {sig.trend_score:.2f}<br>"
        f"Matrix: {sig.matrix_score:.2f}<br>"
        f"<br>{sig.notes}<extra></extra>"
    )


def make_clean_chart(
    df_full: pd.DataFrame,
    df_display: pd.DataFrame,
    signals: List[PatternSignal],
    symbol: str,
    chart_scale: str,
    show_geometry: bool = False,
    show_trade_levels: bool = False,
    selected_signal_key: Optional[str] = None,
    enabled_patterns: Optional[List[str]] = None,
) -> go.Figure:
    if enabled_patterns:
        signals = [s for s in signals if s.pattern_name in enabled_patterns]

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.025, row_heights=[0.78, 0.22])

    fig.add_trace(
        go.Candlestick(
            x=df_display["datetime"], open=df_display["open"], high=df_display["high"], low=df_display["low"], close=df_display["close"],
            name=symbol, increasing_line_color="#00b386", decreasing_line_color="#ff4d4d", increasing_fillcolor="#00b386", decreasing_fillcolor="#ff4d4d",
        ), row=1, col=1,
    )
    fig.add_trace(go.Scatter(x=df_display["datetime"], y=df_display["ema20"], mode="lines", name="EMA 20", line=dict(width=1.1, color="#ff5b5b")), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_display["datetime"], y=df_display["ema50"], mode="lines", name="EMA 50", line=dict(width=1.1, color="#3f6cff")), row=1, col=1)
    if "ema200" in df_display.columns:
        fig.add_trace(go.Scatter(x=df_display["datetime"], y=df_display["ema200"], mode="lines", name="EMA 200", line=dict(width=1.0, color="#94a3b8", dash="dot")), row=1, col=1)

    volume_colors = np.where(df_display["close"] >= df_display["open"], "#00b386", "#ff4d4d")
    fig.add_trace(go.Bar(x=df_display["datetime"], y=df_display["volume"], name="Volume", marker_color=volume_colors, opacity=0.50, showlegend=False), row=2, col=1)

    primary, secondary = resolve_overlaps(signals)
    legend_added = {}
    y_range = get_visible_y_range(df_display, chart_scale, clip_outliers=True)

    def signal_key(sig: PatternSignal) -> str:
        return f"{sig.symbol}|{pd.Timestamp(df_full['datetime'].iloc[sig.breakout_idx]).date()}|{sig.pattern_name}|{sig.confidence:.3f}"

    for sig in primary:
        color, marker_symbol, label = style_for_pattern(sig.pattern_name, sig.direction)
        is_selected = selected_signal_key == signal_key(sig)
        breakout_time = df_full["datetime"].iloc[sig.breakout_idx]
        breakout_price = df_full["close"].iloc[sig.breakout_idx]

        # Optional geometry layer; never controls y-axis because y-axis range is explicitly candle-only.
        if show_geometry:
            geom_start = max(sig.pivot_idx, sig.start_idx, 0)
            geom_end = min(sig.end_idx, len(df_full) - 1)
            if geom_end > geom_start:
                x_seg = df_full["datetime"].iloc[geom_start:geom_end + 1]
                y_high = df_full["high"].iloc[geom_start:geom_end + 1]
                y_low = df_full["low"].iloc[geom_start:geom_end + 1]
                fig.add_trace(go.Scatter(x=x_seg, y=y_high, mode="lines", line=dict(width=2.0 if is_selected else 1.1, color=color, dash="dot"), showlegend=False, hoverinfo="skip", cliponaxis=True), row=1, col=1)
                fig.add_trace(go.Scatter(x=x_seg, y=y_low, mode="lines", line=dict(width=2.0 if is_selected else 1.1, color=color, dash="dot"), showlegend=False, hoverinfo="skip", cliponaxis=True), row=1, col=1)

        # Invisible pivot/entry hover zone. This gives rich details when mouse enters pattern area without visible boxes.
        zone_x0 = df_full["datetime"].iloc[max(sig.start_idx, 0)]
        zone_x1 = df_full["datetime"].iloc[min(sig.breakout_idx + 5, len(df_full) - 1)]
        zone_half = max(abs(sig.entry_price - sig.stop_price) * 0.12, sig.entry_price * 0.002)
        zone_low = sig.entry_price - zone_half
        zone_high = sig.entry_price + zone_half
        if is_price_visible(sig.entry_price, y_range, chart_scale):
            fig.add_trace(
                go.Scatter(
                    x=[zone_x0, zone_x1, zone_x1, zone_x0, zone_x0],
                    y=[zone_low, zone_low, zone_high, zone_high, zone_low],
                    fill="toself",
                    fillcolor="rgba(230,184,0,0.001)",
                    line=dict(width=0, color="rgba(230,184,0,0)"),
                    mode="lines",
                    showlegend=False,
                    hovertemplate=hover_card(sig),
                    name="Pivot hover zone",
                    cliponaxis=True,
                ), row=1, col=1,
            )

        # Optional trade levels, clipped to candle-only visible price range.
        if show_trade_levels:
            x1_idx = min(len(df_full) - 1, sig.breakout_idx + 20)
            for y, dash, line_color in [
                (sig.entry_price, "dash", "#e6b800"),
                (sig.stop_price, "dot", "#ff4747"),
                (sig.target_price, "dash", "#24d06b"),
            ]:
                if is_price_visible(y, y_range, chart_scale):
                    fig.add_trace(
                        go.Scatter(
                            x=[df_full["datetime"].iloc[sig.breakout_idx], df_full["datetime"].iloc[x1_idx]],
                            y=[y, y],
                            mode="lines",
                            line=dict(width=1.3 if is_selected else 1.0, dash=dash, color=line_color),
                            showlegend=False,
                            hoverinfo="skip",
                            cliponaxis=True,
                        ), row=1, col=1,
                    )

        # Clean chart marker only. Pattern detail stays in hover.
        fig.add_trace(
            go.Scatter(
                x=[breakout_time],
                y=[breakout_price],
                mode="markers+text",
                marker=dict(size=(19 if is_selected else 15) if sig.pattern_name == "High Tight Flag" else (17 if is_selected else 12), symbol=marker_symbol, color=color, line=dict(width=2 if is_selected else 1, color="#ffffff")),
                text=[label],
                textposition="top center",
                textfont=dict(size=11 if is_selected else 9, color=color),
                name=sig.pattern_name,
                showlegend=not legend_added.get(sig.pattern_name, False),
                hovertemplate=hover_card(sig),
                cliponaxis=True,
            ), row=1, col=1,
        )
        legend_added[sig.pattern_name] = True

    for sig in secondary:
        color, _, _ = style_for_pattern(sig.pattern_name, sig.direction)
        fig.add_trace(
            go.Scatter(
                x=[df_full["datetime"].iloc[sig.breakout_idx]],
                y=[df_full["close"].iloc[sig.breakout_idx]],
                mode="markers",
                marker=dict(size=7, symbol="diamond", color=color, opacity=0.70),
                showlegend=False,
                hovertemplate="<b>Overlapping pattern</b><br>" + hover_card(sig).replace("<extra></extra>", "") + "<br>Shown as secondary because higher-confidence setup overlaps.<extra></extra>",
                cliponaxis=True,
            ), row=1, col=1,
        )

    fig.update_layout(
        title=f"{symbol} · Institutional Pattern Workbench · Symbols Only by Default",
        template="plotly_dark",
        height=860,
        dragmode="pan",
        hovermode="closest",
        xaxis_rangeslider_visible=False,
        margin=dict(l=20, r=74, t=55, b=30),
        plot_bgcolor="#0d1117",
        paper_bgcolor="#0d1117",
        font=dict(color="#d7dde8"),
        legend=dict(orientation="v", yanchor="top", y=0.98, xanchor="left", x=1.01, font=dict(size=10), bgcolor="rgba(17,24,39,0.75)", bordercolor="rgba(255,255,255,0.12)", borderwidth=1),
    )
    fig.update_yaxes(row=1, col=1, side="right", type="log" if chart_scale == "Logarithmic" else "linear", range=y_range, fixedrange=False, showgrid=True, gridcolor="rgba(255,255,255,0.08)", zeroline=False, title="Price")
    fig.update_yaxes(row=2, col=1, side="right", title="Volume", fixedrange=True, showgrid=True, gridcolor="rgba(255,255,255,0.05)", zeroline=False)
    fig.update_xaxes(row=1, col=1, fixedrange=False, showgrid=True, gridcolor="rgba(255,255,255,0.08)")
    fig.update_xaxes(
        row=2, col=1, fixedrange=False, showgrid=True, gridcolor="rgba(255,255,255,0.08)",
        range=[df_display["datetime"].min(), df_display["datetime"].max()] if not df_display.empty else None,
        rangeselector=dict(
            buttons=[
                dict(count=1, label="1M", step="month", stepmode="backward"),
                dict(count=3, label="3M", step="month", stepmode="backward"),
                dict(count=6, label="6M", step="month", stepmode="backward"),
                dict(count=1, label="1Y", step="year", stepmode="backward"),
                dict(step="all", label="All"),
            ],
            bgcolor="#111827", activecolor="#2563eb", font=dict(color="#d7dde8"),
        ),
    )
    return fig


def render_matrix(matrix: np.ndarray):
    fig = go.Figure(data=go.Heatmap(z=matrix, showscale=False, colorscale="Viridis"))
    fig.update_layout(template="plotly_dark", height=310, margin=dict(l=10, r=10, t=30, b=10), title="Latest 100×100 Normalized Matrix", xaxis_title="Time", yaxis_title="Price Band", plot_bgcolor="#0d1117", paper_bgcolor="#0d1117")
    st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True, "displayModeBar": True, "displaylogo": False})


# ============================================================
# App
# ============================================================
