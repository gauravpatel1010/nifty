# NIFTY 50 Upstox Automatic Paper Trading

**PAPER TRADING ONLY.** The application consumes Upstox market data and simulates option trades locally. It does not submit broker orders.

## Active bot and account

The app runs the existing hybrid paper strategy plus a separate experimental counter-trend paper strategy, each with its own persistent SQLite account. The hybrid uses completed NIFTY 5-minute and 15-minute candles for EMA trend, RSI, and opening-range or swing-breakout checks. The counter-trend candidate fades a failed excursion beyond a 20-bar, two-standard-deviation band only when the candle reclaims/rejects the band and RSI confirms. Paper entries arm automatically when the app starts (`AUTO_ENTRIES=1`); no dashboard start, pause, or manual-close controls are required. Each account starts from `INITIAL_CAPITAL` when no saved account exists.

The reversal rule is experimental. The currently stored NIFTY history is only one market session and its small spot-direction sample is not evidence of durable profitability or CE/PE returns. Compare separate account results over many sessions, including actual option premium spreads and costs, before making strategy decisions.

## Windows setup

1. Install Python 3.10 or newer.
2. Extract the ZIP and open PowerShell in the project folder.
3. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and enter your own Upstox app credentials. Never share `.env`.
5. Keep `APP_MODE=paper`. The code has no broker order-placement flow.
6. Start the app with the helper (it creates `.venv` if needed and installs requirements). From Command Prompt, run:

   ```powershell
   run_paper.bat
   ```

   From PowerShell, run ` .\run_paper.ps1 ` (without a trailing slash).
   The batch launcher enables automatic reload when Python files under `app` or `app/dashboard.html` change.

7. Open `http://127.0.0.1:8000/auth/login`, complete OAuth, copy the access token to local `.env`, and restart the app.
8. Open `http://127.0.0.1:8000`.

Do not run multiple workers or multiple application processes against the same SQLite database.

## Configuration

The main settings are documented in `.env.example`.

- Risk percentages are fractions: `0.005` means 0.5%.
- `STOP_LOSS_PCT=0.08` sets the fallback premium stop; active exit targets are calculated at 1.5R and 2R. `TARGET_PCT` is not used by the current paper executor.
- Existing open positions retain their saved stop and target.
- `AUTO_ENTRIES=1` arms paper entries automatically at startup; entries still wait for live data, candle warmup, a signal, and risk checks.
- `NIFTY_FUTURE_INSTRUMENT_KEY` is optional. If set, a fresh aligned futures VWAP is required for an entry. Without it, signals use spot candle history and do not use spot volume as futures volume.

## Strategy logic

- Loads recent completed NIFTY candles for indicator warmup and evaluates each newly completed 5-minute candle; it does not replay old candles as trades.
- Requires 5-minute and 15-minute EMA alignment, 15-minute higher-high/higher-low or lower-high/lower-low structure, RSI confirmation, and an opening-range or prior-candle swing breakout.
- Rejects extended candles and avoids choppy VWAP conditions when futures data is configured.
- When `NIFTY_FUTURE_INSTRUMENT_KEY` is configured, a fresh aligned futures VWAP confirmation is required. Without it, the bot evaluates NIFTY spot candle signals using a lower maximum achievable score; it does not invent index volume or VWAP.
- Signals select liquid CE/PE contracts from the live option chain and require a fresh option quote before entering.
- After a session closes, use **Analyze last completed session** to compare its NIFTY candles with that day's paper orders. If a side has at least two trades, negative net P&L and a win rate below 50%, the bot filters that side for the next session; the report explains the rule and its small-sample limitation.

## Execution and risk

