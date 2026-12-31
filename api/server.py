"""QuantPair HTTP API - a thin JSON layer over the research engine.

Run:  .venv\\Scripts\\python -m uvicorn api.server:app --port 8000
Routes live in api/routes/, per-browser state and helpers in api/state.py.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from quantpair.data import providers  # noqa: E402

providers.load_env_file()
app = FastAPI(title="QuantPair API", version="0.1.0")
# Only the local web app may call the API: it can store provider keys and spend their quota.
_ORIGINS = os.environ.get("QP_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in _ORIGINS if o.strip()],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-Session"],
                   allow_credentials=True)

from api import public  # noqa: E402
from api.routes import data, replay, reports, research, validation  # noqa: E402
from api.state import _SID, _SID_OK, session_state  # noqa: E402,F401  (session_state: used by tests)


@app.middleware("http")
async def _bind_session(request, call_next):
    sid = request.headers.get("x-session") or request.cookies.get("qp_sid") or "default"
    token = _SID.set(sid if _SID_OK.fullmatch(sid) else "default")
    try:
        return await call_next(request)
    finally:
        _SID.reset(token)


@app.middleware("http")
async def _public_limits(request, call_next):
    path = request.url.path.rstrip("/")
    if not public.is_public():
        return await call_next(request)
    if public.is_blocked(path):
        return JSONResponse({"detail": "Not available in the public demo."}, 403)
    if request.method != "POST" or path not in public.HEAVY:
        return await call_next(request)
    if not await public.take_slot():
        return JSONResponse({"detail": public.BUSY}, 503)
    try:
        return await call_next(request)
    finally:
        public.slot.release()


for _r in (data, research, validation, reports, replay):
    app.include_router(_r.router)
