# Do cointegrated sector pairs survive out of sample?

**No, not in this study.** Pairs chosen by cointegration with false-discovery control lost 2.0% in total over
ten years of out-of-sample trading, a Sharpe ratio of -0.23. About three in four portfolios of *randomly* chosen
pairs from the same sectors did at least as well.

The question, data, settings and pass criteria were [committed before the data was downloaded](PROTOCOL.md).
The study was run once on real data, with nothing tuned.

![Cumulative net return](equity.svg)

## Primary test

| Criterion | Needed | Result | Met? |
|---|---|---|---|
| 95% bootstrap interval for the Sharpe ratio | entirely above 0 | -0.82 to 0.49 | No |
| Sharpe ratio against random pairs | above 0.31 (95th percentile) | -0.23 | No |

The interval is wide. The data rules out a strong edge (Sharpe above about 0.5), not a small one.

## Results

| | FDR-selected (primary) | Raw p < 0.05 (secondary) |
|---|---|---|
| Sharpe ratio, net | -0.23 | -0.11 |
| 95% interval | -0.82 to 0.49 | -0.73 to 0.58 |
| Total return | -2.0% | -2.2% |
| Maximum drawdown | -4.6% | -6.8% |
| Trades | 88 | 542 |
| Sharpe with zero costs | -0.17 | 0.04 |
| Sharpe with doubled costs | -0.29 | -0.25 |
| Random pairs that did at least as well | 76% | 94% |

Returns are small in both directions because most capital sits idle in cash, which earns nothing here.

## Why it fails

**It is not mainly costs.** Even with free trading, the primary strategy loses money.

**The relationships do not last.** When a pair had p < 0.05 in one two-year window, it had p < 0.05 in the next
non-overlapping window 10.4% of the time (19 of 182). The rate for *all* pairs was 9.2%. Passing the test
today says almost nothing about passing it again.

**The test is weak where it matters.** On simulated pairs that really are cointegrated, using two years of data:

| Spread half-life | Found at p < 0.05 | Found at the strictest FDR step (p < 0.0036) |
|---|---|---|
| 5 days | 100% | 99% |
| 10 days | 95% | 69% |
| 20 days | 53% | 11% |
| 40 days | 16% | 2% |

So a two-year window finds fast-reverting pairs and misses most slow ones. With five years of data, detection of a
20-day half-life at the strictest step rises to 90%, but the relationship then has to stay stable for five years.

## Deviations and limits

- **Two tickers were dropped.** Yahoo returned no data for AVB and EQR, so REITs had six names instead of eight.
  They were not replaced, as the protocol requires. The cause was not investigated.
- **Survivorship bias** should favour the strategy, and it still failed.
- **Overlapping windows.** The 2,540 pair tests share data, so they are not independent. 230 (9.1%) had p < 0.05.
- **One configuration.** This says the platform's default rules do not work on these five sectors. It does not say
  no pairs strategy works.
- Yahoo revises adjusted prices, so a later download may give slightly different numbers.
  [`results.json`](results.json) records the SHA-256 of the data used.

## Checks on the study itself

- The platform's own walk-forward engine, which compounds and shares capital, gives a Sharpe ratio of -0.21. Its
  daily returns have a 0.99 correlation with the study's.
- The code was first run on simulated random walks (`--dry-run`), where it correctly reported "not supported".

## Reproduce

```
python studies/sector_pairs/run.py      # about 1 minute, downloads the data on first use
python studies/sector_pairs/chart.py
```
