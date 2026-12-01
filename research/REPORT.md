# Can following the barometer beat SPY and QQQ?

Research behind the "Beat-the-index plans" on the site. Short answer: **not in every period, and not without
taking some extra risk in calm markets.** What the new rules do reliably is cut the worst losses by half or more
and come out ahead over full market cycles. Most of that edge comes from long bear markets (2000-02, 2008). In the
2010-2026 bull market both plans trailed their own index (S&P plan vs. SPY, Nasdaq plan vs. QQQ) by 1-2 points a year.

## Method

- **Real ETFs.** Daily dividend-adjusted closes from Yahoo Finance. Each category maps to one index ETF (SPY, QQQ,
  EFA, EEM, IEF, TLT, TIP, LQD, HYG, VNQ, GLD, DBC, BIL). Before an ETF existed, its record is extended with the
  matching Vanguard index mutual fund (SPY←VFINX, IEF←VFITX, TLT←VUSTX, HYG←VWEHX, VNQ←VGSIX, EEM←VEIEX,
  EFA←VTMGX, TIP←VIPSX, LQD←VWESX) or the index plus dividends (QQQ←Nasdaq-100 + 0.8%/yr). Overlap checks: monthly
  return correlations 0.91-0.999, annual return gaps under 0.7 points. 2x funds (SSO, QLD) are simulated as 2x the
  daily return minus T-bill borrowing on the extra 1x and a 0.9% fee (the live site uses the real funds after 2006).
- **No look-ahead.** Signals use only data available at the signal-day close. Monthly macro data is shifted to its
  release date (unemployment +40 days, weekly data +6-7 days, daily +1 day). Trades execute at the **next** day's
  close, and the new weights first earn the following day's return.
- **Costs.** 0.05% of the amount traded on every trade (also shown at 0.20%). Weights drift between rebalances.
- **Test window.** January 1997 to November 2026: three bear markets (2000-02, 2008, 2022), the 2020 crash, and two
  long bull runs.
- **Metrics.** CAGR, volatility, Sharpe (excess over T-bills), worst drawdown, and the share of rolling 5-year
  windows in which the strategy beat each benchmark ("consistently better" in numbers).

## What we tried (about 40 variants)

`run_all.py`, `explore_*.py` and `walkforward.py` reproduce everything. In brief:

| Family | Idea | Result |
|---|---|---|
| Current app rule | 5 stock factors tilt a stock/bond/cash mix 15% per point | Better Sharpe than SPY, lower return; Sell signals since 2010 were followed by *above-average* months |
| 200-day trend | Hold SPY/QQQ above the 200-day average, else bonds | Halves drawdowns; lagged SPY by ~4 pts/yr since 2010 (whipsaws) |
| 12-month momentum | Hold stocks while they beat T-bills | Similar to trend, slightly worse |
| Barometer-style votes | Out after 2+ of trend, momentum, VIX>30, credit, recession | Worse than trend alone in 2020-26 |
| Dual momentum | Best of SPY/QQQ/EFA/EEM, else bonds | High return, -47% drawdown, very path-dependent |
| GTAA rotation | Top 3-5 of 12 category ETFs by momentum | Best Sharpe (0.83) but 5%/yr in 2010-19 |
| Volatility targeting alone | Scale SPY by target/realized vol | No better than buy-and-hold |
| **Growth-trend timing** | Out only if trend broken **and** economy weakening | Fewest whipsaws; the best unlevered base |
| **+ volatility sizing** | While in, hold long-run vol / last month's vol, capped | Adds return in calm uptrends; chosen |
| Daily or weekly checks | Same rules, checked more often | Worse: 3-4x the trading, more whipsaws |
| Walk-forward picking | Each January pick last 5 years' best rule | Chasing by Sharpe: 9.3%/yr (worse than SPY). Picking by return just ends up in leverage |

The walk-forward result matters: choosing whichever rule looked best recently did **not** work. That is why the
final rules use fixed, published settings instead of the best-looking backtest.

## The rules that went into the app

1. **Gate** (Growth-Trend Timing, Philosophical Economics, 2016): out of stocks only when the S&P 500 is below its
   200-day average **and** the economy is weakening: unemployment above its 12-month average, or the Baa corporate
   bond spread (FRED `BAA10Y`, history back to 1986) above its 1-year average.
2. **Size** (Moreira & Muir, *Volatility-Managed Portfolios*, 2017): while in, hold `long-run volatility / last
   month's volatility` of the index, capped at 1.5x. Above 1x, the extra comes from the 2x fund (at most 50% of the
   portfolio in SSO or QLD); below 1x, the rest sits in T-bills. Long-run volatility is the index's own trailing
   10 years, so there is no tuned target.
3. **Out of stocks:** IEF while Treasuries are above their own 200-day average, else BIL.
4. Monthly: decide on the last trading day, trade the next day.

