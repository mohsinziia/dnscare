"""Hand-written result dictionaries for tests (no network needed)."""
import copy

from rules import evaluate

RESOLVERS = [{"name": "Google", "ip": "8.8.8.8"}, {"name": "Cloudflare", "ip": "1.1.1.1"},
             {"name": "Quad9", "ip": "9.9.9.9"}, {"name": "OpenDNS", "ip": "208.67.222.222"}]
NAMES = [r["name"] for r in RESOLVERS]


def ok(values, ttl=300, ms=20, **kw):
    return {"status": "OK", "values": list(values), "ttl": ttl, "latency_ms": ms, **kw}


def st(status, ms=20):
    return {"status": status, "values": [], "ttl": None, "latency_ms": 3000 if status == "TIMEOUT" else ms}


def healthy_records():
    return {
        "A": ok(["93.184.216.34"]), "AAAA": ok(["2606:2800:220:1::1"]),
        "NS": ok(["a.iana-servers.net.", "b.iana-servers.net."], 3600),
        "MX": ok(["10 mail.example.com."]), "TXT": ok(["v=spf1 -all"]),
        "CNAME": st("NO_ANSWER"), "SOA": ok(["ns. admin. 1 7200 3600 1209600 3600"], 3600),
        "DMARC": ok(["v=DMARC1; p=none"]),
    }


def make_result(domain="example.com", **overrides):
    """Healthy baseline. Each override is one outcome (all resolvers) or a
    {resolver_name: outcome} dict. Use mx_hosts=... to replace MX host data."""
    mx_hosts = overrides.pop("mx_hosts", {"mail.example.com": {"A": ok(["192.0.2.25"])}})
    base = healthy_records()
    base.update(overrides)
    records = {}
    for key, val in base.items():
        per = val if set(val) <= set(NAMES) else {n: copy.deepcopy(val) for n in NAMES}
        records[key] = {n: per[n] for n in NAMES if n in per}
    return {"domain": domain, "domain_display": domain, "checked_at": "2026-12-01T10:30:00Z",
            "duration_ms": 1840, "resolvers": copy.deepcopy(RESOLVERS),
            "records": records, "mx_hosts": mx_hosts}


def evaluated(domain="example.com", **overrides):
    return evaluate(make_result(domain, **overrides))


def ids(result):
    return [f["id"] for f in result["findings"]]
