import unittest
from app.indicators import adx, atr, session_vwap
from app.strategies_extra import vwap_trend_signal


def rising_bars(n=50):
    bars = []
    for i in range(n):
        close = 100 + i
        bars.append({
            "date": f"2026-12-15T{9 + (i*5)//60:02d}:{(i*5)%60:02d}:00+05:30",
            "open": close - 0.5, "high": close + 1,
            "low": close - 1, "close": close, "volume": 100 + i
        })
    return bars


class IndicatorTests(unittest.TestCase):
    def test_atr_and_adx_warmup_and_values(self):
        bars = rising_bars()
        self.assertIsNotNone(atr(bars, 14))
        strength = adx(bars, 14)
        self.assertIsNotNone(strength)
        self.assertGreater(strength, 20)
        self.assertIsNone(adx(bars[:20], 14))

    def test_vwap_uses_only_positive_volume_for_day(self):
        bars = rising_bars()
        value = session_vwap(bars, "2026-12-15")
        self.assertIsNotNone(value)
        self.assertGreater(value, 100)
        zero = [{**b, "volume": 0} for b in bars]
        self.assertIsNone(session_vwap(zero, "2026-12-15"))

    def test_vwap_strategy_requires_futures_data(self):
        bar = {"open": 100, "high": 101, "low": 99, "close": 100,
               "date": "2026-12-15T10:00:00+05:30"}
        side, reason = vwap_trend_signal(bar, 102, 101, 102, 101, [], "2026-12-15")
        self.assertIsNone(side)
        self.assertIn("futures feed", reason)


if __name__ == "__main__":
    unittest.main()
