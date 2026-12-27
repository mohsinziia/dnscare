"""One bounded IPv4 diagnostic on the local machine, or import a user's trace."""
from ipaddress import IPv4Address
from pathlib import Path
import os
import re
import shutil
import subprocess
from threading import Lock

from flask import current_app, jsonify, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from globe import globe, public, map_ips
from utils import RateLimiter

budget = RateLimiter(limit=3, window=60)
running = Lock()
MAX_HOPS = 30
WINDOWS = os.name == "nt"


def find_binary():
    if WINDOWS:
        return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tracert.exe"
    # Some shells omit sbin from PATH.
    return Path(shutil.which("traceroute", path="/usr/bin:/usr/sbin:/bin:/sbin:/usr/local/bin:/opt/homebrew/bin")
                or "/usr/sbin/traceroute")


binary = find_binary()


def route_signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="network-path")


def loopback():
    return (not current_app.jinja_env.globals["hosted"]
            and request.remote_addr in ("127.0.0.1", "::1")
            and request.host.split(":")[0] in ("localhost", "127.0.0.1"))


def local():
    return loopback() and binary.is_file() and os.access(binary, os.X_OK)


@globe.route("/api/route-support", methods=["GET", "OPTIONS"])
def route_support():
    """Only report capability. This endpoint never runs a trace."""
    site = current_app.config["DNSCARE_SITE"]
    if not loopback() or request.headers.get("Origin") != site:
        return "", 403
    response = jsonify(dnscare=True, available=local())
    response.headers.update({
        "Access-Control-Allow-Origin": site,
        "Access-Control-Allow-Methods": "GET",
        "Access-Control-Allow-Private-Network": "true",
        "Vary": "Origin",
        "Cache-Control": "no-store",
    })
    return response


@globe.app_template_global()
def network_action(ip):
    if ":" in ip:
        return None
    return route_signer().dumps({"destination": ip}) if local() else "import"


def parse_trace(output, target):
    """Accept numeric BSD/Linux traceroute and Windows tracert. Ignore headers."""
    hops = []
    for line in output.splitlines():
        match = re.match(r"^\s*(\d{1,2})\s+(.+)$", line)
        if not match:
            continue
        ttl, body = int(match[1]), match[2]
        if ttl != len(hops)+1 or ttl > MAX_HOPS:
            continue
        ip = None
        for candidate in re.findall(r"(?<![\w.:])(?:\d{1,3}\.){3}\d{1,3}(?![\w.:])", body):
            try:
                ip = str(IPv4Address(candidate))
                break
            except ValueError:
                continue
        if not ip and "*" not in body:
            continue
        rtt = re.search(r"(<?\d+(?:[.,]\d+)?)\s*ms\b", body)
        hops.append(dict(ttl=ttl, ip=ip if ip and public(ip) else None,
                         state="timeout" if not ip else "destination" if ip == target
                         else "router" if public(ip) else "private",
                         latency=rtt[1] if ip and rtt else None))
        if ip == target:
            break
    return hops


def measure(target):
    # Windows sends three probes per hop and takes the timeout in milliseconds.
    flags = (["-4", "-d", "-h", str(MAX_HOPS), "-w", "350"] if WINDOWS else
             ["-n", "-q", "1", "-w", "1", "-m", str(MAX_HOPS)])
    try:
        result = subprocess.run([str(binary), *flags, target],
                                capture_output=True, timeout=40,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = result.stdout
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
    return output.decode("utf-8", "replace")


@globe.post("/api/traceroute")
def traceroute():
    if not request.content_length or request.content_length > 16384:
        return jsonify(error="Use up to 30 hops and 16 KB of trace text."), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Invalid route request."), 400
    importing = "output" in data
    if not importing and (not local() or request.headers.get("Origin") != request.host_url.rstrip("/")):
        return jsonify(error="Live network traces are available on localhost only."), 403
    try:
        if importing:
            target = data.get("target")
        else:
            token = data.get("token")
            signed = route_signer().loads(token, max_age=3600) if isinstance(token, str) else None
            target = signed.get("destination") if isinstance(signed, dict) else None
        if not isinstance(target, str) or not public(target) or str(IPv4Address(target)) != target:
            raise ValueError()
    except (BadSignature, ValueError):
        return jsonify(error="Refresh the DNS check to get a valid IPv4 destination."), 400
    client = request.headers.get("x-vercel-forwarded-for") if current_app.jinja_env.globals["hosted"] else None
    if not budget.allow(client or request.remote_addr):
        return jsonify(error="Please wait a minute before tracing again."), 429
    if importing:
        output = data["output"]
        if not isinstance(output, str):
            return jsonify(error="Paste numeric traceroute output."), 400
    else:
        if not running.acquire(blocking=False):
            return jsonify(error="Another trace is still running."), 409
        try:
            output = measure(target)
        except OSError:
            return jsonify(error="This machine could not run traceroute. Try importing a trace."), 503
        finally:
            running.release()
    hops = parse_trace(output, target)
    if not hops:
        if not importing:
            return jsonify(error="No usable hops returned. Try importing the command output instead."), 422
        return jsonify(error="No hops found. Try pasting numeric traceroute output starting at hop 1."), 422
    reached = hops[-1]["state"] == "destination"
    ips = [hop["ip"] for hop in hops if hop["ip"]]
    if not reached:
        ips.append(target)
    return jsonify(hops=hops, reached=reached, locations=map_ips(ips)), 200, {"Cache-Control":"no-store"}
