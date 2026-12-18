"""Place one explicitly confirmed NIFTY CE test order using Upstox Sandbox V3."""
from datetime import datetime, timezone, timedelta
import sys

import httpx
from dotenv import dotenv_values

ROOT = "https://api.upstox.com"
SANDBOX_ORDER = "https://api-sandbox.upstox.com/v3/order/place"
SPOT_KEY = "NSE_INDEX|Nifty 50"
IST = timezone(timedelta(hours=5, minutes=30))


def main():
    env = dotenv_values(".env")
    market_value = (env.get("UPSTOX_MARKET_ACCESS_TOKEN") if "UPSTOX_MARKET_ACCESS_TOKEN" in env
                    else env.get("UPSTOX_ACCESS_TOKEN"))
    market_token = (market_value or "").strip()
    sandbox_token = (env.get("UPSTOX_SANDBOX_ACCESS_TOKEN") or "").strip()
    if not market_token:
        print("UPSTOX_MARKET_ACCESS_TOKEN is missing; needed to look up a valid CE contract.")
        return 1
    if not sandbox_token:
        print("UPSTOX_SANDBOX_ACCESS_TOKEN is missing.")
        return 1

    market_headers = {"Authorization": f"Bearer {market_token}", "Accept": "application/json"}
    try:
        with httpx.Client(timeout=20) as client:
            spot_response = client.get(
                f"{ROOT}/v2/market-quote/ltp",
                params={"instrument_key": SPOT_KEY}, headers=market_headers)
            spot_response.raise_for_status()
            spot_data = spot_response.json().get("data") or {}
            spot_row = next(iter(spot_data.values()))
            spot = float(spot_row["last_price"])

            contract_response = client.get(
                f"{ROOT}/v2/option/contract",
                params={"instrument_key": SPOT_KEY}, headers=market_headers)
            contract_response.raise_for_status()
            contracts = contract_response.json().get("data") or []
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            print("UPSTOX_MARKET_ACCESS_TOKEN was rejected while reading market data.")
            print("This is the regular market-data token, not the sandbox order token.")
            print("Renew it through the app's normal OAuth login at http://127.0.0.1:8000/auth/login, then rerun this test.")
        else:
            print("Could not load NIFTY spot/options:", exc.response.status_code,
                  exc.response.text[:400])
        return 1
    except Exception as exc:
        print("Could not load NIFTY spot/options:", type(exc).__name__, str(exc)[:400])
        return 1

    today = datetime.now(IST).date().isoformat()
    valid = [c for c in contracts if c.get("instrument_type") == "CE"
             and c.get("expiry", "") >= today and c.get("instrument_key")
             and int(c.get("lot_size") or 0) > 0]
    if not valid:
        print("No unexpired NIFTY CE contracts were returned by Upstox.")
        return 1
    expiry = min(c["expiry"] for c in valid)
    same_expiry = [c for c in valid if c["expiry"] == expiry]
    selected = min(same_expiry, key=lambda c: abs(float(c.get("strike_price") or 0) - spot))
    qty = int(selected["lot_size"])
    key = selected["instrument_key"]
    print(f"Selected sandbox test: NIFTY {selected.get('strike_price')} CE, expiry {expiry}, quantity {qty}")
    if input("Type SANDBOX to submit one simulated BUY order: ").strip() != "SANDBOX":
        print("Cancelled; no order submitted.")
        return 0

    order_headers = {"Authorization": f"Bearer {sandbox_token}", "Accept": "application/json",
                     "Content-Type": "application/json"}
    payload = {"quantity": qty, "product": "I", "validity": "DAY", "price": 0,
               "instrument_token": key, "order_type": "MARKET", "transaction_type": "BUY",
               "disclosed_quantity": 0, "trigger_price": 0, "is_amo": False,
               "slice": False, "market_protection": -1}
    try:
        response = httpx.post(SANDBOX_ORDER, headers=order_headers, json=payload, timeout=20)
        print("HTTP status:", response.status_code)
        print("Response:", response.text[:1000])
        return 0 if response.is_success else 1
    except Exception as exc:
        print("Sandbox request failed:", type(exc).__name__, str(exc)[:400])
        return 1


if __name__ == "__main__":
    sys.exit(main())
