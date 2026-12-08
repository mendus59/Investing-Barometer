"""Index-fund plans that try to beat buy-and-hold, measured with real ETF prices.

Two plans, one per benchmark the barometer is judged against:
  * S&P 500 plan  - SPY, SSO (2x S&P 500), IEF, BIL
  * Nasdaq plan   - QQQ, QLD (2x Nasdaq-100), IEF, BIL

Rules (fixed in advance from published research, not fitted to this data; see research/REPORT.md):
  1. Gate (Growth-Trend Timing, Philosophical Economics 2016): get out of stocks only when the S&P 500
     is below its 200-day average AND the economy is weakening (unemployment above its 12-month
     average, or the Baa corporate credit spread above its 1-year average).
  2. Size (volatility management, Moreira & Muir 2017): while in, hold long-run volatility / last
     month's volatility worth of the index, capped at 1.5x. Anything above 1x is held through the
     2x fund; anything below 1x sits in T-bills.
  3. Out of stocks: IEF while Treasuries are above their own 200-day average, otherwise BIL.
  4. Decide on the last trading day of each month, trade at the NEXT day's close, pay 0.05% per trade.

Also measures every category's monthly Buy/Hold/Sell signal against the ETF that represents it.
Only the standard library is used, like the rest of the site's build.
"""
from __future__ import annotations

import bisect
import json
import math
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

COST_BPS = 5.0
CAP = 1.5
HYSTERESIS = 0.25  # don't resize a position for changes smaller than this
SMA_DAYS = 200
VOL_DAYS = 21
LONG_VOL_DAYS = 2520
LEVERAGED_FEE = 0.009  # yearly expense of a 2x fund, used only before SSO/QLD launched
TBILL_FEE = 0.001      # yearly expense of a T-bill ETF such as BIL
START = date(1996, 12, 31)

# One publicly traded index fund per category. "history" names the older index mutual fund or index used
# to extend the ETF's record back before it launched (backtests only).
FUNDS = [
    {"category": "stocks", "ticker": "SPY", "name": "SPDR S&P 500 ETF", "alts": "VOO, IVV, VTI", "history": "VFINX"},
    {"category": "stocks", "ticker": "QQQ", "name": "Invesco QQQ (Nasdaq-100)", "alts": "QQQM", "history": "^NDX"},
    {"category": "intl", "ticker": "EFA", "name": "iShares MSCI EAFE (developed markets)", "alts": "VEA, IEFA", "history": "VTMGX"},
    {"category": "bonds", "ticker": "IEF", "name": "iShares 7-10 Year Treasury Bond", "alts": "VGIT", "history": "VFITX"},
    {"category": "tips", "ticker": "TIP", "name": "iShares TIPS Bond", "alts": "SCHP, VTIP", "history": "VIPSX"},
    {"category": "corp", "ticker": "LQD", "name": "iShares iBoxx Investment Grade Corporate Bond", "alts": "VCIT", "history": "VWESX"},
    {"category": "hy", "ticker": "HYG", "name": "iShares iBoxx High Yield Corporate Bond", "alts": "JNK, USHY", "history": "VWEHX"},
    {"category": "reits", "ticker": "VNQ", "name": "Vanguard Real Estate ETF", "alts": "SCHH, XLRE", "history": "VGSIX"},
    {"category": "commodities", "ticker": "DBC", "name": "Invesco DB Commodity Index Tracking", "alts": "PDBC, GSG", "history": None},
    {"category": "gold", "ticker": "GLD", "name": "SPDR Gold Shares", "alts": "IAU, GLDM", "history": None},
    {"category": "cash", "ticker": "BIL", "name": "SPDR Bloomberg 1-3 Month T-Bill", "alts": "SGOV, money market", "history": None},
    {"category": "bitcoin", "ticker": "IBIT", "name": "iShares Bitcoin Trust", "alts": "FBTC", "history": "BTC-USD"},
    {"category": "plans", "ticker": "SSO", "name": "ProShares Ultra S&P 500 (2x daily)", "alts": "SPUU", "history": None},
    {"category": "plans", "ticker": "QLD", "name": "ProShares Ultra QQQ (2x daily)", "alts": "QQQU", "history": None},
]
PLANS = {
    "sp500": {"label": "S&P 500 plan", "index": "SPY", "lev": "SSO", "benchmark": "SPY"},
    "nasdaq": {"label": "Nasdaq plan", "index": "QQQ", "lev": "QLD", "benchmark": "QQQ"},
}