None of the numbers above were tuned. Nearby choices give similar results (S&P plan at 12.6%/yr: cap 1.25x 11.9%/yr; with a fixed 18% volatility
target, 150- or 250-day trend 12.2-12.7%/yr and an unemployment-only or credit-only economy test 11.9-12.3%/yr).

## Results, Jan 1997 - Nov 2026, after 0.05% trading costs

| Strategy | CAGR | CAGR at 0.20% costs | Volatility | Sharpe | Worst drawdown | Turnover/yr | Beat SPY (5y windows) | Beat QQQ (5y windows) | 1997-2002 | 2003-09 | 2010-19 | 2020-26 | Dec 2016+ |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SPY buy & hold | 9.8% | 9.8% | 19.4% | 0.54 | -55% | 0.0 | – | 19% | 4.3% | 4.9% | 13.3% | 14.2% | 14.7% |
| QQQ buy & hold | 13.1% | 13.1% | 27.2% | 0.53 | -83% | 0.0 | 81% | – | 3.3% | 9.2% | 17.7% | 18.5% | 20.0% |
| Current app rule (aggressive) | 10.3% | 10.1% | 14.4% | 0.69 | -28% | 1.2 | 45% | 36% | 7.8% | 9.4% | 11.5% | 11.2% | 11.7% |
| Classic 200-day trend, SPY | 10.7% | 10.3% | 13.5% | 0.76 | -27% | 2.6 | 46% | 44% | 13.3% | 12.5% | 9.0% | 9.2% | 8.9% |
| S&P plan, no leverage | 10.7% | 10.3% | 12.4% | 0.83 | -20% | 2.6 | 46% | 44% | 12.3% | 12.1% | 9.1% | 10.0% | 9.5% |
| **S&P plan (up to 1.5x)** | **12.6%** | 12.0% | 16.6% | 0.77 | **-25%** | 3.6 | **69%** | 46% | 11.2% | 14.5% | 11.9% | 12.6% | 12.7% |
| Nasdaq plan, no leverage | 15.0% | 14.5% | 16.9% | 0.84 | -24% | 2.7 | 80% | 45% | 19.6% | 14.6% | 13.2% | 13.7% | 14.2% |
| **Nasdaq plan (up to 1.5x)** | **18.2%** | 17.6% | 21.6% | **0.85** | **-30%** | 3.6 | **97%** | **73%** | 20.4% | 19.1% | 16.9% | 17.0% | 18.5% |

"Dec 2016+" starts after Growth-Trend Timing was published, so it is the closest thing to a true out-of-sample test.

## Plain reading

- **Versus SPY:** the S&P plan beat SPY by 2.8 points a year over the whole period with less than half the worst
  loss, and won 69% of 5-year windows. But in 2010-2026 it **trailed** SPY by 1.5-2 points a year. Without the 2x
  fund it trailed by about 4 points.
- **Versus QQQ:** the Nasdaq plan beat QQQ by 5 points a year with a -30% worst loss instead of -83%, and won 73% of
  5-year windows. Since 2010 it trailed QQQ by 1-1.5 points a year, with much smaller drops.
- **Where the edge comes from:** avoiding most of 2000-02 and 2008. In the last 16 years there was no long bear
  market, and every timing rule we tried gave back some return around sharp drops that recovered quickly (late 2018,
  2020, 2025): the rules sold near the bottom and bought back higher.
- **Leverage is doing real work.** Above 100% exposure is what lets the plans keep up in bull markets. It is used
  only in calm uptrends and never above 1.5x, but it is still risk: a sudden crash from a calm market (like
  February 2020) hits harder. The unlevered versions are shown next to the levered ones on the site.
- **The category signals other than stocks** were checked the same way (next-month ETF return after each Buy, Hold,
  Sell since 2010). Treasury, TIPS and commodity Sells were followed by weak months (useful). International and gold
  Sells were followed by *strong* months, so those signals currently add nothing. That table is live on the site
  under "Funds used" and updates daily.

## Caveats

- Taxes are ignored. Monthly switching suits tax-advantaged accounts.
- Pre-ETF history uses mutual funds and index data; 2x funds before 2006 are simulated.
- FRED data is today's revised data, not what was first published. Unemployment revisions are small; the credit
  spread is market data and isn't revised.
- About 40 variants were tried. The chosen rules weren't the in-sample best (a 25% volatility target on QQQ scored
  higher), and they use published settings, but some selection bias remains. Expect future results to be weaker
  than the backtest.

## Reproduce

```sh
# Download raw data (Yahoo Finance + FRED) into research/raw (needs internet; FRED_API_KEY optional)
python3 research/fetch_raw.py research/raw
cd research
python3 run_all.py        # first comparison of all strategy families
python3 walkforward.py    # walk-forward rule selection
python3 final.py          # the table above
# The site's own build reproduces the plan numbers without pandas:
python3 scripts/update.py --prices research/raw --out /tmp/out
```
