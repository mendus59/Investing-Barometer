"""Temporary: download raw research data (Yahoo daily adjusted prices + extra FRED series)."""
import json, sys, time, urllib.request, urllib.parse, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
TICKERS = ("SPY QQQ VTI IWM EFA EEM VEA VWO SHY IEF TLT TIP LQD HYG BIL AGG VNQ GLD DBC GSG IBIT "
           "XLB XLE XLF XLI XLK XLP XLU XLV XLY BTC-USD ^GSPC ^NDX ^IXIC ^VIX ^VIX3M "
           "VFINX VUSTX VFITX VBMFX VWEHX VGSIX VWESX VEIEX VTMGX FSUTX VIPSX VGPMX PRPFX").split()
for t in TICKERS:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?period1=0&period2=9999999999&interval=1d&events=div%2Csplit"
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
            data = json.loads(urllib.request.urlopen(req, timeout=60).read())
            r = data["chart"]["result"][0]
            ts = r["timestamp"]; q = r["indicators"]["quote"][0]
            adj = r["indicators"].get("adjclose", [{}])[0].get("adjclose") or q["close"]
            rows = [(time.strftime("%Y-%m-%d", time.gmtime(a)), c, ad) for a, c, ad in zip(ts, q["close"], adj) if c is not None and ad is not None]
            (OUT / f"Y_{t.replace('^','IDX_')}.csv").write_text("date,close,adjclose\n" + "".join(f"{d},{c},{ad}\n" for d, c, ad in rows))
            print(t, len(rows), rows[0][0], rows[-1])
            break
        except Exception as e:
            print(t, "fail", e); time.sleep(3 * (attempt + 1))
    time.sleep(0.5)

key = os.environ.get("FRED_API_KEY") or None
EXTRA = "BAA10Y AAA10Y T10Y2Y NFCI ICSA PAYEMS INDPRO PERMIT UMCSENT M2SL USREC TB3MS GS10 DTB3 STLFSI4 WALCL BAMLH0A0HYM2EY DGS5 DGS1 CPILFESL".split()
for sid in list(update.SERIES) + EXTRA:
    try:
        obs = update.fetch_series(sid, key, None)
        (OUT / f"F_{sid}.csv").write_text("observation_date," + sid + "\n" + "".join(f"{d},{v}\n" for d, v in obs))
        print(sid, len(obs))
    except Exception as e:
        print(sid, "fail", e)
    time.sleep(0.3)
