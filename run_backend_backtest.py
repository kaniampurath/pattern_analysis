"""
Headless pattern-system backtest runner.

Runs the TradingView large-cap universe through the same data, indicator,
detector, risk, and analytics stack used by the Streamlit app.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from testv4_utils import (
    DEFAULT_DB,
    DEFAULT_REDIS_URL,
    DEFAULT_START_DATE,
    TRADINGVIEW_LARGE_CAP_US,
    add_indicators,
    cache_indicator_frame,
    fetch_eodhd_market_data,
    fetch_ohlcv_from_mysql,
    get_mysql_connection,
    get_redis_client,
    indicator_cache_key,
    load_cached_indicator_frame,
    run_all_detectors,
    summarize_backtest_by_pattern,
    summarize_signals,
    summarize_strategy_performance_by_pattern,
)


DEFAULT_DETECTOR_PARAMS = {
    "detect_flags": True,
    "detect_high_tight": True,
    "detect_cups": True,
    "detect_pennants": True,
    "min_pole_return_pct": 8.0,
    "max_flag_depth_pct": 35.0,
    "min_flag_bars": 4,
    "max_flag_bars": 30,
    "min_confidence": 0.55,
    "min_gap_bars": 8,
    "max_patterns": 1000,
    "include_forming_patterns": False,
    "require_breakout_volume": False,
    "breakout_volume_min_ratio": 1.2,
    "require_adx": False,
    "min_trend_score": 0.55,
    "require_minervini_template": False,
    "high_tight_min_pole_pct": 80.0,
    "high_tight_max_depth_pct": 25.0,
    "cup_min_bars": 45,
    "cup_max_bars": 160,
    "cup_lip_tolerance_pct": 6.0,
    "cup_prior_uptrend_min_pct": 25.0,
    "pennant_min_bars": 5,
    "pennant_max_bars": 25,
    "pennant_max_width_ratio": 0.85,
    "pennant_max_width_pct": 0.08,
}


DEFAULT_BACKTEST_CONFIG = {
    "backtest_hold_bars": 60,
    "risk_model": "CAN SLIM sell rules",
    "initial_loss_pct": 7.0,
    "profit_target_pct": 20.0,
    "trail_activation_pct": 11.0,
    "raised_stop_loss_pct": 5.0,
    "trailing_high_pct": 14.5,
    "eight_week_hold": True,
    "use_50dma_heavy_volume_exit": True,
    "heavy_volume_ratio": 1.5,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run backend pattern strategy backtest.")
    parser.add_argument("--source", choices=["mysql", "eodhd"], default="mysql")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", default=str(pd.Timestamp.today().date()))
    parser.add_argument("--timeframe", default="Daily")
    parser.add_argument("--max-symbols", type=int, default=len(TRADINGVIEW_LARGE_CAP_US))
    parser.add_argument("--symbols", default="", help="Optional comma-separated symbols. Defaults to TradingView large-cap universe.")
    parser.add_argument("--output-dir", default="backtest_runs")
    parser.add_argument("--db-host", default=DEFAULT_DB["host"])
    parser.add_argument("--db-user", default=DEFAULT_DB["user"])
    parser.add_argument("--db-password", default=DEFAULT_DB["password"])
    parser.add_argument("--db-name", default=DEFAULT_DB["database"])
    parser.add_argument("--db-port", type=int, default=DEFAULT_DB["port"])
    parser.add_argument("--db-table", default=DEFAULT_DB["table"])
    parser.add_argument("--redis-url", default=DEFAULT_REDIS_URL)
    parser.add_argument("--no-redis", action="store_true")
    parser.add_argument("--indicator-cache-ttl", type=int, default=86400)
    parser.add_argument("--skip-db-store", action="store_true")
    return parser.parse_args()


def write_status(run_dir: Path, payload: dict) -> None:
    status_path = run_dir / "status.json"
    temp_path = run_dir / "status.json.tmp"
    temp_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    temp_path.replace(status_path)


def minervini_correlation_by_pattern(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        return pd.DataFrame()

    rows = []
    testable = results.copy()
    testable["bt_R"] = pd.to_numeric(testable["bt_R"], errors="coerce")
    testable["minervini_score"] = pd.to_numeric(testable["minervini_score"], errors="coerce")
    testable = testable.dropna(subset=["bt_R", "minervini_score"])
    for pattern, group in testable.groupby("pattern", dropna=False):
        corr = group["minervini_score"].corr(group["bt_R"]) if len(group) >= 3 else np.nan
        pass_group = group[group["minervini"] == "PASS"]
        fail_group = group[group["minervini"] == "FAIL"]
        rows.append({
            "pattern": pattern,
            "trades": int(len(group)),
            "minervini_score_corr_to_R": round(float(corr), 3) if pd.notna(corr) else np.nan,
            "pass_trades": int(len(pass_group)),
            "pass_avg_R": round(float(pass_group["bt_R"].mean()), 2) if not pass_group.empty else np.nan,
            "fail_trades": int(len(fail_group)),
            "fail_avg_R": round(float(fail_group["bt_R"].mean()), 2) if not fail_group.empty else np.nan,
            "pass_minus_fail_R": round(float(pass_group["bt_R"].mean() - fail_group["bt_R"].mean()), 2) if not pass_group.empty and not fail_group.empty else np.nan,
        })
    return pd.DataFrame(rows).sort_values(["pass_minus_fail_R", "minervini_score_corr_to_R"], ascending=[False, False])


def pattern_characteristics(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        return pd.DataFrame()

    numeric_cols = [
        "confidence", "quality", "volume", "trend", "matrix", "minervini_score",
        "bt_R", "bt_return_pct", "bt_MFE_R", "bt_MAE_R", "bt_bars",
    ]
    frame = results.copy()
    for col in numeric_cols:
        if col in frame.columns:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")

    rows = []
    for pattern, group in frame.groupby("pattern", dropna=False):
        rows.append({
            "pattern": pattern,
            "signals": int(len(group)),
            "avg_confidence": round(float(group["confidence"].mean()), 3),
            "avg_quality": round(float(group["quality"].mean()), 3),
            "avg_volume_score": round(float(group["volume"].mean()), 3),
            "avg_trend_score": round(float(group["trend"].mean()), 3),
            "avg_matrix_score": round(float(group["matrix"].mean()), 3),
            "avg_minervini_score": round(float(group["minervini_score"].mean()), 3),
            "avg_R": round(float(group["bt_R"].mean()), 2),
            "median_R": round(float(group["bt_R"].median()), 2),
            "avg_MFE_R": round(float(group["bt_MFE_R"].mean()), 2),
            "avg_MAE_R": round(float(group["bt_MAE_R"].mean()), 2),
            "avg_bars": round(float(group["bt_bars"].mean()), 1),
            "target_rate": round(float(group["bt_outcome"].eq("target").mean() * 100.0), 1),
            "stop_rate": round(float(group["bt_outcome"].eq("stop").mean() * 100.0), 1),
            "support_break_rate": round(float(group["bt_outcome"].eq("support_break").mean() * 100.0), 1),
        })
    return pd.DataFrame(rows).sort_values(["avg_R", "signals"], ascending=[False, False])


def symbol_performance(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        return pd.DataFrame()

    frame = results.copy()
    frame["bt_R"] = pd.to_numeric(frame["bt_R"], errors="coerce")
    frame["bt_return_pct"] = pd.to_numeric(frame["bt_return_pct"], errors="coerce")
    frame["bt_bars"] = pd.to_numeric(frame["bt_bars"], errors="coerce")
    frame = frame.dropna(subset=["bt_R"])
    rows = []
    for symbol, group in frame.sort_values("datetime").groupby("symbol", dropna=False):
        wins = group[group["bt_R"] > 0]
        losses = group[group["bt_R"] <= 0]
        gross_win = wins["bt_R"].sum()
        gross_loss = abs(losses["bt_R"].sum())
        returns = group["bt_return_pct"].fillna(0.0).values / 100.0
        equity = np.cumprod(1.0 + returns)
        peak = np.maximum.accumulate(equity) if len(equity) else np.array([1.0])
        drawdown = equity / np.maximum(peak, 1e-9) - 1.0 if len(equity) else np.array([0.0])
        pattern_rank = group.groupby("pattern")["bt_R"].mean().sort_values(ascending=False)
        rows.append({
            "symbol": symbol,
            "trades": int(len(group)),
            "expectancy_R": round(float(group["bt_R"].mean()), 2),
            "total_R": round(float(group["bt_R"].sum()), 2),
            "profit_factor": round(float(gross_win / gross_loss), 2) if gross_loss > 0 else np.nan,
            "win_rate": round(float((group["bt_R"] > 0).mean() * 100.0), 1),
            "max_drawdown_pct": round(float(drawdown.min() * 100.0), 2),
            "avg_bars_held": round(float(group["bt_bars"].mean()), 1),
            "minervini_pass_rate": round(float(group["minervini"].eq("PASS").mean() * 100.0), 1),
            "best_pattern": str(pattern_rank.index[0]) if not pattern_rank.empty else "",
            "best_pattern_avg_R": round(float(pattern_rank.iloc[0]), 2) if not pattern_rank.empty else np.nan,
        })
    return pd.DataFrame(rows).sort_values(["expectancy_R", "trades"], ascending=[False, False])


def ensure_backend_tables(conn) -> None:
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pattern_backend_runs (
            run_id VARCHAR(64) PRIMARY KEY,
            started_at DATETIME,
            completed_at DATETIME,
            source VARCHAR(24),
            start_date DATE,
            end_date DATE,
            universe_count INT,
            signals INT,
            patterns INT,
            status VARCHAR(24),
            output_dir TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pattern_symbol_performance (
            run_id VARCHAR(64),
            symbol VARCHAR(32),
            trades INT,
            expectancy_R DOUBLE,
            total_R DOUBLE,
            profit_factor DOUBLE,
            win_rate DOUBLE,
            max_drawdown_pct DOUBLE,
            avg_bars_held DOUBLE,
            minervini_pass_rate DOUBLE,
            best_pattern VARCHAR(128),
            best_pattern_avg_R DOUBLE,
            PRIMARY KEY (run_id, symbol)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pattern_overall_performance (
            run_id VARCHAR(64),
            pattern VARCHAR(128),
            trades INT,
            expectancy_R DOUBLE,
            total_R DOUBLE,
            profit_factor DOUBLE,
            win_rate DOUBLE,
            avg_win_R DOUBLE,
            avg_loss_R DOUBLE,
            max_drawdown_pct DOUBLE,
            compounded_return_pct DOUBLE,
            avg_bars_held DOUBLE,
            trades_per_year DOUBLE,
            target_rate DOUBLE,
            stop_rate DOUBLE,
            support_break_rate DOUBLE,
            minervini_pass_rate DOUBLE,
            PRIMARY KEY (run_id, pattern)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pattern_minervini_correlation (
            run_id VARCHAR(64),
            pattern VARCHAR(128),
            trades INT,
            minervini_score_corr_to_R DOUBLE,
            pass_trades INT,
            pass_avg_R DOUBLE,
            fail_trades INT,
            fail_avg_R DOUBLE,
            pass_minus_fail_R DOUBLE,
            PRIMARY KEY (run_id, pattern)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pattern_signal_trade_log (
            run_id VARCHAR(64),
            symbol VARCHAR(32),
            signal_date DATETIME,
            pattern VARCHAR(128),
            direction VARCHAR(12),
            risk_model VARCHAR(64),
            bt_outcome VARCHAR(64),
            bt_exit_rule VARCHAR(96),
            bt_R DOUBLE,
            bt_return_pct DOUBLE,
            bt_bars INT,
            confidence DOUBLE,
            minervini VARCHAR(12),
            entry_price DOUBLE,
            stop_price DOUBLE,
            target_price DOUBLE,
            KEY idx_run_symbol (run_id, symbol),
            KEY idx_run_pattern (run_id, pattern)
        )
    """)
    conn.commit()
    cur.close()


