"""Bubble warning: textbook signs of a speculative bubble in US stocks, US housing and crypto.

Each market gets a few yes/no warning signs with round thresholds taken from the research on bubbles, not fitted
to this data (there are only one to three past bubbles per market, far too few to fit anything). The level is the
number of signs flashing. `build()` also replays the rules month by month, using only data that would have been
published by each month-end, and compares them with past "bursts": a price peak followed by a big fall, defined
mechanically up front (stocks -40% within 2 years, as in Greenwood, Shleifer and You's "Bubbles for Fama"; real
home prices -10% within 3 years; Bitcoin -70% within 2 years).

The signs say a market is stretched and euphoric. They do not say when it will turn, and not every crash follows
a bubble that they can see. Informational only: nothing here changes the signals or allocations.

Called from update.py, which passes in its Series objects. Standard library only.
"""

from __future__ import annotations

import bisect
from datetime import date, timedelta

# FRED series this module needs on top of update.py's own list (update.py fetches them with the rest).
SERIES = {
    "NCBCEL": "Market value of US corporate stock (Fed Z.1)",
    "GDP": "Gross domestic product",
    "CUSR0000SEHA": "CPI: rent of primary residence",
    "HHMSDODNS": "Household home mortgage debt",
    "A679RC1Q027SBEA": "Business investment in information processing equipment and software",
}

# Yahoo Finance indexes (update.py fetches them and passes them in as Series under these ids).
YAHOO = {
    "SP500CAP": "^GSPC",     # S&P 500, weighted by company size
    "SP500EW": "^SPXEW",     # S&P 500 Equal Weight
}

# Thresholds. Round, widely cited settings; the README explains where each comes from.
MKTCAP_GDP = 150.0        # stock market value at least 150% of GDP (Buffett: ~200% is "playing with fire")
RUNUP_2Y = 100.0          # Nasdaq up 100%+ over 2 years (Greenwood, Shleifer and You)
STRETCH_200D = 30.0       # Nasdaq 30%+ above its 200-day average
HOUSE_ABOVE_AVG = 25.0    # real price, price-to-rent, price-to-income 25%+ above their own long-run average
MORTGAGE_GROWTH = 10.0    # household mortgage debt up 10%+ in a year
NARROW_3Y = 20.0          # S&P 500 beats its equal-weight version by 20%+ over 3 years (a few giants carry the market)
TECH_CAPEX = 15.0         # business investment in tech equipment and software up 15%+ in a year (about 3x its usual pace)
MAYER = 2.4               # crypto price at least 2.4x its 200-day average (the "Mayer multiple")
CRYPTO_RUNUP_1Y = 300.0   # crypto up 300%+ (4x) in a year
MIN_AVG_YEARS = 10        # a "long-run average" needs at least this much history

WINDOW_MONTHS = 24        # a High reading counts as "right" if a burst peak comes within this many months


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _ok(s, sid, n=1):
    ser = s.get(sid)
    return ser is not None and len(ser) >= n


def _on_or_before(ser, when: date):
    i = bisect.bisect_right(ser.dates, when)
    return ser.vals[i - 1] if i else None


def _ago(ser, days: int):
    return _on_or_before(ser, ser.dates[-1] - timedelta(days=days))


def _monthly(ser) -> dict[tuple[int, int], float]:
    """Last value in each calendar month."""
    out = {}
    for d, v in zip(ser.dates, ser.vals):
        out[(d.year, d.month)] = v
    return out


def _vs_own_average(ratios: list[float]) -> float | None:
    """How far the latest monthly value is above the average of all months so far, in %."""
    if len(ratios) < MIN_AVG_YEARS * 12:
        return None
    return (ratios[-1] / (sum(ratios) / len(ratios)) - 1) * 100


# --------------------------------------------------------------------------- #
# Signs. Each returns (value, flagged, detail) or None when data is short.
# --------------------------------------------------------------------------- #

