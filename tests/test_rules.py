from helpers import evaluated, ids, ok, st
from rules import overall_status


def test_healthy_baseline_gives_r15():
    r = evaluated()
    assert ids(r) == ["R15"] and r["status"] == "Healthy"


def test_r1_nxdomain_everywhere_is_broken_and_terminal():
    nx = st("NXDOMAIN")
    r = evaluated(A=nx, NS=nx, SOA=nx, AAAA=nx, MX=nx, TXT=nx, CNAME=nx, DMARC=nx)
    assert ids(r) == ["R1"] and r["status"] == "Broken"


def test_r2_no_ns_on_apex():
    r = evaluated(NS=st("NO_ANSWER"))
    assert "R2" in ids(r) and r["status"] == "Broken"


def test_r2_not_raised_for_subdomain():
    r = evaluated("blog.example.com", NS=st("NO_ANSWER"), SOA=st("NO_ANSWER"), MX=st("NO_ANSWER"))
    assert "R2" not in ids(r) and "R6" not in ids(r)


def test_r3_all_timeouts_mentions_blocked_network():
    t = st("TIMEOUT")
    r = evaluated(**{k: t for k in ("A", "AAAA", "NS", "MX", "TXT", "CNAME", "SOA", "DMARC")})
    assert ids(r) == ["R3"]
    assert "block DNS" in r["findings"][0]["explanation"]


def test_r3_servfail_everywhere():
    s = st("SERVFAIL")
    r = evaluated(**{k: s for k in ("A", "AAAA", "NS", "MX", "TXT", "CNAME", "SOA", "DMARC")})
    assert ids(r) == ["R3"] and r["findings"][0]["code"] == "SERVFAIL"


def test_r4_partial_failure_is_warning():
    def partial(good):
        return {"Google": good, "Cloudflare": good, "Quad9": st("SERVFAIL"), "OpenDNS": good}
    kw = {"A": partial(ok(["1.1.1.1"])), "AAAA": partial(ok(["::1"])),
          "NS": partial(ok(["a.ns.", "b.ns."])), "MX": partial(ok(["10 m.example.com."])),
          "TXT": partial(ok(["v=spf1 -all"])), "CNAME": partial(st("NO_ANSWER")),
          "SOA": partial(ok(["x"])), "DMARC": partial(ok(["v=DMARC1; p=none"]))}
    r = evaluated(**kw)
    assert "R4" in ids(r) and r["status"] == "Needs attention"


def test_r5_no_address():
    r = evaluated(A=st("NO_ANSWER"), AAAA=st("NO_ANSWER"))
    assert "R5" in ids(r)


def test_r5_cname_counts_as_address():
    r = evaluated(A=ok(["1.2.3.4"], via_cname=True), CNAME=ok(["target.example.net."]),
                  NS=st("NO_ANSWER"), SOA=st("NO_ANSWER"))
    assert "R5" not in ids(r)


def test_r6_no_mx_but_null_mx_is_fine():
    assert "R6" in ids(evaluated(MX=st("NO_ANSWER")))
    assert "R6" not in ids(evaluated(MX=ok(["0 ."]), TXT=st("NO_ANSWER"), DMARC=st("NXDOMAIN")))


def test_r7_mx_host_without_address():
    nohost = {"mail.example.com": {"A": st("NO_ANSWER"), "AAAA": st("NO_ANSWER")}}
    r = evaluated(mx_hosts=nohost)
    assert "R7" in ids(r) and r["status"] == "Broken"


def test_r7_ignored_when_lookups_merely_failed():
    flaky = {"mail.example.com": {"A": st("TIMEOUT"), "AAAA": st("TIMEOUT")}}
    assert "R7" not in ids(evaluated(mx_hosts=flaky))


def test_r8_resolvers_disagree_on_non_address_records():
    txt = {"Google": ok(["v=spf1 -all"]), "Cloudflare": ok(["v=spf1 ~all"]),
           "Quad9": ok(["v=spf1 -all"]), "OpenDNS": ok(["v=spf1 -all"])}
    r = evaluated(TXT=txt)
    assert "R8" in ids(r) and r["status"] == "Needs attention"


def test_r8_ignores_value_order():
    txt = {n: ok(v) for n, v in zip(("Google", "Cloudflare", "Quad9", "OpenDNS"),
           (["v=spf1 -all", "x"], ["x", "v=spf1 -all"], ["v=spf1 -all", "x"], ["x", "v=spf1 -all"]))}
    assert "R8" not in ids(evaluated(TXT=txt))


def test_r9_address_disagreement_is_info_only():
    a = {"Google": ok(["1.1.1.1"]), "Cloudflare": ok(["2.2.2.2"]),
         "Quad9": ok(["1.1.1.1"]), "OpenDNS": ok(["1.1.1.1"])}
    r = evaluated(A=a)
    assert ids(r) == ["R9"] and r["status"] == "Healthy"


def test_r10_missing_spf():
    assert "R10" in ids(evaluated(TXT=ok(["google-site-verification=abc"])))


def test_r11_missing_dmarc_is_info():
    r = evaluated(DMARC=st("NXDOMAIN"))
    assert ids(r) == ["R11"] and r["status"] == "Healthy"


def test_r12_ttl_uses_highest_seen_value():
    low = evaluated(A=ok(["1.1.1.1"], ttl=30))
    assert "R12" in ids(low)
    cached = {"Google": ok(["1.1.1.1"], ttl=12), "Cloudflare": ok(["1.1.1.1"], ttl=300),
              "Quad9": ok(["1.1.1.1"], ttl=290), "OpenDNS": ok(["1.1.1.1"], ttl=45)}
    assert "R12" not in ids(evaluated(A=cached))      # cache countdown is not a config problem
    assert "R12" in ids(evaluated(NS=ok(["a.", "b."], ttl=172800)))


def test_r13_cname_with_direct_other_records():
    r = evaluated(CNAME=ok(["target.example.net."]), TXT=ok(["v=spf1 -all"], via_cname=False))
    assert "R13" in ids(r) and r["status"] == "Broken"


def test_r13_not_raised_when_answers_came_through_the_alias():
    r = evaluated("www.example.com", CNAME=ok(["target.example.net."]),
                  NS=st("NO_ANSWER"), SOA=st("NO_ANSWER"),
                  MX=st("NO_ANSWER"), TXT=ok(["x"], via_cname=True))
    assert "R13" not in ids(r)


def test_r14_single_name_server():
    assert "R14" in ids(evaluated(NS=ok(["only.ns."], 3600)))


def test_overall_status_picks_worst():
    f = lambda s: {"severity": s}
    assert overall_status([f("info"), f("warning")]) == "Needs attention"
    assert overall_status([f("warning"), f("error")]) == "Broken"
    assert overall_status([f("info")]) == "Healthy"
