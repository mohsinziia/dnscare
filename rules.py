"""Diagnostic rules (PRD section 6). Each rule takes the result dict and
returns a list of findings. Rules are independent and unit-testable."""

FAIL = {"TIMEOUT", "SERVFAIL", "ERROR"}      # resolver could not answer
DEFINITIVE = {"OK", "NO_ANSWER", "NXDOMAIN"}  # resolver gave a real answer
SEVERITY_ORDER = {"ok": 0, "info": 1, "warning": 2, "error": 3}


# ---------------------------------------------------------------- helpers
def finding(rid, severity, title, explanation, fix, command=None, code=None,
            evidence=None):
    f = {"id": rid, "severity": severity, "title": title,
         "explanation": explanation, "fix": fix}
    if command:
        f["command"] = command
    if code:
        f["code"] = code
    if evidence:
        f["evidence"] = evidence
    return f


def overall_status(findings):
    """FR-15: worst severity wins."""
    sevs = {f["severity"] for f in findings}
    if "error" in sevs:
        return "Broken"
    if "warning" in sevs:
        return "Needs attention"
    return "Healthy"


def outcomes(result, key):
    return list(result.get("records", {}).get(key, {}).values())


def ok_values(result, key):
    """Union of values from resolvers that returned OK, sorted."""
    vals = set()
    for o in outcomes(result, key):
        if o["status"] == "OK":
            vals.update(o["values"])
    return sorted(vals)


def has_answer(result, key):
    return any(o["status"] == "OK" for o in outcomes(result, key))


def any_status(result, key, status):
    return any(o["status"] == status for o in outcomes(result, key))


def is_apex(result):
    """True for a zone apex: two labels, or a name that answers its own SOA."""
    return result["domain"].count(".") == 1 or has_answer(result, "SOA")


def has_null_mx(result):
    vals = ok_values(result, "MX")
    return bool(vals) and all(v.strip() in ("0 .", "0") for v in vals)


def real_mx(result):
    return [v for v in ok_values(result, "MX") if not has_null_mx(result)]


def txt_has(result, key, prefix):
    return any(v.lower().startswith(prefix.lower()) for v in ok_values(result, key))


def resolver_health(result):
    """(healthy, failed) resolver names. 'Failed' = every query failed."""
    names = [r["name"] for r in result.get("resolvers", [])]
    healthy, failed = [], []
    for name in names:
        sts = [per[name]["status"] for per in result["records"].values() if name in per]
        (failed if sts and all(s in FAIL for s in sts) else healthy).append(name)
    return healthy, failed


def disagree(result, key):
    """True if resolvers that gave a real answer returned different sets."""
    sets = {frozenset(o["values"]) for o in outcomes(result, key)
            if o["status"] in DEFINITIVE}
    return len(sets) > 1


def dig(name, rtype="A", server=None):
    return f"dig {rtype} {name}" + (f" @{server}" if server else "")


def _short(text, n=70):
    return text if len(text) <= n else text[: n - 1] + "…"


def _per_resolver(result, key):
    lines = []
    for name, o in result["records"].get(key, {}).items():
        shown = ", ".join(o["values"]) if o["status"] == "OK" else o["status"]
        lines.append(f"{name}: {_short(shown)}")
    return lines


# ----------------------------------------------------- terminal rules
def rule_nxdomain(result):
    """R1: every resolver that answered says the name does not exist."""
    probe = [o for k in ("A", "NS", "SOA") for o in outcomes(result, k)]
    responded = [o for o in probe if o["status"] not in FAIL]
    if responded and all(o["status"] == "NXDOMAIN" for o in responded):
        d = result["domain"]
        return [finding(
            "R1", "error", "This domain does not exist",
            "Every resolver answered NXDOMAIN, which means the name is not in "
            "DNS. It is either unregistered, expired, or misspelled.",
            "Check the spelling. If the domain is yours, check registration "
            "and expiry at your registrar.",
            command=dig(d, "NS"), code="NXDOMAIN",
            evidence=_per_resolver(result, "A"))]
    return []


