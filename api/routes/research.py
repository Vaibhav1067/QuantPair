"""Discovery, strategy lab, backtest and risk."""
from __future__ import annotations

import sys
from dataclasses import asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from fastapi import (  # noqa: E402
    APIRouter,  # noqa: E402
    HTTPException,
)

from api.state import J, S, apply_cfg, discovery_for, need_data, records, series, splits, universe, windows_for  # noqa: E402
from quantpair.analytics.market import drawdown, log_returns, rolling_volatility  # noqa: E402
from quantpair.config import (  # noqa: E402
    BENCHMARK,
)
from quantpair.research.spread_model import (  # noqa: E402
    compute_spread,
    fit_ou,
    kalman_hedge_ratio,
    rolling_hedge_ratio,
    rolling_zscore,
)
from quantpair.risk.metrics import (  # noqa: E402
    exposure_concentration,
    historical_var_es,
    pair_attribution,
    rolling_sharpe,
    tail_summary,
)
from quantpair.risk.regimes import regime_performance, volatility_regime  # noqa: E402
from quantpair.risk.stress_testing import cost_stress, pair_scenarios, volatility_stress  # noqa: E402
from quantpair.strategy.pairs_strategy import build_pair_signals  # noqa: E402
from quantpair.validation.robustness import (  # noqa: E402
    buy_and_hold,
    relationship_stability_warning,
    research_warnings,
)
from quantpair.validation.walk_forward import (  # noqa: E402
    discover_many,
    run_pipeline,
)

router = APIRouter()


# ---------- discovery
@router.post("/api/discovery")
def discovery(body: dict):
    p = need_data()
    c = apply_cfg(body)
    if body.get("universe"):
        c.universe = body["universe"]
    win = splits()["train"] if not body.get("window") else (pd.Timestamp(body["window"][0]),
                                                            pd.Timestamp(body["window"][1]))
    res = discover_many(p, universe(), c.discovery, [win])[0]
    S["discovery"] = res
    return discovery_table()


@router.get("/api/discovery")
def discovery_table():
    res = S.get("discovery")
    if res is None:
        return {"ran": False}
    cols = ["pair", "y", "x", "n_obs", "return_corr", "price_corr", "beta", "intercept", "trend", "eg_stat",
            "eg_pvalue", "q_value", "adf_pvalue_naive", "half_life", "half_life_note", "beta_cv", "evidence",
            "stability", "history", "score", "raw_pass", "fdr_pass", "hl_ok", "eligible", "status",
            "johansen_trace", "johansen_pass", "break_pvalue"]
    t = res.table
    t = t[t["status"] == "tested"] if "status" in t else t.iloc[0:0]
    return J({"ran": True, "window": res.window, "n_candidates": res.n_candidates, "n_tested": res.n_tested,
              "n_raw": int(t["raw_pass"].sum()) if len(t) else 0, "n_significant": res.n_significant,
              "n_eligible": res.n_eligible, "excluded": res.excluded, "tickers": res.tickers,
              "alpha": S["cfg"].discovery.coint_alpha, "q": S["cfg"].discovery.fdr_q,
              "rows": records(t[[k for k in cols if k in t]])})


@router.get("/api/pair")
def pair(y: str, x: str):
    p, res, c = need_data(), S.get("discovery"), S["cfg"]
    if res is None:
        raise HTTPException(409, "Run discovery first.")
    row = res.table.set_index("pair").loc[f"{y}/{x}"]
    w = p.loc[res.window[0]:res.window[1], [y, x]].dropna()
    sp = compute_spread(w[y], w[x], row.beta, row.intercept, row.get("trend", 0.0))
    z = rolling_zscore(sp, c.strategy.lookback)
    rb = rolling_hedge_ratio(w[y], w[x], c.discovery.stability_window, c.discovery.use_intercept)["beta"]
    ou = fit_ou(sp)
    warn = []
    if not row.fdr_pass:
        warn.append("Not significant after FDR correction - treat any pattern as likely noise.")
    if not row.hl_ok:
        warn.append(f"Half-life outside the tradeable band or unreliable ({row.half_life_note}).")
    if row.beta_cv > 0.25:
        warn.append(f"Hedge ratio unstable over rolling windows (CV {row.beta_cv:.2f}).")
    return J({"stats": {k: row.get(k) for k in ("beta", "intercept", "trend", "eg_pvalue", "q_value", "adf_pvalue_naive",
                                                 "half_life", "beta_cv", "n_obs", "return_corr", "price_corr",
                                                 "fdr_pass", "eligible", "johansen_pass", "break_pvalue")},
              "ou": asdict(ou), "window": res.window, "warnings": warn,
              "prices": series((y, 100 * w[y] / w[y].iloc[0]), (x, 100 * w[x] / w[x].iloc[0]), step=2),
              "spread": series(("spread", sp), ("mean", sp * 0 + sp.mean()), ("upper", sp * 0 + sp.mean() + 2 * sp.std()),
                               ("lower", sp * 0 + sp.mean() - 2 * sp.std()), step=2),
              "z": series(("z", z), step=2),
              "beta": series(("rolling", rb), ("static", rb * 0 + row.beta), step=2)})


