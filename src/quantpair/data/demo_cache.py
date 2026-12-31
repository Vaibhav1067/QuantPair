"""Stored pair-test results for the demo data at default settings.

The demo prices are deterministic and discovery is the slow step, so small public servers read these
tables instead of recomputing them. Any other setting misses the cache and is computed normally.

Rebuild after changing discovery or the demo data:  python -m quantpair.data.demo_cache
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quantpair.config import DiscoveryConfig, ExperimentConfig, WalkForwardConfig
from quantpair.data.demo import DEMO_TICKERS, demo_prices
from quantpair.research.pair_selection import DiscoveryResult, discover_pairs
from quantpair.validation.walk_forward import _DISC_CACHE, _disc_key, chronological_split

FILE = Path(__file__).with_name("demo_discovery.json.gz")


def default_windows(index: pd.DatetimeIndex) -> list[tuple]:
    """Fit windows used by the default walk-forward and the train / validation / test splits."""
    wf, cfg = WalkForwardConfig(), ExperimentConfig()
    out = [(index[i - wf.train_days], index[i - 1]) for i in range(wf.train_days, len(index) - 1, wf.test_days)]
    sp = chronological_split(index, cfg.train_frac, cfg.val_frac)
    return [*out, sp["train"], (sp["train"][0], sp["validation"][1])]


def warm(prices: pd.DataFrame) -> int:
    """Put the stored results into the discovery cache; returns how many were added."""
    if not FILE.exists():
        return 0
    px, disc = prices[list(DEMO_TICKERS)], DiscoveryConfig()
    stored = json.loads(gzip.decompress(FILE.read_bytes()))
    for r in stored:
        table = pd.DataFrame(r["table"]["data"], columns=r["table"]["columns"])
        res = DiscoveryResult(table, tuple(r["window"]), r["tickers"], r["excluded"], r["n_pairs"], r["n_tested"])
        _DISC_CACHE[_disc_key(px.loc[r["window"][0]:r["window"][1]], disc)] = res
    return len(stored)


def build() -> None:
    px, out = demo_prices()[list(DEMO_TICKERS)], []
    for start, end in default_windows(px.index):
        d = discover_pairs(px.loc[start:end], DiscoveryConfig())
        t = d.table.to_dict("split")
        out.append({"window": d.window, "tickers": d.tickers, "excluded": d.excluded, "n_pairs": len(d.table),
                    "n_tested": d.n_tested, "table": {"columns": t["columns"], "data": t["data"]}})
    text = json.dumps(out, default=lambda v: v.item() if isinstance(v, np.generic) else str(v))
    FILE.write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    print(f"{len(out)} windows, {FILE.stat().st_size // 1024} KB")


if __name__ == "__main__":
    build()