def rule_all_failed(result):
    """R3: every resolver timed out or returned SERVFAIL."""
    healthy, failed = resolver_health(result)
    if healthy or not failed:
        return []
    d = result["domain"]
    sts = {o["status"] for k in result["records"] for o in outcomes(result, k)}
    all_timeout = sts == {"TIMEOUT"}
    expl = ("The domain's name servers are not answering or are misconfigured, "
            "so resolvers give up.")
    code = "TIMEOUT" if all_timeout else "SERVFAIL"
    if all_timeout:
        expl = ("Every query timed out. If other domains also time out, your "
                "network may block DNS to public resolvers (common on campus "
                "and corporate networks). Otherwise the domain's name servers "
                "are not answering.")
    return [finding(
        "R3", "error", "No resolver could get an answer", expl,
        "Check that your DNS provider is up and that the NS records at the "
        "registrar match your DNS host.",
        command=f"dig +trace {d}", code=code,
        evidence=_per_resolver(result, "A"))]


# ------------------------------------------------------ regular rules
def rule_no_ns(result):
    """R2: the domain exists but lists no name servers."""
    if is_apex(result) and not has_answer(result, "NS") \
            and any_status(result, "NS", "NO_ANSWER"):
        return [finding(
            "R2", "error", "No name servers are listed",
            "No NS records were found, so nobody knows which servers answer "
            "for this domain.",
            "Set the name servers at your registrar.",
            command=dig(result["domain"], "NS"))]
    return []


def rule_partial_failure(result):
    """R4: some resolvers answer while others time out or SERVFAIL."""
    healthy, failed = resolver_health(result)
    if healthy and failed:
        return [finding(
            "R4", "warning", "Works from some resolvers but not others",
            "The domain answers from some places but not others, which "
            "suggests a partial outage, a broken delegation, or a DNSSEC "
            "problem that only validating resolvers notice.",
            "Test each name server directly. Check DNSSEC (a stale DS record "
            "is the usual cause) and firewall rules.",
            command=f"dig +trace {result['domain']}", code="SERVFAIL",
            evidence=[f"Not answering: {', '.join(failed)}",
                      f"Answering: {', '.join(healthy)}"])]
    return []


def rule_no_address(result):
    """R5: no A, AAAA or CNAME, so browsers cannot connect."""
    keys = ("A", "AAAA", "CNAME")
    if not any(has_answer(result, k) for k in keys) \
            and any_status(result, "A", "NO_ANSWER"):
        return [finding(
            "R5", "warning", "The domain has no address",
            "There is no A, AAAA or CNAME record, so a browser has nowhere "
            "to connect.",
            "Add an A (or AAAA) record pointing to your server.",
            command=dig(result["domain"], "A"))]
    return []


def rule_no_mx(result):
    """R6: no MX record (apex domains only, to avoid subdomain noise)."""
    if is_apex(result) and not has_answer(result, "MX") \
            and any_status(result, "MX", "NO_ANSWER"):
        return [finding(
            "R6", "warning", "No mail servers (MX) found",
            "Nobody can send email to this domain. That is fine if the "
            "domain does not use email.",
            "Add MX records if you want to receive email.",
            command=dig(result["domain"], "MX"))]
    return []


def rule_mx_unresolvable(result):
    """R7: an MX hostname has neither A nor AAAA."""
    bad = []
    for host, d in result.get("mx_hosts", {}).items():
        a, aaaa = d.get("A", {}), d.get("AAAA", {})
        if a.get("status") == "OK" or aaaa.get("status") == "OK":
            continue
        if a.get("status") in DEFINITIVE or aaaa.get("status") in DEFINITIVE:
            bad.append(host)
    if bad:
        return [finding(
            "R7", "error", "A mail server name does not resolve",
            "Mail servers are listed, but at least one of them has no IP "
            "address, so mail sent to it will fail.",
            "Fix the MX hostname or add an address record for it.",
            command=dig(bad[0], "A"),
            evidence=[f"No address: {h}" for h in bad])]
    return []


def rule_inconsistent(result):
    """R8: resolvers disagree on a non-A/AAAA record type."""
    keys = [k for k in ("NS", "MX", "TXT", "CNAME", "SOA", "DMARC")
            if k in result["records"] and disagree(result, k)]
    if not keys:
        return []
    evidence = [f"{k} — {line}" for k in keys[:2] for line in _per_resolver(result, k)]
    return [finding(
        "R8", "warning", f"Resolvers disagree on {', '.join(keys)}",
        "Different resolvers see different answers. This often means a "
        "recent change is still spreading (propagation) or one name server "
        "is out of date.",
        "Wait for the TTL to expire and verify that all name servers hold "
        "the same zone data.",
        command=dig(result["domain"], keys[0]), evidence=evidence)]


