"""Small helpers: domain cleaning/validation, time formatting, rate limiting."""
import ipaddress
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

_SCHEME = re.compile(r"^[a-z][a-z0-9+.\-]*://")
_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 60 * SECONDS_PER_MINUTE
SECONDS_PER_DAY = 24 * SECONDS_PER_HOUR
ISO_FMT = "%Y-%m-%dT%H:%M:%SZ"


class InvalidDomain(ValueError):
    """Raised with a friendly, user-facing message for unusable input."""


# --------------------------------------------------------------------------
# Domain input (FR-2, FR-3, FR-4)
# --------------------------------------------------------------------------
def clean_domain(raw):
    """Trim, lowercase, and strip scheme, credentials, path, port, trailing dot."""
    s = (raw or "").strip().lower()
    s = _SCHEME.sub("", s)
    s = re.split(r"[/?#]", s, maxsplit=1)[0]
    if "@" in s:
        s = s.rsplit("@", 1)[-1]
    if s.count(":") == 1:  # host:port (IPv6 has several colons, left alone)
        s = s.split(":", 1)[0]
    return s.rstrip(".")


def _is_ip(text):
    try:
        ipaddress.ip_address(text.strip("[]"))
        return True
    except ValueError:
        return False


def validate_domain(raw):
    """Return the cleaned ASCII (punycode) domain, or raise InvalidDomain."""
    cleaned = clean_domain(raw)
    if not cleaned:
        raise InvalidDomain("Enter a domain name, for example example.com.")
    if _is_ip(cleaned):
        raise InvalidDomain("Please enter a domain name, not an IP address.")
    if len(cleaned) > 253:
        raise InvalidDomain("That name is longer than 253 characters, the DNS limit.")
    try:
        ascii_name = cleaned.encode("idna").decode("ascii")  # FR-4
    except UnicodeError:
        raise InvalidDomain(
            "Each part of a domain name must be 1 to 63 characters and use "
            "only letters, digits and hyphens."
        )
    labels = ascii_name.split(".")
    if len(ascii_name) > 253 or len(labels) < 2 or labels[-1].isdigit() \
            or not all(_LABEL.match(lab) for lab in labels):
        raise InvalidDomain(
            "That does not look like a valid domain. Use letters, digits and "
            "hyphens, with at least one dot (example.com)."
        )
    return ascii_name


def to_unicode(domain):
    """Punycode -> Unicode for display; falls back to the input."""
    try:
        return domain.encode("ascii").decode("idna")
    except (UnicodeError, ValueError):
        return domain


# --------------------------------------------------------------------------
# Time
# --------------------------------------------------------------------------
def now_utc():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or now_utc()).strftime(ISO_FMT)


def parse_iso(text):
    return datetime.strptime(text, ISO_FMT).replace(tzinfo=timezone.utc)


def fmt_time(text):
    """'2026-12-01T10:30:00Z' -> '01 Dec 2026, 10:30 UTC'."""
    if not text:
        return "Never"
    return parse_iso(text).strftime("%d %b %Y, %H:%M UTC")


def ago(text, now=None):
    """Relative time such as '3 min ago'."""
    if not text:
        return "Never"
    secs = int(((now or now_utc()) - parse_iso(text)).total_seconds())
    if secs < 45:
        return "just now"
    if secs < SECONDS_PER_HOUR:
        return f"{max(1, secs // SECONDS_PER_MINUTE)} min ago"
    if secs < SECONDS_PER_DAY:
        return f"{secs // SECONDS_PER_HOUR} h ago"
    return f"{secs // SECONDS_PER_DAY} d ago"


# --------------------------------------------------------------------------
# Rate limiting (section 13): simple in-memory sliding window per key
# --------------------------------------------------------------------------
class RateLimiter:
    def __init__(self, limit=10, window=60, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key):
        now = self.clock()
        with self._lock:
            request_times = self._hits[key]
            cutoff_time = now - self.window

            # Only count requests inside the current time window.
            while request_times and request_times[0] <= cutoff_time:
                request_times.popleft()

            if len(request_times) >= self.limit:
                return False
            request_times.append(now)
            return True

    def retry_after(self, key):
        with self._lock:
            request_times = self._hits[key]
            if not request_times:
                return 0
            return max(1, int(request_times[0] + self.window - self.clock()) + 1)
