"""Candidate strategies. Each returns a DataFrame of target weights indexed by signal date.

Every input is read "as of" the signal date: price rows up to that date, and macro series indexed by
their (estimated) publication date, so nothing from the future leaks in.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from engine import fred_lagged, prices_from_returns, signal_dates, yahoo

TD = 21  # trading days per month


class Ctx:
    def __init__(self, R: pd.DataFrame):
        self.R = R
        self.P = prices_from_returns(R)
        self.cash = (1 + R["BIL"]).cumprod()
        vix = yahoo("^VIX")
        self.vix = vix.reindex(R.index).ffill()
        self.baa = fred_lagged("BAA10Y", 1).reindex(R.index, method="ffill")
        self.curve = fred_lagged("T10Y3M", 1).reindex(R.index, method="ffill")
        un = fred_lagged("UNRATE", 40)  # released first Friday of the following month
        self.unrate = un
        self.nfci = fred_lagged("NFCI", 7).reindex(R.index, method="ffill")
        claims = fred_lagged("ICSA", 6)
        self.claims4 = claims.rolling(4).mean().reindex(R.index, method="ffill")
        self.claims_low = claims.rolling(4).mean().rolling(52).min().reindex(R.index, method="ffill")
        self.rv = R["SPY"].rolling(TD).std() * np.sqrt(252)

    # helpers, all "as of" index position i
    def avail(self, a, i, need=260):
        col = self.P[a]
        first = col.first_valid_index()
        return first is not None and self.P.index.get_loc(first) <= i - need

    def above_sma(self, a, i, n=200):
        p = self.P[a].values
        return p[i] > np.nanmean(p[i - n + 1:i + 1])

    def mom(self, a, i, months):
        p = self.P[a].values
        return p[i] / p[i - months * TD] - 1

    def cash_ret(self, i, months):
        c = self.cash.values
        return c[i] / c[i - months * TD] - 1

    def mom13612(self, a, i):
        return (12 * self.mom(a, i, 1) + 4 * self.mom(a, i, 3) + 2 * self.mom(a, i, 6) + self.mom(a, i, 12)) / 4

    def sahm(self, d):
        u = self.unrate[self.unrate.index <= d].values
        if len(u) < 15:
            return 0.0
        a = pd.Series(u).rolling(3).mean().values
        return a[-1] - np.nanmin(a[-13:-1])

    def defensive(self, i, choice="trend"):
        """Where risk-off money goes: IEF while bonds are in an uptrend, else T-bills."""
        if choice == "BIL":
            return {"BIL": 1.0}
        if choice == "IEF":
            return {"IEF": 1.0}
        return {"IEF": 1.0} if self.above_sma("IEF", i, 200) else {"BIL": 1.0}

    # -- risk-off votes used by the barometer-style composites
    def votes(self, i, d, eq="SPY"):
        v = {}
        v["trend"] = not self.above_sma(eq, i, 200)
        v["momentum"] = self.mom(eq, i, 12) < self.cash_ret(i, 12)
        vix = self.vix.iat[i]
        v["vix"] = bool(vix > 30) if not np.isnan(vix) else False
        b = self.baa.values
        v["credit"] = bool(b[i] - b[i - 3 * TD] >= 0.4) if not np.isnan(b[i - 3 * TD]) else False
        s = self.sahm(d)
        c = self.curve.iat[i]
        v["recession"] = bool(s >= 0.5 or (c < 0 and v["trend"]))
        return v


def _frame(rows, dates):
    df = pd.DataFrame(rows, index=dates).fillna(0.0)
    return df


def make(ctx: Ctx, fn, start="1995-01-01", freq="M"):
    dates = signal_dates(ctx.R, freq)
    dates = dates[dates >= pd.Timestamp(start)]
    rows = []
    for d in dates:
        i = ctx.R.index.get_loc(d)
        rows.append(fn(ctx, i, d))
    return _frame(rows, dates)


# --------------------------------------------------------------------------- strategies

def hold(asset):
    return lambda ctx, i, d: {asset: 1.0}


def app_current(profile_core=(85, 12, 3)):
    """The app's current rule: stocks score from 5 factors, slice tilted 15%/point within 25-175%."""
    s0, b0, c0 = profile_core

    def f(ctx, i, d):
        v = ctx.votes(i, d)
        score = (0 if v["trend"] else 1) * 1 + (-1 if v["trend"] else 0)  # trend +1/-1
        score = (1 if not v["trend"] else -1) + (1 if not v["momentum"] else -1) \
            - int(v["vix"]) - int(v["recession"]) - int(v["credit"])
        m = min(1.75, max(0.25, 1 + 0.15 * score))
        st = min(100.0, s0 * m)
        rest = 100 - st
        return {"SPY": st / 100, "IEF": rest * b0 / (b0 + c0) / 100, "BIL": rest * c0 / (b0 + c0) / 100}
    return f