def rule_inconsistent_address(result):
    """R9: resolvers return different A/AAAA (normal for CDNs)."""
    keys = [k for k in ("A", "AAAA") if k in result["records"] and disagree(result, k)]
    if not keys:
        return []
    return [finding(
        "R9", "info", f"Resolvers return different {'/'.join(keys)} answers",
        "Different IPs from different resolvers is normal for CDNs and load "
        "balancers, but it can also mean a recent change is still spreading.",
        "None needed if you use a CDN.",
        evidence=[f"{k} — {line}" for k in keys[:1] for line in _per_resolver(result, k)])]


def rule_no_spf(result):
    """R10: MX exists but there is no SPF TXT record."""
    if real_mx(result) and not txt_has(result, "TXT", "v=spf1"):
        return [finding(
            "R10", "warning", "No SPF record",
            "Without SPF, other mail servers cannot verify who may send mail "
            "for this domain, so your mail may land in spam.",
            'Add a TXT record such as "v=spf1 include:<your-provider> ~all".',
            command=dig(result["domain"], "TXT"))]
    return []


def rule_no_dmarc(result):
    """R11: MX exists but there is no DMARC policy."""
    if real_mx(result) and not txt_has(result, "DMARC", "v=DMARC1"):
        return [finding(
            "R11", "info", "No DMARC policy",
            "Without DMARC, spoofed email that uses your domain is not "
            "blocked and you get no reports about it.",
            'Add a TXT record at _dmarc.<domain> starting with "v=DMARC1; p=none".',
            command=dig(f"_dmarc.{result['domain']}", "TXT"))]
    return []


def rule_ttl(result):
    """R12: TTL under 60 s or over 86400 s.

    Resolvers return the *remaining* cached TTL, so the highest TTL seen
    across resolvers is the best estimate of the configured value."""
    odd = []
    for k in ("A", "AAAA", "NS", "MX", "TXT", "CNAME"):
        ttls = [o.get("original_ttl", o["ttl"]) for o in outcomes(result, k)
                if o["status"] == "OK" and o.get("ttl") is not None]
        if not ttls:
            continue
        top = max(ttls)
        if top < 60:
            odd.append(f"{k}: {top} s is very low")
        elif top > 86400:
            odd.append(f"{k}: {top} s is very high")
    if odd:
        return [finding(
            "R12", "info", "Unusual TTL",
            "A very low TTL causes many repeated lookups. A very high TTL "
            "makes future changes slow to take effect.",
            "A typical TTL is 300 to 3600 seconds.", evidence=odd)]
    return []


def rule_cname_conflict(result):
    """R13: a CNAME sits next to other record types at the same name.

    Recursive resolvers follow a CNAME, so we only count answers that were
    NOT reached through the alias (``via_cname`` is False)."""
    if not has_answer(result, "CNAME"):
        return []
    clash = [k for k in ("NS", "SOA", "MX", "TXT")
             if any(o["status"] == "OK" and not o.get("via_cname")
                    for o in outcomes(result, k))]
    if clash:
        return [finding(
            "R13", "error", "CNAME shares its name with other records",
            "A CNAME must be the only record at its name. Mixing it with "
            "others breaks resolution.",
            "Remove the CNAME or the conflicting records.",
            command=dig(result["domain"], "CNAME"),
            evidence=[f"Also present: {', '.join(clash)}"])]
    return []


def rule_ns_count(result):
    """R14: fewer than two distinct name servers (apex only)."""
    ns = ok_values(result, "NS")
    if is_apex(result) and len(ns) == 1:
        return [finding(
            "R14", "warning", "Only one name server",
            "A single name server is a single point of failure.",
            "Add a second name server on a different network.",
            command=dig(result["domain"], "NS"), evidence=[f"Only: {ns[0]}"])]
    return []


TERMINAL_RULES = [rule_nxdomain, rule_all_failed]
RULES = [rule_no_ns, rule_partial_failure, rule_no_address, rule_no_mx,
         rule_mx_unresolvable, rule_inconsistent, rule_inconsistent_address,
         rule_no_spf, rule_no_dmarc, rule_ttl, rule_cname_conflict,
         rule_ns_count]


def evaluate(result):
    """Run all rules. If a terminal rule fires (domain missing, or nothing
    answers) the other rules would only add noise, so we stop there."""
    findings = []
    for rule in TERMINAL_RULES:
        findings += rule(result)
    if not findings:
        findings = [f for rule in RULES for f in rule(result)]
    if not findings:
        findings = [finding("R15", "ok", "All checks passed",
                            "Everything looks healthy.", "")]
    result["findings"] = findings
    result["status"] = overall_status(findings)
    return result
