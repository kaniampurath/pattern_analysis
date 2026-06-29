# testv4.py
# ------------------------------------------------------------
# Institutional Pattern Workbench v4
# Streamlit main app. Utilities, data, indicators, detectors, and charts live in testv4_utils.py.
#
# Run:
#   pip install streamlit pandas numpy requests plotly mysql-connector-python
#   streamlit run testv4.py
# ------------------------------------------------------------

import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import streamlit.components.v1 as components

from testv4_utils import *


APP_DIR = Path(__file__).resolve().parent
BACKTEST_RUNS_DIR = APP_DIR / "backtest_runs"


def build_signal_key(row) -> str:
    return f"{row['symbol']}|{pd.Timestamp(row['datetime']).date()}|{row['pattern']}|{row['confidence']:.3f}"


def focus_window_from_row(row, default_start, default_end):
    if row is None:
        return default_start, default_end
    center = pd.Timestamp(row["datetime"])
    return center - pd.DateOffset(months=4), center + pd.DateOffset(months=2)


def latest_backend_run_dir() -> Optional[Path]:
    if not BACKTEST_RUNS_DIR.exists():
        return None
    run_dirs = [p for p in BACKTEST_RUNS_DIR.glob("pattern_system_*") if p.is_dir()]
    return max(run_dirs, key=lambda p: p.stat().st_mtime) if run_dirs else None


def display_run_name(latest_run: Dict) -> str:
    run_name = latest_run.get("run_id") or latest_run.get("run_dir") or latest_run.get("output_dir") or "NA"
    if isinstance(run_name, str) and ("\\" in run_name or "/" in run_name):
        return Path(run_name).name
    return str(run_name)


