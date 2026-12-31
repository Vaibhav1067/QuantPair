"""Config, market data, provider keys and live quotes."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
from fastapi import (  # noqa: E402
    APIRouter,  # noqa: E402
    HTTPException,
)

from api.public import is_public  # noqa: E402
from api.state import J, S, apply_cfg, need_data, records, series, splits, status  # noqa: E402
from quantpair.config import (  # noqa: E402
    BENCHMARK,
    ExperimentConfig,
)
from quantpair.data import demo_cache, providers  # noqa: E402
from quantpair.data.demo import DEMO_TICKERS, demo_price_data  # noqa: E402
from quantpair.data.market_data import DataFetchError, fetch_prices, load_snapshot, save_snapshot  # noqa: E402
from quantpair.data.validation import clean_prices  # noqa: E402
from quantpair.research.live import live_reading  # noqa: E402

router = APIRouter()


# ---------- meta & data
@router.get("/api/status")
def get_status():
    return status()


@router.post("/api/config")
def post_config(body: dict):
    if "universe" in body:
        S["cfg"].universe = [t.strip().upper() for t in body["universe"] if t.strip()]
    if "start" in body:
        S["cfg"].start = body["start"]
    if "end" in body:
        S["cfg"].end = body["end"] or None
    apply_cfg(body)
    return status()


@router.post("/api/config/reset")
def reset_config():
    S["cfg"] = ExperimentConfig()
    return status()


@router.post("/api/data/load")
def load(body: dict):
    c = S["cfg"]
    if is_public() and body.get("source") != "demo":
        raise HTTPException(403, "The public demo only has the synthetic demo data.")
    if body.get("universe"):
        c.universe = [t.strip().upper() for t in body["universe"] if t.strip()]
    c.start = body.get("start", c.start)
    c.end = body.get("end", c.end) or None
    try:
        if body.get("source") == "demo":
            data = demo_price_data()
            if is_public():
                demo_cache.warm(data.prices)
            c.universe = list(DEMO_TICKERS)
        elif body.get("source") == "snapshot":
            data = load_snapshot()
        elif body.get("source") == "alpaca":
            data = providers.fetch_prices_alpaca(list(dict.fromkeys(c.universe + [BENCHMARK])), c.start, c.end)
        else:
            data = fetch_prices(list(dict.fromkeys(c.universe + [BENCHMARK])), c.start, c.end)
    except DataFetchError as exc:
        raise HTTPException(502, str(exc)) from exc
    prices, rep = clean_prices(data.prices, min_obs=c.discovery.min_obs)
    if data.is_snapshot:
        prices = prices.loc[c.start:c.end] if c.end else prices.loc[c.start:]
    for k in ("discovery", "bt", "wf", "grid", "split", "ml"):
        S.pop(k, None)
    S.update(prices=prices, report=rep, meta=data)
    return status()


@router.post("/api/data/snapshot")
def snapshot():
    if "meta" not in S or S["meta"].is_snapshot:
        raise HTTPException(409, "Load live data first.")
    return {"path": str(save_snapshot(S["meta"]))}


@router.get("/api/data/quality")
def quality():
    need_data()
    rep = S["report"]
    return {"summary": records(rep.summary.astype({c: str for c in ("first", "last")})),
            "issues": records(rep.issues_frame())}


@router.get("/api/data/prices")
def prices(tickers: str):
    p = need_data()
    cols = [t for t in tickers.split(",") if t in p.columns]
    norm = {t: 100 * p[t] / p[t].dropna().iloc[0] for t in cols}
    return series(*norm.items(), step=2)


# ---------- data providers & live quotes
@router.get("/api/providers")
def provider_status():
    return providers.key_status()


@router.post("/api/providers/keys")
def provider_keys(body: dict):
    """Set API keys. Values are kept server-side; responses only ever contain masked hints."""
    mapping = {"alpaca_key_id": "ALPACA_API_KEY_ID", "alpaca_secret": "ALPACA_API_SECRET_KEY", "finnhub_key": "FINNHUB_API_KEY"}
    values = {env: body[k] for k, env in mapping.items() if k in body}
    try:
        providers.set_keys(values, persist=bool(body.get("persist")))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return providers.key_status()


@router.post("/api/providers/test")
def provider_test(body: dict):
    try:
        return providers.test_connection(body.get("provider", "auto"))
    except DataFetchError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/api/live")
def live(pairs: str, provider: str = "auto"):
    """Live quotes and indicative spread z-scores for 'Y/X,Y2/X2' using the current model and daily history."""
    p, c = need_data(), S["cfg"]
    plist = [tuple(x.split("/")) for x in pairs.split(",") if "/" in x][:12]
    if not plist:
        raise HTTPException(422, "Pass pairs as Y/X, comma separated.")
    syms = sorted({t for pr in plist for t in pr})
    missing = [t for t in syms if t not in p.columns]
    if missing:
        raise HTTPException(422, f"No daily history loaded for: {', '.join(missing)}")
    try:
        quotes = providers.latest_quotes(syms, provider)
    except DataFetchError as exc:
        raise HTTPException(502, str(exc)) from exc
    d = S.get("discovery")
    fit = (pd.Timestamp(d.window[0]), pd.Timestamp(d.window[1])) if d else splits()["train"]
    rows = []
    for y, x in plist:
        if y not in quotes or x not in quotes:
            rows.append({"pair": f"{y}/{x}", "error": "no quote"})
            continue
        r = live_reading(p, y, x, quotes[y].price, quotes[x].price, c.strategy, fit)
        rows.append({**r.__dict__, "time_y": quotes[y].time, "time_x": quotes[x].time})
    return J({"provider": next(iter(quotes.values())).source if quotes else provider, "rows": rows,
              "entry_z": c.strategy.entry_z, "exit_z": c.strategy.exit_z,
              "quotes": {k: {"price": q.price, "time": q.time} for k, q in quotes.items()}})
