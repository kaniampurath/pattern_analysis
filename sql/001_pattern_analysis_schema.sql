-- Pattern Analysis MariaDB schema.
-- Safe to run repeatedly. It creates backend result tables and an optional rs_daily OHLCV table.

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
    output_dir TEXT,
    KEY idx_pattern_backend_runs_completed (completed_at),
    KEY idx_pattern_backend_runs_started (started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
    PRIMARY KEY (run_id, symbol),
    KEY idx_pattern_symbol_symbol (symbol),
    KEY idx_pattern_symbol_expectancy (expectancy_R)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
    PRIMARY KEY (run_id, pattern),
    KEY idx_pattern_overall_pattern (pattern),
    KEY idx_pattern_overall_expectancy (expectancy_R)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS pattern_signal_trade_log (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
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
    PRIMARY KEY (id),
    KEY idx_run_symbol (run_id, symbol),
    KEY idx_run_pattern (run_id, pattern),
    KEY idx_signal_date (signal_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Optional source-data table expected by DB_TABLE=rs_daily.
-- If you already maintain rs_daily elsewhere, keep your table and column mapping via .env.
CREATE TABLE IF NOT EXISTS rs_daily (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    stock_symbol VARCHAR(32) NOT NULL,
    sdate DATE NOT NULL,
    open DOUBLE NOT NULL,
    high DOUBLE NOT NULL,
    low DOUBLE NOT NULL,
    close DOUBLE NOT NULL,
    adj_close DOUBLE NULL,
    volume BIGINT NULL,
    rs_val DOUBLE NULL,
    rs_val_3m DOUBLE NULL,
    mci DOUBLE NULL,
    sector VARCHAR(128) NULL,
    industry VARCHAR(128) NULL,
    ma50 DOUBLE NULL,
    avg_volume_50 DOUBLE NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_rs_daily_symbol_date (stock_symbol, sdate),
    KEY idx_rs_daily_date (sdate),
    KEY idx_rs_daily_symbol (stock_symbol)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
