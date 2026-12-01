"""Walk-forward test: every January, pick the candidate with the best trailing 5-year Sharpe (or CAGR)
using only results up to that date, hold it for the year, pay costs for switching. Reports out-of-sample."""
import sys; sys.path.insert(0,'.')
from run_all import *
from strategies import growth_trend

CANDS = {k: v for k, v in S.items() if "buy & hold" not in k and "2x" not in k}
CANDS.update({
  "GTT SPY unrate": growth_trend("SPY"), "GTT SPY unrate|credit": growth_trend("SPY", macro="any"),
  "GTT QQQ unrate|credit": growth_trend("QQQ", macro="any"), "GTT 50/50": growth_trend(risk_on={"SPY":.5,"QQQ":.5}),
  "SPY buy & hold": hold("SPY"), "QQQ buy & hold": hold("QQQ"),
})
LEV = {"2x SPY + trend (SSO)": S["2x SPY + trend (SSO)"], "2x QQQ + trend (QLD)": S["2x QQQ + trend (QLD)"],
       "GTT 1.5x SPY": growth_trend(risk_on={"SPYx2":.5,"SPY":.5}), "GTT 2x SPY": growth_trend("SPYx2")}

def metric(nav, kind):
    r = nav.resample("ME").last().pct_change().dropna()
    if kind == "sharpe":
        return r.mean() / r.std()
    return nav.iloc[-1] / nav.iloc[0]

def walk(cands, kind="sharpe", lookback=5, cost=5):
    tg = {k: make(ctx, f, start=START) for k, f in cands.items()}
    navs = {k: run(R, t, cost_bps=cost, start=START).nav for k, t in tg.items()}
    picks, parts = [], []
    years = range(1997 + lookback, 2027)
    for y in years:
        d = pd.Timestamp(f"{y-1}-12-31")
        lo = pd.Timestamp(f"{y-1-lookback}-12-31")
        best = max(navs, key=lambda k: metric(navs[k].loc[lo:d], kind))
        picks.append((y, best))
        t = tg[best]
        parts.append(t[(t.index > d - pd.Timedelta(days=1)) & (t.index <= pd.Timestamp(f"{y}-12-31"))])
    stitched = pd.concat(parts).fillna(0.0)
    stitched = stitched[~stitched.index.duplicated(keep="first")]
    return stitched, picks

if __name__ == "__main__":
    out = {}
    s0 = f"{1997+5-1}-12-31"
    bench = {k: run(R, make(ctx, hold(k), start=s0), start=s0).nav for k in ("SPY","QQQ")}
    for label, cands, kind in [("WF unlevered, Sharpe", CANDS, "sharpe"), ("WF unlevered, return", CANDS, "cagr"),
                                ("WF incl. leverage, Sharpe", {**CANDS, **LEV}, "sharpe"), ("WF incl. leverage, return", {**CANDS, **LEV}, "cagr")]:
        tg, picks = walk(cands, kind)
        res = run(R, tg, cost_bps=5, start=s0)
        st = stats(res.nav, R.BIL, res.turnover)
        print(f"\n== {label}: CAGR {st['cagr']:.1%} vol {st['vol']:.1%} Sharpe {st['sharpe']:.2f} maxDD {st['maxdd']:.1%} "
              f"win5 SPY {rolling_win(res.nav, bench['SPY'],5):.0%} QQQ {rolling_win(res.nav, bench['QQQ'],5):.0%}")
        prev=None
        print("   picks:", "; ".join(f"{y}:{p}" for y,p in picks if p!=prev and not (prev:=p) is None))
    for k,n in bench.items():
        st=stats(n,R.BIL); print(f"{k} B&H {s0}+: CAGR {st['cagr']:.1%} vol {st['vol']:.1%} Sharpe {st['sharpe']:.2f} maxDD {st['maxdd']:.1%}")