def mktcap_gdp(s):
    if not (_ok(s, "NCBCEL", 4) and _ok(s, "GDP", 4)):
        return None
    eq, gdp = s["NCBCEL"], s["GDP"]
    g = _on_or_before(gdp, eq.dates[-1])
    if not g:
        return None
    ratio = eq.last / g
    if ratio > 20:  # equities in millions of dollars, GDP in billions
        ratio /= 1000
    pct = ratio * 100
    flagged = pct >= MKTCAP_GDP
    q = (eq.dates[-1].month - 1) // 3 + 1
    detail = (f"US stocks were worth {pct:.0f}% of GDP at the end of Q{q} {eq.dates[-1].year} (warning at {MKTCAP_GDP:.0f}%). "
              + ("Prices are high relative to the economy." if flagged else "Not stretched against the economy."))
    return round(pct), flagged, detail


def runup(s):
    if not _ok(s, "NASDAQCOM", 400):
        return None
    n = s["NASDAQCOM"]
    if n.dates[-1] - n.dates[0] < timedelta(days=730):
        return None
    gain = (n.last / _ago(n, 730) - 1) * 100
    flagged = gain >= RUNUP_2Y
    detail = (f"The Nasdaq Composite is {gain:+.0f}% over 2 years (warning at +{RUNUP_2Y:.0f}%). "
              + ("A run-up this fast has often ended in a crash." if flagged else "Not a bubble-sized run-up."))
    return round(gain, 1), flagged, detail


def stretch(s):
    if not _ok(s, "NASDAQCOM", 200):
        return None
    n = s["NASDAQCOM"]
    pct = (n.last / (sum(n.vals[-200:]) / 200) - 1) * 100
    flagged = pct >= STRETCH_200D
    detail = (f"The Nasdaq is {pct:+.0f}% from its 200-day average (warning at +{STRETCH_200D:.0f}%). "
              + ("Prices are far ahead of their trend." if flagged else "Not far ahead of its trend."))
    return round(pct, 1), flagged, detail


def leadership(s):
    if not (_ok(s, "SP500CAP", 500) and _ok(s, "SP500EW", 500)):
        return None
    cap, ew = s["SP500CAP"], s["SP500EW"]
    if min(cap.dates[-1] - cap.dates[0], ew.dates[-1] - ew.dates[0]) < timedelta(days=3 * 365):
        return None
    c0, e0 = _ago(cap, 3 * 365), _ago(ew, 3 * 365)
    e_now = _on_or_before(ew, cap.dates[-1])
    if not (c0 and e0 and e_now):
        return None
    cg, eg = cap.last / c0, e_now / e0
    gap = (cg / eg - 1) * 100
    flagged = gap >= NARROW_3Y
    detail = (f"Over 3 years the S&P 500 is {(cg - 1) * 100:+.0f}% and its equal-weight version {(eg - 1) * 100:+.0f}%, "
              f"so the biggest companies are {gap:+.0f}% ahead (warning at +{NARROW_3Y:.0f}%). "
              + ("A few giant stocks are carrying the market, as in 1998-2000." if flagged else "Gains are not unusually narrow."))
    return round(gap, 1), flagged, detail


def tech_capex(s):
    if not _ok(s, "A679RC1Q027SBEA", 5):
        return None
    t = s["A679RC1Q027SBEA"]
    prev = _ago(t, 360)
    if not prev or t.dates[-1] - t.dates[0] < timedelta(days=360):
        return None
    g = (t.last / prev - 1) * 100
    share = ""
    if _ok(s, "GDP", 1):
        gdp = _on_or_before(s["GDP"], t.dates[-1])
        if gdp:
            share = f" It is {t.last / gdp * 100:.1f}% of GDP."
    flagged = g >= TECH_CAPEX
    detail = (f"Business spending on computers, communications gear and software is {g:+.0f}% from a year earlier "
              f"(warning at +{TECH_CAPEX:.0f}%).{share} "
              + ("Money is pouring into a tech buildout, as in 1998-2000." if flagged else "Not a tech investment boom."))
    return round(g, 1), flagged, detail


def _house_ratio(s, denom: str | None, deflate_income=False):
    """Monthly Case-Shiller divided by `denom` (CPI, rent CPI or income), as a list in date order."""
    if not _ok(s, "CSUSHPINSA", 12) or (denom and not _ok(s, denom, 2)):
        return []
    cs = _monthly(s["CSUSHPINSA"])
    if denom is None:
        return list(cs.values())
    if deflate_income:  # real price / real income (income is annual, in constant dollars)
        cpi = _monthly(s["CPIAUCSL"]) if _ok(s, "CPIAUCSL", 12) else {}
        inc = s[denom]
        out = []
        for (y, m), v in sorted(cs.items()):
            iv = _on_or_before(inc, date(y, m, 28))
            if iv and (y, m) in cpi:
                out.append(v / cpi[(y, m)] / iv)
        return out
    d = _monthly(s[denom])
    return [v / d[k] for k, v in sorted(cs.items()) if k in d]