# --------------------------------------------------------------------------- data

def fetch_yahoo(ticker: str, retries: int = 3) -> list[tuple[date, float]]:
    """Daily dividend-adjusted closes from Yahoo Finance's public chart endpoint."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}"
           "?period1=0&period2=9999999999&interval=1d&events=div%2Csplit")
    err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                r = json.loads(resp.read())["chart"]["result"][0]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or r["indicators"]["quote"][0]["close"]
            out = {}
            for ts, v in zip(r["timestamp"], adj):
                if v:
                    out[datetime.fromtimestamp(ts, timezone.utc).date()] = float(v)
            return sorted(out.items())
        except Exception as e:  # noqa: BLE001 - retry any failure
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{ticker}: {err}")


def to_returns(prices: list[tuple[date, float]]) -> dict[date, float]:
    return {prices[i][0]: prices[i][1] / prices[i - 1][1] - 1 for i in range(1, len(prices))}


def splice(primary: list, proxy: list | None, extra_yield: float = 0.0) -> dict[date, float]:
    """Daily returns of `primary`, extended back with `proxy` (plus an annual yield) before it existed."""
    out = {}
    if proxy and primary:
        first = primary[0][0]
        out = {d: r + extra_yield / 252 for d, r in to_returns(proxy).items() if d <= first}
    out.update(to_returns(primary))
    return out


class Market:
    """Aligned daily returns on SPY's trading calendar, plus the macro series the gate needs."""

    def __init__(self, px: dict[str, list], fred: dict):
        spy = splice(px["SPY"], px.get("VFINX"))
        self.days = sorted(d for d in spy if d >= date(1990, 1, 2))
        n = len(self.days)
        cols = {
            "SPY": spy,
            "QQQ": splice(px["QQQ"], px.get("^NDX"), 0.008),
            "IEF": splice(px["IEF"], px.get("VFITX")),
        }
        self.R = {k: [v.get(d) for d in self.days] for k, v in cols.items()}
        tb = fred["DGS3MO"]
        self.R["BIL"] = [((tb.value_on_or_before(d) or 0) / 100 - TBILL_FEE) / 252 for d in self.days]
        for idx, lev in (("SPY", "SSO"), ("QQQ", "QLD")):
            real = to_returns(px[lev]) if px.get(lev) else {}
            first = min(real) if real else None
            self.R[lev] = [
                real.get(d) if first and d >= first else
                (None if r is None else 2 * r - c - LEVERAGED_FEE / 252)
                for d, r, c in zip(self.days, self.R[idx], self.R["BIL"])
            ]
            if first:  # fill the rare day the ETF didn't print with the synthetic value
                self.R[lev] = [x if x is not None or r is None else 2 * r - c - LEVERAGED_FEE / 252
                               for x, r, c in zip(self.R[lev], self.R[idx], self.R["BIL"])]
        # price levels (for trend tests); None before data exists
        self.P = {}
        for k, rs in self.R.items():
            lvl, out = None, []
            for r in rs:
                if r is not None:
                    lvl = (lvl or 1.0) * (1 + r)
                out.append(lvl)
            self.P[k] = out
        self.unrate = fred["UNRATE"]
        baa = fred["BAA10Y"]
        self.baa = [baa.value_on_or_before(d - timedelta(days=1)) for d in self.days]
        assert len(self.baa) == n

    def sma_above(self, k: str, i: int, n: int = SMA_DAYS) -> bool:
        w = [x for x in self.P[k][max(0, i - n + 1):i + 1] if x is not None]
        return bool(w) and self.P[k][i] is not None and self.P[k][i] > sum(w) / len(w)

    def vol(self, k: str, i: int, n: int) -> float:
        w = [x for x in self.R[k][max(0, i - n + 1):i + 1] if x is not None]
        if len(w) < 2:
            return float("nan")
        m = sum(w) / len(w)
        return math.sqrt(sum((x - m) ** 2 for x in w) / len(w)) * math.sqrt(252)

    def economy_weak(self, i: int) -> bool:
        d = self.days[i]
        u = self.unrate.upto(d - timedelta(days=40)).vals[-12:]  # UNRATE comes out ~5 weeks after month start
        weak_u = len(u) == 12 and u[-1] > sum(u) / 12
        b = [x for x in self.baa[max(0, i - 252):i + 1] if x is not None]
        weak_b = bool(b) and self.baa[i] is not None and self.baa[i] > sum(b) / len(b)
        return weak_u or weak_b


