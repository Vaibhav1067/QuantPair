# Study protocol: do cointegrated sector pairs survive out of sample?

Written and committed **before** the data for this study was downloaded. The git history is the
timestamp. Anything decided after seeing results is labelled as such in the report.

## Question
If pairs are chosen by a cointegration test with false-discovery control inside one sector, does trading
them over the next six months earn a positive return after costs?

## Data
Daily adjusted closes from Yahoo Finance, 2015-01-01 up to (not including) 2026-12-24. Five sector groups of
eight US-listed stocks, chosen by business similarity. None of the groups is a preset already examined in the README.

| Group | Tickers |
|---|---|
| Transport | UNP CSX NSC CP CNI JBHT ODFL LSTR |
| Semiconductors | TXN ADI MCHP NXPI QCOM AVGO INTC AMAT |
| Pharma | PFE MRK BMY LLY JNJ ABBV AMGN GILD |
| REITs | AVB EQR ESS UDR PSA EXR O NNN |
| Insurers | TRV CB ALL PGR AIG MET PRU AFL |

A ticker that fails to download is dropped and reported. It is not replaced.

## Method
The platform's default settings, with nothing tuned:
- Train on 504 sessions, trade the next 126, then roll forward by 126.
- Engle-Granger p-values with Benjamini-Hochberg at q = 0.10 within each sector and window, half-life of
  1 to 60 days, and at most 5 pairs per sector.
- Static OLS hedge, 60-day z-score, entry 2.0, exit 0.5, stop 4.0, 60-day maximum hold, one-day execution lag.
- Costs: 1 bp fee and 5 bp slippage per unit traded on each leg, plus 25 bp a year to borrow.
- Each pair gets 20% of its sector sleeve. The five sleeves are weighted equally and idle capital earns zero.

## Primary test
Annualised Sharpe ratio of the pooled daily net return. The strategy is **supported** only if both hold:
1. The 95% block-bootstrap interval (21-day blocks, 5,000 draws) lies entirely above zero.
2. The Sharpe ratio beats the 95th percentile of a placebo that trades the same number of randomly chosen
   pairs in the same sectors and windows (1,000 draws).

Otherwise it is **not supported**.

## Secondary measurements (descriptive, no pass or fail)
- The same strategy using raw p < 0.05 instead of FDR.
- Zero costs and doubled costs.
- Persistence: how often a pair with p < 0.05 in one training window also has p < 0.05 in the next
  non-overlapping one, against the base rate for all pairs.
- Power: how often the test detects truly cointegrated simulated pairs over 504 sessions, at half-lives of
  5, 10, 20 and 40 days.

## Known limits
- The groups contain companies that still trade today, so there is survivorship bias in the strategy's favour.
- The settings are the platform defaults, which were already seen on other universes.
