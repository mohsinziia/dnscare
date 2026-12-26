"""Presentation helpers: turn a result dict into what the templates need.
Pure functions, no Flask imports, so they are easy to test."""
from collections import Counter

from rules import FAIL, SEVERITY_ORDER, disagree, resolver_health

DISPLAY_ORDER = ["A", "AAAA", "CNAME", "NS", "MX", "TXT", "DMARC", "SOA"]
RTYPE_INFO = {
    "A": "IPv4 address", "AAAA": "IPv6 address", "CNAME": "Alias to another name",
    "NS": "Authoritative name servers", "MX": "Mail servers",
    "TXT": "Text records (SPF, verification)", "DMARC": "Email policy at _dmarc",
    "SOA": "Start of authority",
}

# tone, icon, label — always a label and an icon, never colour alone
STATUS_META = {
    "Healthy": ("success", "check-circle"),
    "Needs attention": ("warning", "alert-triangle"),
    "Broken": ("error", "x-circle"),
}
SEVERITY_META = {
    "error": ("error", "x-circle", "Error"),
    "warning": ("warning", "alert-triangle", "Warning"),
    "info": ("info", "info", "Info"),
    "ok": ("success", "check-circle", "OK"),
}
QUERY_META = {
    "OK": ("success", "check-circle", "OK", "No values"),
    "NO_ANSWER": ("info", "info", "No record", "No record of this type"),
    "NXDOMAIN": ("error", "x-circle", "NXDOMAIN", "Name does not exist"),
    "SERVFAIL": ("error", "x-circle", "SERVFAIL", "Resolver could not get an answer"),
    "TIMEOUT": ("error", "clock", "Timeout", "No response"),
    "ERROR": ("error", "x-circle", "Error", "Query failed"),
}


def status_meta(status):
    tone, icon = STATUS_META.get(status, ("info", "info"))
    return {"tone": tone, "icon": icon, "label": status}


def severity_meta(sev):
    tone, icon, label = SEVERITY_META.get(sev, SEVERITY_META["info"])
    return {"tone": tone, "icon": icon, "label": label}


def query_meta(status):
    tone, icon, label, empty = QUERY_META.get(status, QUERY_META["ERROR"])
    return {"tone": tone, "icon": icon, "label": label, "empty": empty}


SERVER_META = {
    "healthy": ("success", "check-circle", "Healthy"),
    "unstable": ("warning", "alert-triangle", "Unstable"),
    "lame": ("error", "x-circle", "Lame"),
    "failed": ("error", "x-circle", "No response"),
    "unresolved": ("error", "x-circle", "No address"),
}


def server_meta(status):
    tone, icon, label = SERVER_META.get(status, SERVER_META["failed"])
    return {"tone": tone, "icon": icon, "label": label}


def latency_tone(ms):
    return "success" if ms < 100 else "warning" if ms < 300 else "error"


def _trace(result, key):
    """dig-style text rebuilt from the stored responses (for the dark tile)."""
    qname = f"_dmarc.{result['domain']}" if key == "DMARC" else result["domain"]
    qtype = "TXT" if key == "DMARC" else key
    lines = []
    for res in result["resolvers"]:
        o = result["records"][key].get(res["name"], {})
        lines.append(f"$ dig {qtype} {qname} @{res['ip']}")
        timing = "DNSCARE cache" if o.get("cached") else f"latency: {o.get('latency_ms', '-')} ms"
        lines.append(f";; resolver: {res['name']}  status: {o.get('status', '-')}  {timing}")
        if o.get("status") == "OK":
            for v in o["values"]:
                shown = f'"{v}"' if qtype == "TXT" else v
                lines.append(f"{qname}.  {o['ttl']}  IN  {qtype}  {shown}")
        lines.append("")
    return "\n".join(lines).rstrip()


def build_view(result):
    """Everything the result template needs, derived from one result dict."""
    resolvers = result["resolvers"]
    findings = sorted((dict(f) for f in result["findings"]),
                      key=lambda f: -SEVERITY_ORDER[f["severity"]])
    for f in findings:
        f["meta"] = severity_meta(f["severity"])
    counts = Counter(f["severity"] for f in findings)

    tables, traces = [], []
    for key in DISPLAY_ORDER:
        per = result["records"].get(key)
        if per is None:
            continue
        rows = []
        for res in resolvers:
            o = per.get(res["name"], {"status": "ERROR", "values": [], "ttl": None})
            rows.append({"resolver": res, "o": o, "meta": query_meta(o["status"]),
                         "latency_tone": latency_tone(o.get("latency_ms", 0)),
                         "bar": min(100, max(4, int(o.get("latency_ms", 0) / 5)))})
        tables.append({"key": key, "info": RTYPE_INFO[key], "rows": rows,
                       "mismatch": disagree(result, key),
                       "answers": sum(1 for r in rows if r["o"]["status"] == "OK")})
        traces.append({"key": key, "text": _trace(result, key)})

    healthy, failed = resolver_health(result)
    matrix = []
    for res in resolvers:
        outs = [per[res["name"]] for per in result["records"].values() if res["name"] in per]
        fails = sum(1 for o in outs if o["status"] in FAIL)
        lat = [o["latency_ms"] for o in outs if o["status"] not in FAIL
               and not o.get("cached") and "latency_ms" in o]
        avg = int(sum(lat) / len(lat)) if lat else None
        cached = any(o.get("cached") for o in outs)
        if cached and not fails and avg is None:
            meta = {"tone": "success", "icon": "check-circle", "label": "Cached"}
        elif res["name"] in failed:
            meta = {"tone": "error", "icon": "x-circle", "label": "Failed"}
        elif fails:
            meta = {"tone": "warning", "icon": "alert-triangle", "label": "Partial"}
        else:
            meta = {"tone": "success", "icon": "check-circle", "label": "Responding"}
        matrix.append({"resolver": res, "meta": meta, "avg": avg, "fails": fails,
                       "total": len(outs), "cached": cached,
                       "tone": latency_tone(avg) if avg is not None else "error",
                       "bar": min(100, max(4, int(avg / 5))) if avg is not None else 0})

    cname = result["records"].get("CNAME", {})
    cname_target = next((v for o in cname.values() if o["status"] == "OK"
                         for v in o["values"]), None)

    return {
        "findings": findings, "counts": counts, "tables": tables, "traces": traces,
        "matrix": matrix, "status": status_meta(result["status"]),
        "verdict": verdict(result, findings), "cname_target": cname_target,
        "mismatches": [t["key"] for t in tables if t["mismatch"]],
    }


def verdict(result, findings):
    """One-line summary for the status card."""
    n = len(result["resolvers"])
    if result["status"] == "Healthy":
        notes = [f for f in findings if f["severity"] == "info"]
        extra = f" {len(notes)} note{'s' if len(notes) != 1 else ''} for your information." if notes else ""
        return f"No errors or warnings across {n} resolvers.{extra}"
    top = next(f for f in findings if f["severity"] in ("error", "warning"))
    more = sum(1 for f in findings if f["severity"] in ("error", "warning")) - 1
    return top["title"] + (f", and {more} more issue{'s' if more != 1 else ''}." if more else ".")
