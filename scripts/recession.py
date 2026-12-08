"""Recession warning: six well-known leading indicators, checked against every US recession since 1991.

Each indicator is a yes/no warning sign with a textbook threshold (not fitted to this data). The level is
the number of signs flashing: 0-1 Low, 2 Elevated, 3 or more High. `build()` also replays the rules month
by month since 1991, using only data that would have been published by each month-end, and compares them
with the NBER recession dates (FRED series USREC) to show how much warning each past recession gave and how
often the warning was a false alarm.

Called from update.py, which passes in its Series objects. Standard library only.
"""

from __future__ import annotations

import bisect
from datetime import date, timedelta

# FRED series this module needs (update.py fetches them with the rest).
SERIES = {
    "T10Y3M": "10-year minus 3-month spread",
    "UNRATE": "Unemployment rate",
    "ICSA": "Initial jobless claims",
    "BAA10Y": "Baa corporate bond spread over 10-year Treasury",
    "PERMIT": "Building permits",
    "NASDAQCOM": "Nasdaq Composite",
    "USREC": "NBER recession indicator",
}

HISTORY_START = date(1991, 1, 1)
LEVELS = [(3, "High"), (2, "Elevated"), (0, "Low")]
LEAD_WINDOW_MONTHS = 12   # a warning counts as "on time" if a recession starts within this many months

# Thresholds. Round, widely used settings; the README explains where each comes from.
CURVE_LOOKBACK_MONTHS = 12   # 10y-3m curve inverted (monthly average below 0) at any point in the past year
SAHM_TRIGGER = 0.5           # Sahm rule: 3-mo avg unemployment 0.5 pts above its 12-month low
CLAIMS_RISE = 20.0           # 4-week avg initial claims 20% above its 52-week low
CREDIT_RISE = 0.75           # Baa spread (1-month avg) 0.75 pts above its 52-week low
PERMITS_DROP = -15.0         # building permits (3-mo avg) down 15% from a year earlier
STOCKS_DROP = -20.0          # stock index 20% below its 52-week high (a bear market)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _month_avgs(ser, months: int) -> list[float]:
    """Monthly averages of a daily series for the last `months` calendar months (including the current one)."""
    if not ser:
        return []
    end = ser.dates[-1]
    y, m = end.year, end.month
    out = []
    for _ in range(months):
        lo = date(y, m, 1)
        hi = date(y + (m == 12), m % 12 + 1, 1)
        i0, i1 = bisect.bisect_left(ser.dates, lo), bisect.bisect_left(ser.dates, hi)
        if i1 > i0:
            out.append(sum(ser.vals[i0:i1]) / (i1 - i0))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def _since(ser, days: int) -> list[float]:
    i = bisect.bisect_left(ser.dates, ser.dates[-1] - timedelta(days=days))
    return ser.vals[i:]


# --------------------------------------------------------------------------- #
# Indicators. Each returns (value, flagged, detail) or None when data is short.
# --------------------------------------------------------------------------- #

def yield_curve(s):
    c = s["T10Y3M"]
    avgs = _month_avgs(c, CURVE_LOOKBACK_MONTHS)
    if len(avgs) < CURVE_LOOKBACK_MONTHS // 2:
        return None
    low = min(avgs)
    flagged = low < 0
    now = c.last
    if flagged and now >= 0:
        detail = (f"The curve is {now:+.2f} pts now, but it was inverted within the past year (monthly low {low:+.2f}). "
                  "Recessions have often started after it turns positive again.")
    elif flagged:
        detail = f"The 10-year yield is below the 3-month yield ({now:+.2f} pts). An inverted curve preceded every recession since 1970."
    else:
        detail = f"The curve is {now:+.2f} pts and hasn't inverted in the past year."
    return round(now, 2), flagged, detail


def sahm(s):
    u = s["UNRATE"].vals
    if len(u) < 15:
        return None
    avgs = [sum(u[i - 2:i + 1]) / 3 for i in range(len(u) - 13, len(u))]
    gap = avgs[-1] - min(avgs[:-1])
    flagged = gap >= SAHM_TRIGGER
    detail = (f"The 3-month average unemployment rate is {gap:.2f} pts above its low of the past year "
              f"(trigger {SAHM_TRIGGER}). " + ("The Sahm rule has triggered." if flagged else "Below the trigger."))
    return round(gap, 2), flagged, detail