def trend_switch(eq="SPY", n=200, defense="trend"):
    def f(ctx, i, d):
        return {eq: 1.0} if ctx.above_sma(eq, i, n) else ctx.defensive(i, defense)
    return f


def abs_momentum(eq="SPY", months=12, defense="trend"):
    def f(ctx, i, d):
        return {eq: 1.0} if ctx.mom(eq, i, months) > ctx.cash_ret(i, months) else ctx.defensive(i, defense)
    return f


def composite(eq="SPY", cut_at=2, use=("trend", "momentum", "vix", "credit", "recession"), defense="trend", half=True):
    """Barometer-style vote: 0 flags = fully invested; 1 flag = half (if half); >= cut_at flags = out."""
    def f(ctx, i, d):
        v = ctx.votes(i, d, "SPY")
        n = sum(v[k] for k in use)
        w = 1.0 if n == 0 else (0.0 if n >= cut_at else (0.5 if half else 1.0))
        out = {eq: w}
        for k, x in ctx.defensive(i, defense).items():
            out[k] = out.get(k, 0) + (1 - w) * x
        return out
    return f


def dual_momentum(risky=("SPY", "EFA"), months=12, defense="IEF"):
    """Antonacci-style: best of `risky` by 12-month return, if it beats T-bills; else bonds."""
    def f(ctx, i, d):
        cands = [a for a in risky if ctx.avail(a, i, months * TD + 5)]
        best = max(cands, key=lambda a: ctx.mom(a, i, months))
        if ctx.mom(best, i, months) > ctx.cash_ret(i, months):
            return {best: 1.0}
        return ctx.defensive(i, defense)
    return f


GTAA_UNIVERSE = ("SPY", "QQQ", "EFA", "EEM", "IEF", "TLT", "TIP", "LQD", "HYG", "VNQ", "GLD", "DBC")


def gtaa(top=3, universe=GTAA_UNIVERSE, score="13612"):
    """Relative + absolute momentum across one ETF per category: hold the top N with positive momentum."""
    def f(ctx, i, d):
        cands = [a for a in universe if ctx.avail(a, i, 12 * TD + 5)]
        sc = {a: (ctx.mom13612(a, i) if score == "13612" else ctx.mom(a, i, 12) - ctx.cash_ret(i, 12)) for a in cands}
        picks = sorted(cands, key=lambda a: sc[a], reverse=True)[:top]
        out = {}
        for a in picks:
            k = a if sc[a] > 0 else "BIL"
            out[k] = out.get(k, 0) + 1 / top
        return out
    return f


def vol_target(eq="SPY", target=0.15, cap=1.0):
    def f(ctx, i, d):
        rv = ctx.R[eq].values[i - TD + 1:i + 1].std() * np.sqrt(252)
        w = min(cap, target / rv) if rv > 0 else cap
        return {eq: w, "BIL": 1 - w} if w <= 1 else {eq: w, "BIL": 1 - w}
    return f


def trend_vol(eq="SPY", n=200, target=0.15):
    """Trend filter + volatility scaling while invested."""
    def f(ctx, i, d):
        if not ctx.above_sma(eq, i, n):
            return ctx.defensive(i, "trend")
        rv = ctx.R[eq].values[i - TD + 1:i + 1].std() * np.sqrt(252)
        w = min(1.0, target / rv)
        return {eq: w, "BIL": 1 - w}
    return f


def growth_tilt(n=200):
    """Risk-on: QQQ when it is beating SPY over 6 months, else SPY. Risk-off (trend broken): bonds/cash."""
    def f(ctx, i, d):
        if not ctx.above_sma("SPY", i, n):
            return ctx.defensive(i, "trend")
        return {"QQQ": 1.0} if ctx.mom("QQQ", i, 6) > ctx.mom("SPY", i, 6) else {"SPY": 1.0}
    return f


