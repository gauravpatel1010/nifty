
import os
import requests
from dotenv import load_dotenv, set_key

load_dotenv(override=True)

TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN")

if not TOKEN:
    raise SystemExit("ERROR: Access token missing in .env")

BASE = "https://api.upstox.com"
HEADERS = {
    "Accept": "application/json",
    "Authorization": f"Bearer {TOKEN}"
}

EXPIRY = "2026-12-22"
INDEX_KEY = "NSE_INDEX|Nifty 50"

# 1. Get NIFTY spot LTP
print("Fetching NIFTY spot price...")

r = requests.get(
    f"{BASE}/v2/market-quote/ltp",
    headers=HEADERS,
    params={"instrument_key": INDEX_KEY},
    timeout=30
)
r.raise_for_status()

data = r.json()["data"]
spot_data = next(iter(data.values()))
spot = float(spot_data["last_price"])

print("NIFTY spot:", spot)

# 2. Retrieve option contracts
print("Fetching NIFTY option contracts...")

r = requests.get(
    f"{BASE}/v2/option/contract",
    headers=HEADERS,
    params={"instrument_key": INDEX_KEY},
    timeout=30
)
r.raise_for_status()

contracts = r.json().get("data", [])

# 3. Filter selected expiry
contracts = [
    c for c in contracts
    if c.get("expiry") == EXPIRY
    and c.get("instrument_type") in ("CE", "PE")
]

if not contracts:
    raise SystemExit(f"No contracts found for {EXPIRY}")

# 4. Find closest common CE/PE strike
ce_by_strike = {
    float(c["strike_price"]): c
    for c in contracts
    if c["instrument_type"] == "CE"
}

pe_by_strike = {
    float(c["strike_price"]): c
    for c in contracts
    if c["instrument_type"] == "PE"
}

common_strikes = set(ce_by_strike) & set(pe_by_strike)

if not common_strikes:
    raise SystemExit("No matching CE/PE strikes found")

strike = min(common_strikes, key=lambda x: abs(x - spot))

ce = ce_by_strike[strike]
pe = pe_by_strike[strike]

print("\nSELECTED CONTRACTS")
print("Expiry:", EXPIRY)
print("Spot:", spot)
print("Strike:", strike)
print("CE:", ce["trading_symbol"], ce["instrument_key"])
print("PE:", pe["trading_symbol"], pe["instrument_key"])
print("Lot size:", ce["lot_size"])

# 5. Save instrument keys into .env
env_file = os.path.join(os.getcwd(), ".env")

set_key(env_file, "UPSTOX_CE_INSTRUMENT_KEY", ce["instrument_key"])
set_key(env_file, "UPSTOX_PE_INSTRUMENT_KEY", pe["instrument_key"])

print("\nSUCCESS: Both instrument keys saved in .env")
