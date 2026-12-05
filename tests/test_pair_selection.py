import numpy as np
from statsmodels.stats.multitest import multipletests

from quantpair.config import DiscoveryConfig
from quantpair.research.pair_selection import benjamini_hochberg, candidate_pairs, discover_pairs, select_pairs


def test_bh_matches_statsmodels():
    p = np.array([0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216])
    adj, rej = benjamini_hochberg(p, 0.05)
    rej_sm, adj_sm, *_ = multipletests(p, 0.05, method="fdr_bh")
    assert np.allclose(adj, adj_sm) and (rej == rej_sm).all()
    adj2, rej2 = benjamini_hochberg([0.01, np.nan], 0.05)
    assert np.isnan(adj2[1]) and not rej2[1] and np.isclose(adj2[0], 0.01)


def test_candidate_pairs_unique():
    pairs = candidate_pairs(["A", "B", "C", "D", "A"])
    assert len(pairs) == 6 and len({frozenset(p) for p in pairs}) == 6


def test_discovery_detects_cointegrated_pair(prices):
    res = discover_pairs(prices, DiscoveryConfig(min_obs=200))
    t = res.table.set_index("pair")
    assert res.n_tested == 3
    assert t.loc["Y/X", "eg_pvalue"] < 0.01 and t.loc["Y/X", "eligible"]
    assert abs(t.loc["Y/X", "beta"] - 1.5) < 0.1
    assert select_pairs(res.table, 5)["pair"].tolist()[0] == "Y/X"


def test_discovery_uses_window_only(prices):
    cfg = DiscoveryConfig(min_obs=200)
    end = prices.index[399]
    a = discover_pairs(prices, cfg, end=end)
    altered = prices.copy()
    altered.iloc[400:] *= 3
    b = discover_pairs(altered, cfg, end=end)
    assert a.table.equals(b.table)
    assert a.window[1] == str(end.date()) and (a.table["discovery_end"] == str(end.date())).all()
    assert (a.table["n_obs"] == 400).all()


def test_johansen_agrees_on_cointegrated_pair(prices):
    t = discover_pairs(prices, DiscoveryConfig(min_obs=200)).table.set_index("pair")
    assert t.loc["Y/X", "johansen_pass"] and t.loc["Y/X", "break_pvalue"] > 0.05
    strict = discover_pairs(prices, DiscoveryConfig(min_obs=200, require_johansen=True, min_break_p=0.05))
    assert strict.table.set_index("pair").loc["Y/X", "eligible"]


def test_cusum_flags_structural_break():
    import pandas as pd

    from quantpair.research.pair_selection import cusum_break_pvalue

    rng = np.random.default_rng(0)
    n = 750
    x = 50 + np.cumsum(rng.normal(0, 1, n))
    e = np.zeros(n)
    for t in range(1, n):
        e[t] = 0.8 * e[t - 1] + rng.normal()
    y = 10 + 1.2 * x + e + np.where(np.arange(n) < n // 2, 0.0, 3.0)  # spread level shifts mid-sample
    px = pd.DataFrame({"Y": y, "X": x}, index=pd.bdate_range("2020-01-01", periods=n))
    row = discover_pairs(px, DiscoveryConfig(min_obs=200, min_break_p=0.05)).table.iloc[0]
    assert row["eg_pvalue"] < 0.05  # Engle-Granger alone would accept it
    assert row["break_pvalue"] < 0.05 and not row["eligible"]
    # size under the null: stationary AR(1) spreads are rarely flagged
    null = []
    for s in range(100):
        g, z = np.random.default_rng(100 + s), np.zeros(500)
        for t in range(1, 500):
            z[t] = 0.9 * z[t - 1] + g.normal()
        null.append(cusum_break_pvalue(z) < 0.05)
    assert np.mean(null) <= 0.08


def test_johansen_size_on_independent_random_walks():
    import pandas as pd

    hits = 0
    for s in range(60):
        g = np.random.default_rng(500 + s)
        px = pd.DataFrame({"A": 100 + np.cumsum(g.normal(0, 1, 800)), "B": 100 + np.cumsum(g.normal(0, 1, 800))},
                          index=pd.bdate_range("2020-01-01", periods=800))
        hits += bool(discover_pairs(px, DiscoveryConfig()).table.iloc[0]["johansen_pass"])
    assert hits / 60 <= 0.12  # statsmodels' tabulated values reject ~13% here
