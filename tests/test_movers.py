"""Checks for the daily market tracker. Run: python -m unittest discover tests"""
import math
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import movers as m  # noqa: E402

START = date(2026, 6, 1)


def prices(rets, start=100.0):
    """Closes from a list of daily % changes, one per day."""
    out, v = [(START, start)], start
    for i, r in enumerate(rets, 1):
        v *= 1 + r / 100
        out.append((START + timedelta(days=i), v))
    return out


def wiggle(n, size=1.0):
    """Alternating +size/-size days: steady, ordinary volatility."""
    return [size if i % 2 else -size for i in range(n)]


class Detection(unittest.TestCase):
    def test_ordinary_day_is_normal(self):
        a = m.analyze(prices(wiggle(60) + [1.0]))
        self.assertEqual(a["level"], "Normal")
        self.assertEqual(a["reasons"], [])

    def test_big_drop_is_unusual(self):
        a = m.analyze(prices(wiggle(60) + [-4.0]))
        self.assertEqual(a["level"], "Unusual")
        self.assertIn("day", a["reasons"])
        self.assertEqual(a["direction"], "down")
        self.assertLess(a["z_day"], -3)
        self.assertIn("dropped 4.0% on the day", m.describe("S&P 500", a))

    def test_two_sigma_day_is_notable(self):
        a = m.analyze(prices(wiggle(60) + [2.3]))
        self.assertEqual(a["level"], "Notable")

    def test_sudden_break_from_a_quiet_week(self):
        # A busy month, then a very quiet week, then a 2.6-sigma day: Unusual because it breaks the calm.
        rets = wiggle(60) + [0.1, -0.1, 0.1, -0.1, 0.1]
        a = m.analyze(prices(rets + [2.4]))
        self.assertGreaterEqual(a["vs_week"], m.SUDDEN_VS_WEEK)
        self.assertGreaterEqual(abs(a["z_day"]), m.SUDDEN)
        self.assertEqual(a["level"], "Unusual")
        self.assertEqual(a["reasons"], ["sudden"])

    def test_steady_slide_over_a_week(self):
        # No single day is extreme, but five straight 1.5% drops add up to far more than a normal week.
        a = m.analyze(prices(wiggle(60) + [-1.5] * 5))
        self.assertEqual(a["level"], "Unusual")
        self.assertEqual(a["reasons"], ["week"])
        self.assertEqual(a["lead"], "week")
        self.assertIn("fell", m.describe("Gold", a))

    def test_bond_summary_explains_yields(self):
        a = m.analyze(prices(wiggle(60, 0.3) + [-1.5]))
        a["category"] = "bonds"
        self.assertTrue(m.describe("Treasury bonds", a).endswith("yields rose."))

    def test_crypto_uses_longer_windows(self):
        a = m.analyze(prices(wiggle(60, 3) + [2.0]), crypto=True)
        self.assertEqual((a["week_days"], a["month_days"]), (7, 30))

    def test_too_little_history(self):
        self.assertIsNone(m.analyze(prices(wiggle(10))))

    def test_partial_day_dropped(self):
        today = date(2026, 12, 10)
        obs = [(today - timedelta(days=1), 1.0), (today, 2.0)]
        morning = datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc)
        evening = datetime(2026, 12, 10, 22, 0, tzinfo=timezone.utc)
        self.assertEqual(len(m.complete_days(obs, "SPY", morning)), 1)
        self.assertEqual(len(m.complete_days(obs, "SPY", evening)), 2)
        self.assertEqual(len(m.complete_days(obs, "BTC-USD", evening)), 1)


RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>x</title>
<item><title>Gold slides as dollar jumps - Reuters</title><link>https://news.google.com/rss/articles/abc</link>
<pubDate>Wed, 09 Dec 2026 15:00:00 GMT</pubDate><source url="https://www.reuters.com">Reuters</source></item>
<item><title>Gold hits record on rate-cut bets - CNBC</title><link>https://news.google.com/rss/articles/def</link>
<pubDate>Wed, 09 Dec 2026 18:30:00 GMT</pubDate><source url="https://www.cnbc.com">CNBC</source></item>
<item><title>Gold slides as dollar jumps - Yahoo</title><link>https://news.google.com/rss/articles/ghi</link>
<pubDate>Wed, 09 Dec 2026 16:00:00 GMT</pubDate><source url="https://finance.yahoo.com">Yahoo</source></item>
<item><title>Bad link - Spam</title><link>javascript:alert(1)</link><pubDate>Wed, 09 Dec 2026 19:00:00 GMT</pubDate></item>
</channel></rss>"""


class News(unittest.TestCase):
    def test_parse_rss(self):
        items = m.parse_rss(RSS)
        self.assertEqual([i["title"] for i in items], ["Gold hits record on rate-cut bets", "Gold slides as dollar jumps"])
        self.assertEqual(items[0]["source"], "CNBC")
        self.assertEqual(items[0]["published"], "2026-12-09T18:30:00Z")
        self.assertTrue(all(i["url"].startswith("https://") for i in items))

    def test_news_url(self):
        u = m.news_url('"gold price" OR bullion', 3)
        self.assertTrue(u.startswith("https://news.google.com/rss/search?q="))
        self.assertIn("when%3A3d", u)


class Build(unittest.TestCase):
    def test_build_fetches_news_only_for_unusual(self):
        asked = []

        def fake_news(q, days):
            asked.append((q, days))
            return [{"title": "t", "url": "https://x", "source": "s", "published": None}]

        px = {t: prices(wiggle(60)) for t in m.MARKETS}
        px["GLD"] = prices(wiggle(60) + [-5.0])
        px["SPY"] = prices(wiggle(60) + [2.3])
        now = datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc)
        out = m.build(px, [], now, get_news=fake_news)
        self.assertEqual(out["unusual"], 1)
        self.assertEqual(out["notable"], 1)
        self.assertEqual(out["alerts"], ["GLD", "SPY"])
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0][1], 3)
        gold = next(x for x in out["markets"] if x["ticker"] == "GLD")
        self.assertEqual(len(gold["news"]), 1)
        self.assertNotIn("news", next(x for x in out["markets"] if x["ticker"] == "SPY"))

    def test_news_failure_keeps_alert(self):
        def broken(q, d):
            raise RuntimeError("offline")

        px = {"GLD": prices(wiggle(60) + [-5.0])}
        out = m.build(px, [], datetime(2026, 12, 10, tzinfo=timezone.utc), get_news=broken)
        self.assertEqual(out["unusual"], 1)
        self.assertIsNone(out["markets"][0]["news"])

    def test_no_prices_returns_none(self):
        self.assertIsNone(m.build({}, list(m.MARKETS), datetime(2026, 12, 10, tzinfo=timezone.utc)))

    def test_recent_log_keeps_a_month(self):
        cur = {"as_of": "2026-12-09", "markets": [{"ticker": "GLD", "name": "Gold", "date": "2026-12-09", "level": "Unusual",
                                                    "lead": "day", "day": -5, "week": -4, "z_day": -4, "z_week": -2,
                                                    "summary": "s", "news": []}]}
        prev = {"recent": [{"ticker": "SPY", "name": "S&P 500", "date": "2026-12-01"},
                           {"ticker": "SPY", "name": "S&P 500", "date": "2026-10-01"}]}
        out = m.merge_recent(cur, prev)
        self.assertEqual([r["date"] for r in out["recent"]], ["2026-12-09", "2026-12-01"])
        self.assertIsNone(out["recent"][0]["top_story"])


if __name__ == "__main__":
    unittest.main()