def none_if_nan(value):
    if pd.isna(value):
        return None
    if isinstance(value, np.generic):
        return value.item()
    return value


def store_backend_results(conn, run_id: str, args, run_dir: Path, results: pd.DataFrame, strategy: pd.DataFrame, symbol_perf: pd.DataFrame, trend_corr: pd.DataFrame, started_at: datetime) -> None:
    ensure_backend_tables(conn)
    cur = conn.cursor()
    cur.execute(
        """
        REPLACE INTO pattern_backend_runs
        (run_id, started_at, completed_at, source, start_date, end_date, universe_count, signals, patterns, status, output_dir)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            run_id,
            started_at,
            datetime.now(),
            args.source,
            args.start_date,
            args.end_date,
            args.max_symbols,
            int(len(results)),
            int(results["pattern"].nunique()) if not results.empty else 0,
            "complete",
            str(run_dir.resolve()),
        ),
    )

    if not symbol_perf.empty:
        cur.executemany(
            """
            REPLACE INTO pattern_symbol_performance
            (run_id, symbol, trades, expectancy_R, total_R, profit_factor, win_rate, max_drawdown_pct,
             avg_bars_held, minervini_pass_rate, best_pattern, best_pattern_avg_R)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            [
                (
                    run_id,
                    row["symbol"],
                    int(row["trades"]),
                    none_if_nan(row["expectancy_R"]),
                    none_if_nan(row["total_R"]),
                    none_if_nan(row["profit_factor"]),
                    none_if_nan(row["win_rate"]),
                    none_if_nan(row["max_drawdown_pct"]),
                    none_if_nan(row["avg_bars_held"]),
                    none_if_nan(row["minervini_pass_rate"]),
                    row.get("best_pattern", ""),
                    none_if_nan(row.get("best_pattern_avg_R")),
                )
                for _, row in symbol_perf.iterrows()
            ],
        )

    if not strategy.empty:
        cur.executemany(
            """
            REPLACE INTO pattern_overall_performance
            (run_id, pattern, trades, expectancy_R, total_R, profit_factor, win_rate, avg_win_R, avg_loss_R,
             max_drawdown_pct, compounded_return_pct, avg_bars_held, trades_per_year, target_rate,
             stop_rate, support_break_rate, minervini_pass_rate)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            [
                (
                    run_id,
                    row["strategy"],
                    int(row["trades"]),
                    none_if_nan(row["expectancy_R"]),
                    none_if_nan(row["total_R"]),
                    none_if_nan(row["profit_factor"]),
                    none_if_nan(row["win_rate"]),
                    none_if_nan(row["avg_win_R"]),
                    none_if_nan(row["avg_loss_R"]),
                    none_if_nan(row["max_drawdown_pct"]),
                    none_if_nan(row["compounded_return_pct"]),
                    none_if_nan(row["avg_bars_held"]),
                    none_if_nan(row["trades_per_year"]),
                    none_if_nan(row["target_rate"]),
                    none_if_nan(row["stop_rate"]),
                    none_if_nan(row["support_break_rate"]),
                    none_if_nan(row["minervini_pass_rate"]),
                )
                for _, row in strategy.iterrows()
            ],
        )

    if not trend_corr.empty:
        cur.executemany(
            """
            REPLACE INTO pattern_minervini_correlation
            (run_id, pattern, trades, minervini_score_corr_to_R, pass_trades, pass_avg_R,
             fail_trades, fail_avg_R, pass_minus_fail_R)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            [
                (
                    run_id,
                    row["pattern"],
                    int(row["trades"]),
                    none_if_nan(row["minervini_score_corr_to_R"]),
                    int(row["pass_trades"]),
                    none_if_nan(row["pass_avg_R"]),
                    int(row["fail_trades"]),
                    none_if_nan(row["fail_avg_R"]),
                    none_if_nan(row["pass_minus_fail_R"]),
                )
                for _, row in trend_corr.iterrows()
            ],
        )

    cur.execute("DELETE FROM pattern_signal_trade_log WHERE run_id=%s", (run_id,))
    if not results.empty:
        trade_cols = [
            "symbol", "datetime", "pattern", "direction", "risk_model", "bt_outcome", "bt_exit_rule",
            "bt_R", "bt_return_pct", "bt_bars", "confidence", "minervini", "entry", "stop", "target",
        ]
        cur.executemany(
            """
            INSERT INTO pattern_signal_trade_log
            (run_id, symbol, signal_date, pattern, direction, risk_model, bt_outcome, bt_exit_rule,
             bt_R, bt_return_pct, bt_bars, confidence, minervini, entry_price, stop_price, target_price)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            [
                (
                    run_id,
                    row["symbol"],
                    pd.Timestamp(row["datetime"]).to_pydatetime(),
                    row["pattern"],
                    row["direction"],
                    row["risk_model"],
                    row["bt_outcome"],
                    row["bt_exit_rule"],
                    none_if_nan(row["bt_R"]),
                    none_if_nan(row["bt_return_pct"]),
                    int(row["bt_bars"]) if pd.notna(row["bt_bars"]) else None,
                    none_if_nan(row["confidence"]),
                    row["minervini"],
                    none_if_nan(row["entry"]),
                    none_if_nan(row["stop"]),
                    none_if_nan(row["target"]),
                )
                for _, row in results[trade_cols].iterrows()
            ],
        )

    conn.commit()
    cur.close()


def main() -> int:
    args = parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] if args.symbols else TRADINGVIEW_LARGE_CAP_US[:args.max_symbols]

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_id = f"pattern_system_{timestamp}"
    run_dir = Path(args.output_dir) / f"pattern_system_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now()
    redis_client = None if args.no_redis else get_redis_client(args.redis_url, raise_on_error=False)

    all_results = []
    failures = []
    symbol_status = [
        {
            "order": idx,
            "symbol": symbol,
            "status": "pending",
            "cache": "",
            "bars": 0,
            "signals": 0,
            "error": "",
            "started_at": "",
            "completed_at": "",
        }
        for idx, symbol in enumerate(symbols, start=1)
    ]
    status = {
        "run_id": run_id,
        "started_at": started_at,
        "source": args.source,
        "redis_enabled": redis_client is not None,
        "symbols_requested": len(symbols),
        "symbols_processed": 0,
        "symbols_completed": 0,
        "symbols_failed": 0,
        "cache_hits": 0,
        "cache_misses": 0,
        "current_symbol": "",
        "symbol_status": symbol_status,
        "run_dir": str(run_dir.resolve()),
        "state": "running",
    }
    write_status(run_dir, status)

    for index, symbol in enumerate(symbols, start=1):
        symbol_row = symbol_status[index - 1]
        symbol_row["status"] = "running"
        symbol_row["started_at"] = datetime.now()
        status["current_symbol"] = symbol
        status["updated_at"] = datetime.now()
        write_status(run_dir, status)
        try:
            cache_key = indicator_cache_key(symbol, args.timeframe, args.start_date, args.end_date)
            df = load_cached_indicator_frame(redis_client, cache_key)
            if df is not None and not df.empty:
                status["cache_hits"] += 1
                symbol_row["cache"] = "hit"
            else:
                status["cache_misses"] += 1
                symbol_row["cache"] = "miss"
                if args.source == "mysql":
                    df = fetch_ohlcv_from_mysql(
                        host=args.db_host,
                        user=args.db_user,
                        password=args.db_password,
                        database=args.db_name,
                        port=args.db_port,
                        table=args.db_table,
                        symbol=symbol,
                        start_date=args.start_date,
                        end_date=args.end_date,
                    )
                else:
                    df = fetch_eodhd_market_data(symbol, args.timeframe, args.start_date)
                df = add_indicators(df)
                cache_indicator_frame(redis_client, cache_key, df, ttl_seconds=args.indicator_cache_ttl)

            signals = run_all_detectors(df, symbol, args.timeframe, DEFAULT_DETECTOR_PARAMS)
            summary = summarize_signals(df, signals, **DEFAULT_BACKTEST_CONFIG)
            if not summary.empty:
                all_results.append(summary)
            symbol_row["bars"] = int(len(df))
            symbol_row["signals"] = int(len(summary)) if summary is not None else 0
            symbol_row["status"] = "completed"
            symbol_row["completed_at"] = datetime.now()
        except Exception as exc:
            failures.append({"symbol": symbol, "error": str(exc)})
            symbol_row["status"] = "failed"
            symbol_row["error"] = str(exc)
            symbol_row["completed_at"] = datetime.now()

        status["symbols_completed"] = sum(1 for row in symbol_status if row["status"] == "completed")
        status["symbols_failed"] = sum(1 for row in symbol_status if row["status"] == "failed")
        status["symbols_processed"] = status["symbols_completed"] + status["symbols_failed"]
        status["last_symbol"] = symbol
        status["updated_at"] = datetime.now()
        write_status(run_dir, status)

    results = pd.concat(all_results, ignore_index=True) if all_results else pd.DataFrame()
    strategy = summarize_strategy_performance_by_pattern(results)
    by_pattern = summarize_backtest_by_pattern(results)
    trend_corr = minervini_correlation_by_pattern(results)
    characteristics = pattern_characteristics(results)
    symbol_perf = symbol_performance(results)
    failures_df = pd.DataFrame(failures)

    results.to_csv(run_dir / "signal_trade_log.csv", index=False)
    strategy.to_csv(run_dir / "pattern_strategy_performance.csv", index=False)
    by_pattern.to_csv(run_dir / "pattern_backtest_summary.csv", index=False)
    trend_corr.to_csv(run_dir / "minervini_correlation_by_pattern.csv", index=False)
    characteristics.to_csv(run_dir / "pattern_characteristics.csv", index=False)
    symbol_perf.to_csv(run_dir / "symbol_performance.csv", index=False)
    failures_df.to_csv(run_dir / "failures.csv", index=False)

    db_store_status = "skipped"
    if not args.skip_db_store:
        try:
            conn = get_mysql_connection(args.db_host, args.db_user, args.db_password, args.db_name, args.db_port)
            try:
                store_backend_results(conn, run_id, args, run_dir, results, strategy, symbol_perf, trend_corr, started_at)
                db_store_status = "complete"
            finally:
                conn.close()
        except Exception as exc:
            db_store_status = f"failed: {exc}"

    final_status = {
        **status,
        "state": "complete",
        "completed_at": datetime.now(),
        "signals": int(len(results)),
        "patterns": int(results["pattern"].nunique()) if not results.empty else 0,
        "db_store_status": db_store_status,
        "outputs": {
            "signal_trade_log": str((run_dir / "signal_trade_log.csv").resolve()),
            "pattern_strategy_performance": str((run_dir / "pattern_strategy_performance.csv").resolve()),
            "pattern_backtest_summary": str((run_dir / "pattern_backtest_summary.csv").resolve()),
            "minervini_correlation_by_pattern": str((run_dir / "minervini_correlation_by_pattern.csv").resolve()),
            "pattern_characteristics": str((run_dir / "pattern_characteristics.csv").resolve()),
            "symbol_performance": str((run_dir / "symbol_performance.csv").resolve()),
            "failures": str((run_dir / "failures.csv").resolve()),
        },
    }
    write_status(run_dir, final_status)
    print(json.dumps(final_status, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
