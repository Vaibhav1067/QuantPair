"""Real-network checks against Alpaca/Finnhub. Skipped unless keys are in the environment (or .env).

Run:  python -m pytest -q tests/test_providers_live.py   (with keys set)
"""
import os

import pytest

from quantpair.data import providers as pv

pv.load_env_file()
HAS_ALPACA = bool(os.environ.get("ALPACA_API_KEY_ID") and os.environ.get("ALPACA_API_SECRET_KEY"))
HAS_FINNHUB = bool(os.environ.get("FINNHUB_API_KEY"))


@pytest.mark.skipif(not HAS_ALPACA, reason="no Alpaca keys")
def test_alpaca_history_and_quote():
    data = pv.fetch_prices_alpaca(["SPY", "QQQ"], "2024-01-01", "2024-03-01", feed="iex")
    assert {"SPY", "QQQ"} <= set(data.prices.columns) and len(data.prices) > 30
    q = pv.latest_quotes(["SPY"], "alpaca")["SPY"]
    assert q.price > 0


@pytest.mark.skipif(not HAS_FINNHUB, reason="no Finnhub key")
def test_finnhub_quote():
    q = pv.latest_quotes(["SPY"], "finnhub")["SPY"]
    assert q.price > 0
