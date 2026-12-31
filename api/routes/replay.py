"""Stateless entry point for serverless hosting.

There, consecutive requests can reach different machines, none of which remembers the visitor. The
browser therefore keeps the list of steps that led to its current state and sends it with every request.
A machine that does not have that exact state replays the steps first, then runs the request.
"""
from __future__ import annotations

import asyncio
import hashlib
import json

import httpx
from fastapi import APIRouter, HTTPException, Request, Response

from api import public
from api.state import _SESSIONS, _SID, session_state

router = APIRouter()
MAX_STEPS = 12
# Steps that change the visitor's state. The value is what gets replayed: the step itself, or only its settings
# when its result is returned directly and never read again.
STEPS = {"/api/config": True, "/api/config/reset": True, "/api/data/load": True, "/api/discovery": True,
         "/api/backtest": True, "/api/splits": True, "/api/walkforward": True, "/api/robustness": True,
         "/api/risk/cost-stress": True, "/api/signals": False, "/api/ml": False}
SETTINGS = ("discovery", "strategy", "walkforward", "backtest", "train_frac", "val_frac")
_LOCKS: dict[str, asyncio.Lock] = {}


def _key(steps: list[dict]) -> str:
    return hashlib.sha256(json.dumps(steps, sort_keys=True).encode()).hexdigest()


def add_step(steps: list[dict], path: str, body: dict, config: dict | None = None) -> list[dict]:
    """History after a successful request: short, and equivalent to everything done so far."""
    if path == "/api/config/reset":
        return [s for s in steps if s["path"] != "/api/config"] + [{"path": path, "body": {}}]
    if path == "/api/data/load":  # clears every result, keeps the settings
        cfg = {k: config[k] for k in SETTINGS} if config else {}
        return [{"path": "/api/config", "body": cfg}, {"path": path, "body": body}]
    if not STEPS[path]:
        path, body = "/api/config", {k: body[k] for k in SETTINGS if k in body}
        if not body:
            return steps
    return [s for s in steps if s["path"] != path or path == "/api/config"] + [{"path": path, "body": body}]


@router.post("/api/run")
async def run(req: dict, request: Request) -> Response:
    if not public.is_public():
        raise HTTPException(404, "Only used in public mode.")
    steps, path, method = req.get("steps") or [], str(req.get("path", "")), req.get("method", "GET")
    ok = (isinstance(steps, list) and len(steps) <= MAX_STEPS and method in ("GET", "POST")
          and path.startswith("/api/") and path.split("?")[0].rstrip("/") != "/api/run"
          and all(isinstance(s, dict) and s.get("path") in STEPS and isinstance(s.get("body"), dict) for s in steps))
    if not ok:
        raise HTTPException(422, "Malformed request.")
    sid = _SID.get()
    if len(_LOCKS) > 500:
        _LOCKS.clear()
    async with _LOCKS.setdefault(sid, asyncio.Lock()):
        transport = httpx.ASGITransport(app=request.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://internal", headers={"X-Session": sid},
                                     timeout=None) as c:
            if session_state(sid).get("_steps", _key([])) != _key(steps):
                _SESSIONS.pop(sid, None)
                for s in steps:
                    r = await c.post(s["path"], json=s["body"])
                    if r.status_code != 200:
                        _SESSIONS.pop(sid, None)
                        raise HTTPException(503 if r.status_code == 503 else 410, "Could not restore your session.")
                session_state(sid)["_steps"] = _key(steps)
            body = req.get("body") or {}
            r = await (c.post(path, json=body) if method == "POST" else c.get(path))
            if method == "POST" and path in STEPS and r.status_code == 200:
                steps = add_step(steps, path, body, r.json().get("config") if path == "/api/data/load" else None)
                if len(steps) > MAX_STEPS:  # many settings changes: fold them into one
                    cfg = (await c.get("/api/status")).json()["config"]
                    steps = [{"path": "/api/config", "body": {k: cfg[k] for k in SETTINGS}},
                             *[s for s in steps if s["path"] not in ("/api/config", "/api/config/reset")]]
                session_state(sid)["_steps"] = _key(steps)
    return Response(json.dumps({"status": r.status_code, "type": r.headers.get("content-type", ""), "text": r.text,
                                "steps": steps}), media_type="application/json")
