# Upgrade notes — four-strategy paper engine

This upgrade keeps the original SQLite file and existing account-state JSON unchanged.

## Implemented
- Account 1: existing EMA crossover + momentum/trend fallback.
- Account 2: existing three-candle breakout, now with configurable ADX filter and optional futures-volume filter.
- Account 3: new trend + pullback account using 5m EMA alignment, 15m EMA alignment, 15m ADX and 5m ATR.
- Account 4: new VWAP + EMA account using actual NIFTY futures candles and futures traded volume.
- One application process updates all accounts independently.
- Dashboard account comparison, all-account close control, all-account CSV export and four-account daily report.
- Configurable shared stop, target, risk, daily loss, drawdown and trade-count limits.
- Added indicator tests; the Upstox contract probe was moved out of unittest discovery.

## Important setup
1. Keep your current local `.env` and `paper_state.sqlite3` when upgrading.
2. Do not replace your local `.env` with the placeholder `.env.example`.
3. Review `.env.example`; new Strategy 3 and Strategy 4 are disabled by default.
4. Strategy 4 requires a valid current NIFTY futures instrument key in `NIFTY_FUTURE_INSTRUMENT_KEY`. It will not trade if this is missing or if futures candles have no valid volume.
5. Strategy 2 ADX filter is enabled by default. Optional futures-volume confirmation is disabled by default.
6. Restart the single app process after updating code or configuration.

## Data and safety
- The SQLite database included in this ZIP is the exact database copied from the uploaded project; its integrity check passed.
- The local `.env` was intentionally excluded from this ZIP.
- No virtual environment is included; recreate it using `requirements.txt`.
- No live order placement is implemented. Keep `APP_MODE=paper`.
- All 25 unit tests passed in the build environment. Live Upstox connectivity and live-market data were not tested.