@router.get("/api/correlation")
def correlation():
    p, res = need_data(), S.get("discovery")
    if res is None:
        raise HTTPException(409, "Run discovery first.")
    corr = log_returns(p.loc[res.window[0]:res.window[1], res.tickers]).corr().round(3)
    return {"tickers": list(corr.columns), "matrix": J(corr.values.tolist())}


# ---------- strategy lab
@router.post("/api/signals")
def signals(body: dict):
    p, res = need_data(), S.get("discovery")
    if res is None:
        raise HTTPException(409, "Run discovery first.")
    c = apply_cfg(body)
    strat = replace(c.strategy, use_trend=c.discovery.coint_trend == "ct" and c.strategy.hedge_method == "static_ols")
    fit = (pd.Timestamp(res.window[0]), pd.Timestamp(res.window[1]))
    seg = body.get("segment", "validation")
    ev = fit if seg == "discovery" else splits()["validation"]
    sig = build_pair_signals(p, body["y"], body["x"], strat, fit, ev)
    f = sig.frame
    from quantpair.backtesting.engine import run_backtest
    m = run_backtest(p, [sig], c.backtest, *ev).metrics
    yy, xx = p[body["y"]].loc[:ev[1]], p[body["x"]].loc[:ev[1]]
    rol = rolling_hedge_ratio(yy, xx, strat.hedge_window, strat.use_intercept)["beta"].loc[ev[0]:]
    kal = kalman_hedge_ratio(yy, xx, strat.kalman_delta, use_intercept=strat.use_intercept)["beta"].loc[ev[0]:]
    ev_rows = f[f["event"] != ""]
    return J({"in_sample": ev[0] <= fit[1], "fit": res.window, "eval": [str(ev[0])[:10], str(ev[1])[:10]],
              "series": series(("spread", f["spread"]), ("z", f["z"]), ("position", f["position"].astype(float))),
              "betas": series(("rolling", rol), ("kalman", kal), ("active", f["beta"]), step=2),
              "events": [{"date": str(t)[:10], "event": e, "z": None if pd.isna(z) else float(z)}
                         for t, e, z in zip(ev_rows.index, ev_rows["event"], ev_rows["z"])],
              "counts": f["event"].value_counts().drop("", errors="ignore").to_dict(),
              "time_in_position": float((f["position"] != 0).mean()), "metrics": m})


# ---------- backtest
@router.post("/api/backtest")
def backtest(body: dict):
    p, c = need_data(), apply_cfg(body)
    seg = body.get("segment", "validation")
    fit, ev = windows_for(seg, body.get("custom"))
    disc = discovery_for(fit)
    if seg != "test":
        S["discovery"] = disc
    sel = body.get("selection", "fdr")
    manual = body.get("manual") or []
    pairs = disc.table[disc.table["pair"].isin(manual)] if sel == "manual" else None
    pipe = run_pipeline(p, universe(), fit, ev, c.discovery, c.strategy, c.backtest,
                        int(body.get("top_k", c.walkforward.top_k)), "fdr" if sel == "manual" else sel,
                        discovery=disc, pairs=pairs)
    bench = buy_and_hold(p, BENCHMARK, ev[0], ev[1], c.backtest.initial_capital)
    S["bt"] = {"pipe": pipe, "segment": seg, "bench": bench, "selection": sel}
    S.pop("cost_stress", None)
    return backtest_result()