def leveraged_trend(eq="SPY", lev=2.0, n=200):
    """Leverage Rotation (Gayed 2016): a 2x index ETF (SSO/QLD) above trend, T-bills below.
    Requires the synthetic column f'{eq}x{lev}' in R."""
    col = f"{eq}x{lev:g}"

    def f(ctx, i, d):
        return {col: 1.0} if ctx.above_sma(eq, i, n) else ctx.defensive(i, "trend")
    return f


def add_leveraged(R: pd.DataFrame, eq: str, lev: float, fee=0.009) -> pd.DataFrame:
    """Daily-reset leveraged ETF: lev x daily return, minus borrowing at T-bill rate on (lev-1), minus fee."""
    R = R.copy()
    R[f"{eq}x{lev:g}"] = lev * R[eq] - (lev - 1) * R["BIL"] - fee / 252
    return R


def growth_trend(eq="SPY", n=200, macro="unrate", defense="trend", risk_on=None):
    """Growth-Trend Timing (Philosophical Economics, 2016): leave stocks only when the price trend is
    broken AND the economy is weakening (unemployment above its 12-month average). A broken trend in a
    healthy economy is usually a correction that recovers, which is where pure trend rules whipsaw."""
    def weak(ctx, i, d):
        if macro == "unrate":
            u = ctx.unrate[ctx.unrate.index <= d]
            return u.iloc[-1] > u.iloc[-12:].mean()
        if macro == "claims":
            c = ctx.claims4.iat[i]
            hist = ctx.claims4.values[max(0, i - 252):i + 1]
            return c > np.nanmean(hist)
        if macro == "credit":
            b = ctx.baa.values
            return b[i] > np.nanmean(b[i - 252:i + 1])
        if macro == "any":
            return weak_u(ctx, i, d) or weak_c(ctx, i, d)
        raise ValueError(macro)

    def weak_u(ctx, i, d):
        u = ctx.unrate[ctx.unrate.index <= d]
        return u.iloc[-1] > u.iloc[-12:].mean()

    def weak_c(ctx, i, d):
        b = ctx.baa.values
        return b[i] > np.nanmean(b[i - 252:i + 1])

    def f(ctx, i, d):
        if not ctx.above_sma("SPY", i, n) and weak(ctx, i, d):
            return ctx.defensive(i, defense)
        return dict(risk_on) if risk_on else {eq: 1.0}
    return f


def exposure_weights(eq, e, lev_col=None):
    """Turn an exposure (0..2) to `eq` into weights using the 2x fund for anything above 1."""
    lev_col = lev_col or f"{eq}x2"
    if e <= 1:
        return {eq: e, "BIL": 1 - e}
    return {lev_col: e - 1, eq: 2 - e}


def barometer(eq="SPY", n=200, target=0.18, cap=1.5, macro="any", defense="trend"):
    """Proposed rule: (1) Growth-Trend gate decides in or out; (2) while in, size exposure by volatility
    (Moreira & Muir 2017): target / recent realized vol, capped at `cap` (above 1 uses a 2x index ETF)."""
    gate = growth_trend(eq, n=n, macro=macro, defense=defense)

    def f(ctx, i, d):
        g = gate(ctx, i, d)
        if eq not in g:
            return g
        rv = ctx.R[eq].values[i - TD + 1:i + 1].std() * np.sqrt(252)
        e = min(cap, target / rv) if rv > 0 else 1.0
        return exposure_weights(eq, e)
    return f


def barometer2(eq="SPY", n=200, cap=1.5, macro="any", target=None, band=0.25, vol_window=TD):
    """barometer() with (a) a target vol that is the index's own trailing 10-year volatility (no fitted
    number) and (b) hysteresis so daily checks only trade on meaningful changes."""
    gate = growth_trend(eq, n=n, macro=macro)
    state = {"e": None, "key": None}

    def f(ctx, i, d):
        g = gate(ctx, i, d)
        if eq not in g:
            state["e"] = 0.0
            if state["key"] is None or state["key"] != tuple(sorted(g)):
                state["key"] = tuple(sorted(g))
            return g
        r = ctx.R[eq].values
        rv = r[i - vol_window + 1:i + 1].std() * np.sqrt(252)
        tgt = target or r[max(0, i - 2520):i + 1].std() * np.sqrt(252)
        e = min(cap, tgt / rv) if rv > 0 else 1.0
        if state["e"] is not None and state["e"] > 0 and abs(e - state["e"]) < band:
            e = state["e"]
        state["e"] = e
        state["key"] = None
        return exposure_weights(eq, e)
    return f
