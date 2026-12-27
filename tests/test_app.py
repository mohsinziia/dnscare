"""Route tests. DNS is faked, so no network is needed."""
import app as app_module
import db
import monitor
from helpers import evaluated, ok, st
from utils import RateLimiter


def fake_check(**overrides):
    def _run(domain, resolvers=None, *, cache=False, refresh=False):
        return evaluated(domain, **overrides)
    return _run


def client(monkeypatch, **overrides):
    run = fake_check(**overrides)
    monkeypatch.setattr(app_module, "run_check", run)
    monkeypatch.setattr(monitor, "run_check", run)
    monkeypatch.setattr(app_module, "limiter", RateLimiter(limit=1000))
    return app_module.app.test_client()


def test_home_page(monkeypatch):
    r = client(monkeypatch).get("/")
    assert r.status_code == 200 and b"DNS health" in r.data
    assert b'aria-label="More DNS tools"' in r.data
    for route in (b"/trace", b"/servers", b"/monitor"):
        assert b'href="' + route + b'"' in r.data
    assert b'id="domain"' in r.data and b'Sample report' in r.data


def test_invalid_input_returns_friendly_400(monkeypatch):
    r = client(monkeypatch).get("/check?domain=192.168.1.1")
    assert r.status_code == 400 and b"not an IP address" in r.data
    api = client(monkeypatch).get("/api/check?domain=")
    assert api.status_code == 400 and "error" in api.get_json()


def test_result_page_shows_status_findings_and_records(monkeypatch):
    c = client(monkeypatch, TXT=ok(["google-site-verification=abc"]))
    html = c.get("/check?domain=https://Example.com/x").get_data(as_text=True)
    assert "Needs attention" in html and "No SPF record" in html
    assert "Raw output" in html and "Watch this domain" in html


def test_api_returns_full_json(monkeypatch):
    data = client(monkeypatch).get("/api/check?domain=example.com").get_json()
    assert data["domain"] == "example.com" and data["status"] == "Healthy"
    assert set(data["records"]) >= {"A", "MX", "DMARC"}


def test_rate_limit(monkeypatch):
    c = client(monkeypatch)
    monkeypatch.setattr(app_module, "limiter", RateLimiter(limit=1))
    assert c.get("/api/check?domain=example.com").status_code == 200
    assert c.get("/api/check?domain=example.com").status_code == 429


def test_watch_flow_duplicate_check_now_and_delete(monkeypatch):
    c = client(monkeypatch)
    c.post("/monitor/add", data={"domain": "watch-me.test", "interval_min": "5"})
    row = db.get_watch_by_domain("watch-me.test")
    assert row and row["interval_min"] == 5 and row["last_status"] == "Healthy"
    dup = c.post("/monitor/add", data={"domain": "watch-me.test"}, follow_redirects=True)
    assert b"already watched" in dup.data
    assert db.list_events("watch-me.test") == []            # first snapshot: no events

    client(monkeypatch, A=ok(["198.51.100.9"]))             # the A record "moves"
    c = app_module.app.test_client()
    c.post(f"/monitor/{row['id']}/check-now")
    events = db.list_events("watch-me.test")
    assert any(e["event_type"] == "RECORD_CHANGED" for e in events)
    page = c.get("/monitor").get_data(as_text=True)
    assert "alert" in page and "watch-me.test" in page
    assert c.get("/domain/watch-me.test").status_code == 200

    c.post(f"/monitor/{row['id']}/delete")
    assert db.get_watch_by_domain("watch-me.test") is None


def test_check_now_does_not_redirect_off_site(monkeypatch):
    c = client(monkeypatch)
    c.post("/monitor/add", data={"domain": "safe.test"})
    wid = db.get_watch_by_domain("safe.test")["id"]
    r = c.post(f"/monitor/{wid}/check-now", data={"next": "https://evil.example"})
    assert r.headers["Location"].endswith("/monitor")


def test_snapshot_retention(monkeypatch):
    client(monkeypatch)
    for _ in range(db.KEEP_SNAPSHOTS + 5):
        db.save_snapshot("keep.test", evaluated("keep.test"))
    assert len(db.list_snapshots("keep.test", 1000)) == db.KEEP_SNAPSHOTS


def test_due_domains(monkeypatch):
    client(monkeypatch)
    db.add_watch("due.test", 5)
    assert any(r["domain"] == "due.test" for r in db.due_domains())     # never checked
    db.update_watch("due.test", "Healthy", "2099-01-01T00:00:00Z")
    assert not any(r["domain"] == "due.test" for r in db.due_domains())


def test_trace_page_form_and_validation(monkeypatch):
    c = client(monkeypatch)
    assert b"Trace a DNS lookup" in c.get("/trace").data
    bad = c.get("/trace?domain=10.0.0.1")
    assert bad.status_code == 400 and b"not an IP" in bad.data
    assert c.get("/api/trace?domain=").status_code == 400


