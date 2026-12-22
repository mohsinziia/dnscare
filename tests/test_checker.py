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
