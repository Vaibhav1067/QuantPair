"""Chronological splits, background jobs, walk-forward, robustness and ML."""
from __future__ import annotations

import sys
import threading
import uuid
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import (  # noqa: E402
    APIRouter,  # noqa: E402
    HTTPException,
)

from api import public  # noqa: E402
from api.state import (  # noqa: E402
    _SID,
    J,
    S,
    apply_cfg,
    discovery_for,
    need_data,
    records,
    series,
    session_state,
    splits,
    universe,
)
from quantpair.backtesting.metrics import sharpe_ratio  # noqa: E402
from quantpair.config import (  # noqa: E402
    BENCHMARK,
)
from quantpair.research.ml_reversion import MLConfig, run_ml_study  # noqa: E402
from quantpair.research.pair_selection import select_pairs  # noqa: E402
from quantpair.validation.robustness import (  # noqa: E402
    buy_and_hold,
    parameter_grid,
    run_grid,
)
from quantpair.validation.walk_forward import (  # noqa: E402
    split_evaluation,
    walk_forward,
)

router = APIRouter()


# ---------- validation
@router.post("/api/splits")
def split_eval(body: dict):
    p, c = need_data(), apply_cfg(body)
    t = split_evaluation(p, universe(), splits(), c.discovery, c.strategy, c.backtest, c.walkforward.top_k,
                         body.get("selection", "fdr"), bool(body.get("include_test")))
    S["split"] = t
    return records(t)


# ---------- background jobs (long runs would otherwise hold an HTTP request open for minutes)
_JOBS: OrderedDict[str, dict] = OrderedDict()


def start_job(fn) -> dict:
    """Run fn(progress) in a thread; poll GET /api/jobs/{id} for progress."""
    if public.is_public() and sum(j["state"] == "running" for j in _JOBS.values()) >= public.MAX_QUEUED_JOBS:
        raise HTTPException(503, public.BUSY)
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "state": "running", "progress": 0.0, "message": "starting", "error": None}
    _JOBS[jid] = job
    while len(_JOBS) > 64:
        _JOBS.popitem(last=False)

    def progress(f: float, msg: str) -> None:
        job.update(progress=round(float(f), 3), message=msg)

    def run() -> None:
        try:
            if public.is_public():
                progress(0.0, "waiting for the server")
                with public.slot:
                    fn(progress)
            else:
                fn(progress)
            job.update(state="done", progress=1.0, message="done")
        except Exception as exc:  # surfaced to the client through the job record
            job.update(state="error", error=str(exc))

    threading.Thread(target=run, daemon=True).start()
    return job


@router.get("/api/jobs/{jid}")
def job_status(jid: str):
    if jid not in _JOBS:
        raise HTTPException(404, "Unknown job.")
    return _JOBS[jid]


@router.post("/api/walkforward")
def wf(body: dict):
    p, c = need_data(), apply_cfg(body)
    public.limit((len(p) - c.walkforward.train_days) // max(1, c.walkforward.test_days), public.MAX_WINDOWS, "windows")
    st, uni, test_start = session_state(_SID.get()), universe(), splits()["test"][0]

    def work(progress) -> None:
        st["wf"] = walk_forward(p, uni, c.discovery, c.strategy, c.backtest, c.walkforward,
                                final_test_start=test_start, progress=progress)

    return start_job(work)


@router.get("/api/walkforward")
def wf_result():
    if "wf" not in S:
        return {"ran": False}
    res, k0, p = S["wf"], S["cfg"].backtest.initial_capital, need_data()
    cols = [("strategy", (res.equity / k0 - 1) * 100)]
    bh = buy_and_hold(p, BENCHMARK, res.equity.index[0], res.equity.index[-1], k0)
    if bh is not None:
        cols.append(("benchmark", (bh / k0 - 1) * 100))
    w = res.windows
    traded = w[w["n_trades"] > 0]
    return J({"ran": True, "windows": records(w.astype({k: str for k in ("train_start", "train_end", "test_start", "test_end")})),
              "equity": series(*cols, step=2), "test_start": splits()["test"][0],
              "summary": {"windows": len(w), "with_pairs": int((w["pairs"] != "—").sum()), "trades": int(w["n_trades"].sum()),
                          "return": float(res.equity.iloc[-1] / k0 - 1), "sharpe": sharpe_ratio(res.returns),
                          "profitable": int((traded["return"] > 0).sum()), "traded": len(traded)}})


@router.post("/api/robustness")
def robustness(body: dict):
    p, c = need_data(), apply_cfg(body)
    sp = splits()
    grid = parameter_grid(c.strategy, body.get("entries", [1.5, 2.0, 2.5]), body.get("exits", [0.0, 0.5]),
                          body.get("lookbacks", [40, 60]))
    public.limit(len(grid) * len(body.get("costs", [1.0, 2.0])), public.MAX_GRID, "parameter combinations")
    if not grid:
        raise HTTPException(422, "No valid parameter combinations.")
    disc = discovery_for(sp["train"])
    pairs = select_pairs(disc.table, c.walkforward.top_k, body.get("selection", "fdr"))
    if pairs.empty:
        return {"pairs": [], "rows": [], "note": "No pairs pass the selection rule on the training split."}
    out = run_grid(p, pairs, sp["train"], sp["validation"], grid, c.backtest, tuple(body.get("costs", [1.0, 2.0])))
    S["grid"] = out
    return J({"pairs": list(pairs["pair"]), "rows": records(out)})


@router.post("/api/ml")
def ml(body: dict):
    p, c = need_data(), apply_cfg(body)
    sp = splits()
    disc = discovery_for(sp["train"])
    t = disc.table[disc.table["status"] == "tested"]
    if body.get("source", "eligible") == "eligible":
        t = t[t["eligible"]]
    pairs = t.sort_values("score", ascending=False).head(int(body.get("n_pairs", 5)))
    if pairs.empty:
        raise HTTPException(422, "No pairs available for this source.")
    try:
        mr = run_ml_study(p, pairs, c.strategy, c.backtest, sp["train"], sp["validation"],
                          p[BENCHMARK] if BENCHMARK in p else None,
                          MLConfig(int(body.get("horizon", 10)), float(body.get("min_abs_z", 1.0)),
                                   float(body.get("threshold", 0.5))))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return J({"pairs": list(pairs["pair"]), "summary": mr.summary, "importance": records(mr.importance),
              "comparison": records(mr.comparison)})