def test_trace_page_renders_steps(monkeypatch):
    from test_hierarchy import AUTH, ROOT, TLD, network
    import hierarchy
    send = network()
    monkeypatch.setattr(app_module, "run_trace", lambda d, t="A": hierarchy.trace(
        d, t, send=send, roots=[("a.root-servers.net", ROOT)]))
    c = client(monkeypatch)
    html = c.get("/trace?domain=example.com&type=A").get_data(as_text=True)
    for text in ("Root server", "TLD server", "Authoritative server", "Final answer",
                 "93.184.216.34", "dig +norecurse A example.com @" + ROOT):
        assert text in html, text
    data = c.get("/api/trace?domain=example.com").get_json()
    assert data["ok"] and [s["kind"] for s in data["steps"]] == ["root", "tld", "authoritative"]


def test_servers_page_and_api(monkeypatch):
    from test_authns import reply, run, trace_ok
    result = run({"192.0.2.1": reply(2026120601), "198.51.100.1": reply(2026120500)}, trace_fn=trace_ok())
    monkeypatch.setattr(app_module, "run_servers", lambda d: result)
    c = client(monkeypatch)
    assert b"Name server analyzer" in c.get("/servers").data
    assert c.get("/servers?domain=1.2.3.4").status_code == 400
    html = c.get("/servers?domain=example.com").get_data(as_text=True)
    for text in ("ns1.example.com", "SOA serial numbers differ", "2026120500", "Delegation: parent vs zone"):
        assert text in html, text
    data = c.get("/api/servers?domain=example.com").get_json()
    assert data["applicable"] and {f["id"] for f in data["findings"]} == {"R17"}


def test_servers_page_not_applicable(monkeypatch):
    monkeypatch.setattr(app_module, "run_servers", lambda d: {
        "domain": d, "applicable": False, "reason": "This name has no NS records of its own."})
    html = client(monkeypatch).get("/servers?domain=www.example.com").get_data(as_text=True)
    assert "Nothing to analyze" in html and "no NS records of its own" in html


def test_alert_window_includes_older_errors(monkeypatch):
    from utils import iso

    def event(level):
        return dict(event_type="STATUS_CHANGED", severity=level, message="test")

    db.add_events("busy.test", [event("error")] + [event("warning")] * 6
                  + [event("info")] * 51, iso())
    db.add_events("busy.test", [event("error")], "2000-01-01T00:00:00Z")
    summary = db.recent_summary()
    assert summary["event_count"] == 58 and summary["has_errors"]
    assert len(summary["alerts"]) == 6
    assert b"7 alerts" in client(monkeypatch).get("/monitor").data


def test_removed_watch_cannot_regain_history(monkeypatch):
    domain = "removed.test"
    watch = db.add_watch(domain)

    def replace_watch(name):
        db.remove_watch(watch)
        db.add_watch(name)
        return evaluated(name)

    monkeypatch.setattr(monitor, "run_check", replace_watch)
    monitor.check_and_record(domain)
    assert db.last_snapshot(domain) is None
    assert db.get_watch_by_domain(domain)["last_checked"] is None


def test_snapshot_rolls_back_on_write_failure(monkeypatch):
    import pytest

    def fail(*args, **kwargs):
        raise RuntimeError("write failed")

    db.add_watch("rollback.test")
    monkeypatch.setattr(monitor, "run_check", fake_check())
    monkeypatch.setattr(db, "update_watch", fail)
    with pytest.raises(RuntimeError):
        monitor.check_and_record("rollback.test")
    assert db.last_snapshot("rollback.test") is None


def test_supported_monitoring_intervals():
    for minutes in (5, 15, 30, 60):
        assert app_module._interval(str(minutes)) == minutes


def test_invalid_monitoring_intervals_default_to_15_minutes():
    for value in (None, "", "abc", "-5", "0", "10", "100"):
        assert app_module._interval(value) == 15


def test_mascot_contexts_and_report_status(monkeypatch):
    c = client(monkeypatch)
    for url, pose in [("/", "check"), ("/monitor", "watch"), ("/servers", "servers"),
                      ("/trace", "trace"), ("/check?domain=example.com", "happy")]:
        html = c.get(url).get_data(as_text=True)
        assert f'class="buddy buddy-{pose}"' in html
        assert 'class="buddy buddy-remote"' in html

    warning = client(monkeypatch, TXT=ok(["missing-spf"]))
    assert b'buddy-puzzled' in warning.get("/check?domain=example.com").data
    monkeypatch.setattr(app_module, "HOSTED", True)
    assert b'buddy-watch' in c.get("/monitor").data
