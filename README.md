# Investing Barometer

<!-- site-screenshot: docs/screenshot.jpg -->
![Screenshot of Investing Barometer](docs/screenshot.jpg)

<!-- site-summary:start -->
<!-- This section is this project's card on https://patmendus.com and is copied there daily.
     Keep it true of what's on main: one plain-text summary line (max 160 characters), then 1-6 short bullets.
     See CLAUDE.md ("Site summary"). -->
A daily, rules-based Buy, Hold or Sell read on 12 investment categories, built from Federal Reserve data and measured with real ETFs.

- Scores US and international stocks, Treasuries, TIPS, corporate and high-yield bonds, REITs, commodities, gold, cash, Bitcoin and housing.
- Two monthly S&P 500 and Nasdaq plans built from index ETFs, backtested since 1997 with trading costs against buying and holding SPY or QQQ.
- Lists the index fund used for each category and checks how each fund did after past Buy, Hold and Sell signals.
- Suggested allocations for conservative, moderate and aggressive risk profiles that shift with the signals.
- Look up any US ZIP code for local home values, rents, income and a buy-or-rent read, and find nearby ZIPs that score Buy.
- Borrowing guidance for common loan types, plus a refinance check against your own mortgage rate.
<!-- site-summary:end -->

**Live site:** https://patmendus.com/Investing-Barometer/

Data refreshes every day from [FRED](https://fred.stlouisfed.org/) (St. Louis Fed), with weekly ZIP-level data from
Zillow and the US Census. Everything runs as a static page on GitHub Pages, with no server and no build step.

> **Not financial advice.** This is an educational project built on a few transparent rules. It does not know your
> situation. Consult a licensed professional before investing.

## How it works

1. `.github/workflows/update.yml` runs every day at 14:30 UTC (and on every push to `main`, or by hand).
2. `scripts/update.py` downloads about 30 series from [FRED](https://fred.stlouisfed.org/) (St. Louis Fed),
   scores each category, and writes `data/latest.json`, `data/history.json` and `data/backtest.json`. It then runs
   `scripts/plans.py`, which downloads dividend-adjusted daily prices for about 25 ETFs and index funds from Yahoo
   Finance, backtests the beat-the-index plans and checks each category's signals against its fund
   (`data/plans.json`). If Yahoo is unavailable, yesterday's `plans.json` stays.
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
| US stocks | Trend: S&P 500 above/below its 200-day average. Economy: unemployment or the Baa credit spread above its 1-year average (only a broken trend plus a weakening economy scores Sell). Volatility: last month's volatility well below the long-run level in an uptrend scores Buy |
| International stocks | Dollar 6-month trend, Nikkei 225 vs. 200-day average, 1-year Nikkei vs. S&P 500 |
| Treasury bonds | 10-year yield vs. 5-year average, 10-year TIPS real yield, Fed funds direction, bond trend (yield vs. 12-month average), CPI inflation |
| TIPS | Real yield level, breakeven vs. actual inflation, breakeven level |
| Corporate bonds | Investment-grade spread, Treasury yield vs. 5-year average, recession risk (unemployment rise, inverted curve) |
| High-yield bonds | High-yield spread level, 3-month spread change, recession risk |
| REITs | 10-year yield 6-month change, Fed funds direction, credit stress |
| Commodities | Oil vs. 200-day average, commodity PPI trend, inflation, dollar trend |
| Gold | Real-yield direction, dollar trend, gold import price momentum |
| Cash | T-bill yield minus inflation, yield curve, Fed funds direction |
| Bitcoin (speculative) | Trend vs. 200-day average, 1-year momentum, Fed funds direction |
| Housing (buyer's view) | Payment-to-income on the median home, mortgage rate vs. 10-year average, Case-Shiller YoY, months' supply |
| ZIP code housing | Local payment-to-income, price-to-rent, local 1-year price change, mortgage rate vs. 10-year average |
| Nearby Buy search | When a ZIP scores Sell (or on request), scores every ZIP within 50, then 150, then 400 miles and lists the nearest Buys with the cash a sell-here, buy-there move would free up after ~8% costs |
| Borrowing | Each loan rate vs. a ~10% long-run stock return, plus a refinance check against your own mortgage rate |

Risk profiles start from fixed baseline weights (see `PROFILES` in `scripts/update.py`). Each net factor point in a
category's score moves its slice by 15% (clamped to 25%–175% of baseline). Bonds, TIPS, corporate bonds and cash then
absorb whatever the growth slices give up, so a risk-off signal really moves money out of stocks.

### Beat-the-index plans and funds used

Two all-stock plans, one judged against SPY (using SPY, SSO, IEF, BIL) and one against QQQ (QQQ, QLD, IEF, BIL).
They leave stocks only when the S&P 500 is below its 200-day average and the economy is weakening, and otherwise hold
long-run volatility / last month's volatility worth of the index, up to 1.5x through the 2x fund. They decide on the
last trading day of each month and trade the next day, paying 0.05% per trade. Since 1997 the S&P plan returned
12.6% a year vs. 9.8% for SPY (worst drop -25% vs. -55%) and the Nasdaq plan 18.2% vs. 13.1% for QQQ (-30% vs. -83%),
but since 2010 both trailed their index by 1-2 points a year. The full research, including the ~40 variants that
didn't make it, is in [`research/REPORT.md`](research/REPORT.md).

| Category | Fund | Category | Fund |
| --- | --- | --- | --- |
| US stocks | SPY, QQQ | REITs | VNQ |
| International stocks | EFA | Commodities | DBC |
| Treasury bonds | IEF | Gold | GLD |
| TIPS | TIP | Cash | BIL |
| Corporate bonds | LQD | Bitcoin | IBIT |
| High-yield bonds | HYG | Plans (2x) | SSO, QLD |

### Risk-profile backtest

The backtest rebalances a stocks/Treasuries/cash core mix monthly using only data published by each month-end, over
two periods: the S&P 500 for the ~10 years FRED carries, and the Nasdaq Composite since 1991 as an out-of-sample
check. The stock rules use published settings rather than parameters fitted to this data. Each change to the mix
pays 0.05% of the amount traded. No taxes.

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

FRED (Federal Reserve Bank of St. Louis); Yahoo Finance (ETF and index fund prices); Zillow Home Value Index and Zillow Observed Rent Index (Zillow Research);
US Census Bureau American Community Survey.

## License

MIT. See [LICENSE](LICENSE).
