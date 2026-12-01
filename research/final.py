"""Final candidate rules vs buy-and-hold, with sub-periods and cost sensitivity. Prints a Markdown table."""
import sys; sys.path.insert(0,'.')
from run_all import ctx, R, START, make, run, stats, rolling_win, hold, pd
from strategies import barometer2, growth_trend, trend_switch, app_current
def per(n,a,b):
    s=n.loc[a:b]; return (s.iloc[-1]/s.iloc[0])**(365.25/(s.index[-1]-s.index[0]).days)-1
C = {
 "SPY buy & hold": hold("SPY"), "QQQ buy & hold": hold("QQQ"),
 "Current app rule (aggressive)": app_current(),
 "Classic 200-day trend, SPY": trend_switch("SPY"),
 "S&P plan, no leverage (cap 1.0)": barometer2("SPY", cap=1.0),
 "S&P plan (cap 1.5x)": barometer2("SPY", cap=1.5),
 "Nasdaq plan, no leverage (cap 1.0)": barometer2("QQQ", cap=1.0),
 "Nasdaq plan (cap 1.5x)": barometer2("QQQ", cap=1.5),
}
navs={}; rows=[]
for k,f in C.items():
    tg=make(ctx,f,start=START)
    for cost in (5,20):
        res=run(R,tg,cost_bps=cost,start=START); navs[(k,cost)]=res
spy,qqq=navs[("SPY buy & hold",5)].nav,navs[("QQQ buy & hold",5)].nav
print("| Strategy | CAGR | CAGR @20bp | Volatility | Sharpe | Max drawdown | Trades/yr (turnover) | Beat SPY (5y windows) | Beat QQQ (5y windows) | 1997-2002 | 2003-09 | 2010-19 | 2020-26 | Dec 2016+ |")
print("|"+"---|"*15)
for k in C:
    r=navs[(k,5)]; st=stats(r.nav,R.BIL,r.turnover); st20=stats(navs[(k,20)].nav,R.BIL)
    p=[per(r.nav,a,b) for a,b in [("1997","2002"),("2003","2009"),("2010","2019"),("2020","2026"),("2016-12","2026")]]
    print(f"| {k} | {st['cagr']:.1%} | {st20['cagr']:.1%} | {st['vol']:.1%} | {st['sharpe']:.2f} | {st['maxdd']:.0%} | {st['turnover']:.1f} | {rolling_win(r.nav,spy,5):.0%} | {rolling_win(r.nav,qqq,5):.0%} | "+" | ".join(f"{x:.1%}" for x in p)+" |")
pd.to_pickle({k:v.nav for k,v in navs.items() if k[1]==5},"/tmp/final_navs.pkl")