# --------------------------------------------------------------------------- rules

def plan_reading(m: Market, i: int, eq: str, lev: str, prev_exposure: float | None = None, cap: float = CAP) -> dict:
    """The plan's target weights for trading-day index `i`, with the reasons."""
    trend_up = m.sma_above("SPY", i)
    weak = m.economy_weak(i)
    if not trend_up and weak:
        bonds_up = m.sma_above("IEF", i)
        return {"exposure": 0.0, "trend_up": trend_up, "economy_weak": weak, "bonds_up": bonds_up,
                "weights": {"IEF": 1.0} if bonds_up else {"BIL": 1.0}}
    rv, lt = m.vol(eq, i, VOL_DAYS), m.vol(eq, i, LONG_VOL_DAYS)
    e = min(cap, lt / rv) if rv > 0 else 1.0
    if prev_exposure and abs(e - prev_exposure) < HYSTERESIS:
        e = prev_exposure
    w = {eq: e, "BIL": 1 - e} if e <= 1 else {lev: e - 1, eq: 2 - e}
    return {"exposure": e, "trend_up": trend_up, "economy_weak": weak, "vol": rv, "long_vol": lt,
            "weights": {k: v for k, v in w.items() if v > 1e-9}}


def month_end_indices(days: list[date], start: date) -> list[int]:
    out = []
    for i in range(len(days) - 1):
        if days[i] >= start and days[i].month != days[i + 1].month:
            out.append(i)
    return out


def simulate(m: Market, targets: dict[int, dict[str, float]], first: int, cost_bps: float = COST_BPS) -> list[float]:
    """Daily NAV from day `first`. targets: signal-day index -> weights, executed at the next day's close."""
    nav, w, v, turnover = [], {}, 1.0, 0.0
    execs = {i + 1: t for i, t in targets.items()}
    for i in range(first, len(m.days)):
        if w:
            rs = {k: m.R[k][i] for k in w}
            if any(r is None for r in rs.values()):
                raise ValueError(f"no return for {[k for k, r in rs.items() if r is None]} on {m.days[i]}")
            pr = sum(w[k] * rs[k] for k in w)
            v *= 1 + pr
            w = {k: w[k] * (1 + rs[k]) / (1 + pr) for k in w}
        if i in execs:
            t = execs[i]
            if w:
                traded = sum(abs(t.get(k, 0) - w.get(k, 0)) for k in set(t) | set(w))
                turnover += traded
                v *= 1 - cost_bps / 1e4 * traded
            w = dict(t)
        nav.append(v if w else None)
    return nav


# --------------------------------------------------------------------------- stats

def _monthly(days: list[date], nav: list[float]) -> list[tuple[date, float]]:
    out = []
    for i, (d, v) in enumerate(zip(days, nav)):
        if v is None:
            continue
        if i + 1 == len(days) or days[i + 1].month != d.month:
            out.append((d, v))
    return out


def perf(days, nav, cash_m: dict[str, float]) -> dict:
    pts = [(d, v) for d, v in zip(days, nav) if v is not None]
    (d0, v0), (d1, v1) = pts[0], pts[-1]
    yrs = (d1 - d0).days / 365.25
    daily = [pts[i][1] / pts[i - 1][1] - 1 for i in range(1, len(pts))]
    mu = sum(daily) / len(daily)
    vol = math.sqrt(sum((x - mu) ** 2 for x in daily) / (len(daily) - 1)) * math.sqrt(252)
    mon = _monthly(days, nav)
    ex = [mon[i][1] / mon[i - 1][1] - 1 - cash_m.get(mon[i][0].isoformat()[:7], 0) for i in range(1, len(mon))]
    em = sum(ex) / len(ex)
    esd = math.sqrt(sum((x - em) ** 2 for x in ex) / (len(ex) - 1))
    peak, dd = 0.0, 0.0
    for _, v in pts:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    return {"cagr": round(((v1 / v0) ** (1 / yrs) - 1) * 100, 2), "volatility": round(vol * 100, 2),
            "sharpe": round(em / esd * math.sqrt(12), 2) if esd else None, "max_drawdown": round(dd * 100, 2),
            "final": round(10000 * v1 / v0)}