def _house_sign(s, denom, label, what, deflate_income=False):
    pct = _vs_own_average(_house_ratio(s, denom, deflate_income))
    if pct is None:
        return None
    flagged = pct >= HOUSE_ABOVE_AVG
    detail = (f"{label} {pct:+.0f}% from {what} average since 1990 (warning at +{HOUSE_ABOVE_AVG:.0f}%). "
              + ("Homes are expensive by this measure." if flagged else "Not stretched by this measure."))
    return round(pct, 1), flagged, detail


def real_price(s):
    return _house_sign(s, "CPIAUCSL", "Home prices after inflation (Case-Shiller ÷ CPI) are", "their")


def price_rent(s):
    return _house_sign(s, "CUSR0000SEHA", "Home prices relative to rents are", "their")


def price_income(s):
    return _house_sign(s, "MEHOINUSA672N", "Home prices relative to household income are", "their", deflate_income=True)


def mortgage_credit(s):
    if not _ok(s, "HHMSDODNS", 5):
        return None
    m = s["HHMSDODNS"]
    prev = _ago(m, 360)
    if not prev or m.dates[-1] - m.dates[0] < timedelta(days=360):
        return None
    g = (m.last / prev - 1) * 100
    flagged = g >= MORTGAGE_GROWTH
    detail = (f"Household mortgage debt is {g:+.1f}% from a year earlier (warning at +{MORTGAGE_GROWTH:.0f}%). "
              + ("Credit is pouring into housing, as it did in 2004-06." if flagged else "Not a credit-fuelled boom."))
    return round(g, 1), flagged, detail


COINS = [("CBBTCUSD", "Bitcoin"), ("CBETHUSD", "Ethereum")]


def _crypto(s, fn, fmt, warn, what):
    vals = []
    for sid, name in COINS:
        if _ok(s, sid, 200):
            v = fn(s[sid])
            if v is not None:
                vals.append((name, v))
    if not vals:
        return None
    top = max(v for _, v in vals)
    flagged = top >= warn
    detail = ("Highest in the past 30 days: " + ", ".join(f"{name} {fmt(v)}" for name, v in vals)
              + f" (warning at {fmt(warn)} for either coin). " + what[flagged])
    return round(top, 2), flagged, detail


RECENT_DAYS = 30          # crypto spikes are brief, so its signs look at the highest reading of the past 30 days


def _recent_max(c, fn):
    """Highest value of fn over the past RECENT_DAYS days (fn takes a series cut to that day)."""
    end = c.dates[-1]
    i0 = bisect.bisect_left(c.dates, end - timedelta(days=RECENT_DAYS - 1))
    best = None
    for i in range(max(i0, 1), len(c.dates) + 1):
        v = fn(c.dates[:i], c.vals[:i])
        if v is not None and (best is None or v > best):
            best = v
    return best


def _mayer_at(dates, vals):
    return vals[-1] / (sum(vals[-200:]) / 200) if len(vals) >= 200 else None


def _gain_at(dates, vals):
    if dates[-1] - dates[0] < timedelta(days=365):
        return None
    i = bisect.bisect_right(dates, dates[-1] - timedelta(days=365))
    return (vals[-1] / vals[i - 1] - 1) * 100 if i else None


def mayer(s):
    return _crypto(s, lambda c: _recent_max(c, _mayer_at), lambda v: f"{v:.1f}x its 200-day average", MAYER,
                   {True: "Prices ran far ahead of their trend in the past month, as at the 2017 and 2021 tops.",
                    False: "Not euphoric."})


def crypto_runup(s):
    return _crypto(s, lambda c: _recent_max(c, _gain_at), lambda v: f"{v:+.0f}% in a year", CRYPTO_RUNUP_1Y,
                   {True: "A mania-sized run-up in the past month.", False: "Not a mania-sized run-up."})


# --------------------------------------------------------------------------- #
# Markets
# --------------------------------------------------------------------------- #

