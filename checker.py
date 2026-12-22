"""DNS queries (dnspython) and result building. run_check() is the single
entry point used by both the web UI and the monitoring scheduler."""
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import dns.exception
import dns.resolver

from resolvers import RESOLVERS
from rules import DEFINITIVE, evaluate
from utils import iso, to_unicode

RECORD_TYPES = ["A", "AAAA", "NS", "MX", "TXT", "CNAME", "SOA"]
TIMEOUT = 3          # FR-8: seconds before a query gives up
MAX_WORKERS = 32     # one wave of threads, so a full check stays near 3 s
MAX_MX_HOSTS = 5


def _outcome(status, start, values=None, ttl=None, **extra):
    out = {"status": status, "values": values or [], "ttl": ttl,
           "latency_ms": int((time.perf_counter() - start) * 1000)}
    out.update(extra)
    return out


def query(name, rtype, resolver_ip):
    """Ask one resolver one question. Never raises (FR-9)."""
    r = dns.resolver.Resolver(configure=False)   # ignore system settings
    r.nameservers = [resolver_ip]
    r.timeout = 1.5                              # per try
    r.lifetime = TIMEOUT                         # total before giving up
    start = time.perf_counter()
    try:
        ans = r.resolve(name, rtype)
        if rtype == "TXT":                       # join the 255-byte chunks
            values = sorted(b"".join(rr.strings).decode("utf-8", "replace") for rr in ans)
        else:
            values = sorted(rr.to_text() for rr in ans)
        via_cname = rtype != "CNAME" and ans.canonical_name != ans.qname
        return _outcome("OK", start, values, ans.rrset.ttl, via_cname=via_cname)
    except dns.resolver.NXDOMAIN:
        return _outcome("NXDOMAIN", start)
    except dns.resolver.NoAnswer:
        return _outcome("NO_ANSWER", start)
    except dns.resolver.NoNameservers:           # SERVFAIL / REFUSED
        return _outcome("SERVFAIL", start)
    except dns.exception.Timeout:
        return _outcome("TIMEOUT", start)
    except Exception as exc:                     # never crash a check
        return _outcome("ERROR", start, error=str(exc)[:200])


def _mx_hostnames(records):
    """Hostnames from MX answers, skipping the null MX ('0 .')."""
    hosts = set()
    for response in records["MX"].values():
        if response["status"] == "OK":
            for record in response["values"]:
                parts = record.split()
                if len(parts) == 2 and parts[1] != ".":
                    hostname = parts[1].rstrip(".").lower()
                    hosts.add(hostname)
    return sorted(hosts)[:MAX_MX_HOSTS]


def _lookup_host(host, resolvers):
    """R7 helper: A then AAAA for one MX host. Falls through to the next
    resolver only when one fails outright, so a single flaky resolver does
    not cause a false alarm."""
    result = {}
    for rtype in ("A", "AAAA"):
        out = None
        for res in resolvers:
            out = query(host, rtype, res["ip"])
            if out["status"] in DEFINITIVE:
                break
        result[rtype] = out
        if out["status"] == "OK":
            break
    return host, result


def run_check(domain, resolvers=None):
    """Run every query in parallel, build the result dict, apply the rules."""
    resolvers = resolvers or RESOLVERS
    started = time.perf_counter()
    specs = [(t, domain, t) for t in RECORD_TYPES]
    specs.append(("DMARC", f"_dmarc.{domain}", "TXT"))     # FR-6
    records = {key: {} for key, _, _ in specs}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(query, qname, qtype, res["ip"]): (key, res["name"])
                   for key, qname, qtype in specs for res in resolvers}
        for fut in as_completed(futures):
            key, rname = futures[fut]
            records[key][rname] = fut.result()

        hosts = _mx_hostnames(records)
        mx_hosts = dict(pool.map(lambda h: _lookup_host(h, resolvers), hosts))

    for key in records:                          # stable resolver order
        records[key] = {r["name"]: records[key][r["name"]] for r in resolvers}

    result = {
        "domain": domain,
        "domain_display": to_unicode(domain),
        "checked_at": iso(),
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "resolvers": [dict(r) for r in resolvers],
        "records": records,
        "mx_hosts": mx_hosts,
    }
    return evaluate(result)
