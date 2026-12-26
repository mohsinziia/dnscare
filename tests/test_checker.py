from checker import _mx_hostnames
from helpers import ok, st


def test_mx_hostnames_remove_duplicates_and_sort():
    records = {"MX": {
        "Google": ok(["10 Mail.Example.com.", "20 backup.example.com."]),
        "Cloudflare": ok(["10 mail.example.com."]),
    }}

    assert _mx_hostnames(records) == ["backup.example.com", "mail.example.com"]


def test_mx_hostnames_skip_null_mx_and_failed_responses():
    records = {"MX": {
        "Google": ok(["0 ."]),
        "Cloudflare": st("TIMEOUT"),
    }}

    assert _mx_hostnames(records) == []


def test_dns_cache_isolated_and_expires_at_alias_ttl(monkeypatch):
    import checker
    import dns.message
    import dns.rrset

    now = 1000
    calls = []
    monkeypatch.setattr(checker.time, "time", lambda: now)
    checker._answers.cache_clear()

    def resolve(self, name, rtype):
        calls.append((name, rtype, self.nameservers[0]))
        q = dns.message.make_query(name, rtype)
        reply = dns.message.make_response(q)
        reply.answer.append(dns.rrset.from_text(name + ".", 10, "IN", "CNAME", "target.test."))
        address = "192.0.2.1" if rtype == "A" else "2001:db8::1"
        reply.answer.append(dns.rrset.from_text("target.test.", 300, "IN", rtype, address))
        question = q.question[0]
        return dns.resolver.Answer(question.name, question.rdtype, question.rdclass, dns.message.from_wire(reply.to_wire()))

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", resolve)
    args = ("alias.test", "A", "192.0.2.10")
    assert checker.query(*args, cache=True)["ttl"] == 300
    now += 4
    hit = checker.query("ALIAS.TEST", *args[1:], cache=True)
    assert hit["cached"] and hit["ttl"] == 6 and hit["original_ttl"] == 300
    assert len(calls) == 1
    checker.query("other.test", *args[1:], cache=True)
    checker.query(args[0], "AAAA", args[2], cache=True)
    checker.query(*args[:2], "192.0.2.11", cache=True)
    assert len(calls) == 4
    now += 6
    assert not checker.query(*args, cache=True).get("cached")
    assert not checker.query(*args, cache=True, refresh=True).get("cached")
    assert not checker.query(*args).get("cached")
    assert len(calls) == 7
    checker._answers.cache_clear()


def test_timeouts_are_retried(monkeypatch):
    import checker
    from unittest.mock import Mock

    resolve = Mock(side_effect=checker.dns.exception.Timeout)
    monkeypatch.setattr(checker.dns.resolver.Resolver, "resolve", resolve)
    for _ in range(2):
        assert checker.query("timeout.test", "A", "192.0.2.10", cache=True)["status"] == "TIMEOUT"
    assert resolve.call_count == 2