MARKETS = [
    {
        "key": "stocks", "name": "US stocks", "elevated": 2, "high": 3, "min_available": 3, "start": date(1992, 1, 1),
        "levels": {"Low": "0-1 signs", "Elevated": "2 signs", "High": "3 or more signs"},
        "indicators": [
            ("mktcap", "Valuation", mktcap_gdp, "%", f"US stock market value at least {MKTCAP_GDP:.0f}% of GDP (the Buffett indicator)", "NCBCEL ÷ GDP"),
            ("runup", "Run-up", runup, "%", f"Nasdaq Composite up {RUNUP_2Y:.0f}% or more over 2 years", "NASDAQCOM"),
            ("stretch", "Stretch", stretch, "%", f"Nasdaq Composite {STRETCH_200D:.0f}% or more above its 200-day average", "NASDAQCOM"),
            ("narrow", "Narrow leadership", leadership, "%", f"S&P 500 at least {NARROW_3Y:.0f}% ahead of the equal-weight S&P 500 over 3 years", "Yahoo ^GSPC ÷ ^SPXEW"),
            ("capex", "Tech investment boom", tech_capex, "%", f"Business investment in tech equipment and software up {TECH_CAPEX:.0f}% or more in a year", "A679RC1Q027SBEA"),
        ],
        "burst": {"series": "NASDAQCOM", "fall": 40.0, "months": 24, "what": "the Nasdaq Composite fell 40% or more within 2 years"},
    },
    {
        "key": "housing", "name": "US housing", "elevated": 2, "high": 3, "min_available": 3, "start": date(1992, 1, 1),
        "levels": {"Low": "0-1 signs", "Elevated": "2 signs", "High": "3 or 4 signs"},
        "indicators": [
            ("real", "Real prices", real_price, "%", f"Case-Shiller home prices after inflation {HOUSE_ABOVE_AVG:.0f}% above their average since 1990", "CSUSHPINSA ÷ CPIAUCSL"),
            ("rent", "Price-to-rent", price_rent, "%", f"Home prices relative to rents {HOUSE_ABOVE_AVG:.0f}% above their average since 1990", "CSUSHPINSA ÷ CUSR0000SEHA"),
            ("income", "Price-to-income", price_income, "%", f"Home prices relative to median household income {HOUSE_ABOVE_AVG:.0f}% above their average since 1990", "CSUSHPINSA ÷ MEHOINUSA672N"),
            ("credit", "Mortgage credit", mortgage_credit, "%", f"Household mortgage debt up {MORTGAGE_GROWTH:.0f}% or more in a year", "HHMSDODNS"),
        ],
        "burst": {"series": "_real_home_price", "fall": 10.0, "months": 36, "what": "home prices after inflation fell 10% or more within 3 years"},
    },
    {
        "key": "crypto", "name": "Crypto", "elevated": 1, "high": 2, "min_available": 2, "start": date(2016, 1, 1),
        "levels": {"Low": "No signs", "Elevated": "1 sign", "High": "Both signs"},
        "indicators": [
            ("mayer", "Mayer multiple", mayer, "x", f"Bitcoin or Ethereum at least {MAYER}x its 200-day average at any point in the past 30 days", "CBBTCUSD, CBETHUSD"),
            ("runup", "Run-up", crypto_runup, "%", f"Bitcoin or Ethereum up {CRYPTO_RUNUP_1Y:.0f}% or more in a year at any point in the past 30 days", "CBBTCUSD, CBETHUSD"),
        ],
        "burst": {"series": "CBBTCUSD", "fall": 70.0, "months": 24, "what": "Bitcoin fell 70% or more within 2 years"},
    },
]

# Every series the signs read (so the replay can cut each to what was published).
USED = ["NCBCEL", "GDP", "NASDAQCOM", "CSUSHPINSA", "CPIAUCSL", "CUSR0000SEHA", "MEHOINUSA672N", "HHMSDODNS",
        "CBBTCUSD", "CBETHUSD", "A679RC1Q027SBEA", "SP500CAP", "SP500EW"]


def level_for(mk: dict, count: int, available: int) -> str:
    if available < mk["min_available"]:
        return "No signal"
    return "High" if count >= mk["high"] else "Elevated" if count >= mk["elevated"] else "Low"


