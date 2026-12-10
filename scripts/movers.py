"""Daily market tracker: flag unusual, out-of-trend moves and pull news that may explain them.

For each tracked market (one index fund per category, plus the Nasdaq 100, Bitcoin and Ethereum) it compares
the latest complete day with how that market has been behaving lately:

  * vs. the past month: the day's % change divided by the standard deviation of the daily changes over the
    month before it (21 market days, 30 days for crypto, which trades every day). This is a z-score: 1 is an
    ordinary day for this market right now; 3 or more is rare (about 1 day in 60 per market since 2016, since
    real markets have fatter tails than a bell curve).
  * vs. the past week: the day's move divided by the average size of the daily moves in the week before it
    (5 market days, 7 for crypto). A big number means a sudden break from a quiet week.
  * the week as a whole: the past week's % change divided by what a typical week would be given the month
    before it (daily standard deviation x sqrt(week length)). Catches a slide or rally that builds over several
    days without any single big day.

A market is flagged **Unusual** when the day is 3 or more standard deviations from normal, the week is
3 or more, or the day is at least 2.5 and 4 times the past week's average move. It is **Notable** when the day or
the week is 2 or more. Replayed on 2016-2026 prices, at least one of the 12 markets is Unusual on about 1 market
day in 4, so an alert means something, but the page isn't quiet for months either. Every Unusual market gets a short list of recent headlines
from Google News (free RSS, no key), searched with a query written for that market, so the reader can see what
the press says caused it.

Prices are Yahoo Finance's daily closes (the same public chart endpoint dca.py uses). Called from update.py.
Standard library only.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import dca

# ticker -> (display name, barometer category, Google News query)
MARKETS = {
    "SPY": ("S&P 500", "stocks", '"S&P 500" OR "stock market" OR "Wall Street" stocks'),
    "QQQ": ("Nasdaq 100", "stocks", 'Nasdaq OR "tech stocks"'),
    "EFA": ("International stocks", "intl", '"European stocks" OR "Asian stocks" OR Nikkei OR "global stocks"'),
    "IEF": ("Treasury bonds", "bonds", '"Treasury yields" OR "bond market" OR Treasuries'),
    "TIP": ("TIPS", "tips", '"inflation expectations" OR TIPS OR "real yields" OR breakevens'),
    "LQD": ("Corporate bonds", "corp", '"corporate bonds" OR "credit spreads" OR "investment grade"'),
    "HYG": ("High-yield bonds", "hy", '"junk bonds" OR "high-yield bonds" OR "credit markets"'),
    "VNQ": ("REITs", "reits", 'REITs OR "real estate stocks"'),
    "DBC": ("Commodities", "commodities", '"oil prices" OR commodities OR crude'),
    "GLD": ("Gold", "gold", '"gold price" OR "gold prices" OR bullion'),
    "BTC-USD": ("Bitcoin", "crypto", "bitcoin price"),
    "ETH-USD": ("Ethereum", "crypto", "ethereum OR ether price"),
}
CRYPTO = {"BTC-USD", "ETH-USD"}
BOND_CATS = {"bonds", "tips", "corp", "hy"}

UNUSUAL = 3.0         # standard deviations, day or week
NOTABLE = 2.0
SUDDEN = 2.5          # a day this big counts as Unusual when it is also...
SUDDEN_VS_WEEK = 4.0  # ...this many times the past week's average move
MAX_NEWS = 4
SPARK_DAYS = 45

US_CLOSE_UTC_HOUR = 21  # 4 PM Eastern in winter (20:00 in summer); a bar dated today is final after this


# --------------------------------------------------------------------------- #
# Prices
# --------------------------------------------------------------------------- #

def fetch_recent(ticker: str, retries: int = 3) -> list[tuple[date, float]]:
    """About a year of daily closes from Yahoo Finance."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}"
           "?range=1y&interval=1d&events=div%2Csplit")
    err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                r = json.loads(resp.read())["chart"]["result"][0]
            # Adjusted closes fold dividends into the price history, so an ex-dividend day doesn't show up as a dip.
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose")
            vals = adj or r["indicators"]["quote"][0]["close"]
            out = {}
            for ts, v in zip(r["timestamp"], vals):
                if v:
                    out[datetime.fromtimestamp(ts, timezone.utc).date()] = float(v)
            return sorted(out.items())
        except Exception as e:  # noqa: BLE001 - retry any failure
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{ticker}: {err}")


