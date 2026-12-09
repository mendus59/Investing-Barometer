"""Checks for the $100-a-day buy-only backtest. Run: python -m unittest discover tests"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import dca  # noqa: E402

D0 = date(2020, 1, 6)
DAYS = [D0 + timedelta(days=i) for i in range(3)]


def flat(prices_by_day):
    return dca._Px(list(zip(DAYS, prices_by_day)))


class SimulateTest(unittest.TestCase):
    def setUp(self):
        self.px = {t: flat([10.0, 10.0, 10.0]) for ts in dca.FUNDS.values() for t in ts}

    def run_plan(self, actions):
        return dca.simulate(DAYS, {d: a for d, a in zip(DAYS, actions)}, self.px)

    def test_rolls_over_until_a_buy(self):
        res = self.run_plan([{}, {}, {"stocks": "Buy"}])
        self.assertEqual(res["no_buy_days"], 2)
        self.assertEqual(res["biggest_buy"], 300)
        self.assertEqual(res["categories"]["stocks"]["invested"], 300)
        self.assertEqual(res["stats"]["plan"]["uninvested"], 0)

    def test_splits_evenly_and_counts_overweight_cash(self):
        res = self.run_plan([{"stocks": "Buy", "gold": "Buy", "cash": "Overweight", "bonds": "Hold"}] * 3)
        for c in ("stocks", "gold", "cash"):
            self.assertAlmostEqual(res["categories"][c]["invested"], 100)
        self.assertEqual(res["categories"]["bonds"]["invested"], 0)

    def test_reports_gain_not_contributions(self):
        self.px["SPY"] = flat([10.0, 10.0, 20.0])  # doubles on the last day
        res = self.run_plan([{"stocks": "Buy"}] * 3)
        self.assertEqual(res["contributed"], 300)
        self.assertEqual(res["stats"]["plan"]["value"], 500)   # 2 days bought at 10 -> 400, 1 day at 20 -> 100
        self.assertEqual(res["stats"]["plan"]["gain"], 200)
        self.assertEqual(res["curve"][-1][1], 200)

    def test_waiting_cash_counts_in_value(self):
        res = self.run_plan([{}, {}, {}])
        self.assertEqual(res["stats"]["plan"]["value"], 300)
        self.assertEqual(res["stats"]["plan"]["gain"], 0)
        self.assertEqual(res["stats"]["plan"]["uninvested"], 300)

    def test_skips_buy_rated_category_without_prices(self):
        del self.px["BTC-USD"], self.px["ETH-USD"]
        res = self.run_plan([{"crypto": "Buy"}, {"crypto": "Buy", "stocks": "Buy"}, {}])
        self.assertEqual(res["categories"]["crypto"]["invested"], 0)
        self.assertEqual(res["categories"]["stocks"]["invested"], 200)


class SignalTimingTest(unittest.TestCase):
    def test_extend_sp500_prepends_older_closes(self):
        import update as u
        sp = u.Series("SP500", [("2016-12-01", 2200.0), ("2016-12-02", 2210.0)])
        out = dca.extend_sp500({"SP500": sp}, [(date(2016, 11, 30), 2190.0), (date(2016, 12, 1), 9999.0)])
        self.assertEqual(out["SP500"].vals, [2190.0, 2200.0, 2210.0])


if __name__ == "__main__":
    unittest.main()
