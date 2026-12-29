"""Per-browser research state and shared helpers for the API routes."""
from __future__ import annotations

import os
import re
import sys
import threading
from collections import OrderedDict
from collections.abc import MutableMapping
from contextvars import ContextVar
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from api.public import is_public  # noqa: E402
from quantpair.config import (  # noqa: E402
    UNIVERSE_PRESETS,
    BacktestConfig,
    CostConfig,
    DiscoveryConfig,
    ExperimentConfig,
    StrategyConfig,
    WalkForwardConfig,
)
from quantpair.data.market_data import snapshot_info  # noqa: E402
from quantpair.reporting.exports import to_jsonable  # noqa: E402
from quantpair.validation.walk_forward import (  # noqa: E402
    chronological_split,
    discover_many,
)

# ---------- per-browser research state
# Each browser sends a random id (X-Session header, or the qp_sid cookie for download links), so
# separate users no longer overwrite each other's data and results.
MAX_SESSIONS = int(os.environ.get("QP_MAX_SESSIONS", "16"))
_SESSIONS: OrderedDict[str, dict] = OrderedDict()
_SID: ContextVar[str] = ContextVar("qp_sid", default="default")
_SID_OK = re.compile(r"[A-Za-z0-9-]{1,64}")


def session_state(sid: str) -> dict:
    """State for one session; least recently used sessions are dropped beyond MAX_SESSIONS."""
    with _SESSIONS_LOCK:
        if sid not in _SESSIONS:
            _SESSIONS[sid] = {"cfg": ExperimentConfig()}
            while len(_SESSIONS) > MAX_SESSIONS:
                _SESSIONS.popitem(last=False)
        _SESSIONS.move_to_end(sid)
        return _SESSIONS[sid]


class _SessionProxy(MutableMapping):
    """Dict-like view of the current request's session state."""

    def _d(self) -> dict:
        return session_state(_SID.get())

    def __getitem__(self, k):
        return self._d()[k]

    def __setitem__(self, k, v):
        self._d()[k] = v

    def __delitem__(self, k):
        del self._d()[k]

    def __iter__(self):
        return iter(self._d())

    def __len__(self):
        return len(self._d())


_SESSIONS_LOCK = threading.Lock()
S = _SessionProxy()


# ---------- helpers
def J(obj):
    return to_jsonable(obj)


def series(*cols: tuple[str, pd.Series], step: int = 1) -> list[dict]:
    """Merge named series into [{date, a, b, ...}] rows for charts."""
    df = pd.concat({k: v for k, v in cols}, axis=1).iloc[::step]
    out = []
    for t, row in df.iterrows():
        rec = {"date": str(t)[:10]}
        for k, v in row.items():
            rec[k] = None if pd.isna(v) else round(float(v), 6)
        out.append(rec)
    return out


def records(df: pd.DataFrame) -> list[dict]:
    return J(df.replace([np.inf, -np.inf], np.nan).astype(object).where(df.notna(), None).to_dict("records"))


def need_data() -> pd.DataFrame:
    if "prices" not in S:
        raise HTTPException(409, "No market data loaded. Load data first.")
    return S["prices"]


def splits() -> dict:
    c = S["cfg"]
    return chronological_split(need_data().index, c.train_frac, c.val_frac)


def universe() -> list[str]:
    p = need_data()
    return [t for t in S["cfg"].universe if t in p.columns]


def windows_for(segment: str, custom: dict | None = None):
    sp = splits()
    if segment == "train":
        return sp["train"], sp["train"]
    if segment == "validation":
        return sp["train"], sp["validation"]
    if segment == "test":
        return (sp["train"][0], sp["validation"][1]), sp["test"]
    if not custom:
        raise HTTPException(422, "Custom segment needs fit/eval dates.")
    return ((pd.Timestamp(custom["fit_start"]), pd.Timestamp(custom["fit_end"])),
            (pd.Timestamp(custom["eval_start"]), pd.Timestamp(custom["eval_end"])))


def discovery_for(fit) -> object:
    c = S["cfg"]
    return discover_many(need_data(), universe(), c.discovery, [fit])[0]


def apply_cfg(body: dict) -> ExperimentConfig:
    c = S["cfg"]
    try:
        for key, cls in (("discovery", DiscoveryConfig), ("strategy", StrategyConfig),
                         ("walkforward", WalkForwardConfig)):
            if body.get(key):
                setattr(c, key, cls(**{**asdict(getattr(c, key)), **body[key]}))
        if body.get("backtest"):
            b = {**asdict(c.backtest), **body["backtest"]}
            b["costs"] = CostConfig(**{**asdict(c.backtest.costs), **(body["backtest"].get("costs") or {})})
            c.backtest = BacktestConfig(**b)
        for k in ("train_frac", "val_frac"):
            if k in body:
                setattr(c, k, float(body[k]))
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, f"Invalid settings: {exc}") from exc
    return c


def status() -> dict:
    base = {"config": asdict(S["cfg"]), "presets": UNIVERSE_PRESETS, "snapshot": snapshot_info(), "public": is_public(),
            "loaded": "prices" in S}
    if "prices" in S:
        p, rep, meta = S["prices"], S["report"], S["meta"]
        sp = splits()
        base.update(data={"source": meta.source, "is_snapshot": meta.is_snapshot, "retrieved_at": meta.retrieved_at,
                          "failed": meta.failed, "tickers": list(p.columns), "start": rep.start, "end": rep.end,
                          "sessions": rep.n_dates, "common_dates": rep.common_dates, "errors": rep.n_errors,
                          "warnings": rep.n_warnings},
                    splits={k: [str(v[0])[:10], str(v[1])[:10]] for k, v in sp.items()})
        d = S.get("discovery")
        if d is not None:
            base["discovery"] = {"window": d.window, "n_tested": d.n_tested, "n_significant": d.n_significant,
                                 "n_eligible": d.n_eligible, "n_tickers": len(d.tickers)}
        if "bt" in S:
            base["last_backtest"] = {"segment": S["bt"]["segment"], "metrics": J(S["bt"]["pipe"].backtest.metrics)}
        if "wf" in S:
            w = S["wf"]
            base["walkforward"] = {"windows": len(w.windows), "trades": int(w.windows["n_trades"].sum()),
                                   "return": float(w.equity.iloc[-1] / S["cfg"].backtest.initial_capital - 1)}
    return J(base)
