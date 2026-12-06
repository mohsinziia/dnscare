"""Authoritative name server analyzer (PRD stretch rules R16 and R17, plus more).

Finds a domain's delegation with the hierarchy trace (parent side), asks every
name server directly for the zone's SOA with recursion off, and checks:

  R16  lame or unreachable server       (no answer, or answer without the AA flag)
  R17  SOA serial mismatch              (zone out of sync between servers)
  R18  parent and child NS sets differ  (delegation drift)
  R19  all servers on one /24 network   (single point of failure)
  R20  unstable server                  (some of several probes got no answer)
  R21  name server name has no address

Network access is injectable (`send`, `resolve_host`, `trace_fn`) so the logic
is unit-tested without internet.
"""
import ipaddress
import time
from concurrent.futures import ThreadPoolExecutor

import hierarchy
from rules import finding, overall_status

PROBES = 3
MAX_SERVERS = 8


# ------------------------------------------------------------------ helpers
def _net24(ip):
    try:
        return str(ipaddress.ip_network(f"{ip}/24", strict=False))
    except ValueError:
        return None


def _serial(answers):
    for a in answers:
        if a["type"] == "SOA":
            parts = a["value"].split()
            if len(parts) >= 3 and parts[2].isdigit():
                return int(parts[2])
    return None


def _probe_server(server, domain, send):
    """Ask one server for the zone SOA PROBES times; summarise the replies."""
    probes, last = [], None
    for _ in range(PROBES):
        try:
            resp = send(server["ip"], domain.rstrip(".") + ".", "SOA")
            probes.append({"ok": True, "ms": resp["latency_ms"]})
            last = resp
        except Exception as exc:
            probes.append({"ok": False, "error": hierarchy._fmt_exc(exc)})
    ok_ms = [p["ms"] for p in probes if p["ok"]]
    out = dict(server, probes=probes, loss=sum(1 for p in probes if not p["ok"]),
               avg_ms=int(sum(ok_ms) / len(ok_ms)) if ok_ms else None,
               rcode=None, aa=False, serial=None)
    if last is None:
        out["status"] = "failed"
        out["error"] = next((p["error"] for p in probes if not p["ok"]), "No response")
        return out
    out.update(rcode=last["rcode"], aa=last["aa"], serial=_serial(last["answer"]))
    if last["rcode"] != "NOERROR" or not last["aa"] or out["serial"] is None:
        out["status"] = "lame"
        out["error"] = (f"Answered {last['rcode']}" if last["rcode"] != "NOERROR"
                        else "Answered without the AA flag" if not last["aa"]
                        else "Answer had no SOA record")
    elif out["loss"]:
        out["status"] = "unstable"
    else:
        out["status"] = "healthy"
    return out


# ------------------------------------------------------------------ rules
def evaluate_servers(servers, parent_ns, child_ns):
    """Pure function: server rows + delegation sets -> findings."""
    f = []
    bad = [s for s in servers if s["status"] in ("failed", "lame")]
    if bad:
        f.append(finding(
            "R16", "error", "A name server is not answering authoritatively",
            "These servers are listed for the domain but did not give an "
            "authoritative answer (no reply, or a reply without the AA flag). "
            "Resolvers that pick them get slow or failed lookups.",
            "Check that the server is running, reachable on UDP and TCP port 53, "
            "and configured to serve this zone. Remove it from the NS list if it is retired.",
            command=f"dig +norecurse SOA {{domain}} @{bad[0]['ip']}", code="LAME",
            evidence=[f"{s['name']} ({s['ip']}): {s['error']}" for s in bad]))
    serials = {s["serial"] for s in servers if s["serial"] is not None}
    if len(serials) > 1:
        f.append(finding(
            "R17", "warning", "SOA serial numbers differ between servers",
            "The zone is out of sync: some servers hold an older copy. This is normal "
            "for a few minutes after a change, but not if it lasts.",
            "Check zone transfers (AXFR/IXFR and NOTIFY) from the primary to the secondaries.",
            command="dig +norecurse SOA {domain} @<each server>",
            evidence=[f"{s['name']}: serial {s['serial']}" for s in servers if s["serial"] is not None]))
    if parent_ns and child_ns and set(parent_ns) != set(child_ns):
        only_p = sorted(set(parent_ns) - set(child_ns))
        only_c = sorted(set(child_ns) - set(parent_ns))
        f.append(finding(
            "R18", "warning", "Parent and zone disagree about the name servers",
            "The registry (parent) delegates to one set of name servers, while the zone "
            "itself lists another. Resolvers may get different answers depending on which they trust.",
            "Make the NS records at your registrar and inside the zone identical.",
            command="dig +norecurse NS {domain} @<parent server>",
            evidence=[f"Only at parent: {', '.join(only_p) or '(none)'}",
                      f"Only in zone: {', '.join(only_c) or '(none)'}"]))
    nets = {s["net"] for s in servers if s.get("net")}
    if len([s for s in servers if s.get("ip")]) >= 2 and len(nets) == 1:
        f.append(finding(
            "R19", "warning", "All name servers are on one network",
            "Every server sits in the same /24 address block, so one network outage "
            "takes the whole domain offline.",
            "Host at least one name server on a different network or provider.",
            evidence=[f"{s['name']}: {s['ip']}" for s in servers if s.get("ip")]))
    flaky = [s for s in servers if s["status"] == "unstable"]
    if flaky:
        f.append(finding(
            "R20", "warning", "A name server answers inconsistently",
            "Some of the repeated queries to these servers got no answer, which points "
            "to packet loss, rate limiting or an overloaded server.",
            "Check the server's load, firewall and rate-limit settings.",
            evidence=[f"{s['name']}: {s['loss']} of {len(s['probes'])} probes failed" for s in flaky]))
    missing = [s for s in servers if s["status"] == "unresolved"]
    if missing:
        f.append(finding(
            "R21", "error", "A name server name has no IP address",
            "The NS record points at a hostname that does not resolve, so nobody can reach that server.",
            "Fix the hostname in the NS record, or add an A record (glue) for it.",
            evidence=[f"No address: {s['name']}" for s in missing]))
    if not f:
        f = [finding("R22", "ok", "All name servers are healthy",
                     "Every name server answered authoritatively with the same SOA serial.", "")]
    return f


