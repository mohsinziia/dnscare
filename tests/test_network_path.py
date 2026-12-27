import sys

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
    monkeypatch.setattr(path, "binary", path.Path(sys.executable))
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


def test_capability_is_read_only_and_site_scoped(client, monkeypatch):
    monkeypatch.setattr(path, "binary", path.Path(sys.executable))
    url = "/api/route-support"
    site = {"Origin": app.config["DNSCARE_SITE"]}
    assert client.get(url).status_code == 403
    assert client.get(url, headers={"Origin": "https://unrelated.example"}).status_code == 403
    assert client.get(url, headers=site, base_url="http://example.com").status_code == 403
    assert client.get(url, headers=site, environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    assert client.options(url, headers=site).headers["Access-Control-Allow-Origin"] == site["Origin"]
    assert client.get(url, headers=site).json == {"dnscare": True, "available": True}
    monkeypatch.setattr(path, "binary", path.Path("missing-tool"))
    assert client.get(url, headers=site).json["available"] is False
    monkeypatch.setitem(app.jinja_env.globals, "hosted", True)
    assert client.get(url, headers=site).status_code == 403


@pytest.mark.parametrize("windows", [True, False])
def test_platform_command_preserves_partial_data(monkeypatch, windows):
    monkeypatch.setattr(path, "WINDOWS", windows)
    def run(args, **kwargs):
        flags = ["-4", "-d", "-h", "30", "-w", "350"] if windows else [
            "-n", "-q", "1", "-w", "1", "-m", "30"]
        assert args == [str(path.binary), *flags, "1.1.1.1"]
        assert kwargs["timeout"] == 40 and not kwargs.get("shell")
        raise path.subprocess.TimeoutExpired(args, 40, output=b"  1   *   *   *\n")
    monkeypatch.setattr(path.subprocess, "run", run)
    assert path.measure("1.1.1.1").strip() == "1   *   *   *"


def test_windows_route_and_privacy(client):
    output = ("Tracing route to 1.1.1.1\n"
              "  1    <1 ms    <1 ms     1 ms  192.168.0.1\n"
              "  2     *        *        *     Request timed out.\n"
              "  3    15 ms    16 ms    13 ms  1.1.1.1\nTrace complete.")
    route = client.post("/api/traceroute", json={"target":"1.1.1.1", "output":output})
    assert route.json["reached"]
    assert route.json["locations"] == [None, "1.1.1.1"]
    assert b"192.168.0.1" not in route.data
    assert [h["state"] for h in route.json["hops"]] == ["private","timeout","destination"]
