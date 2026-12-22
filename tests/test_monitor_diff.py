from helpers import evaluated, ids, ok, st
from monitor import diff


def kinds(events):
    return [e["event_type"] for e in events]


def test_identical_results_create_no_events():
    assert diff(evaluated(), evaluated()) == []


def test_record_change_message_and_type():
    old, new = evaluated(A=ok(["1.2.3.4"])), evaluated(A=ok(["5.6.7.8"]))
    events = diff(old, new)
    assert kinds(events) == ["RECORD_CHANGED"]
    assert events[0]["message"] == "A changed: 1.2.3.4 -> 5.6.7.8"


def test_status_change_severity():
    healthy = evaluated()
    broken = evaluated(NS=st("NO_ANSWER"))
    down = diff(healthy, broken)
    assert "STATUS_CHANGED" in kinds(down)
    assert [e for e in down if e["event_type"] == "STATUS_CHANGED"][0]["severity"] == "error"
    up = diff(broken, healthy)
    s = [e for e in up if e["event_type"] == "STATUS_CHANGED"][0]
    assert s["severity"] == "info" and "Broken -> Healthy" in s["message"]


def test_new_and_resolved_findings():
    healthy, no_mx = evaluated(), evaluated(MX=st("NO_ANSWER"))
    assert "R6" in ids(no_mx)
    appeared = diff(healthy, no_mx)
    assert "FINDING_NEW" in kinds(appeared)
    gone = diff(no_mx, healthy)
    assert "FINDING_RESOLVED" in kinds(gone)


def test_outage_is_not_reported_as_record_change():
    t = st("TIMEOUT")
    down = evaluated(**{k: t for k in ("A", "AAAA", "NS", "MX", "TXT", "CNAME", "SOA", "DMARC")})
    events = diff(evaluated(), down)
    assert "RECORD_CHANGED" not in kinds(events)
    assert "STATUS_CHANGED" in kinds(events)


def test_union_across_resolvers_ignores_per_resolver_differences():
    split = {"Google": ok(["1.1.1.1"]), "Cloudflare": ok(["2.2.2.2"]),
             "Quad9": ok(["1.1.1.1"]), "OpenDNS": ok(["2.2.2.2"])}
    both = evaluated(A=split)
    same_union = evaluated(A={"Google": ok(["1.1.1.1", "2.2.2.2"]), "Cloudflare": ok(["1.1.1.1", "2.2.2.2"]),
                              "Quad9": ok(["1.1.1.1", "2.2.2.2"]), "OpenDNS": ok(["1.1.1.1", "2.2.2.2"])})
    assert "RECORD_CHANGED" not in kinds(diff(both, same_union))


def test_recovery_has_no_record_baseline():
    assert "RECORD_CHANGED" not in kinds(diff(evaluated(A=st("TIMEOUT")), evaluated()))
    assert "RECORD_CHANGED" in kinds(diff(evaluated(A=st("NO_ANSWER")), evaluated()))