def complete_days(obs: list[tuple[date, float]], ticker: str, now: datetime) -> list[tuple[date, float]]:
    """Drop today's bar while it is still trading (crypto never closes, so its today bar is always partial)."""
    today = now.date()
    if obs and obs[-1][0] >= today and (ticker in CRYPTO or now.hour < US_CLOSE_UTC_HOUR):
        return [p for p in obs if p[0] < today]
    return obs


def fetch_prices(fixtures: Path | None, now: datetime) -> tuple[dict[str, list[tuple[date, float]]], list[str]]:
    prices, failed = {}, []
    for t in MARKETS:
        try:
            if fixtures is not None:
                path = fixtures / dca._fixture_name(t)
                obs = dca.read_fixture(path) if path.exists() else []
            else:
                obs = fetch_recent(t)
                time.sleep(0.3)
        except Exception as err:  # noqa: BLE001 - one bad ticker shouldn't sink the run
            print(f"  {t:8} FAILED: {err}")
            obs = []
        obs = complete_days(obs, t, now)
        print(f"  {t:8} {len(obs):4} closes, last {obs[-1] if obs else None}")
        if obs:
            prices[t] = obs
        else:
            failed.append(t)
    return prices, failed


# --------------------------------------------------------------------------- #
# Detection
# --------------------------------------------------------------------------- #

def _pct(a: float, b: float) -> float:
    return (b / a - 1) * 100


def analyze(obs: list[tuple[date, float]], crypto: bool = False) -> dict | None:
    """How unusual the latest day and week are compared with the week and month before them."""
    week, month = (7, 30) if crypto else (5, 21)
    if len(obs) < week + month + 2:
        return None
    closes = [v for _, v in obs]
    rets = [_pct(a, b) for a, b in zip(closes, closes[1:])]
    day = rets[-1]
    prior_month = rets[-1 - month:-1]       # the month before today
    prior_week = rets[-1 - week:-1]         # the week before today
    sd = statistics.stdev(prior_month)
    week_avg = statistics.fmean(abs(r) for r in prior_week)
    z_day = day / sd if sd > 0 else None
    vs_week = abs(day) / week_avg if week_avg > 0 else None

    # The past week as one move, against the month before that week started.
    week_chg = _pct(closes[-1 - week], closes[-1])
    base = rets[-week - month:-week]
    sd_base = statistics.stdev(base)
    z_week = week_chg / (sd_base * math.sqrt(week)) if sd_base > 0 else None
    month_chg = _pct(closes[-1 - month], closes[-1])

    reasons = []
    az, aw = abs(z_day or 0), abs(z_week or 0)
    if az >= UNUSUAL:
        reasons.append("day")
    if aw >= UNUSUAL:
        reasons.append("week")
    if az >= SUDDEN and (vs_week or 0) >= SUDDEN_VS_WEEK and "day" not in reasons:
        reasons.append("sudden")
    if reasons:
        level = "Unusual"
    elif az >= NOTABLE or aw >= NOTABLE:
        level = "Notable"
    else:
        level = "Normal"

    # Which move is the story: the day unless only the week stands out.
    lead = "week" if reasons == ["week"] or (not reasons and aw > az) else "day"
    move = week_chg if lead == "week" else day
    return {
        "date": obs[-1][0].isoformat(),
        "close": round(closes[-1], 2),
        "day": round(day, 2),
        "z_day": None if z_day is None else round(z_day, 2),
        "vs_week": None if vs_week is None else round(vs_week, 1),
        "typical_day": round(sd, 2),
        "week": round(week_chg, 2),
        "z_week": None if z_week is None else round(z_week, 2),
        "month": round(month_chg, 2),
        "level": level,
        "reasons": reasons,
        "lead": lead,
        "direction": "up" if move > 0 else "down",
        "week_days": week,
        "month_days": month,
        "spark": [[d.isoformat(), round(v, 2)] for d, v in obs[-SPARK_DAYS:]],
    }


def describe(name: str, a: dict) -> str:
    """One plain sentence on why a market was flagged."""
    up = a["direction"] == "up"
    if a["lead"] == "week":
        s = (f"{name} {'rose' if up else 'fell'} {abs(a['week']):.1f}% over the past week, "
             f"{abs(a['z_week']):.1f} times a normal week's swing given the month before.")
    else:
        s = (f"{name} {'jumped' if up else 'dropped'} {abs(a['day']):.1f}% on the day, "
             f"{abs(a['z_day']):.1f} times its typical daily move over the past month")
        if a.get("vs_week"):
            s += f" and {a['vs_week']:.1f} times its average move over the past week"
        s += "."
    if a.get("category") in BOND_CATS:
        s += " Bond prices move opposite to yields, so " + ("yields fell." if up else "yields rose.")
    return s


