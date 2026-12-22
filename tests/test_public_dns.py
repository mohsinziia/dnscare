import pytest
import hierarchy


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "224.0.0.1", "0.0.0.0", "100.64.0.1"])
def test_nonpublic_delegation_is_skipped(ip, monkeypatch):
    import dns.query
    monkeypatch.setattr(dns.query, "udp", lambda *a, **kw: pytest.fail("unexpected network access"))
    with pytest.raises(ValueError):
        hierarchy._send(ip, "example.com.", "A")
