import pytest

from app import app
import network_path as path
from utils import RateLimiter

TRACE = """traceroute to example.com (1.1.1.1), 30 hops max
 1  192.168.1.1  1.217 ms
 2  *
 3  8.8.8.8  10.234 ms
 4  1.1.1.1  11.2 ms
"""


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(path, "budget", RateLimiter(limit=3, window=60))
    monkeypatch.setattr(path, "map_ips", lambda ips: [None] + ips)
    monkeypatch.setattr(path, "measure", lambda target: pytest.fail("unexpected probe"))
    return app.test_client()


def test_hops():
    hops = path.parse_trace(TRACE, "1.1.1.1")
    assert [h["state"] for h in hops] == ["private", "timeout", "router", "destination"]
    assert hops[0]["ip"] is None and hops[2]["latency"] == "10.234"
    windows = "  1    <1 ms   2 ms  3 ms  8.8.8.8\n  2    *   *   *   Request timed out."
    assert path.parse_trace(windows, "1.1.1.1")[0]["latency"] == "<1"


def test_hosted_import_only(client, monkeypatch):
    monkeypatch.setitem(app.jinja_env.globals, "hosted", True)
    assert client.post("/api/traceroute", json={"token": "x"}, headers={"Origin": "http://localhost"}).status_code == 403
    response = client.post("/api/traceroute", json={"output": TRACE, "target": "9.9.9.9"})
    assert response.status_code == 200
    assert response.json["locations"] == [None, "8.8.8.8", "1.1.1.1", "9.9.9.9"]
    assert not response.json["reached"]


def test_live_requires_signed_public_target(client, monkeypatch):
    monkeypatch.setattr(path, "binary", path.Path(__file__))
    with app.app_context():
        token = path.route_signer().dumps({"destination": "1.1.1.1"})
        private = path.route_signer().dumps({"destination": "10.0.0.1"})
    post = lambda t, origin="http://localhost": client.post("/api/traceroute", json={"token": t}, headers={"Origin":origin})
    assert post(token, "https://elsewhere.test").status_code == 403
    assert post(private).status_code == 400
    assert post("bad").status_code == 400
    monkeypatch.setattr(path, "measure", lambda target: TRACE)
    assert post(token).json["reached"]


def test_no_fake_hops(client):
    response = client.post("/api/traceroute", json={"output":"no trace", "target":"1.1.1.1"})
    assert response.status_code == 422