def claims(s):
    c = s["ICSA"]
    if len(c) < 60:
        return None
    v = c.vals
    avg4 = [sum(v[i - 3:i + 1]) / 4 for i in range(len(v) - 52, len(v))]
    rise = (avg4[-1] / min(avg4) - 1) * 100
    flagged = rise >= CLAIMS_RISE
    detail = (f"New jobless claims average {avg4[-1] / 1000:,.0f}k a week, {rise:.0f}% above their 52-week low "
              f"(warning at {CLAIMS_RISE:.0f}%). " + ("Layoffs are climbing." if flagged else "Layoffs are not climbing much."))
    return round(rise, 1), flagged, detail


def credit(s):
    b = s["BAA10Y"]
    if len(b) < 260 or b.dates[-1] - b.dates[0] < timedelta(days=365):
        return None
    year = _since(b, 365)
    now = _mean(_since(b, 30))
    rise = now - min(year)
    flagged = rise >= CREDIT_RISE
    detail = (f"Baa corporate bonds pay {now:.2f} pts over Treasuries, {rise:.2f} pts above the 52-week low "
              f"(warning at {CREDIT_RISE}). " + ("Lenders are demanding more to take credit risk." if flagged else "Credit markets are calm."))
    return round(rise, 2), flagged, detail


def permits(s):
    p = s["PERMIT"]
    if len(p) < 15:
        return None
    chg = (sum(p.vals[-3:]) / sum(p.vals[-15:-12]) - 1) * 100
    flagged = chg <= PERMITS_DROP
    detail = (f"Building permits (3-month average, {p.vals[-1]:,.0f}k a year) are {chg:+.0f}% from a year earlier "
              f"(warning at {PERMITS_DROP:.0f}%). " + ("Housing is contracting." if flagged else "No housing slump."))
    return round(chg, 1), flagged, detail


def stocks(s):
    n = s["NASDAQCOM"]
    if len(n) < 200:
        return None
    high = max(_since(n, 365))
    dd = (n.last / high - 1) * 100
    flagged = dd <= STOCKS_DROP
    detail = (f"The Nasdaq Composite is {abs(dd):.0f}% below its 52-week high (warning at {abs(STOCKS_DROP):.0f}%). "
              + ("A bear market." if flagged else "Not a bear market."))
    return round(dd, 1), flagged, detail


INDICATORS = [
    # key, name, function, unit for display, short "what triggers it"
    ("curve", "Yield curve", yield_curve, " pts", "10-year minus 3-month Treasury yield inverted within the past 12 months"),
    ("sahm", "Sahm rule", sahm, " pts", f"Unemployment's 3-month average up {SAHM_TRIGGER} pts from its 12-month low"),
    ("claims", "Jobless claims", claims, "%", f"4-week average of new claims {CLAIMS_RISE:.0f}% above its 52-week low"),
    ("credit", "Credit spreads", credit, " pts", f"Baa corporate spread {CREDIT_RISE} pts above its 52-week low"),
    ("permits", "Building permits", permits, "%", f"3-month average down {abs(PERMITS_DROP):.0f}% from a year earlier"),
    ("stocks", "Stock market", stocks, "%", f"Nasdaq Composite {abs(STOCKS_DROP):.0f}% below its 52-week high"),
]


def level(count: int, available: int) -> str:
    if available < 3:
        return "No signal"
    return next(name for lo, name in LEVELS if count >= lo)


def evaluate(s) -> dict:
    """Current readings for one point in time."""
    out, count, avail = [], 0, 0
    for key, name, fn, unit, rule in INDICATORS:
        try:
            r = fn(s)
        except KeyError:  # series not fetched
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
    return {"count": count, "available": avail, "level": level(count, avail), "indicators": out}


# --------------------------------------------------------------------------- #
# History and calibration
# --------------------------------------------------------------------------- #

