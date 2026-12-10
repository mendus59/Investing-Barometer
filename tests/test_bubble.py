"""Checks for the bubble warning. Run: python -m unittest discover tests"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import bubble as b  # noqa: E402
import update as u  # noqa: E402

END = date(2026, 11, 30)
STOCKS, HOUSING, CRYPTO = b.MARKETS


def daily(sid, fn, days=900):
    """fn(i) gives the value i days before END."""
    return u.Series(sid, [((END - timedelta(days=i)).isoformat(), fn(i)) for i in range(days)])


def monthly(sid, fn, months=240):
    out, y, m = [], END.year, END.month
    for i in range(months):
        out.append((date(y, m, 1).isoformat(), fn(i)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return u.Series(sid, out)


def quarterly(sid, fn, quarters=12):
    out, y, m = [], END.year, 7
    for i in range(quarters):
        out.append((date(y, m, 1).isoformat(), fn(i)))
        y, m = (y - 1, 10) if m == 1 else (y, m - 3)
    return u.Series(sid, out)


def calm():
    return {
        "NCBCEL": quarterly("NCBCEL", lambda i: 30_000_000.0),   # $30 trillion, in millions
        "GDP": quarterly("GDP", lambda i: 30_000.0),               # $30 trillion, in billions -> 100%
        "NASDAQCOM": daily("NASDAQCOM", lambda i: 20000 * (1 - i * 0.0002)),
        "CSUSHPINSA": monthly("CSUSHPINSA", lambda i: 300.0),
        "CPIAUCSL": monthly("CPIAUCSL", lambda i: 300.0),
        "CUSR0000SEHA": monthly("CUSR0000SEHA", lambda i: 400.0),
        "MEHOINUSA672N": u.Series("MEHOINUSA672N", [(f"{y}-01-01", 80000.0) for y in range(2000, 2026)]),
        "HHMSDODNS": quarterly("HHMSDODNS", lambda i: 14000.0 * (1 - i * 0.01)),
        "CBBTCUSD": daily("CBBTCUSD", lambda i: 60000 * (1 - i * 0.0003)),
        "CBETHUSD": daily("CBETHUSD", lambda i: 3000.0),
        "SP500CAP": daily("SP500CAP", lambda i: 7000 * (1 - i * 0.0002), days=1200),
        "SP500EW": daily("SP500EW", lambda i: 8000 * (1 - i * 0.0002), days=1200),
        "A679RC1Q027SBEA": quarterly("A679RC1Q027SBEA", lambda i: 1500.0 * 0.985 ** i),   # ~+6% a year
    }


class Signs(unittest.TestCase):
    def test_calm_markets_are_low(self):
        s = calm()
        for mk in b.MARKETS:
            ev = b.evaluate(mk, s)
            self.assertEqual(ev["available"], len(mk["indicators"]), mk["key"])
            self.assertEqual(ev["count"], 0, mk["key"])
            self.assertEqual(ev["level"], "Low", mk["key"])

    def test_market_value_units(self):
        s = calm()
        s["NCBCEL"] = quarterly("NCBCEL", lambda i: 60_000_000.0)   # 200% of GDP
        self.assertEqual(b.mktcap_gdp(s)[:2], (200, True))
        s["NCBCEL"] = quarterly("NCBCEL", lambda i: 45_000.0)       # same units as GDP: 150%
        self.assertEqual(b.mktcap_gdp(s)[:2], (150, True))

    def test_dotcom_style_stocks_are_high(self):
        s = calm()
        s["NCBCEL"] = quarterly("NCBCEL", lambda i: 48_000_000.0)                    # 160% of GDP
        s["NASDAQCOM"] = daily("NASDAQCOM", lambda i: 5000 * 0.997 ** i)             # ~+330% in 2y, far above trend
        ev = b.evaluate(STOCKS, s)
        self.assertEqual(ev["count"], 3)
        self.assertEqual(ev["level"], "High")

    def test_expensive_alone_is_low_but_narrow_and_expensive_is_elevated(self):
        s = calm()
        s["NCBCEL"] = quarterly("NCBCEL", lambda i: 60_000_000.0)
        self.assertEqual(b.evaluate(STOCKS, s)["level"], "Low")
        s["SP500CAP"] = daily("SP500CAP", lambda i: 7000 * 0.9997 ** i, days=1200)     # ~+39% over 3 years
        s["SP500EW"] = daily("SP500EW", lambda i: 8000.0, days=1200)                    # equal weight flat
        ev = b.evaluate(STOCKS, s)
        self.assertTrue(ev["indicators"][3]["flag"], ev["indicators"][3]["detail"])
        self.assertEqual(ev["level"], "Elevated")

    def test_ai_style_boom_is_high(self):
        s = calm()
        s["NCBCEL"] = quarterly("NCBCEL", lambda i: 75_000_000.0)                      # 250% of GDP
        s["SP500CAP"] = daily("SP500CAP", lambda i: 7000 * 0.9997 ** i, days=1200)     # narrow gains
        s["SP500EW"] = daily("SP500EW", lambda i: 8000.0, days=1200)
        s["A679RC1Q027SBEA"] = quarterly("A679RC1Q027SBEA", lambda i: 1500.0 * 0.95 ** i)  # ~+23% a year
        ev = b.evaluate(STOCKS, s)
        self.assertEqual([i["flag"] for i in ev["indicators"]], [True, False, False, True, True])
        self.assertEqual(ev["level"], "High")

    def test_leadership_needs_three_years(self):
        s = calm()
        s["SP500EW"] = daily("SP500EW", lambda i: 8000.0, days=700)
        self.assertIsNone(b.leadership(s))

    def test_housing_boom_with_credit_is_high(self):
        s = calm()
        # prices 40% above their old level for the last 3 years; rents and incomes flat
        s["CSUSHPINSA"] = monthly("CSUSHPINSA", lambda i: 420.0 if i < 36 else 300.0)
        s["HHMSDODNS"] = quarterly("HHMSDODNS", lambda i: 14000.0 * 0.97 ** i)        # ~+13% a year
        ev = b.evaluate(HOUSING, s)
        self.assertEqual([i["flag"] for i in ev["indicators"]], [True, True, True, True])
        self.assertEqual(ev["level"], "High")

    def test_housing_needs_ten_years_for_an_average(self):
        s = calm()
        s["CSUSHPINSA"] = monthly("CSUSHPINSA", lambda i: 300.0, months=60)
        ev = b.evaluate(HOUSING, s)
        self.assertEqual(ev["available"], 1)
        self.assertEqual(ev["level"], "No signal")

    def test_crypto_spike_counts_for_a_month(self):
        s = calm()
        # ETH spiked to 4x its trend 20 days ago and has since fallen back
        s["CBETHUSD"] = daily("CBETHUSD", lambda i: 12000.0 if i == 20 else 3000.0)
        ev = b.evaluate(CRYPTO, s)
        self.assertTrue(ev["indicators"][0]["flag"])
        self.assertIn("Ethereum", ev["indicators"][0]["detail"])
        s["CBETHUSD"] = daily("CBETHUSD", lambda i: 12000.0 if i == 40 else 3000.0)
        self.assertFalse(b.evaluate(CRYPTO, s)["indicators"][0]["flag"])


class Bursts(unittest.TestCase):
    def months(self, vals):
        out, y, m = [], 2000, 1
        for v in vals:
            out.append((f"{y:04d}-{m:02d}", v))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        return out

    def test_peak_then_crash(self):
        vals = [100] * 30 + [150, 200, 120, 90, 80] + [85] * 30
        found = b.find_bursts(self.months(vals), 40, 24)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["peak"], "2002-08")
        self.assertEqual(found[0]["fall"], -60.0)

    def test_small_dip_is_not_a_burst(self):
        vals = [100] * 30 + [150, 120] + [110] * 30
        self.assertEqual(b.find_bursts(self.months(vals), 40, 24), [])

    def test_build_replays_history(self):
        out = b.build(calm(), {"NCBCEL": 120, "GDP": 120, "HHMSDODNS": 120, "CSUSHPINSA": 60, "CPIAUCSL": 45,
                               "CUSR0000SEHA": 45, "MEHOINUSA672N": 640})
        self.assertEqual([m["key"] for m in out["markets"]], ["stocks", "housing", "crypto"])
        for m in out["markets"]:
            self.assertEqual(m["current"]["level"], "Low")
            self.assertTrue(m["history"])
            self.assertEqual(m["bursts"], [])


if __name__ == "__main__":
    unittest.main()