def cagr_between(days, nav, a: date, b: date) -> float | None:
    pts = [(d, v) for d, v in zip(days, nav) if v is not None and a <= d <= b]
    if len(pts) < 2:
        return None
    yrs = (pts[-1][0] - pts[0][0]).days / 365.25
    return round(((pts[-1][1] / pts[0][1]) ** (1 / yrs) - 1) * 100, 1)


def rolling_win(days, nav, bench, years: int = 5) -> float | None:
    a, b = _monthly(days, nav), dict(_monthly(days, bench))
    n = years * 12
    wins = tot = 0
    for i in range(n, len(a)):
        d0, d1 = a[i - n][0], a[i][0]
        if d0 in b and d1 in b:
            tot += 1
            wins += a[i][1] / a[i - n][1] > b[d1] / b[d0]
    return round(wins / tot * 100) if tot else None


PERIODS = [("1997-2002 (dot-com bust)", date(1996, 12, 31), date(2002, 12, 31)),
           ("2003-2009 (incl. 2008)", date(2002, 12, 31), date(2009, 12, 31)),
           ("2010-2019 (bull market)", date(2009, 12, 31), date(2019, 12, 31)),
           ("2020-today", date(2019, 12, 31), date(2100, 1, 1))]


# --------------------------------------------------------------------------- build

def run_plan(m: Market, key: str) -> dict:
    p = PLANS[key]
    eq, lev = p["index"], p["lev"]
    mes = month_end_indices(m.days, START)
    first = mes[0] + 1

    readings = {}

    def targets_for(cap):
        out, prev = {}, None
        for i in mes:
            r = plan_reading(m, i, eq, lev, prev, cap)
            prev = r["exposure"] or None
            out[i] = r["weights"]
            if cap == CAP:
                readings[i] = r
        return out

    targets = targets_for(CAP)
    last_signal = mes[-1]
    nav = simulate(m, targets, first)
    unlevered = simulate(m, targets_for(1.0), first)
    # benchmarks: buy and hold, bought at the same moment
    bench = {k: simulate(m, {mes[0]: {k: 1.0}}, first) for k in ("SPY", "QQQ")}
    days = m.days[first:]
    cash_m = {}
    for d, c in zip(m.days, m.R["BIL"]):
        k = d.isoformat()[:7]
        cash_m[k] = (1 + cash_m.get(k, 0)) * (1 + c) - 1
    stats = {"plan": perf(days, nav, cash_m), "unlevered": perf(days, unlevered, cash_m),
             **{k: perf(days, b, cash_m) for k, b in bench.items()}}
    for k, b in bench.items():
        stats["plan"][f"beat_{k}_5y"] = rolling_win(days, nav, b)
        stats["unlevered"][f"beat_{k}_5y"] = rolling_win(days, unlevered, b)
    periods = [{"label": lbl, "plan": cagr_between(days, nav, a, b), "unlevered": cagr_between(days, unlevered, a, b),
                **{k: cagr_between(days, bn, a, b) for k, bn in bench.items()}} for lbl, a, b in PERIODS]
    mon = {d: v for d, v in _monthly(days, nav)}
    mb = {k: dict(_monthly(days, b)) for k, b in bench.items()}
    expo = {m.days[i + 1].isoformat()[:7]: targets[i].get(eq, 0) + 2 * targets[i].get(lev, 0) for i in mes if i + 1 < len(m.days)}
    curve = [[d.isoformat()[:7], round(10000 * v), round(10000 * mb["SPY"][d]), round(10000 * mb["QQQ"][d]),
              round(100 * (expo.get(d.isoformat()[:7], 0)))] for d, v in mon.items()]

    held = readings[last_signal]
    now = plan_reading(m, len(m.days) - 1, eq, lev, held["exposure"] or None)
    return {"label": p["label"], "benchmark": p["benchmark"], "funds": [eq, lev, "IEF", "BIL"],
            "current": {"as_of": m.days[last_signal].isoformat(), **_pretty(held)},
            "today": {"as_of": m.days[-1].isoformat(), **_pretty(now)},
            "stats": stats, "periods": periods, "curve": curve,
            "start": days[0].isoformat(), "end": days[-1].isoformat()}


