"""Follow-up check, added after the main results were known: one 80:20 chronological split.

    python studies/sector_pairs/split_80_20.py    # about 40 seconds, same cached data as run.py
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from run import HERE, SECTORS, SEED, load, placebo, pooled, sector_window, sharpe_ratio, summary


def main() -> None:
    prices, meta = load(False)
    cut = int(len(prices) * 0.8)
    fit, ev = (prices.index[0], prices.index[cut - 1]), (prices.index[cut], prices.index[-1])
    jobs = [(s, 0, prices[[t for t in ts if t in prices]], fit, ev) for s, ts in SECTORS.items()]
    with ProcessPoolExecutor(len(jobs)) as ex:
        runs = list(ex.map(sector_window, jobs))
    dates, rng = prices.loc[ev[0]:].index, np.random.default_rng(SEED)
    ps = [p["p"] for r in runs for p in r["pairs"].values()]
    out = {"sha256": meta["sha256"], "train": [str(d.date()) for d in fit], "test": [str(d.date()) for d in ev],
           "test_sessions": len(dates), "tests": len(ps), "raw_05": sum(p < 0.05 for p in ps),
           "fdr_significant": sum(r["n_fdr"] for r in runs)}
    for arm in ("fdr", "raw"):
        picks = [r[arm] for r in runs]
        res = summary(pooled(runs, picks, dates), runs, picks, rng)
        sims = placebo(runs, picks, dates, rng)
        out[arm] = {"pairs": [p for ps_ in picks for p in ps_], **res,
                    "placebo_share_at_least_as_good": float((sims >= (res["sharpe"] or 0.0)).mean()),
                    "sharpe_zero_cost": sharpe_ratio(pooled(runs, picks, dates, 0.0))}
    text = json.dumps(out, indent=2)
    (HERE / "split_80_20.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
