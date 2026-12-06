"""Authoritative server analyzer tests with a fake network."""
from authns import analyze, evaluate_servers

SOA = lambda serial: [{"name": "example.com.", "type": "SOA", "ttl": 3600,
                       "value": f"ns1.example.com. admin.example.com. {serial} 7200 3600 1209600 300"}]


def trace_ok(parent=("ns1.example.com", "ns2.example.com"), child=("ns1.example.com", "ns2.example.com"),
             ips=None):
    ips = ips or {"ns1.example.com": "192.0.2.1", "ns2.example.com": "198.51.100.1"}
    return lambda domain, qtype: {"steps": [
        {"outcome": "referral", "referral": {"zone": "example.com.", "ns": [
            {"name": n, "ip": ips[n], "glue": True} for n in parent if n in ips]}},
        {"outcome": "answer", "answers": [{"name": "example.com.", "type": "NS", "ttl": 1, "value": c + "."}
                                          for c in child]}]}


def reply(serial=2026120601, aa=True, rcode="NOERROR", ms=12):
    return {"rcode": rcode, "aa": aa, "answer": SOA(serial) if rcode == "NOERROR" else [],
            "authority": [], "glue": {}, "latency_ms": ms}


def run(servers, **kw):
    def send(ip, q, t):
        item = servers[ip]
        if isinstance(item, Exception):
            raise item
        return item() if callable(item) else item
    return analyze("example.com", send=send, resolve_host=lambda n: None, **kw)


def ids(r):
    return [f["id"] for f in r["findings"]]


def test_all_healthy():
    r = run({"192.0.2.1": reply(), "198.51.100.1": reply()}, trace_fn=trace_ok())
    assert r["applicable"] and ids(r) == ["R22"] and r["status"] == "Healthy"
    assert all(s["status"] == "healthy" and len(s["probes"]) == 3 for s in r["servers"])
    assert r["networks"] == 2


def test_r16_lame_server_without_aa_flag():
    r = run({"192.0.2.1": reply(), "198.51.100.1": reply(aa=False)}, trace_fn=trace_ok())
    assert "R16" in ids(r) and r["status"] == "Broken"
    assert [s["status"] for s in r["servers"]] == ["healthy", "lame"]


def test_r16_unreachable_server():
    r = run({"192.0.2.1": reply(), "198.51.100.1": TimeoutError("timed out")}, trace_fn=trace_ok())
    assert "R16" in ids(r)
    assert r["servers"][1]["status"] == "failed" and "Timeout" in r["servers"][1]["error"]


def test_r17_serial_mismatch():
    r = run({"192.0.2.1": reply(2026120601), "198.51.100.1": reply(2026120500)}, trace_fn=trace_ok())
    assert ids(r) == ["R17"] and r["status"] == "Needs attention"


def test_r18_parent_child_mismatch():
    t = trace_ok(parent=("ns1.example.com", "ns2.example.com"), child=("ns1.example.com", "ns3.example.com"),
                 ips={"ns1.example.com": "192.0.2.1", "ns2.example.com": "198.51.100.1"})
    r = run({"192.0.2.1": reply(), "198.51.100.1": reply()}, trace_fn=t)
    f = [x for x in r["findings"] if x["id"] == "R18"][0]
    assert any("ns2.example.com" in e for e in f["evidence"]) and any("ns3.example.com" in e for e in f["evidence"])
    assert [s["status"] for s in r["servers"]].count("unresolved") == 1 and "R21" in ids(r)


def test_r19_same_network():
    t = trace_ok(ips={"ns1.example.com": "192.0.2.1", "ns2.example.com": "192.0.2.200"})
    r = run({"192.0.2.1": reply(), "192.0.2.200": reply()}, trace_fn=t)
    assert ids(r) == ["R19"] and r["networks"] == 1


def test_r20_unstable_server():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 2:
            raise TimeoutError("timed out")
        return reply()
    r = run({"192.0.2.1": flaky, "198.51.100.1": reply()}, trace_fn=trace_ok())
    assert ids(r) == ["R20"] and r["servers"][0]["status"] == "unstable" and r["servers"][0]["loss"] == 1


def test_not_applicable_for_subdomain_and_nxdomain():
    nodata = lambda d, t: {"steps": [{"outcome": "nodata"}]}
    nx = lambda d, t: {"steps": [{"outcome": "nxdomain"}]}
    assert "not a zone apex" in analyze("www.example.com", trace_fn=nodata)["reason"]
    assert "does not exist" in analyze("nope.example", trace_fn=nx)["reason"]


def test_command_gets_domain_filled_in():
    r = run({"192.0.2.1": reply(), "198.51.100.1": reply(aa=False)}, trace_fn=trace_ok())
    assert "{domain}" not in r["findings"][0]["command"] and "example.com" in r["findings"][0]["command"]


def test_evaluate_servers_is_pure():
    s = [{"name": "a", "ip": "1.1.1.1", "net": "1.1.1.0/24", "status": "healthy", "serial": 1, "probes": [], "loss": 0}]
    assert [f["id"] for f in evaluate_servers(s, ["a"], ["a"])] == ["R22"]
