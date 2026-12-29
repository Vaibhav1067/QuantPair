"""Update the forward paper-trading log. Run once per US trading day, after the close.

    python studies/paper_trading/run.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE.parent / "sector_pairs")]

from run import BT, DISC, SECTORS, STRAT, WF  # noqa: E402  (same universe and settings as the sector study)

from quantpair.backtesting.metrics import sharpe_ratio  # noqa: E402
from quantpair.data.market_data import fetch_prices  # noqa: E402
from quantpair.research.pair_selection import discover_pairs, select_pairs  # noqa: E402
from quantpair.research.paper import LOG_COLS, completed_sessions, new_rows  # noqa: E402

PERIODS, LOG = HERE / "periods.json", HERE / "log.csv"


def open_period(prices: pd.DataFrame, now: dt.datetime) -> dict:
    """Choose pairs on the last 504 completed sessions."""
    fit = (prices.index[-WF.train_days], prices.index[-1])
    pairs = []
    for sector, tickers in SECTORS.items():
        table = discover_pairs(prices[[t for t in tickers if t in prices]], DISC, *fit).table
        for arm in ("fdr", "raw"):
            pairs += [{"arm": arm, "sector": sector, "y": r.y, "x": r.x, "p": round(r.eg_pvalue, 5),
                       "half_life": round(r.half_life, 1)} for r in select_pairs(table, WF.top_k, arm).itertuples()]
    return {"fit": [str(d.date()) for d in fit], "chosen_at": now.astimezone(dt.UTC).isoformat(timespec="seconds"),
            "pairs": pairs}


def report(log: pd.DataFrame, sessions: int) -> None:
    for arm in ("fdr", "raw"):
        a = log[log["arm"] == arm]
        daily = a.groupby("session")["net_return"].sum() / len(SECTORS)
        s = sharpe_ratio(daily)
        print(f"{arm}: {a['pair'].nunique()} pairs, {int((a['event'].fillna('').str.startswith('enter')).sum())} entry "
              f"signals, net return {daily.sum():+.3%}, Sharpe {'too early' if s is None else f'{s:.2f}'}")
    print(f"{sessions} forward sessions; {int((~log['on_time'].astype(bool)).sum()) if len(log) else 0} late rows")


def main() -> None:
    now = dt.datetime.now(dt.UTC)
    start = (now - dt.timedelta(days=365 * 4)).date().isoformat()
    data = fetch_prices([t for ts in SECTORS.values() for t in ts], start)
    prices = completed_sessions(data.prices, now)
    if data.failed:
        print("no data for:", ", ".join(data.failed))
    periods = json.loads(PERIODS.read_text()) if PERIODS.exists() else []
    log = pd.read_csv(LOG) if LOG.exists() else pd.DataFrame(columns=LOG_COLS)

    if periods:
        rows = new_rows(prices, periods[-1], log, STRAT, BT, now, WF.test_days)
        log = pd.concat([log, rows], ignore_index=True) if len(log) else rows
    if not periods or len(prices.loc[periods[-1]["fit"][1]:]) > WF.test_days:
        periods.append(open_period(prices, now))
        rows = new_rows(prices, periods[-1], log.iloc[:0], STRAT, BT, now, WF.test_days)
        log = pd.concat([log, rows], ignore_index=True) if len(log) else rows
        PERIODS.write_text(json.dumps(periods, indent=2) + "\n", encoding="utf-8")
        print("new period, pairs fixed until", WF.test_days, "sessions after", periods[-1]["fit"][1])
    log.to_csv(LOG, index=False, float_format="%.8g", lineterminator="\n")
    print("data through", prices.index[-1].date())
    report(log, len(prices.loc[periods[0]["fit"][1]:]) - 1)


if __name__ == "__main__":
    main()
