from fastapi.testclient import TestClient

from api.server import app


def test_sessions_do_not_share_state():
    c = TestClient(app)
    a, b = {"X-Session": "alice-1"}, {"X-Session": "bob-1"}
    c.post("/api/config", json={"universe": ["KO", "PEP"]}, headers=a)
    c.post("/api/config", json={"universe": ["XOM", "CVX"]}, headers=b)
    assert c.get("/api/status", headers=a).json()["config"]["universe"] == ["KO", "PEP"]
    assert c.get("/api/status", headers=b).json()["config"]["universe"] == ["XOM", "CVX"]
    # download links carry the id as a cookie instead of a header
    c.cookies.set("qp_sid", "alice-1")
    assert c.get("/api/status").json()["config"]["universe"] == ["KO", "PEP"]


def test_bad_session_id_falls_back_to_default():
    c = TestClient(app)
    r = c.get("/api/status", headers={"X-Session": "../../etc/passwd"})
    assert r.status_code == 200


def test_walkforward_runs_as_background_job(monkeypatch):
    import time
    from types import SimpleNamespace

    import api.routes.data as srv
    from tests.conftest import make_prices

    snap = SimpleNamespace(prices=make_prices(), is_snapshot=True, source="test", retrieved_at="", failed=[])
    monkeypatch.setattr(srv, "load_snapshot", lambda: snap)
    c, h = TestClient(app), {"X-Session": "wf-job"}
    c.post("/api/config", json={"universe": ["Y", "X", "W"], "discovery": {"min_obs": 150}}, headers=h)
    assert c.post("/api/data/load", json={"source": "snapshot"}, headers=h).status_code == 200
    job = c.post("/api/walkforward", json={"walkforward": {"train_days": 200, "test_days": 60}}, headers=h).json()
    assert job["state"] == "running"
    for _ in range(300):
        job = c.get(f"/api/jobs/{job['id']}").json()
        if job["state"] != "running":
            break
        time.sleep(0.2)
    assert job["state"] == "done", job
    out = c.get("/api/walkforward", headers=h).json()
    assert out["ran"] and out["summary"]["windows"] >= 1


def test_discovery_table_exposes_johansen_and_break(monkeypatch):
    from types import SimpleNamespace

    import api.routes.data as srv
    from tests.conftest import make_prices

    snap = SimpleNamespace(prices=make_prices(), is_snapshot=True, source="test", retrieved_at="", failed=[])
    monkeypatch.setattr(srv, "load_snapshot", lambda: snap)
    c, h = TestClient(app), {"X-Session": "disc-cols"}
    c.post("/api/config", json={"universe": ["Y", "X", "W"], "discovery": {"min_obs": 150}}, headers=h)
    c.post("/api/data/load", json={"source": "snapshot"}, headers=h)
    c.post("/api/discovery", json={}, headers=h)
    row = c.get("/api/discovery", headers=h).json()["rows"][0]
    assert {"johansen_pass", "break_pvalue"} <= row.keys()


def test_demo_data_finds_planted_pairs():
    c, h = TestClient(app), {"X-Session": "demo"}
    assert c.post("/api/data/load", json={"source": "demo"}, headers=h).status_code == 200
    c.post("/api/discovery", json={}, headers=h)
    elig = {r["pair"] for r in c.get("/api/discovery", headers=h).json()["rows"] if r["eligible"]}
    assert {"SYN1/SYN2", "SYN3/SYN4"} <= elig and "SYN7/SYN8" not in elig
