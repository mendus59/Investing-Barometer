# Investing Barometer

<!-- site-screenshot: docs/screenshot.jpg -->
![Screenshot of Investing Barometer](docs/screenshot.jpg)

<!-- site-summary:start -->
<!-- This section is this project's card on https://patmendus.com and is copied there daily.
     Keep it true of what's on main: one plain-text summary line (max 160 characters), then 1-6 short bullets.
     See CLAUDE.md ("Site summary"). -->
A daily, rules-based Buy, Hold or Sell read on 12 investment categories, built from public Federal Reserve data.

- Scores US and international stocks, bonds, TIPS, REITs, commodities, gold, cash, crypto (Bitcoin and Ethereum) and housing, with a Why? link showing each factor.
- A daily market tracker flags unusual jumps or drops against the past week and month, with news headlines that may explain them.
- Recession and bubble warnings (stocks, housing, crypto) from classic signs, replayed against past recessions and the 2000, 2006, 2017 and 2021 crashes.
- Suggested allocations for conservative, moderate and aggressive risk profiles that shift with the signals.
- Backtests of the rules since 1991, a Bitcoin and Ethereum backtest, a $100-a-day buy-only plan since 2007, and a monthly signal history.
- Look up any US ZIP code for a local buy-or-rent read and nearby Buy ZIPs, plus borrowing and refinance guidance.
<!-- site-summary:end -->

**Live site:** https://patmendus.com/Investing-Barometer/