def _month_ends(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while True:
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        if nxt - timedelta(days=1) > end:
            return out
        out.append(nxt - timedelta(days=1))
        y, m = nxt.year, nxt.month


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def recessions(usrec) -> list[dict]:
    """NBER recessions as [{start, end}] (first and last month with USREC = 1; end None if ongoing)."""
    out, cur = [], None
    for d, v in zip(usrec.dates, usrec.vals):
        if v >= 0.5 and cur is None:
            cur = {"start": d, "end": None}
        elif v < 0.5 and cur is not None:
            cur["end"] = d - timedelta(days=1)
            out.append(cur)
            cur = None
    if cur:
        out.append(cur)
    return out


def build(series: dict, lags: dict[str, int]) -> dict:
    """Everything the page's recession section needs."""
    now = evaluate(series)
    last = max((series[sid].dates[-1] for sid in SERIES if sid != "USREC" and series.get(sid)), default=date.today())
    usrec = series.get("USREC")
    recs = recessions(usrec) if usrec else []
    labeled_through = usrec.dates[-1] if usrec else None

    def in_rec(d):
        return any(r["start"] <= d and (r["end"] is None or d <= r["end"]) for r in recs)

    history = []
    for d in _month_ends(HISTORY_START, last):
        seen = {sid: series[sid].upto(d - timedelta(days=lags.get(sid, 1))) for sid in SERIES if sid in series}
        ev = evaluate(seen)
        history.append({
            "date": d.isoformat()[:7],
            "count": ev["count"], "available": ev["available"],
            "flags": "".join("1" if i["flag"] else "0" if i["flag"] is False else "-" for i in ev["indicators"]),
            "values": [i["value"] for i in ev["indicators"]],
            "recession": None if labeled_through is None or d > labeled_through + timedelta(days=31) else int(in_rec(d)),
        })

    by_month = {h["date"]: h for h in history}

    def at(d: date, months_before: int) -> dict | None:
        y, m = d.year, d.month - months_before
        while m <= 0:
            y, m = y - 1, m + 12
        return by_month.get(f"{y:04d}-{m:02d}")

    # How each recession since 1991 looked beforehand.
    past = []
    for r in recs:
        st = r["start"]
        if st < date(1990, 1, 1):
            continue
        covered = st >= date(1992, 1, 1)
        first_high = first_elev = None
        for h in history:
            hd = date.fromisoformat(h["date"] + "-01")
            if hd > st:
                break
            if 0 <= _months_between(hd, st) <= 24:
                if first_elev is None and h["count"] >= 2:
                    first_elev = _months_between(hd, st)
                if first_high is None and h["count"] >= 3:
                    first_high = _months_between(hd, st)
        past.append({
            "start": st.isoformat()[:7],
            "end": r["end"].isoformat()[:7] if r["end"] else None,
            "covered": covered,
            "before": {str(k): at(st, k) for k in (12, 6, 1)} if covered else {},
            "lead_elevated": first_elev if covered else None,
            "lead_high": first_high if covered else None,
        })

    # Track record of the High level: how often it came before or during a recession.
    starts = [r["start"] for r in recs]
    scored = [h for h in history if h["recession"] is not None and h["available"] >= 5]

    def ahead(d: date) -> bool:
        return any(0 <= _months_between(d, s) <= LEAD_WINDOW_MONTHS for s in starts)

    def stats_for(threshold: int) -> dict:
        flagged = [h for h in scored if h["count"] >= threshold]
        good = [h for h in flagged if h["recession"] or ahead(date.fromisoformat(h["date"] + "-01"))]
        episodes, prev = [], False
        for h in scored:
            on = h["count"] >= threshold
            if on and not prev:
                d = date.fromisoformat(h["date"] + "-01")
                episodes.append({"start": h["date"], "warned": bool(h["recession"] or ahead(d))})
            if on and episodes:
                episodes[-1]["end"] = h["date"]
            prev = on
        return {
            "months": len(flagged),
            "of_months": len(scored),
            "right_share": round(len(good) / len(flagged) * 100) if flagged else None,
            "false_alarms": [e for e in episodes if not e["warned"]],
        }

    return {
        "as_of": last.isoformat(),
        "current": now,
        "levels": {"Low": "0-1 warning signs", "Elevated": "2 warning signs", "High": "3 or more warning signs"},
        "indicators": [{"key": k, "name": n, "rule": r, "unit": u, "source": sid}
                       for (k, n, _, u, r), sid in zip(INDICATORS, ("T10Y3M", "UNRATE", "ICSA", "BAA10Y", "PERMIT", "NASDAQCOM"))],
        "history": history,
        "recessions": past,
        "track_record": {"high": stats_for(3), "elevated": stats_for(2), "window_months": LEAD_WINDOW_MONTHS},
        "labeled_through": labeled_through.isoformat()[:7] if labeled_through else None,
        "notes": [
            "Each month uses only data that would have been published by that month-end (about 6 weeks' delay for "
            "monthly data like unemployment and permits).",
            "Recession dates are the NBER's, which it announces months after the fact, so the last year or so may "
            "not be labeled yet.",
            "Thresholds are standard settings, not fitted to these recessions. Nearby settings (for example a 15% or "
            "25% rise in claims, or a 0.5-1.0 pt rise in spreads) give nearly the same record.",
            "FRED's data starts in 1990, so the 1990-91 recession is only partly covered. That leaves three "
            "recessions to learn from, so treat the track record as a rough guide.",
        ],
    }
