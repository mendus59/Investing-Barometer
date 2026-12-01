"""Backtest engine for the signal research.

Honesty rules baked in:
- Signals are computed from data available at the close of a signal day (macro series are lagged by
  their publication delay), and trades execute at the NEXT day's close. The new weights first earn
  the return of the day after that.
- Every trade pays `cost_bps` per side on the traded fraction of the portfolio.
- Weights drift with prices between rebalances.
- Assets that did not exist yet cannot be held (the engine refuses).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path(__file__).resolve().parent / "raw"


# --------------------------------------------------------------------------- data

def yahoo(t: str) -> pd.Series:
    p = RAW / f"Y_{t.replace('^', 'IDX_')}.csv"
    if not p.exists():
        return pd.Series(dtype=float)
    df = pd.read_csv(p, parse_dates=["date"]).dropna()
    s = df.set_index("date")["adjclose"].astype(float)
    s = s[~s.index.duplicated(keep="last")]
    s.index = s.index.normalize()
    return s[s > 0].sort_index()


def fred(sid: str) -> pd.Series:
    p = RAW / f"F_{sid}.csv"
    if not p.exists():
        return pd.Series(dtype=float)
    df = pd.read_csv(p)
    s = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(df.iloc[:, 0]))
    return s.dropna().sort_index()


def fred_lagged(sid: str, lag_days: int | None = None) -> pd.Series:
    """Series re-indexed to the date it would have been PUBLISHED (observation date + lag)."""
    s = fred(sid)
    if s.empty:
        return s
    if lag_days is None:
        gap = np.median(np.diff(s.index.values).astype("timedelta64[D]").astype(int))
        lag_days = 1 if gap <= 4 else 7 if gap <= 10 else 45 if gap <= 40 else 120
    s.index = s.index + pd.Timedelta(days=lag_days)
    return s


def splice(primary: pd.Series, proxy: pd.Series | None, extra_yield: float = 0.0) -> pd.Series:
    """Daily returns of `primary`; before it existed, returns of `proxy` (+ extra annual yield)."""
    r = primary.pct_change()
    if proxy is None or proxy.empty:
        return r.iloc[1:]
    pr = proxy.pct_change() + extra_yield / 252
    pr = pr[pr.index < primary.index[0] + pd.Timedelta(days=1)]
    out = pd.concat([pr.iloc[1:], r.iloc[1:]])
    return out[~out.index.duplicated(keep="last")].sort_index()


# Each category maps to one ETF. Before the ETF launched, a Vanguard index mutual fund (or the index
# itself plus a dividend estimate) stands in, so the test can cover the 2000-02 and 2008 crashes.
FUNDS = {
    #  key        ETF     proxy before launch            extra yield  category
    "SPY":  ("SPY",  "VFINX",  0.0,  "US stocks (S&P 500)"),
    "QQQ":  ("QQQ",  "^NDX",   0.008, "US stocks (Nasdaq-100)"),
    "EFA":  ("EFA",  "VTMGX",  0.0,  "International developed stocks"),
    "EEM":  ("EEM",  "VEIEX",  0.0,  "Emerging-market stocks"),
    "IEF":  ("IEF",  "VFITX",  0.0,  "Treasury bonds (7-10 yr)"),
    "TLT":  ("TLT",  "VUSTX",  0.0,  "Long Treasury bonds (20+ yr)"),
    "TIP":  ("TIP",  "VIPSX",  0.0,  "TIPS"),
    "LQD":  ("LQD",  "VWESX",  0.0,  "Investment-grade corporate bonds"),
    "HYG":  ("HYG",  "VWEHX",  0.0,  "High-yield bonds"),
    "VNQ":  ("VNQ",  "VGSIX",  0.0,  "REITs"),
    "GLD":  ("GLD",  None,     0.0,  "Gold"),
    "DBC":  ("DBC",  None,     0.0,  "Commodities"),
}


def load_returns() -> pd.DataFrame:
    cols = {}
    for key, (etf, proxy, extra, _) in FUNDS.items():
        p = yahoo(etf)
        if p.empty:
            continue
        cols[key] = splice(p, yahoo(proxy) if proxy else None, extra)
    R = pd.DataFrame(cols)
    # Cash: 3-month T-bill (FRED DTB3, discount yield) minus a 0.10%/yr fund fee, i.e. a T-bill ETF like BIL.
    tb = fred("DTB3").reindex(R.index).ffill()
    R["BIL"] = (tb / 100 - 0.001) / 252
    R = R[R.index >= "1990-01-01"]
    # Trading days only: SPY's calendar
    return R[R["SPY"].notna()]


def prices_from_returns(R: pd.DataFrame) -> pd.DataFrame:
    return (1 + R.fillna(0)).cumprod().where(R.notna().cumsum() > 0)


# --------------------------------------------------------------------------- engine

def run(R: pd.DataFrame, targets: pd.DataFrame, cost_bps: float = 5.0, start=None, end=None) -> pd.DataFrame:
    """Simulate. `targets` rows are signal dates (index) -> target weights (sum to 1)."""
    R = R.loc[start:end] if (start or end) else R
    cols = list(targets.columns)
    Rv = R[cols].values
    idx = R.index
    # execution: next trading day after each signal date
    tpos = idx.searchsorted(targets.index, side="right")  # first index strictly after signal date
    exec_at = {}
    for p, (_, row) in zip(tpos, targets.iterrows()):
        if p < len(idx):
            exec_at[p] = row.values.astype(float)
    nav = np.empty(len(idx))
    turn = np.zeros(len(idx))
    w = np.zeros(len(cols))
    v = 1.0
    started = False
    for i in range(len(idx)):
        if started:
            r = Rv[i]
            held = w != 0
            if np.isnan(r[held]).any():
                bad = [c for c, h, x in zip(cols, held, r) if h and np.isnan(x)]
                raise ValueError(f"holding unavailable asset {bad} on {idx[i].date()}")
            r = np.nan_to_num(r)
            pr = float(w @ r)
            v *= 1 + pr
            w = w * (1 + r) / (1 + pr)
        if i in exec_at:
            tgt = exec_at[i]
            t = float(np.abs(tgt - w).sum()) if started else 0.0  # initial buy-in is free (benchmarks too)
            v *= 1 - cost_bps / 1e4 * t
            turn[i] = t
            w = tgt.copy()
            started = True
        nav[i] = v if started else np.nan
    out = pd.DataFrame({"nav": nav, "turnover": turn}, index=idx).dropna()
    return out


def signal_dates(R: pd.DataFrame, freq: str = "M") -> pd.DatetimeIndex:
    """Last trading day of each month (freq 'M'), each week ('W') or every day ('D')."""
    if freq == "D":
        return R.index
    s = pd.Series(R.index, index=R.index)
    key = {"M": [R.index.year, R.index.month], "W": [R.index.isocalendar().year.values, R.index.isocalendar().week.values]}[freq]
    return pd.DatetimeIndex(s.groupby(key).last().values).sort_values()


def buy_hold(R: pd.DataFrame, asset: str, start=None) -> pd.DataFrame:
    d = signal_dates(R)
    t = pd.DataFrame({asset: 1.0}, index=d[:1] if start is None else d[d >= pd.Timestamp(start)][:1])
    return t


# --------------------------------------------------------------------------- metrics

def stats(nav: pd.Series, cash_r: pd.Series, turnover: pd.Series | None = None) -> dict:
    nav = nav.dropna()
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    r = nav.pct_change().dropna()
    m = nav.resample("ME").last().pct_change().dropna()
    cm = (1 + cash_r.reindex(r.index).fillna(0)).resample("ME").prod().reindex(m.index) - 1
    ex = m - cm
    dd = nav / nav.cummax() - 1
    downside = ex[ex < 0]
    out = {
        "cagr": (nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1,
        "vol": r.std() * math.sqrt(252),
        "sharpe": ex.mean() / ex.std() * math.sqrt(12) if ex.std() > 0 else float("nan"),
        "sortino": ex.mean() / math.sqrt((downside ** 2).sum() / len(ex)) * math.sqrt(12) if len(downside) else float("nan"),
        "maxdd": dd.min(),
        "years": yrs,
    }
    out["calmar"] = out["cagr"] / abs(out["maxdd"]) if out["maxdd"] < 0 else float("nan")
    if turnover is not None:
        out["turnover"] = turnover.sum() / yrs
    return out


def rolling_win(nav: pd.Series, bench: pd.Series, years: int) -> float:
    """Share of rolling `years`-year windows (monthly steps) in which nav beat bench."""
    a = nav.resample("ME").last()
    b = bench.resample("ME").last().reindex(a.index)
    n = years * 12
    ra = a / a.shift(n) - 1
    rb = b / b.shift(n) - 1
    ok = ra.notna() & rb.notna()
    return float((ra[ok] > rb[ok]).mean()) if ok.any() else float("nan")
