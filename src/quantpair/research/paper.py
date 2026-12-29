"""Forward paper trading: freeze pairs today, then log signals on sessions nobody has seen yet.

Discipline
* Pairs are chosen on a fit window that ends at the last completed session, and are written to disk
  before the first forward session exists.
* The log is append-only. Data revisions never rewrite an earlier row.
* Every row stores when it was written. ``on_time`` is True only if that was before the next session's
  close, so sessions back-filled after a missed run stay visible.
* No orders are sent anywhere.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd

from quantpair.backtesting.engine import run_backtest
from quantpair.config import BacktestConfig, StrategyConfig
from quantpair.strategy.pairs_strategy import build_pair_signals

NEW_YORK = ZoneInfo("America/New_York")
SETTLED = dt.time(16, 30)  # daily bars are treated as final half an hour after the regular close
LOG_COLS = ["session", "arm", "sector", "pair", "z", "position", "event", "beta", "gross_return", "cost",
            "net_return", "on_time", "logged_at"]


def completed_sessions(prices: pd.DataFrame, now: dt.datetime, min_coverage: float = 0.9) -> pd.DataFrame:
    """Drop today's still-moving bar and a trailing bar that most tickers have not reported yet."""
    ny = now.astimezone(NEW_YORK)
    last = ny.date() if ny.time() >= SETTLED else ny.date() - dt.timedelta(days=1)
    out = prices.loc[:pd.Timestamp(last)]
    while len(out) and out.iloc[-1].notna().mean() < min_coverage:
        out = out.iloc[:-1]
    return out


def is_on_time(session: pd.Timestamp, now: dt.datetime) -> bool:
    """Written before the next weekday's close, i.e. before the signal could have been acted on."""
    nxt = (pd.Timestamp(session) + pd.offsets.BDay(1)).date()
    return now.astimezone(NEW_YORK) < dt.datetime.combine(nxt, dt.time(16, 0), NEW_YORK)


def pair_rows(prices: pd.DataFrame, y: str, x: str, fit: tuple, strat: StrategyConfig, bt: BacktestConfig,
              final: bool = False) -> pd.DataFrame:
    """Signal and return for each session from the end of the fit window onwards.

    The signal at the fit window's last close uses only data known then and is executed one session
    later, so the first session that can earn a return is entirely out of sample.
    """
    window = (pd.Timestamp(fit[1]), prices.index[-1])
    sig = build_pair_signals(prices, y, x, strat, fit, window)
    rows = sig.frame[["z", "position", "event", "beta"]].copy()
    rows[["gross_return", "cost"]] = 0.0
    if len(prices.loc[window[0]:]) >= 2:
        bt = BacktestConfig(**{**bt.__dict__, "close_at_end": final})
        r = run_backtest(prices, [sig], bt, *window)
        rows["gross_return"] = r.pair_gross_pnl.iloc[:, 0] / bt.initial_capital
        rows["cost"] = r.pair_costs.iloc[:, 0] / bt.initial_capital
    rows["net_return"] = rows["gross_return"] - rows["cost"]
    return rows


def new_rows(prices: pd.DataFrame, period: dict, log: pd.DataFrame, strat: StrategyConfig, bt: BacktestConfig,
             now: dt.datetime, test_days: int) -> pd.DataFrame:
    """Rows for sessions of this period that are not in the log yet."""
    fit = tuple(pd.Timestamp(d) for d in period["fit"])
    dates = prices.loc[fit[1]:].index[: test_days + 1]  # fit end (signal only) + test_days sessions
    done = len(dates) == test_days + 1
    px = prices.loc[:dates[-1]]
    seen = set(zip(pd.to_datetime(log["session"]), log["arm"], log["pair"])) if len(log) else set()
    out = []
    for p in period["pairs"]:
        name = f"{p['y']}/{p['x']}"
        for session, r in pair_rows(px, p["y"], p["x"], fit, strat, bt, final=done).iterrows():
            if (session, p["arm"], name) in seen:
                continue
            out.append({"session": session.date().isoformat(), "arm": p["arm"], "sector": p["sector"], "pair": name,
                        **r.to_dict(), "on_time": is_on_time(session, now),
                        "logged_at": now.astimezone(dt.UTC).isoformat(timespec="seconds")})
    return pd.DataFrame(out, columns=LOG_COLS)