def evaluate(mk: dict, s) -> dict:
    out, count, avail = [], 0, 0
    for key, name, fn, unit, rule, _src in mk["indicators"]:
        try:
            r = fn(s)
        except (KeyError, ZeroDivisionError, TypeError):
            r = None
        if r is None:
            out.append({"key": key, "name": name, "rule": rule, "unit": unit, "value": None, "flag": None,
                        "detail": "Not enough data."})
            continue
        value, flagged, detail = r
        avail += 1
        count += bool(flagged)
        out.append({"key": key, "name": name, "rule": rule, "unit": unit, "value": value, "flag": bool(flagged),
                    "detail": detail})
    return {"count": count, "available": avail, "level": level_for(mk, count, avail), "indicators": out}


# --------------------------------------------------------------------------- #
# History and bursts
# --------------------------------------------------------------------------- #

def _month_ends(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while True:
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        if nxt - timedelta(days=1) > end:
            return out
        out.append(nxt - timedelta(days=1))
        y, m = nxt.year, nxt.month


def _months_between(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def burst_prices(mk: dict, series: dict) -> list[tuple[str, float]]:
    """Month-end prices used to date bursts: [(YYYY-MM, value)]."""
    sid = mk["burst"]["series"]
    if sid == "_real_home_price":
        if not (series.get("CSUSHPINSA") and series.get("CPIAUCSL")):
            return []
        cs, cpi = _monthly(series["CSUSHPINSA"]), _monthly(series["CPIAUCSL"])
        pts = [(k, v / cpi[k]) for k, v in sorted(cs.items()) if k in cpi]
    else:
        if not series.get(sid):
            return []
        pts = sorted(_monthly(series[sid]).items())
    return [(f"{y:04d}-{m:02d}", v) for (y, m), v in pts]


def find_bursts(prices: list[tuple[str, float]], fall: float, months: int) -> list[dict]:
    """A burst peak is the highest month-end within `months` either side, followed within `months` by a fall of
    at least `fall` %. Returns [{peak, trough, fall}]."""
    out = []
    vals = [v for _, v in prices]
    for i, (d, v) in enumerate(prices):
        if i + 1 >= len(prices):
            break
        if i < months:  # can't tell if it's a peak without the years before it
            continue
        lo, hi = i - months, min(len(prices), i + months + 1)
        if v < max(vals[lo:hi]):
            continue
        after = vals[i + 1:hi]
        j = min(range(len(after)), key=after.__getitem__)
        drop = (after[j] / v - 1) * 100
        if drop <= -fall and (not out or _months_between(out[-1]["peak"], d) > months):
            out.append({"peak": d, "trough": prices[i + 1 + j][0], "fall": round(drop, 1)})
    return out


def build(series: dict, lags: dict[str, int]) -> dict:
    """Everything the page's bubble section needs."""
    avail = [series[sid].dates[-1] for sid in USED if series.get(sid)]
    last = max(avail, default=date.today())
    markets = []
    for mk in MARKETS:
        now = evaluate(mk, series)
        history = []
        for d in _month_ends(mk["start"], last):
            seen = {sid: series[sid].upto(d - timedelta(days=lags.get(sid, 1))) for sid in USED if series.get(sid)}
            ev = evaluate(mk, seen)
            if ev["available"] == 0:
                continue
            history.append({
                "date": d.isoformat()[:7],
                "count": ev["count"], "available": ev["available"], "level": ev["level"],
                "flags": "".join("1" if i["flag"] else "0" if i["flag"] is False else "-" for i in ev["indicators"]),
                "values": [i["value"] for i in ev["indicators"]],
            })

        b = mk["burst"]
        prices = burst_prices(mk, series)
        judged_through = prices[-b["months"] - 1][0] if len(prices) > b["months"] else None
        bursts = find_bursts(prices, b["fall"], b["months"])
        first = history[0]["date"] if history else None
        by_month = {h["date"]: h for h in history}
        for x in bursts:
            x["covered"] = bool(first) and _months_between(first, x["peak"]) >= 12
            # Count back from the peak through the unbroken run of Elevated-or-higher months that led into it.
            lead_e = lead_h = None
            run = [h for h in history if h["date"] <= x["peak"]]
            for h in reversed(run):
                if h["level"] not in ("Elevated", "High"):
                    break
                gap = _months_between(h["date"], x["peak"])
                lead_e = gap
                if h["level"] == "High":
                    lead_h = gap
            at = by_month.get(x["peak"])
            x.update({"lead_elevated": lead_e, "lead_high": lead_h,
                      "at_peak": {"count": at["count"], "available": at["available"], "level": at["level"]} if at else None})

        def ahead(dm: str) -> bool:
            """Within WINDOW_MONTHS before a burst peak, or between a peak and its trough."""
            return any(0 <= _months_between(dm, x["peak"]) <= WINDOW_MONTHS or x["peak"] <= dm <= x["trough"]
                       for x in bursts)

        def stats_for(lvls) -> dict:
            scored = [h for h in history if judged_through and h["date"] <= judged_through and h["level"] != "No signal"]
            flagged = [h for h in scored if h["level"] in lvls]
            good = [h for h in flagged if ahead(h["date"])]
            episodes, prev = [], False
            for h in scored:
                on = h["level"] in lvls
                if on and not prev:
                    episodes.append({"start": h["date"], "warned": ahead(h["date"])})
                if on:
                    episodes[-1]["end"] = h["date"]
                    episodes[-1]["warned"] = episodes[-1]["warned"] or ahead(h["date"])
                prev = on
            return {"months": len(flagged), "of_months": len(scored),
                    "right_share": round(len(good) / len(flagged) * 100) if flagged else None,
                    "false_alarms": [e for e in episodes if not e["warned"]]}

        markets.append({
            "key": mk["key"], "name": mk["name"], "levels": mk["levels"],
            "thresholds": {"elevated": mk["elevated"], "high": mk["high"]},
            "indicators": [{"key": k, "name": n, "rule": r, "unit": u, "source": src}
                           for k, n, _, u, r, src in mk["indicators"]],
            "current": now,
            "history": history,
            "burst_rule": b["what"],
            "bursts": bursts,
            "judged_through": judged_through,
            "track_record": {"high": stats_for(("High",)), "elevated": stats_for(("Elevated", "High")),
                             "window_months": WINDOW_MONTHS},
        })

    return {
        "as_of": last.isoformat(),
        "markets": markets,
        "notes": [
            "Each month uses only data that would have been published by that month-end (about 4 months' delay for "
            "quarterly data like stock market value, tech investment and mortgage debt, and nearly 2 years for annual household income).",
            "Thresholds are round settings from the research on bubbles, not fitted to this data. There are only one "
            "to three past bubbles per market, so the replay is an illustration, not proof.",
            "A burst is dated mechanically: the highest month-end price within 2 years either side (3 for housing), "
            "followed by a big fall within that window. Recent months can't be judged yet, because the fall could still come.",
            "Long-run averages use every month since 1990 up to that point, and need 10 years of data, so housing "
            "readings start in 2000.",
            "Bubble signs show when a market is stretched and euphoric, not when it will turn. Expensive markets can "
            "stay expensive for years, and crashes that start from ordinary prices (like 2008 for stocks) give no "
            "bubble warning.",
        ],
    }


def summary(bub: dict) -> list[str]:
    """Log lines for the daily run."""
    out = []
    for m in bub["markets"]:
        out.append(f"Bubble warning, {m['name']}: {m['current']['level']} ({m['current']['count']} of {m['current']['available']} signs)")
        for i in m["current"]["indicators"]:
            out.append(f"    {'FLAG' if i['flag'] else 'ok  ' if i['flag'] is False else 'n/a '} {i['name']}: {i['detail']}")
        for x in m["bursts"]:
            out.append(f"  burst peak {x['peak']} ({x['fall']}% by {x['trough']}): first Elevated {x['lead_elevated']} mo before, "
                  f"first High {x['lead_high']} mo before, at peak {x['at_peak']}")
        for k in ("elevated", "high"):
            tr = m["track_record"][k]
            out.append(f"  {k}: {tr['months']}/{tr['of_months']} months, {tr['right_share']}% before a burst, "
                  f"false alarms {[(e['start'], e['end']) for e in tr['false_alarms']]}")
        runs, prev = [], None
        for h in m["history"]:
            if h["level"] != prev:
                runs.append(f"{h['date']} {h['level']}({h['flags']})")
                prev = h["level"]
        out.append("  level changes: " + "; ".join(runs))
    return out
