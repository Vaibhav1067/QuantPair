"""Checks on the statistics used by studies/sector_pairs (no network, simulated inputs)."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "sector_study", Path(__file__).resolve().parents[1] / "studies" / "sector_pairs" / "run.py")
study = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(study)


def _run(dates, **nets):
    zero = pd.Series(0.0, index=dates)
    return {"sector": "A", "k": 0, "pairs": {n: {"p": 0.01, "gross": zero + v, "cost": zero + 0.001, "trades": 1}
                                             for n, v in nets.items()}}


def test_windows_train_strictly_before_test_and_cover_every_session():
    dates = pd.bdate_range("2015-01-01", periods=1000)
    plan = study.windows(dates)
    assert all(fit[1] < ev[0] for fit, ev in plan)
    covered = [d for _, ev in plan for d in dates[(dates >= ev[0]) & (dates <= ev[1])]]
    assert covered == list(dates[504:])


def test_pooled_return_charges_costs_and_only_uses_picked_pairs():
    dates = pd.bdate_range("2020-01-01", periods=5)
    r = _run(dates, good=0.01, ignored=0.5)
    got = study.pooled([r], [["good"]], dates, cost_mult=2.0)
    assert np.allclose(got, (0.01 - 0.002) / len(study.SECTORS))


def test_bootstrap_interval_separates_edge_from_noise():
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 0.01, 2000)
    noise -= noise.mean()
    lo, hi = np.quantile(study.bootstrap_sharpe(noise, rng), [0.025, 0.975])
    assert lo < 0 < hi
    assert np.quantile(study.bootstrap_sharpe(noise + 0.002, rng), 0.025) > 0


def test_placebo_matches_strategy_when_all_pairs_are_picked():
    dates = pd.bdate_range("2020-01-01", periods=60)
    r = _run(dates, a=np.random.default_rng(1).normal(0, 0.01, 60), b=np.random.default_rng(2).normal(0, 0.01, 60))
    picks = [["a", "b"]]
    actual = study.sharpe_ratio(study.pooled([r], picks, dates))
    assert np.allclose(study.placebo([r], picks, dates, np.random.default_rng(3)), actual)
