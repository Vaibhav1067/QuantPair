# Forward paper trading

> **Status: stopped on 2026-12-29, before any forward session was recorded.** The log holds only the starting
> signals, so there is no forward result. The historical tests in the [sector study](../sector_pairs/REPORT.md)
> already answer the question. The code works and can be restarted by deleting `periods.json` and `log.csv`
> and running the script daily.

A public record of the strategy on data that did not exist when the pairs were chosen. No orders are sent and
no money is involved.

- **Universe and settings:** identical to the [sector study](../sector_pairs/PROTOCOL.md), which found no edge.
  The expectation is therefore a result near zero. This log tests that conclusion going forward.
- **Pairs:** chosen on the last 504 completed sessions and fixed for the next 126, then chosen again. They are
  written to [`periods.json`](periods.json). The first set was chosen on data through 2026-12-28.
- **Two arms:** `fdr` (primary) and `raw` (p < 0.05, for comparison).
- **Log:** [`log.csv`](log.csv) has one row per pair and session, and is append-only. A signal at one close is
  traded at the next close, after costs. Returns are fractions of one sector sleeve; the pooled return is their
  sum divided by five.
- **Missed days:** they are filled in on the next run and marked `on_time = False`. The commit time is the
  independent evidence of when a row was written.

Run once per US trading day, after 16:30 New York time (03:00 in India is safe all year):

```
python studies/paper_trading/run.py
```

Do not read anything into the results before roughly 126 sessions. Even then, a Sharpe ratio from six months
of data has a 95% interval of about plus or minus 2.8.