- Auto-selects CE/PE contracts using the existing contract-selection and option-chain quality logic.
- Simulated entries use fresh option quotes; stale or missing quotes are rejected.
- One open position in the paper account at a time.
- Shared default stop: 8% below entry premium.
- Targets are managed at 1.5R partial and 2R final.
- Default risk per trade: 0.5% of account equity.
- Default daily loss threshold: 1%.
- Default maximum drawdown threshold: 6%.
- Default maximum entries: 3 per day, with a halt after 2 consecutive losses.
- Paper entries arm automatically on startup (`AUTO_ENTRIES=1`) after fresh data and candle warmup; entry window is 09:30 IST inclusive to 14:30 IST exclusive.
- Open positions are closed automatically by stop, target, risk halt or session exit at/after 15:15 IST, using a fresh option quote.
- Estimated slippage and order costs are applied by the paper simulator.
- Stop orders can fill worse than the stop price during gaps or illiquid conditions.
- Daily, weekly and drawdown risk limits are enforced automatically.

These are experimental settings, not proof of profitability. Validate the strategy with historical option data and forward paper trading before considering any real-money use.

## Signal research

Compare the current spot-candle signal, its inverse, and a failed-breakout reversal on historical NIFTY 5-minute data:

```powershell
.\.venv\Scripts\python.exe -m tools.research_signals --from-date 2022-01-01
```

This command writes a JSON summary and CSV trades under `reports`. Results are spot-direction points with a fixed holding window, not option P&L, and do not change the live bot. Real CE/PE evaluation needs historical option candles plus realistic premium, spread, and cost modeling.

Compare both active paper strategies date by date over the latest 10 completed sessions using Upstox 1-minute NIFTY candles:

```powershell
.\.venv\Scripts\python.exe -m tools.backtest_two_strategies --sessions 10
```

This writes a date-wise CSV summary and trade-detail CSV under `reports`. Since this endpoint supplies NIFTY spot candles only, results are index-point proxies with a fixed 15-minute exit, not historical CE/PE premium P&L.

## Database and reporting

- SQLite file: `paper_state.sqlite3`.
- NIFTY spot ticks, market candles, compact 5/15-minute bars, and session stats are not automatically deleted; they remain in SQLite across sessions.
- Live market recording and spot candles use the weekday session from 09:15 inclusive to 15:30 IST exclusive.
- Recent historical NIFTY candles are fetched into memory for strategy warmup and are not replayed as trades.
- `market_ticks` stores each distinct incoming NIFTY spot update during market hours with the exchange timestamp in milliseconds, plus selected CE/PE and configured futures quotes, including bid/ask, OI and Greeks. This is event-driven feed data, not a guaranteed update every millisecond. Option history is preserved.
- `market_candles` stores closed 5-minute NIFTY and option candles; current-session NIFTY 5/15-minute bars are also retained in `spot_bars`.
- `session_stats` stores the current and latest completed NIFTY session's open, running high/low, last price, and previous close.
- `session_analysis` stores the daily NIFTY/order comparison and CE/PE side filters applied to the next session.
- `strategy_profiles` persists each comparison account's strategy type and entry-rule profile; `account_metrics` persists its realized P&L, trade outcomes, equity, and daily/weekly P&L summary.
- Full per-account order and balance state, including each trade's realized net P&L, remains in the `account` table. Dashboard comparison rows derive profile and performance from these saved records.
- Paper account state is persistent. Existing saved account state is not reset by changing `INITIAL_CAPITAL`.
- Spot candle history is persisted and used for indicator warmup only; it is not replayed as historical entries.
- Dashboard includes signal diagnostics, the account and order history.
- `/paper/trades.csv` exports closed trades.
- Daily XLSX reports include paper account results.

Back up `paper_state.sqlite3` before upgrading. Do not delete it if you want to preserve account history.

## Tests

Run unit tests without making broker API calls:

```powershell
python -m unittest -v test_automation test_strategy_indicators
```

The manual contract lookup script is separate and makes real Upstox API requests only when explicitly run.

## Security

- Keep `.env` private and out of ZIP files, Git, screenshots and chat.
- Rotate any Upstox client secret or access token that has been shared.
- Bind the local dashboard to `127.0.0.1` unless proper authentication and network security are added.
- Keep paper mode enabled. No live order placement is implemented.
