import sys, time, json
sys.path.insert(0, '.')
import pandas as pd, numpy as np
from engine import *
from strategies import *

START = "1996-12-31"
R = load_returns()
for eq in ("SPY", "QQQ"):
    R = add_leveraged(R, eq, 2.0)
ctx = Ctx(R)

S = {
  "SPY buy & hold": hold("SPY"),
  "QQQ buy & hold": hold("QQQ"),
  "60/40 SPY/IEF": lambda c,i,d: {"SPY":.6,"IEF":.4},
  "App today (aggressive core)": app_current(),
  "Trend 200d SPY": trend_switch("SPY"),
  "Trend 200d QQQ": trend_switch("QQQ"),
  "Abs mom 12m SPY": abs_momentum("SPY"),
  "Composite SPY (2 flags out)": composite("SPY"),
  "Composite QQQ (2 flags out)": composite("QQQ"),
  "Composite SPY no-half": composite("SPY", half=False),
  "Dual mom SPY/EFA": dual_momentum(),
  "Dual mom SPY/QQQ/EFA/EEM": dual_momentum(("SPY","QQQ","EFA","EEM")),
  "GTAA top3": gtaa(3),
  "GTAA top5": gtaa(5),
  "Vol target 15% SPY": vol_target("SPY"),
  "Trend+vol SPY": trend_vol("SPY"),
  "Growth tilt QQQ/SPY + trend": growth_tilt(),
  "2x SPY + trend (SSO)": leveraged_trend("SPY"),
  "2x QQQ + trend (QLD)": leveraged_trend("QQQ"),
}
if __name__ == "__main__":
    navs = {}
    rows = []
    for name, fn in S.items():
        t0 = time.time()
        tg = make(ctx, fn, start=START)
        res = run(R, tg, cost_bps=5, start=START)
        navs[name] = res
        st = stats(res.nav, R.BIL, res.turnover)
        rows.append({"strategy": name, **st})
    spy, qqq = navs["SPY buy & hold"].nav, navs["QQQ buy & hold"].nav
    df = pd.DataFrame(rows).set_index("strategy")
    df["win5_spy"] = [rolling_win(navs[n].nav, spy, 5) for n in df.index]
    df["win5_qqq"] = [rolling_win(navs[n].nav, qqq, 5) for n in df.index]
    for a, b in [("1997","2002"),("2003","2009"),("2010","2019"),("2020","2026")]:
        df[f"{a[2:]}-{b[2:]}"] = [ (lambda s: (s.iloc[-1]/s.iloc[0])**(365.25/(s.index[-1]-s.index[0]).days)-1)(navs[n].nav.loc[a:b]) for n in df.index]
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    fmt = df.copy()
    for c in fmt.columns:
        if c in ("sharpe","sortino","calmar","years","turnover"): fmt[c]=fmt[c].map(lambda x:f"{x:.2f}")
        else: fmt[c]=fmt[c].map(lambda x:f"{x:.1%}")
    print(fmt.drop(columns=["years"]).to_string())
    pd.to_pickle(navs, "/tmp/navs.pkl")
