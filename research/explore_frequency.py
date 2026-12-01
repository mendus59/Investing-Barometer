import sys; sys.path.insert(0,'.')
from explore_sizing import per, ctx, R, START, make, run, stats, rolling_win, hold, pd
from strategies import barometer2
import pickle
navs=pickle.load(open("/tmp/navs3.pkl","rb")); spy,qqq=navs["SPY B&H 5bp"],navs["QQQ B&H 5bp"]
rows=[]
for eq in ("SPY","QQQ"):
  for cap in (1.0,1.25,1.5):
    for freq,band in (("M",0.0),("W",0.25),("D",0.25),("D",0.5)):
        tg=make(ctx, barometer2(eq,cap=cap,band=band), start=START, freq=freq)
        for cost in (5,20):
            res=run(R,tg,cost_bps=cost,start=START); st=stats(res.nav,R.BIL,res.turnover)
            b = spy if eq=="SPY" else qqq
            rows.append({"s":f"{eq} cap{cap} {freq} band{band} {cost}bp", **{x:st[x] for x in ("cagr","vol","sharpe","maxdd","turnover")},
              "w5own":rolling_win(res.nav,b,5),"w5spy":rolling_win(res.nav,spy,5), **{f"{a[2:]}-{bb[2:]}":per(res.nav,a,bb) for a,bb in [("1997","2002"),("2003","2009"),("2010","2019"),("2020","2026")]}})
df=pd.DataFrame(rows).set_index("s"); f=df.copy()
for c in f.columns: f[c]=f[c].map(lambda x:f"{x:.2f}") if c in ("sharpe","turnover") else f[c].map(lambda x:f"{x:.1%}")
pd.set_option("display.width",250); print(f.to_string())