def _pretty(r: dict) -> dict:
    out = {"exposure": round(r["exposure"] * 100), "trend_up": r["trend_up"], "economy_weak": r["economy_weak"],
           "weights": {k: round(v * 100) for k, v in r["weights"].items()}}
    if "vol" in r:
        out["vol"], out["long_vol"] = round(r["vol"] * 100, 1), round(r["long_vol"] * 100, 1)
    if "bonds_up" in r:
        out["bonds_up"] = r["bonds_up"]
    return out


def signal_check(px: dict[str, list], timeline: list[dict], fred: dict) -> list[dict]:
    """For each category: average next-month return of its ETF after Buy, Hold and Sell month-ends."""
    tb = fred["DGS3MO"]
    out = []
    for f in FUNDS:
        cat, t = f["category"], f["ticker"]
        if cat in ("plans", "cash") or (cat == "stocks" and t != "SPY"):
            continue
        prices = px.get("BTC-USD" if t == "IBIT" else t)
        if not prices:
            continue
        me = {}
        for d, v in prices:
            me[(d.year, d.month)] = v
        by = {"Buy": [], "Hold": [], "Sell": []}
        hold_r, cash_r = [], []
        for e in timeline:
            d = date.fromisoformat(e["date"])
            a = (e.get(cat) or {}).get("a")
            nxt = (d.year + (d.month == 12), d.month % 12 + 1)
            if (d.year, d.month) not in me or nxt not in me or a not in ("Buy", "Hold", "Sell", "Overweight", "Underweight"):
                continue
            r = me[nxt] / me[(d.year, d.month)] - 1
            a = {"Overweight": "Buy", "Underweight": "Sell"}.get(a, a)
            by[a].append(r)
            c = (tb.value_on_or_before(d) or 0) / 1200
            hold_r.append(r)
            cash_r.append(c if a == "Sell" else r)
        if len(hold_r) < 12:
            continue
        yrs = len(hold_r) / 12
        g = lambda rs: round((math.prod(1 + x for x in rs) ** (1 / yrs) - 1) * 100, 1)  # noqa: E731
        out.append({"category": cat, "ticker": t if t != "IBIT" else "IBIT (bitcoin price before 2024)",
                    "months": len(hold_r),
                    **{a.lower(): {"n": len(v), "avg": round(sum(v) / len(v) * 100, 2) if v else None} for a, v in by.items()},
                    "buy_and_hold": g(hold_r), "skip_sells": g(cash_r)})
    return out


def load_csv(path) -> list[tuple[date, float]]:
    """Offline fixtures: a CSV with date,close,adjclose columns (research/fetch_raw.py writes these)."""
    rows = path.read_text().splitlines()[1:]
    return sorted((date.fromisoformat(r.split(",")[0]), float(r.split(",")[-1])) for r in rows if r)


def build(fred: dict, timeline: list[dict], fixtures=None) -> dict:
    tickers = {f["ticker"] for f in FUNDS} | {f["history"] for f in FUNDS if f["history"]}
    px, failed = {}, []
    for t in sorted(tickers):
        try:
            if fixtures is not None:
                f = fixtures / f"Y_{t.replace('^', 'IDX_')}.csv"
                if not f.exists():
                    raise FileNotFoundError(f.name)
                px[t] = load_csv(f)
                continue
            px[t] = fetch_yahoo(t)
        except Exception as err:  # noqa: BLE001
            failed.append(t)
            print(f"  {t:8} FAILED: {err}")
        time.sleep(0.3)
    for k in ("SPY", "QQQ", "IEF", "VFINX", "^NDX", "VFITX"):
        if not px.get(k):
            raise RuntimeError(f"missing price history for {k}")
    m = Market(px, fred)
    funds = []
    for f in FUNDS:
        p = px.get(f["ticker"]) or []
        row = {k: f[k] for k in ("category", "ticker", "name", "alts")}
        if p:
            last_d, last_v = p[-1]
            i = bisect.bisect_right([d for d, _ in p], last_d - timedelta(days=365)) - 1
            row.update(price=round(last_v, 2), as_of=last_d.isoformat(),
                       one_year=round((last_v / p[i][1] - 1) * 100, 1) if i >= 0 else None)
        funds.append(row)
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Yahoo Finance (dividend-adjusted daily closes)",
        "missing": failed,
        "funds": funds,
        "plans": {k: run_plan(m, k) for k in PLANS},
        "signal_check": signal_check(px, timeline, fred),
        "assumptions": {"cost_bps": COST_BPS, "cap": CAP, "sma_days": SMA_DAYS, "vol_days": VOL_DAYS},
    }
