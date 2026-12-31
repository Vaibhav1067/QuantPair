"""Restrictions for a public deployment, switched on with QP_PUBLIC=1.

Visitors get the synthetic demo data and the whole research pipeline. Anything that touches provider
keys, third-party market data or files shared between users is refused, and heavy computations take
turns so that one visitor cannot exhaust a small server.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time

from fastapi import HTTPException

BLOCKED = ("/api/providers", "/api/live", "/api/data/snapshot", "/api/experiments")
HEAVY = {"/api/discovery", "/api/signals", "/api/backtest", "/api/splits", "/api/robustness", "/api/ml",
         "/api/walkforward", "/api/risk/cost-stress"}
MAX_WAIT_S, MAX_GRID, MAX_WINDOWS = 30.0, 60, 60
BUSY = "The demo server is busy. Please try again in a minute."
slot = threading.BoundedSemaphore(1)


def is_public() -> bool:
    return os.environ.get("QP_PUBLIC", "") == "1"


def is_blocked(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in BLOCKED)


async def take_slot() -> bool:
    """Wait for the compute slot without blocking the event loop."""
    deadline = time.monotonic() + MAX_WAIT_S
    while not slot.acquire(blocking=False):
        if time.monotonic() > deadline:
            return False
        await asyncio.sleep(0.2)
    return True


def limit(value: int, maximum: int, what: str) -> None:
    if is_public() and value > maximum:
        raise HTTPException(422, f"The public demo allows at most {maximum} {what} (requested {value}).")
