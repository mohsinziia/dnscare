import globe
from app import app


def test_public_answer_only():
    records = {"A": {"Google": {"status": "OK", "values": ["127.0.0.1", "10.0.0.1", "224.0.0.1"]}}}
    report = {"domain": "example.com", "records": records}
    assert globe.points("check", report) == []
    records["AAAA"] = {"Google": {"status": "OK", "values": ["2606:4700:4700::1111"]}}
    assert globe.points("check", report) == [["Answer", "example.com", "2606:4700:4700::1111"]]


def test_trace_uses_responding_servers_only():
    report = {"domain": "example.com", "steps": [
        {"kind": "root", "server": {"name": "a.root-servers.net", "ip": "198.41.0.4"}},
        {"kind": "tld", "server": None, "tried": [{"ip": "8.8.8.8"}]}
    ]}
    assert globe.points("trace", report) == [["Root", "a.root-servers.net", "198.41.0.4"]]


def test_map_signature_and_partial_outage(monkeypatch):
    with app.app_context():
        token = globe.signer().dumps(["8.8.8.8", "1.1.1.1"])
    seen = []
    def mock_lookup(ip, hour):
        seen.append(ip)
        if ip == "8.8.8.8":
            raise TimeoutError()
        return {"lat": 0, "lon": 0, "place": "Test"}
    monkeypatch.setattr(globe, "lookup", mock_lookup)
    client = app.test_client()
    assert client.post("/api/map", json={"token": "bad"}).status_code == 400
    assert not seen
    response = client.post("/api/map", json={"token": token})
    assert response.status_code == 200
    assert response.json[1] is None
    assert response.json[0]["place"] == response.json[2]["place"] == "Test"
    assert set(seen) == {"", "8.8.8.8", "1.1.1.1"}


def test_companion_prefers_only_an_observed_address():
    report = {"domain":"example.com", "records":{"A":{"Google":{
        "status":"OK","values":["1.1.1.1","8.8.8.8"]}}}}
    for candidate, expected in [("8.8.8.8","8.8.8.8"),("9.9.9.9","1.1.1.1")]:
        with app.test_request_context("/check?preferred="+candidate):
            rows, token = globe.map_report("check",report)
            assert rows[-1][-1] == expected
            assert globe.signer().loads(token) == [expected]


def test_coincident_servers_keep_distinct_rows():
    from flask import render_template
    report = {"domain":"example.com", "servers":[
        {"ip":"8.8.8.8","name":"ns1.example.com","avg_ms":0},
        {"ip":"8.8.4.4","name":"ns2.example.com","avg_ms":18}]}
    with app.test_request_context("/servers"):
        html = render_template("_globe.html",mode="servers",report=report)
        assert 'data-step="1" data-time="0"' in html
        assert 'data-step="2" data-time="18"' in html
        assert html.count("data-layer=") == 5


def test_lookup_returns_public_origin_for_click_details(monkeypatch):
    from io import BytesIO
    monkeypatch.setattr(globe, "tls", lambda: None)
    monkeypatch.setattr(globe, "urlopen", lambda *args, **kwargs: BytesIO(
        b'{"success":true,"ip":"1.1.1.1","latitude":1,"longitude":2,"city":"Test"}'))
    assert globe.lookup("", -1)["ip"] == "1.1.1.1"
    assert globe.lookup("8.8.8.8", -1)["ip"] == "8.8.8.8"
