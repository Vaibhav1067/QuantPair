"""Public deployment mode: no keys, no third-party data, no shared files, bounded compute."""
import pytest
from fastapi.testclient import TestClient

from api import public
from api.server import app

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