def load_latest_backend_csv_results() -> Tuple[Dict, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    run_dir = latest_backend_run_dir()
    if run_dir is None:
        return {}, pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    status = {}
    status_path = run_dir / "status.json"
    if status_path.exists():
        try:
            import json
            status = json.loads(status_path.read_text(encoding="utf-8"))
        except Exception:
            status = {"run_id": run_dir.name, "output_dir": str(run_dir)}

    def safe_read_csv(path: Path) -> pd.DataFrame:
        if not path.exists() or path.stat().st_size <= 2:
            return pd.DataFrame()
        try:
            return pd.read_csv(path)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()

    symbol_path = run_dir / "symbol_performance.csv"
    pattern_path = run_dir / "pattern_strategy_performance.csv"
    trade_path = run_dir / "signal_trade_log.csv"
    failure_path = run_dir / "failures.csv"
    symbol_df = safe_read_csv(symbol_path)
    pattern_df = safe_read_csv(pattern_path)
    trades_df = safe_read_csv(trade_path)
    failures_df = safe_read_csv(failure_path)
    return status, symbol_df, pattern_df, trades_df, failures_df


def start_headless_backend_job(source: str, symbols: List[str], max_symbols: int, start_date: str, end_date: str, db_password: str) -> Tuple[bool, str]:
    logs_dir = BACKTEST_RUNS_DIR / f"logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    logs_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = logs_dir / "stdout.log"
    stderr_path = logs_dir / "stderr.log"
    args = [
        sys.executable,
        "run_backend_backtest.py",
        "--source",
        source,
        "--max-symbols",
        str(max_symbols),
        "--start-date",
        start_date,
        "--end-date",
        end_date,
        "--output-dir",
        "backtest_runs",
    ]
    selected_symbols = [symbol.strip().upper() for symbol in symbols if symbol and symbol.strip()]
    if selected_symbols:
        args.extend(["--symbols", ",".join(selected_symbols)])
    env = None
    if db_password:
        import os
        env = os.environ.copy()
        env["DB_PASSWORD"] = db_password
    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
        subprocess.Popen(
            args,
            cwd=str(APP_DIR),
            stdout=stdout,
            stderr=stderr,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            env=env,
        )
    return True, str(logs_dir)


def main():
    st.set_page_config(page_title="Pattern Workbench v4", page_icon="chart_with_upwards_trend", layout="wide")

    st.markdown(
        """
        <style>
        .block-container {padding-top: 0.8rem; padding-bottom: 1.2rem; max-width: 98vw;}
        div[data-testid="stMetric"] {background: #111827; border: 1px solid rgba(255,255,255,.08); padding: 10px; border-radius: 12px;}
        div[data-testid="stMetricValue"] {font-size: 1.65rem; line-height: 1.15; white-space: normal; overflow-wrap: anywhere;}
        .small-caption {font-size: 0.83rem; color: #94a3b8;}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("Institutional Pattern Intelligence Workbench - v4")
    st.caption(
        "Clean TradingView-style view: candles + volume + pattern symbols only by default. "
        "Hover symbols or pivot zones for setup details. Detection remains independent and headless-ready."
    )
    workbench_tab, system_tab, settings_tab = st.tabs(["Workbench", "Trading System", "Settings"])

    with settings_tab:
        st.header("Data Source")
        data_source = st.radio("OHLCV source", ["Local MySQL Database", "EODHD API"], index=0)

        db_host = DEFAULT_DB["host"]
        db_user = DEFAULT_DB["user"]
        db_password = DEFAULT_DB["password"]
        db_name = DEFAULT_DB["database"]
        db_port = DEFAULT_DB["port"]
        db_table = DEFAULT_DB["table"]
        use_mariadb_metrics = False

        if data_source == "Local MySQL Database":
            with st.expander("Local MySQL rs_daily settings", expanded=True):
                db_host = st.text_input("DB host", value=DEFAULT_DB["host"])
                db_port = st.number_input("DB port", min_value=1, max_value=65535, value=DEFAULT_DB["port"], step=1)
                db_user = st.text_input("DB user", value=DEFAULT_DB["user"])
                db_password = st.text_input("DB password", value=DEFAULT_DB["password"], type="password")
                db_name = st.text_input("DB name", value=DEFAULT_DB["database"])
                db_table = st.text_input("OHLCV table", value="rs_daily")
                use_mariadb_metrics = st.checkbox(
                    "Read dashboard metrics from MariaDB",
                    value=False,
                    help="Leave off for the fastest UI. Turn on after DB credentials are confirmed to load persisted backend metrics from MariaDB instead of latest CSV status files.",
                )
                st.caption("Uses rs_daily mapping: stock_symbol, sdate, open, high, low, close, adj_close, volume, rs_val, rs_val_3m, mci, sector, industry.")
                if st.button("Test DB connection"):
                    try:
                        info = test_mysql_connection(db_host, db_user, db_password, db_name, int(db_port), db_table)
                        st.success(f"Connected. Symbols: {info['symbol_count']} | Bars: {info['bar_count']} | Latest: {info['latest_bar']}")
                    except Exception as exc:
                        st.error(str(exc))
        else:
            st.info("EODHD selected. Ensure EODHD_API_KEY is set in environment.")

        st.header("Scan Settings")
        scan_mode = st.radio("Scan mode", ["TradingView large-cap US", "Mega-cap US basket", "Single symbol"])
        if scan_mode == "Single symbol":
            symbols = [st.text_input("Symbol", value="NVDA.US").strip().upper()]
        elif scan_mode == "TradingView large-cap US":
            max_tv_symbols = st.slider("Max TradingView large-cap symbols", 10, len(TRADINGVIEW_LARGE_CAP_US), 75, 5)
            symbols = st.multiselect(
                "TradingView large-cap symbols",
                TRADINGVIEW_LARGE_CAP_US,
                default=TRADINGVIEW_LARGE_CAP_US[:max_tv_symbols],
            )
            st.caption("Snapshot from TradingView US large-cap market movers page. Symbols are normalized for local DB/EODHD lookup.")
        else:
            symbols = st.multiselect(
                "Mega-cap US symbols",
                MEGA_CAP_US,
                default=["NVDA.US", "AAPL.US", "MSFT.US", "AMZN.US", "META.US"],
            )

        timeframe_label = st.selectbox("Timeframe", list(SUPPORTED_INTERVALS.keys()), index=0)

        st.subheader("Display Period")
        start_date = st.text_input("Start date", value=DEFAULT_START_DATE)
        end_date = st.text_input("End date", value=str(pd.Timestamp.today().date()))
        st.info("The headless backend uses the selected source, symbol universe, date range, and DB password from this screen. Detector and risk parameters below are displayed for review; the backend currently uses the default institutional template in run_backend_backtest.py.")

        st.subheader("Chart Behaviour")
        chart_scale = st.radio("Chart scale", ["Regular", "Logarithmic"], horizontal=True)
        default_recent_months = st.slider("Default visible months", 3, 36, 18, 1)
        reset_chart = st.button("Reset chart view")
        show_geometry = st.checkbox("Show pattern geometry", value=False)
        show_trade_levels = st.checkbox("Show entry / stop / target", value=False)

        st.subheader("Detector Switches")
        detect_flags = st.checkbox("Bull / Bear Flags", value=True)
        detect_high_tight = st.checkbox("High Tight Flag", value=True)
        detect_cups = st.checkbox("Cup patterns", value=True)
        detect_pennants = st.checkbox("Pennants", value=True)

        st.subheader("Pattern Filter")
        all_pattern_names = [
            "Bull Flag",
            "Bear Flag",
            "High Tight Flag",
            "Cup with Handle",
            "Inverted Cup with Handle",
            "Bull Pennant",
            "Bear Pennant",
        ]
        enabled_patterns = st.multiselect("Show pattern types", all_pattern_names, default=all_pattern_names)

        st.subheader("Pattern Quality")
        min_pole_return_pct = st.slider("Minimum pole return %", 3.0, 30.0, 8.0, 0.5)
        max_flag_depth_pct = st.slider("Max flag depth % of pole", 10.0, 80.0, 35.0, 1.0)
        min_flag_bars = st.slider("Minimum flag/pennant bars", 3, 20, 4, 1)
        max_flag_bars = st.slider("Maximum flag/pennant bars", 8, 60, 30, 1)
        min_confidence = st.slider("Minimum confidence", 0.30, 0.95, 0.55, 0.05)
        min_gap_bars = st.slider("Minimum gap per same pattern", 1, 30, 8, 1)
        max_patterns = st.slider("Max patterns per detector", 20, 2000, 1000, 20)

        st.subheader("Validation Filters")
        include_forming_patterns = st.checkbox("Include forming / unconfirmed setups", value=False)
        require_breakout_volume = st.checkbox("Require breakout volume", value=False)
        breakout_volume_min_ratio = st.slider("Breakout volume ratio", 0.8, 3.0, 1.2, 0.1)
        require_adx = st.checkbox("Require ADX/trend filter", value=False)
        min_trend_score = st.slider("Minimum trend score", 0.0, 1.0, 0.55, 0.05)
        require_minervini_template = st.checkbox("Require Minervini template for long setups", value=False)

        st.subheader("Backtest")
        risk_model = st.selectbox("Exit / risk model", ["CAN SLIM sell rules", "Pattern target/stop"], index=0)
        backtest_hold_bars = st.slider("Max holding bars", 5, 120, 30, 5)
        c_rm1, c_rm2, c_rm3 = st.columns(3)
        with c_rm1:
            initial_loss_pct = st.slider("Initial loss stop %", 5.0, 10.0, 7.0, 0.5)
            profit_target_pct = st.slider("Profit goal %", 15.0, 30.0, 20.0, 0.5)
        with c_rm2:
            trail_activation_pct = st.slider("Trail activation gain %", 7.0, 17.0, 11.0, 0.5)
            raised_stop_loss_pct = st.slider("Raised stop below entry %", 0.0, 7.0, 5.0, 0.5)
        with c_rm3:
            trailing_high_pct = st.slider("Trailing stop below highs %", 8.0, 16.0, 14.5, 0.5)
            heavy_volume_ratio = st.slider("Heavy volume ratio", 1.0, 3.0, 1.5, 0.1)
        eight_week_hold = st.checkbox("Hold 20% gain in <= 3 weeks for 8 weeks", value=True)
        use_50dma_heavy_volume_exit = st.checkbox("Sell 50-day break on heavy volume", value=True)
        st.caption("CAN SLIM model: next-bar entry, initial 7-8% loss control, 20-25% profit goal, trailing cushion after a gain, optional 8-week hold exception, and 50-day heavy-volume failure exit.")

        st.subheader("High Tight Flag")
        high_tight_min_pole_pct = st.slider("High Tight min pole %", 50.0, 150.0, 80.0, 5.0)
        high_tight_max_depth_pct = st.slider("High Tight max flag depth %", 10.0, 50.0, 25.0, 1.0)

        st.subheader("Cup Patterns")
        cup_min_bars = st.slider("Cup min bars", 35, 120, 45, 5)
        cup_max_bars = st.slider("Cup max bars", 80, 325, 160, 5)
        cup_lip_tolerance_pct = st.slider("Cup lip/rim tolerance %", 2.0, 12.0, 6.0, 0.5)
        cup_prior_uptrend_min_pct = st.slider("Cup prior uptrend min %", 5.0, 50.0, 25.0, 1.0)

        st.subheader("Pennants")
        pennant_min_bars = st.slider("Pennant min bars", 3, 20, 5, 1)
        pennant_max_bars = st.slider("Pennant max bars", 8, 45, 25, 1)
        pennant_max_width_ratio = st.slider("Pennant max end/start width", 0.40, 0.95, 0.85, 0.05)
        pennant_max_width_pct = st.slider("Pennant max avg width %", 0.02, 0.20, 0.08, 0.01)

        st.button("Refresh persisted dashboard", type="primary")
        st.divider()
        st.subheader("Headless Backend Load")
        st.caption("Runs symbol loading, indicator caching, pattern backtesting, and MariaDB persistence outside the Streamlit request path.")
        headless_source = "mysql" if data_source == "Local MySQL Database" else "eodhd"
        default_headless_count = max(1, min(len(symbols), len(TRADINGVIEW_LARGE_CAP_US)))
        headless_max_symbols = st.number_input("Headless max symbols", min_value=1, max_value=len(TRADINGVIEW_LARGE_CAP_US), value=default_headless_count, step=1)
        if st.button("Start headless load/backtest job"):
            try:
                _, log_dir = start_headless_backend_job(headless_source, symbols, int(headless_max_symbols), start_date, end_date, db_password)
                st.success(f"Headless backend job started. Logs: {log_dir}")
            except Exception as exc:
                st.error(f"Could not start headless backend job: {exc}")

    def render_persisted_backend_metrics():
        st.subheader("Persisted Backend Performance")
        source_label = "MariaDB"
        latest_run = {}
        symbol_perf_db = pd.DataFrame()
        pattern_perf_db = pd.DataFrame()
        trades_df = pd.DataFrame()
        failures_df = pd.DataFrame()

        if use_mariadb_metrics and db_password:
            latest_run = fetch_latest_backend_run(db_host, db_user, db_password, db_name, int(db_port))
            if latest_run:
                symbol_perf_db = fetch_backend_symbol_performance(db_host, db_user, db_password, db_name, int(db_port), latest_run.get("run_id", ""))
                pattern_perf_db = fetch_backend_pattern_performance(db_host, db_user, db_password, db_name, int(db_port), latest_run.get("run_id", ""))

        if not latest_run or (symbol_perf_db.empty and pattern_perf_db.empty):
            csv_status, csv_symbol_perf, csv_pattern_perf, csv_trades, csv_failures = load_latest_backend_csv_results()
            if csv_status or not csv_symbol_perf.empty or not csv_pattern_perf.empty:
                source_label = "latest backend CSV fallback"
                latest_run = csv_status
                symbol_perf_db = csv_symbol_perf
                pattern_perf_db = csv_pattern_perf.rename(columns={"strategy": "pattern"}) if "strategy" in csv_pattern_perf.columns else csv_pattern_perf
                trades_df = csv_trades
                failures_df = csv_failures

        if not latest_run and symbol_perf_db.empty and pattern_perf_db.empty:
            st.info("No backend performance is available yet. Start a headless load/backtest job from Settings.")
            return

        run_cols = st.columns(6)
        run_cols[0].metric("Source", source_label)
        run_cols[1].metric("Run", display_run_name(latest_run))
        run_cols[2].metric("Signals", latest_run.get("signals", 0))
        run_cols[3].metric("Patterns", latest_run.get("patterns", 0))
        run_cols[4].metric("Universe", latest_run.get("universe_count", latest_run.get("symbols_requested", 0)))
        run_cols[5].metric("Status", latest_run.get("status", latest_run.get("state", "NA")))

        if not symbol_perf_db.empty:
            st.subheader("Loaded / Backtested Symbols")
            symbol_options = symbol_perf_db["symbol"].dropna().astype(str).tolist()
            selected_perf_symbol = st.selectbox("Backtested symbol metrics", symbol_options, index=0)
            selected_perf = symbol_perf_db[symbol_perf_db["symbol"] == selected_perf_symbol].iloc[0]
            sm1, sm2, sm3, sm4, sm5, sm6 = st.columns(6)
            sm1.metric("Trades", int(selected_perf.get("trades", 0)))
            sm2.metric("Expectancy R", f"{selected_perf.get('expectancy_R', 0):.2f}")
            sm3.metric("Win Rate", f"{selected_perf.get('win_rate', 0):.1f}%")
            sm4.metric("Profit Factor", f"{selected_perf.get('profit_factor', np.nan):.2f}" if pd.notna(selected_perf.get("profit_factor", np.nan)) else "NA")
            sm5.metric("Max DD", f"{selected_perf.get('max_drawdown_pct', 0):.2f}%")
            sm6.metric("Best Pattern", selected_perf.get("best_pattern", "NA"))
            st.dataframe(symbol_perf_db, use_container_width=True, hide_index=True)

            if source_label == "MariaDB":
                symbol_trades = fetch_backend_symbol_trades(db_host, db_user, db_password, db_name, int(db_port), selected_perf_symbol, latest_run.get("run_id", ""))
            else:
                symbol_trades = trades_df[trades_df["symbol"] == selected_perf_symbol].copy() if not trades_df.empty and "symbol" in trades_df.columns else pd.DataFrame()
            if not symbol_trades.empty:
                st.subheader(f"Trade Log: {selected_perf_symbol}")
                st.dataframe(symbol_trades, use_container_width=True, hide_index=True)

        st.subheader("Stored Overall Trading-System Performance by Pattern")
        if pattern_perf_db.empty:
            st.info("No stored pattern performance rows found.")
        else:
            st.dataframe(pattern_perf_db, use_container_width=True, hide_index=True)
            index_col = "pattern" if "pattern" in pattern_perf_db.columns else pattern_perf_db.columns[0]
            chart_cols = [c for c in ["expectancy_R", "profit_factor", "win_rate", "max_drawdown_pct", "trades"] if c in pattern_perf_db.columns]
            if chart_cols:
                st.bar_chart(pattern_perf_db.set_index(index_col)[chart_cols])

        if not failures_df.empty:
            with st.expander("Backend Failures", expanded=pattern_perf_db.empty and symbol_perf_db.empty):
                st.dataframe(failures_df.head(100), use_container_width=True, hide_index=True)
                if len(failures_df) > 100:
                    st.caption(f"Showing first 100 of {len(failures_df)} failure rows.")

    def load_backend_dashboard_data() -> Tuple[str, Dict, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        source_label = "MariaDB"
        latest_run = {}
        symbol_perf_db = pd.DataFrame()
        pattern_perf_db = pd.DataFrame()
        trades_df = pd.DataFrame()
        failures_df = pd.DataFrame()
        csv_status, csv_symbol_perf, csv_pattern_perf, csv_trades, csv_failures = load_latest_backend_csv_results()

        if str(csv_status.get("state", "")).lower() == "running":
            return (
                "live backend CSV status",
                csv_status,
                csv_symbol_perf,
                csv_pattern_perf.rename(columns={"strategy": "pattern"}) if "strategy" in csv_pattern_perf.columns else csv_pattern_perf,
                csv_trades,
                csv_failures,
            )

        if use_mariadb_metrics and db_password:
            latest_run = fetch_latest_backend_run(db_host, db_user, db_password, db_name, int(db_port))
            if latest_run:
                run_id = latest_run.get("run_id", "")
                symbol_perf_db = fetch_backend_symbol_performance(db_host, db_user, db_password, db_name, int(db_port), run_id)
                pattern_perf_db = fetch_backend_pattern_performance(db_host, db_user, db_password, db_name, int(db_port), run_id)

        if not latest_run or (symbol_perf_db.empty and pattern_perf_db.empty):
            if csv_status or not csv_symbol_perf.empty or not csv_pattern_perf.empty:
                source_label = "latest backend CSV fallback"
                latest_run = csv_status
                symbol_perf_db = csv_symbol_perf
                pattern_perf_db = csv_pattern_perf.rename(columns={"strategy": "pattern"}) if "strategy" in csv_pattern_perf.columns else csv_pattern_perf
                trades_df = csv_trades
                failures_df = csv_failures

        return source_label, latest_run, symbol_perf_db, pattern_perf_db, trades_df, failures_df

    def render_symbol_processing_status(latest_run: Dict, failures_df: pd.DataFrame):
        symbol_status = latest_run.get("symbol_status", []) if latest_run else []
        if not symbol_status and not failures_df.empty and "symbol" in failures_df.columns:
            symbol_status = [
                {
                    "order": idx,
                    "symbol": row.get("symbol", ""),
                    "status": "failed",
                    "cache": "",
                    "bars": 0,
                    "signals": 0,
                    "started_at": "",
                    "completed_at": "",
                    "error": row.get("error", ""),
                }
                for idx, row in enumerate(failures_df.to_dict("records"), start=1)
            ]
        total_symbols = int(latest_run.get("symbols_requested", len(symbol_status) or 0)) if latest_run else 0
        completed = int(latest_run.get("symbols_completed", 0)) if latest_run else 0
        failed = int(latest_run.get("symbols_failed", 0)) if latest_run else 0
        processed = int(latest_run.get("symbols_processed", completed + failed)) if latest_run else 0
        current_symbol = latest_run.get("current_symbol") or latest_run.get("last_symbol") or "NA"
        state = str(latest_run.get("state", "NA")).lower() if latest_run else "na"
        state_label = {
            "running": "Running",
            "complete": "Done",
            "failed": "Failed",
            "na": "NA",
        }.get(state, state.upper())

        st.subheader("Backend Processing Status")
        status_cols = st.columns(6)
        status_cols[0].metric("State", state_label)
        status_cols[1].metric("Current", current_symbol)
        status_cols[2].metric("Processed", f"{processed}/{total_symbols}")
        status_cols[3].metric("Completed", completed)
        status_cols[4].metric("Failed", failed)
        status_cols[5].metric("Cache Hit/Miss", f"{latest_run.get('cache_hits', 0)}/{latest_run.get('cache_misses', 0)}")

        if total_symbols > 0:
            st.progress(min(1.0, processed / total_symbols), text=f"{processed} of {total_symbols} symbols processed")

        if not failures_df.empty and "error" in failures_df.columns:
            top_errors = failures_df["error"].fillna("").astype(str).value_counts().head(3)
            most_common_error = top_errors.index[0] if len(top_errors) else ""
            if most_common_error:
                st.error(f"{int(top_errors.iloc[0])} symbols failed with: {most_common_error}")
            with st.expander("Failure Summary", expanded=False):
                summary_df = top_errors.rename_axis("error").reset_index(name="symbols")
                st.dataframe(summary_df, use_container_width=True, hide_index=True)

        if symbol_status:
            status_df = pd.DataFrame(symbol_status)
            if "status" in status_df.columns:
                status_df["status"] = status_df["status"].astype(str).str.title()
            if "error" in status_df.columns:
                status_df["error_short"] = status_df["error"].fillna("").astype(str).str.slice(0, 140)
            display_cols = [
                "order", "symbol", "status", "cache", "bars", "signals",
                "started_at", "completed_at", "error_short",
            ]
            status_df = status_df[[c for c in display_cols if c in status_df.columns]]
            visible_status_df = status_df.head(75)
            st.dataframe(
                visible_status_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "status": st.column_config.TextColumn(
                        "Status",
                        help="pending: queued, running: currently loading/backtesting, completed: metrics persisted to run output, failed: symbol had a data/API/validation error.",
                    ),
                    "cache": st.column_config.TextColumn(
                        "Cache",
                        help="hit means indicators came from Redis cache; miss means backend loaded OHLCV and recalculated indicators.",
                    ),
                    "signals": st.column_config.NumberColumn(
                        "Signals",
                        help="Number of persisted pattern trade rows generated for this symbol in the backend run.",
                    ),
                    "error_short": st.column_config.TextColumn(
                        "Error",
                        help="Short error message. Expand Failure Log below for full backend errors.",
                    ),
                },
            )
            if len(status_df) > len(visible_status_df):
                st.caption(f"Showing first {len(visible_status_df)} of {len(status_df)} symbol status rows.")
        else:
            st.info("This run was created before per-symbol processing status was enabled. Start a new headless job to see symbol-by-symbol progress.")

        if state == "running":
            st.caption("Auto-refreshing every 5 seconds while the backend job is running.")
            components.html(
                "<script>setTimeout(function(){ window.parent.location.reload(); }, 5000);</script>",
                height=0,
            )

    def render_processed_symbol_workbench():
        st.subheader("Processed Symbol Metrics")
        st.caption("Dashboard-only view. Symbols appear here only after the headless backend has loaded, cached, backtested, and persisted them.")
        source_label, latest_run, symbol_perf_db, pattern_perf_db, trades_df, failures_df = load_backend_dashboard_data()

        if not latest_run and symbol_perf_db.empty and pattern_perf_db.empty and failures_df.empty:
            st.info("No processed symbols are available yet. Start a headless load/backtest job from Settings.")
            return

        render_symbol_processing_status(latest_run, failures_df)

        run_cols = st.columns(5)
        run_cols[0].metric("Source", source_label)
        run_cols[1].metric("Run", display_run_name(latest_run))
        run_cols[2].metric("Processed Symbols", len(symbol_perf_db))
        run_cols[3].metric("Signals", latest_run.get("signals", 0))
        run_cols[4].metric("Status", latest_run.get("status", latest_run.get("state", "NA")))

        if symbol_perf_db.empty or "symbol" not in symbol_perf_db.columns:
            st.warning("The latest backend run exists, but no symbol-level performance rows were stored.")
            db_store_status = latest_run.get("db_store_status", "")
            if db_store_status and str(db_store_status).lower() != "complete":
                st.error(f"Persistence status: {db_store_status}")
            if not failures_df.empty:
                st.subheader("Failure Log")
                st.dataframe(failures_df.head(100), use_container_width=True, hide_index=True)
                if len(failures_df) > 100:
                    st.caption(f"Showing first 100 of {len(failures_df)} failure rows.")
            return

        symbol_options = symbol_perf_db["symbol"].dropna().astype(str).sort_values().tolist()
        selected_symbol = st.selectbox("Processed symbol", symbol_options, index=0)
        selected_perf = symbol_perf_db[symbol_perf_db["symbol"].astype(str) == selected_symbol].iloc[0]

        sm1, sm2, sm3, sm4, sm5, sm6 = st.columns(6)
        sm1.metric("Trades", int(selected_perf.get("trades", 0)))
        sm2.metric("Expectancy R", f"{selected_perf.get('expectancy_R', 0):.2f}")
        sm3.metric("Win Rate", f"{selected_perf.get('win_rate', 0):.1f}%")
        sm4.metric("Profit Factor", f"{selected_perf.get('profit_factor', np.nan):.2f}" if pd.notna(selected_perf.get("profit_factor", np.nan)) else "NA")
        sm5.metric("Max DD", f"{selected_perf.get('max_drawdown_pct', 0):.2f}%")
        sm6.metric("Best Pattern", selected_perf.get("best_pattern", "NA"))

        if source_label == "MariaDB" and use_mariadb_metrics:
            symbol_trades = fetch_backend_symbol_trades(db_host, db_user, db_password, db_name, int(db_port), selected_symbol, latest_run.get("run_id", ""))
        else:
            symbol_trades = trades_df[trades_df["symbol"].astype(str) == selected_symbol].copy() if not trades_df.empty and "symbol" in trades_df.columns else pd.DataFrame()

        st.subheader("Symbol Trade Log")
        if symbol_trades.empty:
            st.info("No trades were persisted for this symbol in the latest run.")
        else:
            display_cols = [
                "symbol", "datetime", "pattern", "direction", "risk_model", "bt_outcome", "bt_exit_rule",
                "bt_R", "bt_return_pct", "bt_bars", "confidence", "minervini", "entry", "stop", "target",
            ]
            st.dataframe(symbol_trades[[c for c in display_cols if c in symbol_trades.columns]], use_container_width=True, hide_index=True)

        with st.expander("All Processed Symbols", expanded=True):
            st.dataframe(symbol_perf_db, use_container_width=True, hide_index=True)

    with workbench_tab:
        render_processed_symbol_workbench()

    with system_tab:
        render_persisted_backend_metrics()

    return


if __name__ == "__main__":
    main()

