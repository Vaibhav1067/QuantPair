"""Run the pre-registered sector-pairs study (see PROTOCOL.md).

    python studies/sector_pairs/run.py            # real data, cached in data/ (gitignored)
    python studies/sector_pairs/run.py --dry-run  # simulated random walks, checks the code only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

# One BLAS thread per worker process; otherwise the workers fight over the same cores.
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from statsmodels.tsa.stattools import coint  # noqa: E402

from quantpair.backtesting.metrics import sharpe_ratio  # noqa: E402
from quantpair.config import BacktestConfig, DiscoveryConfig, StrategyConfig, WalkForwardConfig  # noqa: E402
from quantpair.data.market_data import fetch_prices  # noqa: E402
from quantpair.data.validation import clean_prices  # noqa: E402
from quantpair.research.pair_selection import discover_pairs, select_pairs  # noqa: E402
from quantpair.validation.walk_forward import _DISC_CACHE, _disc_key, run_pipeline, walk_forward  # noqa: E402

START, END = "2015-01-01", "2026-12-24"
SECTORS = {
    "Transport": "UNP CSX NSC CP CNI JBHT ODFL LSTR".split(),
    "Semiconductors": "TXN ADI MCHP NXPI QCOM AVGO INTC AMAT".split(),
    "Pharma": "PFE MRK BMY LLY JNJ ABBV AMGN GILD".split(),
    "REITs": "AVB EQR ESS UDR PSA EXR O NNN".split(),
    "Insurers": "TRV CB ALL PGR AIG MET PRU AFL".split(),
}
DISC, STRAT, BT, WF = DiscoveryConfig(), StrategyConfig(), BacktestConfig(), WalkForwardConfig()
BLOCK, N_BOOT, N_PLACEBO, SEED = 21, 5000, 1000, 20261229
HERE = Path(__file__).resolve().parent


def windows(dates: pd.DatetimeIndex) -> list[tuple]:
    """Same plan as quantpair.validation.walk_forward."""
    out, i = [], WF.train_days
    while i < len(dates) - 1:
        j = min(i + WF.test_days, len(dates))
        out.append(((dates[i - WF.train_days], dates[i - 1]), (dates[i], dates[j - 1])))
        i = j
    return out


def sector_window(args) -> dict:
    """Discover on the training window, then backtest every tested pair alone on the next window."""
    sector, k, prices, fit, ev = args
    warnings.simplefilter("ignore")
    d = discover_pairs(prices, DISC, *fit)
    pairs = {}
    for r in d.table[d.table["status"].eq("tested")].itertuples():
        b = run_pipeline(prices, list(prices.columns), fit, ev, DISC, STRAT, BT, discovery=d,
                         pairs=d.table[d.table["pair"].eq(r.pair)]).backtest
        pairs[r.pair] = {"p": r.eg_pvalue, "gross": b.pair_gross_pnl.iloc[:, 0] / BT.initial_capital,
                         "cost": b.pair_costs.iloc[:, 0] / BT.initial_capital,
                         "trades": len(b.trades)}
    return {"sector": sector, "k": k, "pairs": pairs, "discovery": d, "n_fdr": int(d.table["fdr_pass"].sum()),
            **{s: list(select_pairs(d.table, WF.top_k, s)["pair"]) for s in ("fdr", "raw")}}


def detection(args) -> dict:
    """Share of truly cointegrated simulated pairs found with p < .05 and at the strictest BH step."""
    half_life, n, seed = args
    warnings.simplefilter("ignore")
    rng, phi, ps = np.random.default_rng(seed), 0.5 ** (1 / half_life), []
    for _ in range(300):
        x, e = np.cumsum(rng.normal(size=n)), np.zeros(n)
        shocks = rng.normal(size=n)
        e[0] = shocks[0] / np.sqrt(1 - phi**2)
        for t in range(1, n):
            e[t] = phi * e[t - 1] + shocks[t]
        ps.append(coint(x + e, x, autolag="aic")[1])
    ps = np.array(ps)
    return {"half_life": half_life, "n": n, "raw_05": float((ps < 0.05).mean()),
            "bh_first_step": float((ps < DISC.fdr_q / 28).mean())}


def pooled(runs: list[dict], picks: list[list[str]], dates: pd.DatetimeIndex, cost_mult: float = 1.0) -> pd.Series:
    """Equal-weight mean of the sector sleeves; a sleeve's return is the sum of its pairs' returns."""
    total = pd.Series(0.0, index=dates)
    for r, names in zip(runs, picks):
        for name in names:
            p = r["pairs"][name]
            total = total.add(p["gross"] - cost_mult * p["cost"], fill_value=0.0)
    return total / len(SECTORS)


def bootstrap_sharpe(r: np.ndarray, rng) -> np.ndarray:
    """Circular block bootstrap of the annualised Sharpe ratio."""
    n, m = len(r), int(np.ceil(len(r) / BLOCK))
    starts = rng.integers(0, n, size=(N_BOOT, m))
    draws = r[(starts[:, :, None] + np.arange(BLOCK)) % n].reshape(N_BOOT, -1)[:, :n]
    sd = draws.std(axis=1, ddof=1)
    return np.where(sd > 1e-12, draws.mean(axis=1) / np.where(sd > 1e-12, sd, 1) * np.sqrt(252), 0.0)


def summary(r: pd.Series, runs, picks, rng) -> dict:
    boot, wealth = bootstrap_sharpe(r.to_numpy(), rng), (1 + r).cumprod()
    return {"sharpe": sharpe_ratio(r), "ci95": [float(q) for q in np.quantile(boot, [0.025, 0.975])],
            "total_return": float(wealth.iloc[-1] - 1), "ann_return": float(r.mean() * 252),
            "ann_vol": float(r.std() * np.sqrt(252)),
            "max_drawdown": float((wealth / wealth.cummax().clip(lower=1) - 1).min()),
            "pair_windows": sum(map(len, picks)), "sector_windows_traded": sum(bool(p) for p in picks),
            "trades": sum(r_["pairs"][p]["trades"] for r_, ps in zip(runs, picks) for p in ps)}


def placebo(runs, picks, dates, rng) -> np.ndarray:
    """Sharpe ratios from trading equally many random tested pairs in each sector and window."""
    pos, cols, index = {d: i for i, d in enumerate(dates)}, [], []
    for r in runs:
        index.append(range(len(cols), len(cols) + len(r["pairs"])))
        for p in r["pairs"].values():
            net = p["gross"] - p["cost"]
            cols.append((np.array([pos[d] for d in net.index]), net.to_numpy()))
    out = np.zeros(N_PLACEBO)
    for i in range(N_PLACEBO):
        total = np.zeros(len(dates))
        for ids, names in zip(index, picks):
            for c in rng.choice(ids, size=len(names), replace=False) if names else ():
                total[cols[c][0]] += cols[c][1]
        out[i] = sharpe_ratio(pd.Series(total)) or 0.0
    return out


def persistence(runs) -> dict:
    """P(p<.05 in the next non-overlapping training window | p<.05 now) against the base rate."""
    gap, p = WF.train_days // WF.test_days, {(r["sector"], r["k"]): r["pairs"] for r in runs}
    now_hit = both = nxt_hit = n = 0
    for (s, k), cur in p.items():
        nxt = p.get((s, k + gap), {})
        for name in cur.keys() & nxt.keys():
            a, b = cur[name]["p"] < 0.05, nxt[name]["p"] < 0.05
            n, now_hit, nxt_hit, both = n + 1, now_hit + a, nxt_hit + b, both + (a and b)
    return {"comparisons": n, "significant_now": now_hit, "still_significant": both,
            "repeat_rate": both / now_hit if now_hit else None, "base_rate": nxt_hit / n if n else None}


def load(dry_run: bool) -> tuple[pd.DataFrame, dict]:
    tickers = [t for ts in SECTORS.values() for t in ts]
    if dry_run:
        idx = pd.bdate_range("2021-01-04", periods=1300)
        steps = np.random.default_rng(1).normal(0, 0.015, (len(idx), len(tickers)))
        return pd.DataFrame(100 * np.exp(steps.cumsum(0)), idx, tickers), {"source": "simulated random walks"}
    cache = ROOT / "data" / "study_sector_pairs.csv"
    if not cache.exists():
        data = fetch_prices(tickers, START, END)
        data.prices.to_csv(cache)
        cache.with_suffix(".json").write_text(json.dumps({"retrieved_at": data.retrieved_at, "failed": data.failed}))
    raw = pd.read_csv(cache, index_col=0, parse_dates=True)
    prices, report = clean_prices(raw)
    issues = report.issues_frame()
    return prices, {"source": "yfinance", **json.loads(cache.with_suffix(".json").read_text()),
                    "sha256": hashlib.sha256(cache.read_bytes()).hexdigest(),
                    "quality_issues": issues.astype(str).to_dict("records")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    dry = ap.parse_args().dry_run
    prices, meta = load(dry)
    t0 = time.perf_counter()
    groups = {s: [t for t in ts if t in prices.columns] for s, ts in SECTORS.items()}
    plan = windows(prices.index)
    jobs = [(s, k, prices[ts], fit, ev) for s, ts in groups.items() for k, (fit, ev) in enumerate(plan)]
    sims = [(h, n, SEED + i) for i, (h, n) in enumerate((h, n) for n in (504, 1260) for h in (5, 10, 20, 40))]
    with ProcessPoolExecutor(min(8, max(1, (os.cpu_count() or 2) - 1))) as ex:
        power = ex.map(detection, sims)
        runs = list(ex.map(sector_window, jobs))
        power = list(power)
    print(f"discovery, backtests and power: {time.perf_counter() - t0:.0f}s", file=sys.stderr)
    dates = prices.index[WF.train_days:]
    rng = np.random.default_rng(SEED)
    out: dict = {"data": {**meta, "start": str(prices.index[0].date()), "end": str(prices.index[-1].date()),
                          "tickers": groups, "windows": len(plan)}}
    curves = {}
    for arm in ("fdr", "raw"):
        picks = [r[arm] for r in runs]
        r = pooled(runs, picks, dates)
        curves[arm] = r
        plac = placebo(runs, picks, dates, rng)
        res = summary(r, runs, picks, rng)
        res["placebo"] = {"median": float(np.median(plac)), "p95": float(np.quantile(plac, 0.95)),
                          "share_at_least_as_good": float((plac >= (res["sharpe"] or 0.0)).mean())}
        res["sharpe_by_cost"] = {str(m): sharpe_ratio(pooled(runs, picks, dates, m)) for m in (0.0, 1.0, 2.0)}
        res["by_sector"] = {s: {"pair_windows": sum(len(q[arm]) for q in runs if q["sector"] == s),
                                "return": float(sum((q["pairs"][p]["gross"] - q["pairs"][p]["cost"]).sum()
                                                    for q in runs if q["sector"] == s for p in q[arm]))}
                            for s in SECTORS}
        out[arm] = res
    f = out["fdr"]
    out["supported"] = bool(f["ci95"][0] > 0 and (f["sharpe"] or 0.0) > f["placebo"]["p95"])
    ps = np.array([p["p"] for r in runs for p in r["pairs"].values()])
    out["discovery"] = {"tests": len(ps), "raw_05": int((ps < 0.05).sum()), "fdr": sum(r["n_fdr"] for r in runs)}
    out["persistence"], out["power"] = persistence(runs), power
    # Cross-check: the platform's own walk-forward (compounding, shared capital) on every sector.
    # Its discovery step would repeat the work above exactly, so hand it those tables.
    for (_, _, px, fit, _), r in zip(jobs, runs):
        _DISC_CACHE[_disc_key(px.loc[fit[0]:fit[1]], DISC)] = r["discovery"]
    engine = sum(walk_forward(prices, ts, DISC, STRAT, BT, WF).returns for ts in groups.values()) / len(groups)
    out["engine_check"] = {"sharpe": sharpe_ratio(engine), "corr_with_study": float(engine.corr(curves["fdr"]))}
    print(f"total: {time.perf_counter() - t0:.0f}s", file=sys.stderr)
    text = json.dumps(out, indent=2)
    if not dry:
        (HERE / "results.json").write_text(text + "\n", encoding="utf-8")
        pd.DataFrame(curves).round(8).to_csv(HERE / "daily_returns.csv", index_label="date")
    print(text)


if __name__ == "__main__":
    main()
