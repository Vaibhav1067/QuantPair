"""Markdown report, CSV/JSON exports and the experiment log."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import (  # noqa: E402
    APIRouter,  # noqa: E402
    HTTPException,
)
from fastapi.responses import PlainTextResponse, Response  # noqa: E402

from api.state import J, S, need_data, status  # noqa: E402
from quantpair.config import (  # noqa: E402
    ExperimentConfig,
    _from_dict,
)
from quantpair.reporting.exports import csv_bytes, load_experiments, make_experiment, save_experiment  # noqa: E402
from quantpair.reporting.research_report import build_report  # noqa: E402
from quantpair.risk.metrics import (  # noqa: E402
    historical_var_es,
)
from quantpair.validation.robustness import (  # noqa: E402
    research_warnings,
)

router = APIRouter()


# ---------- reports
def _report() -> str:
    c, meta, rep = S["cfg"], S["meta"], S["report"]
    data_info = {"source": meta.source, "retrieved_at": meta.retrieved_at, "range": f"{rep.start} → {rep.end}",
                 "sessions": rep.n_dates, "tickers": ", ".join(S["prices"].columns)}
    d, bt = S.get("discovery"), S.get("bt")
    metrics = {"segment": bt["segment"], **bt["pipe"].backtest.metrics} if bt else None
    return build_report(c.to_dict(), data_info, d.table if d else None, bt["pipe"].selected if bt else None, metrics,
                        historical_var_es(bt["pipe"].backtest.returns) if bt else None, S.get("split"),
                        S["wf"].windows if "wf" in S else None,
                        research_warnings(bt["pipe"].backtest) if bt else [], "See findings above.")


@router.get("/api/report.md", response_class=PlainTextResponse)
def report():
    need_data()
    return _report()


@router.get("/api/export/{name}.csv")
def export(name: str):
    src = {"discovery": lambda: S["discovery"].table, "trades": lambda: S["bt"]["pipe"].backtest.trades,
           "equity": lambda: S["bt"]["pipe"].backtest.exposure.assign(equity=S["bt"]["pipe"].backtest.equity),
           "walkforward": lambda: S["wf"].windows, "robustness": lambda: S["grid"]}
    try:
        df = src[name]()
    except KeyError as exc:
        raise HTTPException(404, f"{name} not available - run it first.") from exc
    return Response(csv_bytes(df), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/api/export/summary.json")
def export_json():
    return status()


@router.get("/api/experiments")
def experiments():
    return J(load_experiments()[::-1])


@router.post("/api/experiments")
def save_exp():
    need_data()
    bt = S.get("bt")
    rec = make_experiment(S["cfg"].to_dict(), {"range": f"{S['report'].start} → {S['report'].end}"},
                          {"segment": bt["segment"] if bt else None,
                           "metrics": bt["pipe"].backtest.metrics if bt else None,
                           "selected_pairs": list(bt["pipe"].selected["pair"]) if bt else []})
    save_experiment(rec)
    return J(rec)


@router.post("/api/experiments/{exp_id}/load")
def load_exp(exp_id: str):
    rec = next((h for h in load_experiments() if h["id"] == exp_id), None)
    if rec is None:
        raise HTTPException(404, "Experiment not found.")
    S["cfg"] = _from_dict(ExperimentConfig, rec["config"])
    return status()
