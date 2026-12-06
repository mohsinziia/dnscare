"""Trace walker tests with a fake network (no internet, no dnspython)."""
from hierarchy import trace

ROOT, TLD, AUTH = "198.41.0.4", "192.5.6.30", "203.0.113.53"


def resp(rcode="NOERROR", aa=False, answer=(), authority=(), glue=None, ms=10):
    return {"rcode": rcode, "aa": aa, "answer": list(answer), "authority": list(authority),
            "glue": glue or {}, "latency_ms": ms}


def ns(zone, *hosts):
    return [{"name": zone, "type": "NS", "ttl": 172800, "value": h} for h in hosts]


def network(**overrides):
    table = {
        ROOT: resp(authority=ns("com.", "a.gtld-servers.net."), glue={"a.gtld-servers.net.": TLD}),
        TLD: resp(authority=ns("example.com.", "ns1.example.com."), glue={"ns1.example.com.": AUTH}),
        AUTH: resp(aa=True, answer=[{"name": "example.com.", "type": "A", "ttl": 300, "value": "93.184.216.34"}]),
    }
    table.update(overrides)

    def send(ip, qname, qtype):
        item = table[ip]
        if isinstance(item, Exception):
            raise item
        return item
    return send


def test_full_walk_root_tld_authoritative_answer():
    t = trace("example.com", "A", send=network(), roots=[("a.root", ROOT)])
    assert t["ok"] and t["outcome"] == "answer"
    assert [s["kind"] for s in t["steps"]] == ["root", "tld", "authoritative"]
    assert [s["outcome"] for s in t["steps"]] == ["referral", "referral", "answer"]
    assert t["steps"][0]["referral"]["zone"] == "com."
    assert t["steps"][1]["referral"]["ns"][0]["glue"] is True
    assert t["steps"][2]["aa"] is True and t["steps"][2]["answers"][0]["value"] == "93.184.216.34"
    assert t["steps"][0]["dig"] == f"dig +norecurse A example.com @{ROOT}"


def test_failover_to_next_root_server_is_recorded():
    send = network(**{"1.1.1.1": TimeoutError("timed out")})
    t = trace("example.com", send=send, roots=[("bad.root", "1.1.1.1"), ("a.root", ROOT)])
    assert t["ok"] and t["steps"][0]["server"]["ip"] == ROOT
    assert t["steps"][0]["tried"][0]["server"]["ip"] == "1.1.1.1"


def test_glueless_referral_resolves_name_server_separately():
    send = network(**{TLD: resp(authority=ns("example.com.", "ns1.elsewhere.net."))})
    seen = []
    t = trace("example.com", send=send, roots=[("a.root", ROOT)],
              resolve_host=lambda name: seen.append(name) or AUTH)
    assert t["ok"] and seen == ["ns1.elsewhere.net"]
    assert t["steps"][1]["referral"]["ns"][0]["glue"] is False


def test_nxdomain_from_tld_ends_the_walk():
    send = network(**{TLD: resp(rcode="NXDOMAIN", aa=True)})
    t = trace("nothere.com", send=send, roots=[("a.root", ROOT)])
    assert t["ok"] and t["outcome"] == "nxdomain" and len(t["steps"]) == 2


def test_nodata_when_name_exists_without_that_type():
    send = network(**{AUTH: resp(aa=True, authority=[{"name": "example.com.", "type": "SOA", "ttl": 1, "value": "x"}])})
    assert trace("example.com", "MX", send=send, roots=[("a.root", ROOT)])["outcome"] == "nodata"


def test_lame_server_servfail_is_skipped():
    send = network(**{"9.9.9.9": resp(rcode="SERVFAIL")})
    t = trace("example.com", send=send, roots=[("lame", "9.9.9.9"), ("a.root", ROOT)])
    assert t["ok"] and t["steps"][0]["tried"][0]["error"] == "SERVFAIL"


def test_everything_down_reports_error_not_crash():
    send = network(**{ROOT: OSError("network unreachable")})
    t = trace("example.com", send=send, roots=[("a.root", ROOT)])
    assert not t["ok"] and t["steps"][0]["outcome"] == "error" and t["steps"][0]["tried"]


def test_sideways_referral_is_stopped():
    loop = resp(authority=ns("com.", "a.gtld-servers.net."), glue={"a.gtld-servers.net.": TLD})
    t = trace("example.com", send=network(**{TLD: loop}), roots=[("a.root", ROOT)])
    assert not t["ok"] and "Unexpected referral" in t["steps"][1]["error"]


def test_cname_answer_is_surfaced():
    cname = resp(aa=True, answer=[{"name": "www.example.com.", "type": "CNAME", "ttl": 60, "value": "edge.cdn.net."}])
    t = trace("www.example.com", send=network(**{AUTH: cname}), roots=[("a.root", ROOT)])
    assert t["cname"] == "edge.cdn.net."
