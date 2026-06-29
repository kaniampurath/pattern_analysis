# Pattern Analysis Installation Guide

This repository runs a Streamlit dashboard plus a headless backend job for loading OHLCV data, caching indicators, running pattern backtests, and persisting trading-system metrics.

## Architecture

- `testv4.py` - Streamlit dashboard. It reads persisted backend outputs and does not run data processing in the UI request path.
- `run_backend_backtest.py` - headless symbol processor and pattern backtester.
- `testv4_utils.py` - data access, indicators, pattern detectors, risk/backtest analytics, chart helpers.
- `sql/001_pattern_analysis_schema.sql` - MariaDB schema for backend metrics and optional `rs_daily` OHLCV source table.
- `scripts/verify_install.py` - installation validator.

## Requirements

- Python 3.10+
- MariaDB/MySQL when using `--source mysql`
- Redis optional but recommended for indicator cache
- EODHD API key only when using `--source eodhd`

## Windows Quick Start

Open PowerShell in the repository root:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\install_windows.ps1
```

Edit `.env` and set at minimum:

```env
DB_HOST=localhost
DB_PORT=3307
DB_USER=tradeuser
DB_PASSWORD=your-password
DB_NAME=myts
DB_TABLE=rs_daily
```

To create the database, user, and tables using the MySQL client:

```powershell
.\scripts\init_database_windows.ps1 -RootUser root -RootPassword "root-password"
```

Run the UI:

```powershell
.\scripts\run_app_windows.ps1
```

Run a backend job:

```powershell
.\scripts\run_backend_windows.ps1 -Source mysql -MaxSymbols 25
```

## Ubuntu Quick Start

```bash
chmod +x install_ubuntu.sh scripts/*.sh
./install_ubuntu.sh
```

Edit `.env` and set the database values. Then bootstrap MariaDB:

```bash
MYSQL_ROOT_PASSWORD='root-password' ./scripts/init_database_ubuntu.sh
```

Run the UI:

```bash
./scripts/run_app_ubuntu.sh
```

Run a backend job:

```bash
./scripts/run_backend_ubuntu.sh --source mysql --max-symbols 25
```

## Full Install With DB Bootstrap

Windows:

```powershell
.\install_windows.ps1 -BootstrapDatabase
```

Ubuntu:

```bash
MYSQL_ROOT_PASSWORD='root-password' ./install_ubuntu.sh --bootstrap-database
```

## Verification

Basic verification checks Python version, imports, and Python syntax:

```bash
python scripts/verify_install.py
```

Require live DB and Redis checks:

```bash
python scripts/verify_install.py --require-db --require-redis
```

## Data Contract

For MySQL-backed jobs, the source OHLCV table defaults to `rs_daily` with:

- `stock_symbol`
- `sdate`
- `open`
- `high`
- `low`
- `close`
- `adj_close`
- `volume`
- `rs_val`
- `rs_val_3m`
- `mci`
- `sector`
- `industry`
- `ma50`
- `avg_volume_50`

Use `.env` to change table and key column names:

```env
DB_TABLE=rs_daily
DB_SYMBOL_COL=stock_symbol
DB_DATE_COL=sdate
```

## Operational Notes

- The UI is intentionally dashboard-only. Start backend jobs from Settings or the run scripts.
- A backend run writes live status to `backtest_runs/pattern_system_*/status.json`.
- Successful symbol and pattern metrics are stored in MariaDB when credentials are valid.
- If MariaDB is unavailable, the UI still displays the latest CSV/status output from `backtest_runs`.
- Redis failures do not stop processing; the backend falls back to direct loading and recalculation.

## Common Failures

- `Access denied for user 'tradeuser'`: update `DB_PASSWORD` in `.env` or the Streamlit Settings tab, then rerun the backend.
- `No OHLCV rows found`: confirm symbols exist in `rs_daily` without or with `.US` suffix and that the date range includes candles.
- `Missing EODHD_API_KEY`: set `EODHD_API_KEY` in `.env` or use MySQL source.
- `Redis unavailable`: start Redis or run backend with `--no-redis`.
