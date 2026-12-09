"""$100 a day, buy-only: put $100 every market day into whichever categories the barometer rates Buy.

The plan:
  * Every market day adds $100 to the pot.
  * The pot is split evenly across every category the app rated Buy that day, using only data that would
    have been published by the day before (no lookahead), and bought at that day's close.
  * If nothing is rated Buy, the pot waits (earning nothing) and rolls into the next day.
  * Nothing is ever sold.

What it reports is the gain: what the holdings (plus any cash still waiting) are worth minus the money put
in. Two comparisons get the same $100 a day: all of it into an S&P 500 fund, and an even split across every
category every day regardless of the signals (shows whether the Buy ratings themselves helped).

Each category is priced with a real index fund's dividend-adjusted daily close from Yahoo Finance. Housing
is left out: the Housing card is about buying a home, not a fund. The stock rules read the S&P 500 from FRED,
which only keeps 10 years, so earlier S&P closes come from Yahoo's ^GSPC (the same index).

Called from update.py, which passes in its FRED Series and signal functions. Standard library only.
"""

from __future__ import annotations

import bisect
import json
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DAILY = 100.0
START = date(2007, 7, 2)   # first market day once every non-crypto fund below was trading

# category -> funds it is bought through (split evenly among those with a price that day)
FUNDS = {
    "stocks": ("SPY",),
    "intl": ("EFA",),
    "bonds": ("IEF",),
    "tips": ("TIP",),
    "corp": ("LQD",),
    "hy": ("HYG",),
    "reits": ("VNQ",),
    "commodities": ("DBC",),
    "gold": ("GLD",),
    "cash": ("BIL",),
    "crypto": ("BTC-USD", "ETH-USD"),
}
FUND_NAMES = {
    "SPY": "SPDR S&P 500", "EFA": "iShares MSCI EAFE", "IEF": "iShares 7-10 Year Treasury",
    "TIP": "iShares TIPS Bond", "LQD": "iShares Investment Grade Corporate", "HYG": "iShares High Yield Corporate",
    "VNQ": "Vanguard Real Estate", "DBC": "Invesco DB Commodity Index", "GLD": "SPDR Gold Shares",
    "BIL": "SPDR 1-3 Month T-Bill", "BTC-USD": "Bitcoin", "ETH-USD": "Ethereum",
}
BUY = {"Buy", "Overweight"}   # the Cash card's top rating is "Overweight"; it counts as Buy here
BENCHMARK = "SPY"
SP_INDEX = "^GSPC"   # extends FRED's 10-year S&P 500 history for the stock signals


# --------------------------------------------------------------------------- #
# Prices
# --------------------------------------------------------------------------- #

def _fixture_name(ticker: str) -> str:
    return "Y_" + ticker.replace("^", "IDX_") + ".csv"


def fetch_yahoo(ticker: str, adjusted: bool = True, retries: int = 3) -> list[tuple[date, float]]:
    """Daily closes (dividend-adjusted unless adjusted=False) from Yahoo Finance's public chart endpoint."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}"
           "?period1=0&period2=9999999999&interval=1d&events=div%2Csplit")
    err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                r = json.loads(resp.read())["chart"]["result"][0]
            close = r["indicators"]["quote"][0]["close"]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") if adjusted else None
            out = {}
            for ts, v in zip(r["timestamp"], adj or close):
                if v:
                    out[datetime.fromtimestamp(ts, timezone.utc).date()] = float(v)
            return sorted(out.items())
        except Exception as e:  # noqa: BLE001 - retry any failure
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{ticker}: {err}")


def read_fixture(path: Path, adjusted: bool = True) -> list[tuple[date, float]]:
    """A saved Yahoo download: date,close,adjclose."""
    out = []
    for line in path.read_text().splitlines()[1:]:
        parts = line.split(",")
        try:
            v = float(parts[2] if adjusted and len(parts) > 2 and parts[2] else parts[1])
        except (IndexError, ValueError):
            continue
        out.append((date.fromisoformat(parts[0]), v))
    return out


def fetch_prices(fixtures: Path | None) -> tuple[dict[str, list[tuple[date, float]]], list[str]]:
    """Every fund's daily closes, plus the tickers that failed."""
    tickers = [t for ts in FUNDS.values() for t in ts] + [SP_INDEX]
    prices, failed = {}, []
    for t in tickers:
        adjusted = t != SP_INDEX
        try:
            if fixtures is not None:
                path = fixtures / _fixture_name(t)
                obs = read_fixture(path, adjusted) if path.exists() else []
            else:
                obs = fetch_yahoo(t, adjusted)
                time.sleep(0.3)
        except Exception as err:  # noqa: BLE001 - one bad ticker shouldn't sink the run
            print(f"  {t:10} FAILED: {err}")
            obs = []
        print(f"  {t:10} {len(obs):6} closes, last {obs[-1] if obs else None}")
        if obs:
            prices[t] = obs
        else:
            failed.append(t)
    return prices, failed