# --------------------------------------------------------------------------- #
# News
# --------------------------------------------------------------------------- #

def news_url(query: str, days: int) -> str:
    qs = urllib.parse.urlencode({"q": f"{query} when:{days}d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    return f"https://news.google.com/rss/search?{qs}"


def parse_rss(xml_text: str, limit: int = MAX_NEWS) -> list[dict]:
    """Headlines from a Google News RSS feed, newest first."""
    root = ET.fromstring(xml_text)
    items = []
    seen = set()
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].rstrip()
        if not title or not link.startswith("https://"):
            continue
        key = re.sub(r"\W+", " ", title.lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        published = None
        try:
            published = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc)
        except (TypeError, ValueError):
            pass
        items.append({
            "title": title,
            "url": link,
            "source": source,
            "published": published.strftime("%Y-%m-%dT%H:%M:%SZ") if published else None,
        })
    items.sort(key=lambda x: x["published"] or "", reverse=True)
    return items[:limit]


def fetch_news(query: str, days: int, retries: int = 2) -> list[dict]:
    url = news_url(query, days)
    err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return parse_rss(resp.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001 - retry any failure
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"news for {query!r}: {err}")


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #

def build(prices: dict, failed: list[str], now: datetime, get_news=fetch_news) -> dict | None:
    markets = []
    for t, (name, cat, query) in MARKETS.items():
        a = analyze(prices.get(t, []), t in CRYPTO)
        if a is None:
            continue
        a.update({"ticker": t, "name": name, "category": cat})
        if a["level"] != "Normal":
            a["summary"] = describe(name, a)
        if a["level"] == "Unusual":
            days = 3 if a["lead"] == "day" else 8
            try:
                a["news"] = get_news(query, days)
            except Exception as err:  # noqa: BLE001 - headlines are a bonus; the alert still stands
                print(f"::warning::{err}")
                a["news"] = None
            a["news_search"] = f"https://news.google.com/search?{urllib.parse.urlencode({'q': f'{query} when:{days}d', 'hl': 'en-US', 'gl': 'US', 'ceid': 'US:en'})}"
        markets.append(a)
    if not markets:
        return None
    rank = {"Unusual": 0, "Notable": 1, "Normal": 2}
    alerts = sorted((m for m in markets if m["level"] != "Normal"),
                    key=lambda m: (rank[m["level"]], -max(abs(m["z_day"] or 0), abs(m["z_week"] or 0))))
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": max(m["date"] for m in markets),
        "thresholds": {"unusual": UNUSUAL, "notable": NOTABLE, "sudden": SUDDEN, "sudden_vs_week": SUDDEN_VS_WEEK},
        "unusual": sum(m["level"] == "Unusual" for m in markets),
        "notable": sum(m["level"] == "Notable" for m in markets),
        "alerts": [m["ticker"] for m in alerts],
        "markets": markets,
        "missing": failed,
        "source": "Prices: Yahoo Finance daily closes. Headlines: Google News.",
    }


def history_rate(obs: list[tuple[date, float]], crypto: bool = False) -> tuple[int, int]:
    """(days flagged Unusual, days checked) replaying the rule over a price history. For tuning sanity checks."""
    week, month = (7, 30) if crypto else (5, 21)
    hits = n = 0
    for i in range(week + month + 2, len(obs) + 1):
        a = analyze(obs[i - week - month - 2:i], crypto)
        if a:
            n += 1
            hits += a["level"] == "Unusual"
    return hits, n


def merge_recent(current: dict, previous: dict | None, keep_days: int = 30) -> dict:
    """Carry a short log of past Unusual alerts (newest first) so the page can show the last month's alerts."""
    log = {(r["ticker"], r["date"]): r for r in ((previous or {}).get("recent") or [])}
    for m in current["markets"]:
        if m["level"] == "Unusual":
            log[(m["ticker"], m["date"])] = {
                "ticker": m["ticker"], "name": m["name"], "date": m["date"], "lead": m["lead"],
                "day": m["day"], "week": m["week"], "z_day": m["z_day"], "z_week": m["z_week"],
                "summary": m.get("summary"),
                "top_story": (m.get("news") or [None])[0],
            }
    cutoff = date.fromisoformat(current["as_of"]).toordinal() - keep_days
    current["recent"] = sorted((r for r in log.values() if date.fromisoformat(r["date"]).toordinal() > cutoff),
                               key=lambda r: (r["date"], r["ticker"]), reverse=True)
    return current
