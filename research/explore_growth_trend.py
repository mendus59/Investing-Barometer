import sys; sys.path.insert(0,'.')
from run_all import *
S2 = {
  "SPY buy & hold": hold("SPY"), "QQQ buy & hold": hold("QQQ"),
  "Trend 200d SPY": trend_switch("SPY"),
  "GTT SPY unrate": growth_trend("SPY"),
  "GTT SPY claims": growth_trend("SPY", macro="claims"),
  "GTT SPY credit": growth_trend("SPY", macro="credit"),
  "GTT SPY unrate|credit": growth_trend("SPY", macro="any"),
  "GTT QQQ unrate": growth_trend("QQQ"),
  "GTT QQQ unrate|credit": growth_trend("QQQ", macro="any"),
  "GTT 50/50 SPY/QQQ": growth_trend(risk_on={"SPY":.5,"QQQ":.5}),
  "GTT 1.5x SPY": growth_trend(risk_on={"SPYx2":.5,"SPY":.5}),
  "GTT 2x SPY": growth_trend("SPYx2"),
  "GTT 2x QQQ": growth_trend("QQQx2"),
  "GTT 1.5x QQQ": growth_trend(risk_on={"QQQx2":.5,"QQQ":.5}),
}
navs={}; rows=[]
for name, fn in S2.items():
    for freq in (("M",) if "buy" in name else ("M","W")):
        tg = make(ctx, fn, start=START, freq=freq); res = run(R, tg, cost_bps=5, start=START)
        k=f"{name} [{freq}]"; navs[k]=res; rows.append({"strategy":k, **stats(res.nav, R.BIL, res.turnover)})
spy, qqq = navs["SPY buy & hold [M]"].nav, navs["QQQ buy & hold [M]"].nav
df=pd.DataFrame(rows).set_index("strategy")
df["win5_spy"]=[rolling_win(navs[n].nav,spy,5) for n in df.index]
df["win5_qqq"]=[rolling_win(navs[n].nav,qqq,5) for n in df.index]
for a,b in [("1997","2002"),("2003","2009"),("2010","2019"),("2020","2026"),("2016","2026")]:
    df[f"{a[2:]}-{b[2:]}"]=[(lambda s:(s.iloc[-1]/s.iloc[0])**(365.25/(s.index[-1]-s.index[0]).days)-1)(navs[n].nav.loc[a:b]) for n in df.index]
fmt=df.copy()
for c in fmt.columns:
    fmt[c]=fmt[c].map(lambda x:f"{x:.2f}") if c in ("sharpe","sortino","calmar","years","turnover") else fmt[c].map(lambda x:f"{x:.1%}")
print(fmt.drop(columns=["years","sortino"]).to_string())
