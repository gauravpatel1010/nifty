# NIFTY Hybrid Paper Bot — updated implementation

This build adapts the uploaded FastAPI/Upstox project to the supplied hybrid strategy plan. It is paper-only. It does not place live orders.

## Implemented

- One shared paper account initialized at ₹5,00,000 (legacy comparison accounts are no longer used for new entries).
- Hybrid signal evaluation on completed 5-minute candles, with 15-minute trend confirmation.
- EMA 9/21, RSI 14, 15-minute higher-high/higher-low or lower-high/lower-low structure, NIFTY futures session VWAP, 15-minute opening range (09:15–09:30), and recent swing breakout.
- Weighted score: 15m trend 2, EMA alignment 2, VWAP 2, RSI 1, breakout 2, futures volume 1. Entry requires all core filters and score >= 8/10. If reliable futures volume is unavailable, that point is not awarded. A repeated VWAP-cross chop filter and 1.5×ATR breakout-candle extension filter are also applied.
- Contract selection fails closed unless both CE/PE pass spread, OI, delta, lot-size and expiry checks. No nearest-ATM fallback bypasses quality filters.
- One open position, 3 trades/day, 2 consecutive losses halt, 1% daily loss halt, 3% weekly loss halt, 6% peak-to-equity drawdown halt.
- Standard risk 0.5% of equity/trade, capped by 1%; position cash deployment capped at ₹2,00,000.
- 1.5R partial exit (when at least 2 lots are available), stop moves to estimated break-even-plus-costs, remaining quantity exits at 2R. A one-lot trade exits fully at 1.5R.
- Uses best ask for paper entries and best bid for exits when available, with configured extra slippage and order costs.
- Entries do not arm automatically. Operator must start automation manually.
- OAuth callback saves the token to local `.env` with restrictive file permissions and does not return the token in the browser response.
- Synthetic `/paper/simulate-signal` no longer fabricates a ₹50 quote or writes a fake trade.

## Important limitations

1. The current uploaded dataset contains NIFTY spot candles and five prior paper trades, but no historical option-premium candles or historical option bid/ask series. It cannot establish historical CE/PE profitability or accurately map an underlying technical stop to an option-premium stop.
2. Until that mapping is available, the implementation uses the configured 8% option-premium stop as an execution fallback. This is not the same as the requested underlying-invalidation stop.
3. Futures VWAP requires a valid current NIFTY futures instrument key in `NIFTY_FUTURE_INSTRUMENT_KEY`. If it is blank, stale, or not subscribed, VWAP confirmation fails and the bot will not open trades.
4. The futures instrument key is expiry-specific and must be updated when the contract rolls. Options CE/PE are selected dynamically from the current option contracts and chain.
5. This project is not authorized for live order placement. Keep `APP_MODE=paper`.

## Windows setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env locally; set Upstox credentials and a current NIFTY futures instrument key.
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Complete Upstox OAuth at `/auth/login`; the callback stores the token locally. Check connection, current contracts, futures quote freshness and the hybrid signal diagnostics before manually starting paper automation.

## Existing database

Keep your existing `paper_state.sqlite3` beside the project root. The app preserves account 1's existing equity and closed-trade history, then adds weekly P&L and consecutive-loss state. It does not reset your account. Make a backup before upgrading.

## Safe validation

- Keep entries paused until a fresh NIFTY spot, selected option quotes, and futures feed are visible.
- Verify the current futures contract key and that futures candles have non-zero volume.
- Confirm the opening range, VWAP, RSI, EMA values and score in `/dashboard/state` before enabling entries.
- Run forward paper trading and reconcile all simulated fills. Do not infer profitability from the five existing trades.
