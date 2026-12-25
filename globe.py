"""Map only public IPs from a signed DNS report."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from ipaddress import ip_address
import json
from pathlib import Path
import ssl
import time
from urllib.request import urlopen

from flask import Blueprint, current_app, jsonify, request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from utils import RateLimiter

globe = Blueprint("globe", __name__)
limit = RateLimiter(limit=10, window=60)


def public(value):
    try:
        ip = ip_address(value)
        return ip.is_global and not ip.is_multicast and not ip.is_reserved and "%" not in value
    except ValueError:
        return False


def points(kind, report):
    """Use observed servers only. A check cannot reveal a resolver's upstream hops."""
    rows = []
    addresses = []
    if kind == "check":
        for key in ("A", "AAAA"):
            for answer in report["records"].get(key, {}).values():
                if answer["status"] == "OK":
                    addresses.extend(answer["values"])
    elif kind == "trace":
        for step in report["steps"]:
            server = step.get("server")
            if server:
                label = {"root": "Root", "tld": "TLD", "authoritative": "Zone"}[step["kind"]]
                rows.append([label, server["name"], server["ip"]])
        addresses = [a["value"] for a in report["steps"][-1].get("answers", [])
                     if a["type"] in ("A", "AAAA")]
    elif kind == "servers":
        rows = [["NS", s["name"], s["ip"]] for s in report["servers"] if s["ip"]]
    target = next((ip for ip in addresses if public(ip)), None)
    if target:
        rows.append(["Answer", report["domain"], target])
    return [row for row in rows if public(row[2])]


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="dns-map")


@globe.app_template_global()
def map_report(kind, report):
    rows = points(kind, report)
    # The companion may prefer one of several answers. Only use IPs actually
    # returned here, never a raw query parameter as a diagnostic destination.
    preferred = request.args.get("preferred")
    if kind == "check" and rows and preferred and public(preferred) and ":" not in preferred:
        if any(a["status"] == "OK" and preferred in a["values"]
               for a in report["records"].get("A", {}).values()):
            rows[-1][2] = preferred
    return rows, signer().dumps([row[2] for row in rows])


@lru_cache(maxsize=1)
def tls():
    context = ssl.create_default_context()
    # Some macOS Python installations have no bundled trust store.
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


@lru_cache(maxsize=512)
def lookup(ip, hour):
    url = f"https://ipwho.is/{ip}?fields=success,ip,latitude,longitude,city,country_code"
    with urlopen(url, context=tls(), timeout=3) as response:
        data = json.loads(response.read(4096))
    if not data.get("success"):
        raise ValueError("No location")
    lat, lon = float(data["latitude"]), float(data["longitude"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Invalid location")
    return dict(lat=lat, lon=lon, ip=ip or data.get("ip"), place=", ".join(filter(None, [
        data.get("city"), data.get("country_code")])) or "Approximate")


def locate(ip):
    try:
        return lookup(ip, int(time.time() // 3600))
    except (OSError, KeyError, ValueError, TypeError):
        return None


@globe.post("/api/map")
def locations():
    if not limit.allow(request.remote_addr):
        return jsonify(error="Try again in a minute."), 429
    payload = request.get_json(silent=True)
    token = payload.get("token") if isinstance(payload, dict) else None
    try:
        if not isinstance(token, str) or len(token) > 2048:
            raise BadSignature("Invalid report")
        ips = signer().loads(token, max_age=3600)
    except BadSignature:
        return jsonify(error="Refresh the report to enable the map."), 400
    return jsonify(map_ips(ips)), 200, {"Cache-Control": "no-store"}


def map_ips(ips):
    # Empty lookup locates the server's own public network, appropriate on localhost.
    origin = request.remote_addr
    if origin in ("127.0.0.1", "::1"):
        origin = None if current_app.jinja_env.globals["hosted"] else ""
    elif not public(origin):
        origin = None
    keys = list(dict.fromkeys(ip for ip in [origin, *ips] if ip is not None))
    with ThreadPoolExecutor(max_workers=5) as pool:
        found = dict(zip(keys, pool.map(locate, keys)))
    return [found.get(ip) for ip in [origin, *ips]]
