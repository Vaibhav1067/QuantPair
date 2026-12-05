"""Synthetic demo dataset: offline, deterministic, with known answers.

Used by the end-to-end tests and for trying the app without network or keys.
Ground truth: SYN1/SYN2 and SYN3/SYN4 are cointegrated, SYN5/SYN6 is cointegrated
until a level break halfway through, SYN7 and SYN8 are independent random walks.
SPY is a synthetic market index, not real S&P 500 data.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from quantpair.data.market_data import PriceData

DEMO_TICKERS = ["SYN1", "SYN2", "SYN3", "SYN4", "SYN5", "SYN6", "SYN7", "SYN8"]


def _ar1(rng, n: int, phi: float, sd: float) -> np.ndarray:
    e = np.zeros(n)
    for t in range(1, n):
        e[t] = phi * e[t - 1] + rng.normal(0, sd)
    return e


def demo_prices(n: int = 2600, seed: int = 7, start: str = "2015-01-02") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    market = np.cumsum(rng.normal(0.0003, 0.011, n))

    def walk(level: float, beta: float) -> np.ndarray:  # stock = market exposure + own noise
        return level * np.exp(beta * market + np.cumsum(rng.normal(0, 0.012, n)))

    x1, x3, x5 = walk(60, 0.9), walk(40, 1.0), walk(80, 0.8)
    brk = np.where(np.arange(n) < n // 2, 0.0, 12.0)
    px = {
        "SYN2": x1, "SYN1": 15 + 1.3 * x1 + _ar1(rng, n, 0.93, 0.9),
        "SYN4": x3, "SYN3": 5 + 0.8 * x3 + _ar1(rng, n, 0.96, 0.5),
        "SYN6": x5, "SYN5": 20 + 1.1 * x5 + _ar1(rng, n, 0.94, 1.0) + brk,
        "SYN7": walk(30, 1.1), "SYN8": walk(120, 0.7),
        "SPY": 200 * np.exp(market),
    }
    out = pd.DataFrame(px, index=idx)[DEMO_TICKERS + ["SPY"]]
    return out.clip(lower=1.0)


def demo_price_data() -> PriceData:
    p = demo_prices()
    return PriceData(p, "demo (synthetic)", dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                     list(p.columns), [], is_snapshot=True)
