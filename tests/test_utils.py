from utils import InvalidDomain, RateLimiter, ago, clean_domain, validate_domain


def bad(raw):
    try:
        validate_domain(raw)
    except InvalidDomain as exc:
        return str(exc)
    raise AssertionError(f"{raw!r} should have been rejected")


def test_cleaning_strips_scheme_path_port_dot_and_case():
    assert clean_domain("  HTTPS://WWW.Google.com/path?q=1  ") == "www.google.com"
    assert clean_domain("example.com:8080") == "example.com"
    assert clean_domain("example.com.") == "example.com"
    assert clean_domain("user@example.com") == "example.com"


def test_valid_domains():
    assert validate_domain("https://www.google.com/path") == "www.google.com"
    assert validate_domain("a-b.example.co.uk") == "a-b.example.co.uk"


def test_idn_is_converted_to_punycode():
    assert validate_domain("bücher.de") == "xn--bcher-kva.de"


def test_rejections():
    assert "not an IP" in bad("192.168.1.1")
    assert "not an IP" in bad("http://[::1]/")
    assert bad("")
    assert bad("https://")
    assert bad("localhost")                 # no dot
    assert bad("-bad.example.com")          # leading hyphen
    assert bad("exa mple.com")              # space
    assert bad("a..b.com")                  # empty label
    assert bad("x" * 64 + ".com")           # label too long
    assert bad(("a" * 60 + ".") * 5 + "com")  # name too long
    assert bad("example.123")               # numeric TLD


def test_rate_limiter_sliding_window():
    now = [0.0]
    rl = RateLimiter(limit=3, window=60, clock=lambda: now[0])
    assert [rl.allow("ip") for _ in range(4)] == [True, True, True, False]
    assert rl.allow("other")                # separate key
    now[0] = 61
    assert rl.allow("ip")                   # window has passed


def test_ago():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert ago("2026-12-01T11:57:00Z", now) == "3 min ago"
    assert ago("2026-12-01T11:59:50Z", now) == "just now"
    assert ago(None) == "Never"


def test_ago_at_hour_and_day_boundaries():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc)
    assert ago("2026-12-05T11:00:01Z", now) == "59 min ago"
    assert ago("2026-12-05T11:00:00Z", now) == "1 h ago"
    assert ago("2026-12-04T12:00:01Z", now) == "23 h ago"
    assert ago("2026-12-04T12:00:00Z", now) == "1 d ago"
