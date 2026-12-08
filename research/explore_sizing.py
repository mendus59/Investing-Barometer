import sys; sys.path.insert(0,'.')
from run_all import *
from strategies import growth_trend, barometer
def per(n,a,b):
    s=n.loc[a:b]; return (s.iloc[-1]/s.iloc[0])**(365.25/(s.index[-1]-s.index[0]).days)-1
S3 = {
 "SPY B&H": hold("SPY"), "QQQ B&H": hold("QQQ"),
 "GTT SPY any": growth_trend("SPY", macro="any"),
 "Baro SPY t18 c1.0": barometer("SPY", target=.18, cap=1.0),
 "Baro SPY t18 c1.5": barometer("SPY", target=.18, cap=1.5),
 "Baro SPY t20 c1.5": barometer("SPY", target=.20, cap=1.5),
 "Baro SPY t15 c1.5": barometer("SPY", target=.15, cap=1.5),
 "Baro SPY t18 c2.0": barometer("SPY", target=.18, cap=2.0),
 "Baro SPY unrate t18 c1.5": barometer("SPY", macro="unrate"),
 "Baro SPY credit t18 c1.5": barometer("SPY", macro="credit"),
 "Baro SPY n150": barometer("SPY", n=150), "Baro SPY n250": barometer("SPY", n=250),
 "Baro QQQ t22 c1.0": barometer("QQQ", target=.22, cap=1.0),
 "Baro QQQ t22 c1.5": barometer("QQQ", target=.22, cap=1.5),
 "Baro QQQ t25 c1.5": barometer("QQQ", target=.25, cap=1.5),
}
rows=[]; navs={}
for name, fn in S3.items():
    for cost in ((5,) if "B&H" in name else (5,20)):
        tg = make(ctx, fn, start=START); res = run(R, tg, cost_bps=cost, start=START)
        k=f"{name} {cost}bp"; navs[k]=res.nav; st=stats(res.nav,R.BIL,res.turnover)
        rows.append({"s":k, **{x:st[x] for x in ("cagr","vol","sharpe","maxdd","turnover")}})
spy,qqq=navs["SPY B&H 5bp"],navs["QQQ B&H 5bp"]
df=pd.DataFrame(rows).set_index("s")
df["w5spy"]=[rolling_win(navs[k],spy,5) for k in df.index]; df["w5qqq"]=[rolling_win(navs[k],qqq,5) for k in df.index]
df["w3spy"]=[rolling_win(navs[k],spy,3) for k in df.index]
for a,b in [("1997","2002"),("2003","2009"),("2010","2019"),("2020","2026"),("2016","2026")]:
    df[f"{a[2:]}-{b[2:]}"]=[per(navs[k],a,b) for k in df.index]
f=df.copy()
for c in f.columns: f[c]=f[c].map(lambda x:f"{x:.2f}") if c in ("sharpe","turnover") else f[c].map(lambda x:f"{x:.1%}")
pd.set_option("display.width",250); print(f.to_string())
pd.to_pickle(navs,"/tmp/navs3.pkl")
