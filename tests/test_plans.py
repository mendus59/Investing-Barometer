"""Checks for the ETF plan engine. Run: python -m unittest discover tests"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import plans as p  # noqa: E402
import update as u  # noqa: E402


def trading_days(n, end=date(2026, 11, 30)):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def market(daily_ret=0.0004, wiggle=0.006, n=3200, unrate_rising=False):
    days = trading_days(n)
    px = {}
    for t, scale in (("SPY", 1.0), ("QQQ", 1.3), ("IEF", 0.2), ("SSO", 2.0), ("QLD", 2.6)):
        v, rows = 100.0, []
        for i, d in enumerate(days):
            v *= 1 + scale * (daily_ret + wiggle * (-1) ** i)
            rows.append((d, v))
        px[t] = rows
    months = sorted({date(d.year, d.month, 1) for d in days})
    fred = {
        "DGS3MO": u.Series("DGS3MO", [(d.isoformat(), 2.0) for d in days]),
        "UNRATE": u.Series("UNRATE", [(m.isoformat(), 4.0 + (0.05 * k if unrate_rising else 0)) for k, m in enumerate(months)]),
        "BAA10Y": u.Series("BAA10Y", [(d.isoformat(), 2.0) for d in days]),
    }
    return p.Market(px, fred)


class Plans(unittest.TestCase):
    def test_execution_waits_a_day_and_charges_costs(self):
        m = market()
        i = 3000
        nav = p.simulate(m, {i: {"SPY": 1.0}, i + 5: {"BIL": 1.0}}, i)
        self.assertIsNone(nav[0])                       # nothing held on the signal day itself
        self.assertEqual(nav[1], 1.0)                   # bought at the next close, no return yet
        self.assertAlmostEqual(nav[2], 1 + m.R["SPY"][i + 2])
        # switching 100% SPY -> 100% BIL trades 200% of the portfolio at 5 bps
        v5 = nav[5]
        self.assertAlmostEqual(nav[6] / v5, (1 + m.R["SPY"][i + 6]) * (1 - 2 * p.COST_BPS / 1e4))

    def test_calm_uptrend_uses_leverage_up_to_cap(self):
        m = market(wiggle=0.002)
        m.R["SPY"][-21:] = [0.0005 + 0.0003 * (-1) ** k for k in range(21)]  # very calm last month
        r = p.plan_reading(m, len(m.days) - 1, "SPY", "SSO")
        self.assertAlmostEqual(r["exposure"], p.CAP)
        self.assertAlmostEqual(r["weights"]["SSO"], 0.5)
        self.assertAlmostEqual(r["weights"]["SPY"], 0.5)

    def test_out_only_when_trend_broken_and_economy_weak(self):
        for rising, expect_out in ((False, False), (True, True)):
            m = market(daily_ret=-0.0008, unrate_rising=rising)
            r = p.plan_reading(m, len(m.days) - 1, "SPY", "SSO")
            self.assertFalse(r["trend_up"])
            self.assertEqual(r["exposure"] == 0, expect_out, rising)
            if expect_out:
                self.assertTrue(set(r["weights"]) <= {"IEF", "BIL"})

    def test_signals_use_only_past_data(self):
        m = market()
        i = 3000
        before = p.plan_reading(m, i, "QQQ", "QLD")
        for k in m.R:
            for j in range(i + 1, len(m.days)):
                m.R[k][j] = -0.2 if m.R[k][j] is not None else None
                m.P[k][j] = 1e-6
        self.assertEqual(before, p.plan_reading(m, i, "QQQ", "QLD"))


if __name__ == "__main__":
    unittest.main()
