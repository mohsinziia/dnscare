"""DNS hierarchy trace: resolve a name the way a recursive resolver does,
one step at a time, starting at the root servers.

    root  ->  TLD servers  ->  authoritative servers  ->  answer

Every step is a real, non-recursive query (RD flag off) sent straight to
that server, so the trace shows the actual referrals, glue records and AA
flag. The walker is separate from the network code (`send`, `resolve_host`
are injectable), so it can be unit-tested without internet access.
(Named hierarchy.py because `trace` is a standard-library module.)
"""
import time

TRACE_TYPES = ("A", "AAAA", "MX", "NS", "TXT", "CNAME")
TIMEOUT = 3
MAX_HOPS = 8          # root + TLD + a few delegation levels is plenty
MAX_TRIES = 4         # servers tried per step before giving up

# IANA root server hints (letters A-M). If one is unreachable the next is tried.
ROOT_SERVERS = [
    ("a.root-servers.net", "198.41.0.4"), ("b.root-servers.net", "170.247.170.2"),
    ("c.root-servers.net", "192.33.4.12"), ("d.root-servers.net", "199.7.91.13"),
    ("e.root-servers.net", "192.203.230.10"), ("f.root-servers.net", "192.5.5.241"),
    ("g.root-servers.net", "192.112.36.4"), ("h.root-servers.net", "198.97.190.53"),
    ("i.root-servers.net", "192.36.148.17"), ("j.root-servers.net", "192.58.128.30"),
    ("k.root-servers.net", "193.0.14.129"), ("l.root-servers.net", "199.7.83.42"),
    ("m.root-servers.net", "202.12.27.33"),
]

STAGE_INFO = {
    "root": {
        "title": "Root server",
        "role": "Knows who runs each top-level domain",
        "text": "The 13 root server identities (A to M) sit at the top of the DNS "
                "hierarchy. They hold no records for ordinary domains. They only "
                "answer with a referral: the name servers of the top-level domain "
                "(.com, .org, .pk and so on).",
    },
    "tld": {
        "title": "TLD server",
        "role": "Knows which name servers each domain uses",
        "text": "Top-level domain servers are run by registries. They store the "
                "delegation for every registered domain under them and answer with "
                "a referral to that domain's own name servers, often with glue "
                "records (their IP addresses) so the resolver can continue.",
    },
    "authoritative": {
        "title": "Authoritative server",
        "role": "Holds the domain's actual records",
        "text": "Authoritative servers are the source of truth for a zone. Their "
                "answers carry the AA (authoritative answer) flag, which tells a "
                "resolver the data comes first-hand, not from a cache.",
    },
}


# ------------------------------------------------------------ network layer
def _normalise(resp, ms):
    """dnspython message -> plain dict (the only place that touches dnspython)."""
    import dns.flags
    import dns.rcode
    import dns.rdatatype

    def records(section):
        out = []
        for rrset in section:
            rtype = dns.rdatatype.to_text(rrset.rdtype)
            for rdata in rrset:
                out.append({"name": rrset.name.to_text().lower(), "type": rtype,
                            "ttl": rrset.ttl, "value": rdata.to_text()})
        return out

    glue = {}
    for rrset in resp.additional:
        if rrset.rdtype == dns.rdatatype.A:
            glue.setdefault(rrset.name.to_text().lower(), next(iter(rrset)).address)
    return {"rcode": dns.rcode.to_text(resp.rcode()),
            "aa": bool(resp.flags & dns.flags.AA),
            "answer": records(resp.answer), "authority": records(resp.authority),
            "glue": glue, "latency_ms": ms}


def _send(ip, qname, qtype):
    """One non-recursive query (RD=0) sent directly to `ip`."""
    import dns.flags
    import dns.message
    import dns.query
    import ipaddress
    address = ipaddress.IPv4Address(ip)
    if not address.is_global or address.is_multicast:
        raise ValueError("Only public unicast name servers are supported")
    query = dns.message.make_query(qname, qtype, flags=0)
    start = time.perf_counter()
    resp = dns.query.udp(query, ip, timeout=TIMEOUT)
    if resp.flags & dns.flags.TC:                     # truncated -> retry over TCP
        resp = dns.query.tcp(query, ip, timeout=TIMEOUT)
    return _normalise(resp, int((time.perf_counter() - start) * 1000))