# ------------------------------------------------------------------ analyze
def analyze(domain, send=None, resolve_host=None, trace_fn=None):
    """Full analysis for one domain. Returns a JSON-friendly dict."""
    send = send or hierarchy._send
    resolve_host = resolve_host or hierarchy._resolve_host
    trace_fn = trace_fn or hierarchy.trace
    started = time.perf_counter()
    base = {"domain": domain, "applicable": False, "servers": [], "findings": [],
            "parent_ns": [], "child_ns": [], "status": None}

    tr = trace_fn(domain, "NS")
    final = tr["steps"][-1]
    if final["outcome"] == "nxdomain":
        return dict(base, reason="This domain does not exist, so it has no name servers to check.")
    if final["outcome"] == "nodata":
        return dict(base, reason="This name has no NS records of its own. It is not a zone "
                                 "apex, so its records are served by its parent zone's name servers.")
    if final["outcome"] != "answer":
        return dict(base, reason=final.get("error") or "The delegation could not be traced.")

    referrals = [s for s in tr["steps"] if s["outcome"] == "referral"]
    parent = referrals[-1]["referral"]["ns"] if referrals else []
    parent_ns = sorted({n["name"].lower() for n in parent})
    child_ns = sorted({a["value"].rstrip(".").lower() for a in final["answers"] if a["type"] == "NS"})
    known_ip = {n["name"].lower(): n["ip"] for n in parent}

    names = sorted(set(parent_ns) | set(child_ns))[:MAX_SERVERS]
    rows = []
    for name in names:
        ip = known_ip.get(name) or resolve_host(name)
        rows.append({"name": name, "ip": ip, "net": _net24(ip) if ip else None,
                     "in_parent": name in parent_ns, "in_child": name in child_ns})

    live = [r for r in rows if r["ip"]]
    with ThreadPoolExecutor(max_workers=max(1, len(live))) as pool:
        probed = dict(zip((r["name"] for r in live),
                          pool.map(lambda r: _probe_server(r, domain, send), live)))
    servers = []
    for r in rows:
        servers.append(probed.get(r["name"]) or dict(
            r, status="unresolved", probes=[], loss=0, avg_ms=None, rcode=None,
            aa=False, serial=None, error="Hostname did not resolve"))

    findings = evaluate_servers(servers, parent_ns, child_ns)
    for f in findings:                                  # fill {domain} in commands
        if f.get("command"):
            f["command"] = f["command"].replace("{domain}", domain)
    return dict(base, applicable=True, servers=servers, parent_ns=parent_ns, child_ns=child_ns,
                findings=findings, status=overall_status(findings),
                networks=len({s["net"] for s in servers if s.get("net")}),
                duration_ms=int((time.perf_counter() - started) * 1000))