Data refreshes every day from [FRED](https://fred.stlouisfed.org/) (St. Louis Fed), with weekly ZIP-level data from
Zillow and the US Census. Everything runs as a static page on GitHub Pages, with no server and no build step.

> **Not financial advice.** This is an educational project built on a few transparent rules. It does not know your
> situation. Consult a licensed professional before investing.

## How it works

1. `.github/workflows/update.yml` runs every day at 14:30 UTC (and on every push to `main`, or by hand).
2. `scripts/update.py` downloads about 30 series from [FRED](https://fred.stlouisfed.org/) (St. Louis Fed),
   scores each category, and writes `data/latest.json`, `data/history.json` and `data/backtest.json`.
   `scripts/recession.py` turns six of those series into the recession warning and writes `data/recession.json`.
   `scripts/bubble.py` turns others into the bubble warning for stocks, housing and crypto (`data/bubble.json`).
   `scripts/dca.py` adds the $100-a-day backtest to `data/backtest.json`, using index fund prices from Yahoo Finance.
   `scripts/movers.py` writes the daily market tracker to `data/movers.json`: Yahoo Finance closes for 12 markets,
   checked for unusual moves, with Google News headlines for anything flagged.
3. `scripts/update_zip.py` (weekly) builds `data/zip/*.json` from Zillow's ZIP-level home value and rent indexes and
   Census median household income, plus Census Gazetteer ZIP centroids for the nearby search (`data/zip/near.json`).
4. The workflow commits the new data and deploys the site to GitHub Pages. Pull requests run `check.yml`, which runs
   the tests and a dry run against live data.
5. `index.html` + `assets/app.js` render the JSON in the browser. No build step and no dependencies.

### Signals

Each category is scored on 3–5 factors worth +1, 0 or −1. A total of +2 or more is **Buy** (cash: *Overweight*),
−2 or less is **Sell** (cash: *Underweight*), anything else is **Hold**.

| Category | Factors |
| --- | --- |
| US stocks | Trend: S&P 500 above/below its 200-day average. 12-month momentum vs. T-bills. Volatility: VIX above 30 cuts risk. Recession risk: rising unemployment, or an inverted curve confirmed by a broken trend. 3-month change in high-yield spreads |
| International stocks | Dollar 6-month trend, Nikkei 225 vs. 200-day average, 1-year Nikkei vs. S&P 500 |
| Treasury bonds | 10-year yield vs. 5-year average, 10-year TIPS real yield, Fed funds direction, bond trend (yield vs. 12-month average), CPI inflation |
| TIPS | Real yield level, breakeven vs. actual inflation, breakeven level |
| Corporate bonds | Investment-grade spread, Treasury yield vs. 5-year average, recession risk (unemployment rise, inverted curve) |
| High-yield bonds | High-yield spread level, 3-month spread change, recession risk |
| REITs | 10-year yield 6-month change, Fed funds direction, credit stress |
| Commodities | Oil vs. 200-day average, commodity PPI trend, inflation, dollar trend |
| Gold | Real-yield direction, dollar trend, gold import price momentum |
| Cash | T-bill yield minus inflation, yield curve, Fed funds direction |
| Crypto (speculative) | Bitcoin and Ethereum scored on the same rules: trend vs. 200-day average and 1-year momentum (each counts only when both coins agree), plus Fed funds direction |
| Housing (buyer's view) | Payment-to-income on the median home, mortgage rate vs. 10-year average, Case-Shiller YoY, months' supply |
| ZIP code housing | Local payment-to-income, price-to-rent, local 1-year price change, mortgage rate vs. 10-year average |
| Nearby Buy search | When a ZIP scores Sell (or on request), scores every ZIP within 50, then 150, then 400 miles and lists the nearest Buys with the cash a sell-here, buy-there move would free up after ~8% costs |
| Borrowing | Each loan rate vs. a ~10% long-run stock return, plus a refinance check against your own mortgage rate |

### Market moves today

The first section on the page compares each market's latest day and week with how it has been moving lately. Each
market is tracked through an index fund (SPY, QQQ, EFA, IEF, TIP, LQD, HYG, VNQ, DBC, GLD) or the coin itself (Bitcoin,
Ethereum). Stock and bond funds use a 5-day week and a 21-day month; crypto, which trades every day, uses 7 and 30.

| Measure | What it is |
| --- | --- |
| Day vs. month (σ) | The day's % change divided by the standard deviation of daily changes over the month before it |
| Day vs. week (×) | The day's move divided by the average daily move over the week before it |
| Week vs. normal (σ) | The past week's change divided by a normal week's swing (daily standard deviation of the month before × √week) |

A market is **Unusual** when the day or the week is 3σ or more, or the day is 2.5σ or more and at least 4× the past
week's average move (a sudden break from a quiet week). It is **Notable** at 2σ. Replayed on 2016-2026 prices, at least
one market is Unusual on about 1 market day in 4. Each Unusual market gets up to four recent headlines from the free
Google News RSS search (no key), using a query written for that market, plus a link to the full search. The page also
keeps a log of the past 30 days' alerts. The tracker is a heads-up only and does not change the ratings.

### Recession warning

Six well-known leading indicators, each a yes/no warning sign with a standard threshold. 0-1 signs flashing is
**Low**, 2 is **Elevated**, 3 or more is **High**.

| Sign | Warning when | FRED series |
| --- | --- | --- |
| Yield curve | 10-year minus 3-month Treasury yield inverted (monthly average below 0) in the past 12 months | `T10Y3M` |
| Sahm rule | 3-month average unemployment 0.5 pts above its low of the prior 12 months | `UNRATE` |
| Jobless claims | 4-week average of initial claims 20% above its 52-week low | `ICSA` |
| Credit spreads | Baa corporate spread over 10-year Treasuries (1-month average) 0.75 pts above its 52-week low | `BAA10Y` |
| Building permits | 3-month average down 15% from a year earlier | `PERMIT` |
| Stock market | Nasdaq Composite 20% below its 52-week high (the only FRED stock index back to 1990) | `NASDAQCOM` |

The page replays the rules month by month since 1991, using only data published by each month-end, and compares
them with the NBER recession dates (`USREC`). With data through November 2026, the warning first reached High 9
months before the 2001 recession and 1 month before 2008 (Elevated 12 and 16 months before). The 2020 pandemic
recession gave no warning. High readings with no recession after them began in April 1991, October 2002 (both just
after a recession, while unemployment was still high) and in early and mid 2023. Nearby thresholds give nearly the
same record. The warning is for context only and does not change the allocations.

### Bubble warning

Textbook signs of a speculative bubble in three markets, each a yes/no sign with a round threshold from the research
on bubbles rather than one fitted to this data (each market has only one to three past bubbles, far too few to fit).

| Market | Sign | Warning when | FRED series |
| --- | --- | --- | --- |
| US stocks | Valuation | Stock market value at least 150% of GDP (the Buffett indicator; Buffett called ~200% "playing with fire") | `NCBCEL` ÷ `GDP` |
| US stocks | Run-up | Nasdaq Composite up 100% or more over 2 years (Greenwood, Shleifer and You, "Bubbles for Fama") | `NASDAQCOM` |
| US stocks | Stretch | Nasdaq Composite 30% or more above its 200-day average | `NASDAQCOM` |
| US stocks | Narrow leadership | S&P 500 at least 20% ahead of the equal-weight S&P 500 over 3 years (a few giant companies carrying the market) | Yahoo `^GSPC` ÷ `^SPXEW` |
| US stocks | Tech investment boom | Business investment in information processing equipment and software up 15% or more in a year (about 3x its usual pace) | `A679RC1Q027SBEA` |
| US housing | Real prices | Case-Shiller after inflation 25% above its average since 1990 | `CSUSHPINSA` ÷ `CPIAUCSL` |
| US housing | Price-to-rent | Case-Shiller relative to CPI rent 25% above its average since 1990 (the Dallas Fed's main bubble gauge) | `CSUSHPINSA` ÷ `CUSR0000SEHA` |
| US housing | Price-to-income | Case-Shiller relative to median household income 25% above its average since 1990 | `CSUSHPINSA` ÷ `MEHOINUSA672N` |
| US housing | Mortgage credit | Household mortgage debt up 10% or more in a year (it separates the credit boom of 2004-06 from the 2020s) | `HHMSDODNS` |
| Crypto | Mayer multiple | Bitcoin or Ethereum at least 2.4x its 200-day average at any point in the past 30 days | `CBBTCUSD`, `CBETHUSD` |
| Crypto | Run-up | Bitcoin or Ethereum up 300% or more in a year at any point in the past 30 days | `CBBTCUSD`, `CBETHUSD` |

Levels: stocks are Elevated at 2 signs and High at 3 or more; housing Elevated at 2 and High at 3 or 4; crypto Elevated
at 1 and High at 2. The page replays the signs month by month (stocks from 1992, housing from 2000, crypto from 2016)
using only data published by each month-end, against "bursts" defined up front: a peak followed within 2 years by a
40% fall in the Nasdaq, a 10% fall in real home prices within 3 years, or a 70% fall in Bitcoin within 2 years. With
data through November 2026, stocks reached High 2 months before the February 2000 peak and gave no warning before the
2007 peak, which was a credit crash rather than a stock bubble. Valuation has flashed since 2018, but alone it only
reads Low; with the tech investment boom (up 25% a year by mid 2026) stocks have been Elevated since May 2025 and
briefly High when gains also narrowed. Yahoo's equal-weight S&P 500 starts in December 2006, so the narrow-leadership
sign can't be checked against 2000. Housing reached High 26 months before the 2006 peak, but also in 2021-22 and 2023-24 on
prices alone, without the mortgage boom, and no burst followed. Crypto reached High 7 months before the December 2017
peak and in early 2021, ahead of the October 2021 peak. The signs say a market is stretched, not when it will turn, and
the warning does not change the allocations.

Risk profiles start from fixed baseline weights (see `PROFILES` in `scripts/update.py`). Each net factor point in a
category's score moves its slice by 15% (clamped to 25%–175% of baseline). Bonds, TIPS, corporate bonds and cash then
absorb whatever the growth slices give up, so a risk-off signal really moves money out of stocks.

The backtest rebalances a stocks/Treasuries/cash core mix monthly using only data published by each month-end, over
two periods: the S&P 500 for the ~10 years FRED carries, and the Nasdaq Composite since 1991 as an out-of-sample
check. The stock rules use textbook settings (200-day trend, 12-month time-series momentum, volatility management)
rather than parameters fitted to this data. No taxes or fees.

The crypto backtest follows the Crypto card one coin at a time: own Bitcoin (or Ethereum) while the card says Buy or
Hold, move to T-bills while it says Sell, checked monthly, with a 0.5% cost per switch. It is compared with simply
holding each coin, including worst drops. Bitcoin prices start in 2014 and Ethereum in 2016, so it covers only a few
crypto cycles.

The $100-a-day backtest (`scripts/dca.py`) puts $100 in every market day since July 2007, split evenly across every
category rated Buy that day (Cash counts when it says Overweight), and never sells. Days with no Buy roll their $100
into the next day's buys. Each day's ratings use only data published by the day before, and each category is bought
through an index fund priced with Yahoo Finance's dividend-adjusted closes (SPY, EFA, IEF, TIP, LQD, HYG, VNQ, DBC,
GLD, BIL, and Bitcoin/Ethereum for crypto; housing is left out). It reports the gain over the money put in, next to the
same $100 a day into SPY and spread across every category regardless of rating. If Yahoo can't be reached, the daily
update keeps the previous result.

## Setup (one time)

1. **Enable Pages:** *Settings → Pages → Build and deployment → Source: **GitHub Actions***.
2. **(Recommended) Add a FRED API key.** Without one, the script uses FRED's public CSV download, which works but is
   less reliable for automated jobs. Get a free key at <https://fredaccount.stlouisfed.org/apikeys>, then add it under
   *Settings → Secrets and variables → Actions → New repository secret* with the name `FRED_API_KEY`.
3. **(Recommended) Add a Census API key** for the ZIP lookup's local income and affordability figures. The Census API
   now refuses keyless downloads of this size. Get a free key at <https://api.census.gov/data/key_signup.html> and save
   it as the repository secret `CENSUS_API_KEY`. Without it, ZIP lookups still work but skip the income-based factor.
4. Run the workflow once: *Actions → Update data and deploy → Run workflow*.

The site will be at `https://patmendus.com/Investing-Barometer/`.

## Run locally

```sh
python3 scripts/update.py          # optional: FRED_API_KEY=... python3 scripts/update.py
python3 scripts/update_zip.py --force
python3 -m unittest discover tests
python3 -m http.server 8000        # then open http://localhost:8000
```

## Data credits

FRED (Federal Reserve Bank of St. Louis); Yahoo Finance (index fund and crypto prices); Google News (headlines); Zillow Home Value Index and Zillow Observed Rent Index (Zillow Research);
US Census Bureau American Community Survey.

## License

MIT. See [LICENSE](LICENSE).