def _resolve_host(name):
    """Find the IPv4 address of a name server that came without glue."""
    import dns.resolver
    r = dns.resolver.Resolver(configure=False)
    r.nameservers = ["8.8.8.8"]
    r.lifetime = TIMEOUT
    try:
        return next(iter(r.resolve(name, "A"))).address
    except Exception:
        return None


# ------------------------------------------------------------------ helpers
def _kind(zone):
    """What kind of server answers for this zone."""
    if zone == ".":
        return "root"
    return "tld" if zone.rstrip(".").count(".") == 0 else "authoritative"


def _is_subzone(child, parent):
    child, parent = child.lower(), parent.lower()
    return child != parent and (parent == "." or child.endswith("." + parent))


def _dig(ip, domain, qtype):
    return f"dig +norecurse {qtype} {domain} @{ip}"


def _fmt_exc(exc):
    return exc.__class__.__name__ if not str(exc) else f"{exc.__class__.__name__}: {exc}"


# ----------------------------------------------------------------- the walk
def trace(domain, qtype="A", send=None, resolve_host=None, roots=None):
    """Walk the hierarchy from the root. Returns a JSON-friendly dict."""
    send = send or _send
    resolve_host = resolve_host or _resolve_host
    candidates = [{"name": n, "ip": ip} for n, ip in (roots or ROOT_SERVERS)]
    qname = domain.rstrip(".") + "."
    zone, steps = ".", []
    started = time.perf_counter()

    for hop in range(1, MAX_HOPS + 1):
        step = {"n": hop, "kind": _kind(zone), "zone": zone, "query": f"{qtype} {domain}",
                "server": None, "tried": [], "outcome": "error"}
        resp = None
        for cand in candidates[:MAX_TRIES]:
            try:
                got = send(cand["ip"], qname, qtype)
            except Exception as exc:                       # timeout, refused, bad packet...
                step["tried"].append({"server": cand, "error": _fmt_exc(exc)})
                continue
            if got["rcode"] in ("SERVFAIL", "REFUSED"):    # lame server: try the next
                step["tried"].append({"server": cand, "error": got["rcode"]})
                continue
            resp, step["server"] = got, cand
            break
        steps.append(step)
        if resp is None:
            step["error"] = "No server for this zone answered."
            break

        step.update(rcode=resp["rcode"], aa=resp["aa"], latency_ms=resp["latency_ms"],
                    dig=_dig(step["server"]["ip"], domain, qtype))
        ns = [r for r in resp["authority"] if r["type"] == "NS"]

        if resp["rcode"] == "NXDOMAIN":
            step["outcome"] = "nxdomain"
            break
        if resp["answer"]:
            step["outcome"], step["answers"] = "answer", resp["answer"]
            break
        if not ns:                                         # NOERROR, nothing to give
            step["outcome"] = "nodata"
            break

        child = ns[0]["name"]
        if not _is_subzone(child, zone):                   # sideways/upward = loop guard
            step["error"] = f"Unexpected referral to {child} from {zone}."
            break
        nxt = []
        for rec in ns:
            host = rec["value"].lower()
            ip = resp["glue"].get(host)
            glued = ip is not None
            if ip is None and len(nxt) < MAX_TRIES:
                ip = resolve_host(host.rstrip("."))
            if ip:
                nxt.append({"name": host.rstrip("."), "ip": ip, "glue": glued})
        step["outcome"] = "referral"
        step["referral"] = {"zone": child, "ns": nxt,
                            "ns_names": [r["value"].rstrip(".") for r in ns]}
        if not nxt:
            step["outcome"], step["error"] = "error", "None of the name servers could be resolved."
            break
        candidates, zone = nxt, child

    last = steps[-1]
    return {"domain": domain, "qtype": qtype, "steps": steps, "outcome": last["outcome"],
            "ok": last["outcome"] in ("answer", "nxdomain", "nodata"),
            "total_ms": int((time.perf_counter() - started) * 1000),
            "cname": next((a["value"] for a in last.get("answers", [])
                           if a["type"] == "CNAME" and qtype != "CNAME"), None),
            "cmd": f"dig +trace {qtype} {domain}"}