@router.get("/api/backtest")
def backtest_result():
    if "bt" not in S:
        return {"ran": False}
    bt = S["bt"]
    pipe, r = bt["pipe"], bt["pipe"].backtest
    k0 = r.config.initial_capital
    cols = [("net", (r.equity / k0 - 1) * 100), ("gross", (r.gross_equity / k0 - 1) * 100)]
    if bt["bench"] is not None:
        cols.append(("benchmark", (bt["bench"] / k0 - 1) * 100))
    dd = drawdown(pd.concat([pd.Series([k0], index=[r.equity.index[0] - pd.Timedelta(days=1)]), r.equity])).iloc[1:]
    act = r.returns[r.returns != 0] * 100
    hist = []
    if len(act) > 1:
        cnt, edges = np.histogram(act, bins=40)
        hist = [{"bin": round(float((edges[i] + edges[i + 1]) / 2), 4), "count": int(cnt[i])} for i in range(len(cnt))]
    att = pair_attribution(r.pair_pnl, r.pair_gross_pnl, r.pair_costs).reset_index(names="pair") if r.pairs else pd.DataFrame()
    trades = r.trades.copy()
    for col in ("signal_date", "entry_date", "exit_date"):
        if col in trades:
            trades[col] = trades[col].astype(str).str[:10].replace("NaT", None)
    return J({"ran": True, "segment": seg_label(bt["segment"]), "selection": bt["selection"],
              "in_sample": pipe.in_sample, "fit": [str(pipe.fit_window[0])[:10], str(pipe.fit_window[1])[:10]],
              "eval": [str(pipe.eval_window[0])[:10], str(pipe.eval_window[1])[:10]],
              "pairs": list(pipe.selected["pair"]) if len(pipe.selected) else [],
              "metrics": r.metrics, "equity": series(*cols), "drawdown": series(("drawdown", dd * 100)),
              "histogram": hist, "attribution": records(att) if len(att) else [],
              "cum_pair": series(*[(k, r.pair_pnl[k].cumsum()) for k in r.pairs]) if r.pairs else [],
              "trades": records(trades), "config": asdict(r.config),
              "warnings": research_warnings(r) + relationship_stability_warning(pipe.selected)})


def seg_label(s: str) -> str:
    return {"train": "In-sample (train)", "validation": "Validation", "test": "Final test", "custom": "Custom"}.get(s, s)


# ---------- risk
@router.get("/api/risk")
def risk(level: float = 0.95, window: int = 0, roll: int = 63, regime_window: int = 63):
    if "bt" not in S:
        raise HTTPException(409, "Run a backtest first.")
    p, r, pipe = need_data(), S["bt"]["pipe"].backtest, S["bt"]["pipe"]
    ve = historical_var_es(r.returns, level, window or None)
    reg_perf, reg_series = [], []
    if BENCHMARK in p:
        reg = volatility_regime(p[BENCHMARK], regime_window)
        reg_perf = records(regime_performance(r.returns, reg))
        rr = reg.shift(1).reindex(r.returns.index)
        reg_series = [{"date": str(t)[:10], "high": v == "high-vol"} for t, v in rr.items()]
    conc = exposure_concentration(r.pair_gross_exposure)
    budget = r.config.alloc_per_pair * r.config.initial_capital
    scen = [row | {"pair": s.name} for s in pipe.signals
            for row in records(pair_scenarios(s, budget, borrow_bps=r.config.costs.borrow_bps_annual))]
    return J({"var": ve, "tail": tail_summary(r.returns), "max_drawdown": r.metrics["max_drawdown"],
              "drawdown": series(("drawdown", drawdown(r.equity) * 100)),
              "rolling": series(("vol", rolling_volatility(r.returns, roll) * 100),
                                ("sharpe", rolling_sharpe(r.returns, roll, r.config.risk_free_rate))),
              "exposure": series(("gross", r.exposure["gross_pct"] * 100), ("net", r.exposure["net_pct"] * 100),
                                 ("max_pair_share", conc["max_share"] * 100)),
              "costs": series(*[(k, r.costs[k].cumsum()) for k in r.costs]),
              "attribution": records(pair_attribution(r.pair_pnl, r.pair_gross_pnl, r.pair_costs)
                                     .reset_index(names="pair")) if r.pairs else [],
              "regimes": reg_perf, "regime_series": reg_series, "scenarios": scen,
              "vol_stress": records(volatility_stress(r.returns, (1.0, 1.5, 2.0, 3.0), level)),
              "cost_stress": records(S["cost_stress"]) if "cost_stress" in S else None})


@router.post("/api/risk/cost-stress")
def risk_cost(body: dict):
    if "bt" not in S:
        raise HTTPException(409, "Run a backtest first.")
    pipe = S["bt"]["pipe"]
    S["cost_stress"] = cost_stress(need_data(), pipe.signals, pipe.backtest.config, *pipe.eval_window,
                                   tuple(body.get("multipliers", (1.0, 2.0, 3.0))))
    return records(S["cost_stress"])