# --------------------------------------------------------------------------- #
# Simulation
# --------------------------------------------------------------------------- #

class _Px:
    """Last close on or before a date, only once the fund has started trading."""

    def __init__(self, obs: list[tuple[date, float]]):
        self.dates = [d for d, _ in obs]
        self.vals = [v for _, v in obs]

    def on(self, d: date) -> float | None:
        i = bisect.bisect_right(self.dates, d)
        return self.vals[i - 1] if i else None


def extend_sp500(series: dict, gspc: list[tuple[date, float]] | None) -> dict:
    """FRED's S&P 500 with older ^GSPC closes in front of it."""
    sp = series.get("SP500")
    if not gspc or sp is None:
        return series
    first = sp.dates[0] if sp else date.max
    early = [(d, v) for d, v in gspc if d < first and d.isoformat() >= "1990-01-01"]
    out = dict(series)
    out["SP500"] = type(sp)("SP500", dates=[d for d, _ in early] + list(sp.dates), vals=[v for _, v in early] + list(sp.vals))
    return out


def irr(flows: list[tuple[date, float]], final_value: float, end: date) -> float | None:
    """Money-weighted annual return: the rate at which the deposits grow into the final value."""
    if not flows or final_value <= 0:
        return None
    t = [((end - d).days / 365.25, amt) for d, amt in flows]

    def fv(r):
        return sum(a * (1 + r) ** y for y, a in t) - final_value

    lo, hi = -0.99, 10.0
    if fv(lo) > 0 or fv(hi) < 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if fv(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2 * 100


def simulate(days: list[date], actions: dict[date, dict[str, str]], px: dict[str, _Px]) -> dict:
    """Run the plan and the two comparisons over `days`. actions[d][category] is the card's action on day d."""
    cats = list(FUNDS)

    def priced(cat, d):
        return [t for t in FUNDS[cat] if t in px and px[t].on(d)]

    units = {"plan": {}, "spy": {}, "all": {}}
    pot = 0.0
    contributed = 0.0
    per_cat = {c: {"buy_days": 0, "invested": 0.0} for c in cats}
    no_buy_days, wait, longest_wait, biggest_pot = 0, 0, 0, 0.0
    flows, curve, month = [], [], None

    def value(book, d):
        return sum(u * px[t].on(d) for t, u in units[book].items())

    def buy(book, amount, tickers, d):
        for t in tickers:
            units[book][t] = units[book].get(t, 0.0) + amount / len(tickers) / px[t].on(d)

    for i, d in enumerate(days):
        contributed += DAILY
        flows.append((d, DAILY))
        pot += DAILY
        buys = [c for c in cats if actions[d].get(c) in BUY and priced(c, d)]
        if buys:
            share = pot / len(buys)
            for c in buys:
                buy("plan", share, priced(c, d), d)
                per_cat[c]["buy_days"] += 1
                per_cat[c]["invested"] += share
            biggest_pot = max(biggest_pot, pot)
            pot, wait = 0.0, 0
        else:
            no_buy_days += 1
            wait += 1
            longest_wait = max(longest_wait, wait)
        buy("spy", DAILY, [BENCHMARK], d)
        everyone = [c for c in cats if priced(c, d)]
        for c in everyone:
            buy("all", DAILY / len(everyone), priced(c, d), d)

        last_of_month = i == len(days) - 1 or days[i + 1].month != d.month
        if last_of_month:
            vals = {"plan": value("plan", d) + pot, "spy": value("spy", d), "all": value("all", d)}
            curve.append([d.isoformat()[:7], round(vals["plan"] - contributed), round(vals["spy"] - contributed),
                          round(vals["all"] - contributed), round(contributed)])

    end = days[-1]
    finals = {"plan": value("plan", end) + pot, "spy": value("spy", end), "all": value("all", end)}
    stats = {}
    for k, v in finals.items():
        stats[k] = {"value": round(v), "gain": round(v - contributed),
                    "gain_pct": round((v / contributed - 1) * 100, 1),
                    "annual": None if (r := irr(flows, v, end)) is None else round(r, 2)}
    stats["plan"]["uninvested"] = round(pot)

    cat_out = {}
    for c in cats:
        held = [t for t in FUNDS[c] if t in units["plan"]]
        val = sum(units["plan"][t] * px[t].on(end) for t in held)
        cat_out[c] = {"funds": list(FUNDS[c]), "buy_days": per_cat[c]["buy_days"],
                      "invested": round(per_cat[c]["invested"]), "value": round(val),
                      "gain": round(val - per_cat[c]["invested"])}
    return {
        "start": days[0].isoformat(), "end": end.isoformat(), "days": len(days),
        "contributed": round(contributed),
        "no_buy_days": no_buy_days, "longest_wait": longest_wait, "biggest_buy": round(biggest_pot),
        "stats": stats, "categories": cat_out,
        # [month, plan gain, S&P 500 gain, all-categories gain, total put in so far]
        "curve": curve,
    }


def build(series: dict, lags: dict[str, int], prices: dict[str, list[tuple[date, float]]], failed: list[str],
          signal_funcs: dict) -> dict | None:
    """The whole section for data/backtest.json, or None if the benchmark fund has no prices."""
    if BENCHMARK not in prices:
        return None
    sim = extend_sp500(series, prices.get(SP_INDEX))
    px = {t: _Px(obs) for t, obs in prices.items() if t != SP_INDEX}
    days = [d for d in px[BENCHMARK].dates if d >= START]
    if len(days) < 250:
        return None

    cats = list(FUNDS)
    sids = list(sim)
    cols = {sid: (sim[sid].dates, sim[sid].vals) for sid in sids}
    Ser = type(sim["SP500"])
    actions: dict[date, dict[str, str]] = {}
    for d in days:
        # What a reader would have seen that morning: each series up to its publication delay before `d`.
        seen = {}
        for sid in sids:
            ds, vs = cols[sid]
            j = bisect.bisect_right(ds, d - timedelta(days=lags.get(sid, 1)))
            seen[sid] = Ser(sid, dates=ds[:j], vals=vs[:j])
        cpi = seen["CPIAUCSL"].pct_change(365)
        actions[d] = {c: signal_funcs[c](seen, cpi)["action"] for c in cats}

    res = simulate(days, actions, px)
    res["unpriced"] = [t for t in failed if t != SP_INDEX]
    res["fund_names"] = {t: FUND_NAMES[t] for ts in FUNDS.values() for t in ts}
    res["assumptions"] = {
        "daily": DAILY,
        "notes": [
            f"${DAILY:.0f} goes in every US market day. It is split evenly across every category rated Buy that day "
            "and bought at that day's close. Nothing is ever sold.",
            "Cash counts as Buy when its card says Overweight. If nothing is rated Buy, the money waits as cash (earning nothing) and rolls into the next day's buys.",
            "Each day's ratings use only data that would have been published by the day before, the same rules the "
            "app uses today. The rules were not fitted to this test.",
            "Gain = what the holdings and any waiting cash are worth, minus everything put in. "
            "Return / yr is the money-weighted annual return on the deposits.",
            "Each category is priced with an index fund's dividend-adjusted closes from Yahoo Finance: "
            + ", ".join(f"{c} {'/'.join(FUNDS[c])}" for c in cats) + ". Crypto is split between Bitcoin and Ethereum "
            "(Bitcoin alone before Ethereum has prices). Housing is left out because it is not a fund.",
            "FRED only keeps 10 years of the S&P 500, so the stock rules read older S&P 500 closes from Yahoo (^GSPC).",
            "No taxes or trading costs. Uses today's revised economic data, not the figures first reported.",
        ],
    }
    return res
