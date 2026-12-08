"""Checks for the recession warning. Run: python -m unittest discover tests"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import recession as r  # noqa: E402
import update as u  # noqa: E402

END = date(2026, 11, 20)


def daily(sid, fn, days=800):
    """fn(i) gives the value i days before END."""
    return u.Series(sid, [((END - timedelta(days=i)).isoformat(), fn(i)) for i in range(days)])


def weekly(sid, fn, weeks=120):
    return u.Series(sid, [((END - timedelta(weeks=i)).isoformat(), fn(i)) for i in range(weeks)])


def monthly(sid, fn, months=30):
    out = []
    y, m = END.year, END.month
    for i in range(months):
        out.append((date(y, m, 1).isoformat(), fn(i)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return u.Series(sid, out)


def calm():
    return {
        "T10Y3M": daily("T10Y3M", lambda i: 1.0),
        "UNRATE": monthly("UNRATE", lambda i: 4.0),
        "ICSA": weekly("ICSA", lambda i: 220000),
        "BAA10Y": daily("BAA10Y", lambda i: 1.8),
        "PERMIT": monthly("PERMIT", lambda i: 1400),
        "NASDAQCOM": daily("NASDAQCOM", lambda i: 20000),
    }


class Recession(unittest.TestCase):
    def test_calm_economy_is_low(self):
        ev = r.evaluate(calm())
        self.assertEqual(ev["available"], 6)
        self.assertEqual(ev["count"], 0)
        self.assertEqual(ev["level"], "Low")

    def test_classic_downturn_is_high(self):
        s = calm()
        s["T10Y3M"] = daily("T10Y3M", lambda i: 0.3 if i < 60 else -0.5)        # inverted until 2 months ago
        s["UNRATE"] = monthly("UNRATE", lambda i: 4.8 if i < 3 else 4.0)       # Sahm rule triggered
        s["ICSA"] = weekly("ICSA", lambda i: 300000 if i < 6 else 220000)      # claims up 36%
        s["BAA10Y"] = daily("BAA10Y", lambda i: 2.8 if i < 40 else 1.8)       # spread up 1 pt
        s["PERMIT"] = monthly("PERMIT", lambda i: 1100 if i < 4 else 1400)     # permits down 21%
        s["NASDAQCOM"] = daily("NASDAQCOM", lambda i: 15000 if i < 30 else 20000)  # down 25%
        ev = r.evaluate(s)
        self.assertEqual(ev["count"], 6)
        self.assertEqual(ev["level"], "High")
        self.assertTrue(all(i["flag"] for i in ev["indicators"]))

    def test_curve_flag_lingers_after_uninverting(self):
        s = calm()
        s["T10Y3M"] = daily("T10Y3M", lambda i: 0.5 if i < 200 else -0.4)  # inverted 7-12 months ago
        ind = {i["key"]: i for i in r.evaluate(s)["indicators"]}
        self.assertTrue(ind["curve"]["flag"])
        s["T10Y3M"] = daily("T10Y3M", lambda i: 0.5 if i < 400 else -0.4)  # inverted over a year ago
        ind = {i["key"]: i for i in r.evaluate(s)["indicators"]}
        self.assertFalse(ind["curve"]["flag"])

    def test_two_signs_is_elevated(self):
        s = calm()
        s["T10Y3M"] = daily("T10Y3M", lambda i: -0.2)
        s["PERMIT"] = monthly("PERMIT", lambda i: 1100 if i < 4 else 1400)
        self.assertEqual(r.evaluate(s)["level"], "Elevated")

    def test_missing_data_is_no_signal(self):
        ev = r.evaluate({"T10Y3M": daily("T10Y3M", lambda i: 1.0)})
        self.assertEqual(ev["level"], "No signal")

    def test_recession_dates_from_usrec(self):
        s = monthly("USREC", lambda i: 1.0 if 5 <= i <= 8 else 0.0)
        recs = r.recessions(s)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["start"], date(2026, 3, 1))
        self.assertEqual(recs[0]["end"], date(2026, 6, 30))

    def test_build_has_no_lookahead(self):
        s = calm()
        # A crash in the last 10 days must not show up in last month's history entry.
        s["NASDAQCOM"] = daily("NASDAQCOM", lambda i: 10000 if i < 10 else 20000)
        s["USREC"] = monthly("USREC", lambda i: 0.0)
        out = r.build(s, {k: 1 for k in s})
        oct_ = next(h for h in out["history"] if h["date"] == "2026-10")
        self.assertEqual(oct_["flags"][5], "0")
        self.assertTrue(out["current"]["indicators"][5]["flag"])


if __name__ == "__main__":
    unittest.main()
