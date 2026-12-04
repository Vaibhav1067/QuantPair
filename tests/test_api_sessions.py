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
