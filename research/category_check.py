"""Does each category's monthly Buy/Hold/Sell (the app's own timeline, computed with data available at
each month-end) predict its ETF's return over the following month? Compares 'hold the ETF only when not
Sell' with buy-and-hold of the same ETF."""
import sys, json; sys.path.insert(0,'.')
import pandas as pd, numpy as np
from engine import yahoo, fred
from pathlib import Path
tl = json.load(open(Path(__file__).resolve().parent.parent/"data/backtest.json"))["timeline"]
MAP = {"stocks":"SPY","intl":"EFA","bonds":"IEF","tips":"TIP","corp":"LQD","hy":"HYG","reits":"VNQ","commodities":"DBC","gold":"GLD","bitcoin":"BTC-USD"}
tb = fred("DTB3")
rows=[]
for cat, t in MAP.items():
    p = yahoo(t).resample("ME").last()
    fwd = p.shift(-1)/p - 1
    cash = (tb.resample("ME").mean()/100/12).reindex(p.index).ffill()
    rec = []
    for e in tl:
        d = pd.Timestamp(e["date"]) + pd.offsets.MonthEnd(0)
        a = e.get(cat, {}).get("a")
        if d in fwd.index and not np.isnan(fwd[d]) and a and a != "No signal":
            rec.append((d, a, fwd[d], cash[d]))
    df = pd.DataFrame(rec, columns=["d","a","r","c"]).set_index("d")
    if df.empty: continue
    out = {"category":cat, "etf":t, "months":len(df)}
    for a in ("Buy","Hold","Sell"):
        s = df[df.a==a].r; out[f"{a} n"] = len(s); out[f"{a} avg/mo"] = s.mean()*100 if len(s) else np.nan
    strat = np.where(df.a=="Sell", df.c, df.r)
    yrs = len(df)/12
    out["B&H cagr"] = (np.prod(1+df.r)**(1/yrs)-1)*100
    out["avoid-Sell cagr"] = (np.prod(1+strat)**(1/yrs)-1)*100
    rows.append(out)
pd.set_option("display.width",250)
print(pd.DataFrame(rows).set_index("category").round(2).to_string())
