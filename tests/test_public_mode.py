"""Public deployment mode: no keys, no third-party data, no shared files, bounded compute."""
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import public
from api.server import app
from quantpair.config import DiscoveryConfig
from quantpair.data import demo_cache
from quantpair.data.demo import DEMO_TICKERS, demo_prices
from quantpair.research.pair_selection import discover_pairs
from quantpair.validation.walk_forward import _DISC_CACHE, _disc_key

H = {"X-Session": "public-test"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("QP_PUBLIC", "1")
    return TestClient(app)


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/providers"), ("POST", "/api/providers/keys"), ("POST", "/api/providers/keys/"),
    ("POST", "/api/providers/test"), ("GET", "/api/live?pairs=A/B"), ("POST", "/api/data/snapshot"),
    ("GET", "/api/experiments"), ("POST", "/api/experiments"), ("POST", "/api/experiments/x/load")])
def test_sensitive_routes_are_refused(client, monkeypatch, method, path):
    from quantpair.data import providers
    monkeypatch.setattr(providers, "set_keys", lambda *a, **k: pytest.fail("keys were written"))
    assert client.request(method, path, json={"finnhub_key": "x"} if method == "POST" else None).status_code == 403


def test_only_demo_data_loads_and_pipeline_runs(client):
    for source in ("live", "alpaca", "snapshot", None):
        assert client.post("/api/data/load", json={"source": source}, headers=H).status_code == 403
    r = client.post("/api/data/load", json={"source": "demo"}, headers=H)
    assert r.status_code == 200 and r.json()["public"] is True
    assert client.post("/api/discovery", json={}, headers=H).status_code == 200


def test_oversized_requests_are_refused(client):
    client.post("/api/data/load", json={"source": "demo"}, headers=H)
    grid = {"entries": [1 + i / 10 for i in range(1, 30)], "exits": [0, 0.5], "lookbacks": [40, 60]}
    assert client.post("/api/robustness", json=grid, headers=H).status_code == 422
    assert client.post("/api/walkforward", json={"walkforward": {"test_days": 1}}, headers=H).status_code == 422


def test_heavy_requests_take_turns(client, monkeypatch):
    client.post("/api/data/load", json={"source": "demo"}, headers=H)
    monkeypatch.setattr(public, "MAX_WAIT_S", 0.3)
    with public.slot:
        assert client.post("/api/discovery", json={}, headers=H).status_code == 503
        assert client.get("/api/status", headers=H).status_code == 200
    assert client.post("/api/discovery", json={}, headers=H).status_code == 200


def test_normal_mode_is_unchanged(monkeypatch):
    monkeypatch.delenv("QP_PUBLIC", raising=False)
    c = TestClient(app)
    assert c.get("/api/providers").status_code == 200
    assert c.get("/api/status", headers=H).json()["public"] is False


def _run(client, steps, path, body=None, sid="replay"):
    r = client.post("/api/run", headers={"X-Session": sid},
                    json={"steps": steps, "path": path, "method": "GET" if body is None else "POST", "body": body})
    assert r.status_code == 200, r.text
    j = r.json()
    return j["status"], json.loads(j["text"]) if "json" in j["type"] else j["text"], j["steps"]


def test_any_machine_can_rebuild_a_visitor_from_their_steps(client):
    steps = []
    for path, body in [("/api/data/load", {"source": "demo"}), ("/api/discovery", {"discovery": {"fdr_q": 0.2}}),
                       ("/api/backtest", {"segment": "validation", "strategy": {"entry_z": 1.8}}),
                       ("/api/walkforward", {"walkforward": {"top_k": 2}})]:
        status, _, steps = _run(client, steps, path, body)
        assert status == 200
    paths = ("/api/status", "/api/discovery", "/api/backtest", "/api/walkforward", "/api/risk",
             "/api/export/trades.csv")
    here = [_run(client, steps, p)[1] for p in paths]
    elsewhere = [_run(client, steps, p, sid="another-machine")[1] for p in paths]
    for a in (here[0], elsewhere[0]):
        a["data"].pop("retrieved_at")
    assert here == elsewhere
    assert here[0]["config"]["discovery"]["fdr_q"] == 0.2 and here[0]["config"]["strategy"]["entry_z"] == 1.8


def test_history_stays_short_and_rejects_anything_unexpected(client):
    steps = _run(client, [], "/api/data/load", {"source": "demo"}, "short")[2]
    for i in range(20):
        steps = _run(client, steps, "/api/config", {"strategy": {"lookback": 40 + i}}, "short")[2]
    assert len(steps) <= 12
    assert _run(client, steps, "/api/status", sid="short-2")[1]["config"]["strategy"]["lookback"] == 59
    for bad in ({"steps": [{"path": "/api/providers/keys", "body": {}}], "path": "/api/status"},
                {"steps": [], "path": "/api/run", "method": "POST"}, {"steps": [{}] * 13, "path": "/api/status"}):
        assert client.post("/api/run", json=bad).status_code == 422
    assert _run(client, [], "/api/providers/keys", {"finnhub_key": "x"})[0] == 403


def test_stored_demo_results_match_a_fresh_computation():
    px = demo_prices()[list(DEMO_TICKERS)]
    _DISC_CACHE.clear()
    windows = demo_cache.default_windows(px.index)
    assert demo_cache.warm(px) == len(windows)
    for start, end in (windows[0], windows[-2]):
        stored = _DISC_CACHE[_disc_key(px.loc[start:end], DiscoveryConfig())]
        fresh = discover_pairs(px.loc[start:end], DiscoveryConfig())
        assert (stored.window, stored.tickers, stored.n_tested, stored.n_eligible) == (
            fresh.window, fresh.tickers, fresh.n_tested, fresh.n_eligible)
        pd.testing.assert_frame_equal(stored.table, fresh.table, check_dtype=False, rtol=1e-6)
    _DISC_CACHE.clear()


def test_settings_sent_back_by_a_browser_still_hit_the_stored_results():
    cfg = DiscoveryConfig()
    from_js = {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in cfg.__dict__.items()}
    assert repr(DiscoveryConfig(**from_js)) == repr(cfg)
