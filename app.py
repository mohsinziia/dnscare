"""DNSCARE — Flask app, routes, and scheduler start-up."""
import os
import secrets

from flask import (Flask, flash, jsonify, redirect, render_template, request,
                   url_for)

import authns
import db
import hierarchy
from globe import globe
import network_path  # Register local traceroute and trace import before the blueprint.
import monitor
import present
from checker import run_check
from authns import analyze as run_servers
from hierarchy import trace as run_trace
from utils import (InvalidDomain, RateLimiter, ago, fmt_time, to_unicode,
                   validate_domain)

app = Flask(__name__)
app.config.update(DNSCARE_PORT=5000, DNSCARE_SITE="https://dnscare.vercel.app")
app.register_blueprint(globe)
app.secret_key = os.environ.get("DNSCARE_SECRET") or secrets.token_hex(16)
app.json.sort_keys = False
HOSTED = os.environ.get("VERCEL") == "1"
if not HOSTED:
    db.init_db()
else:
    # Hosted watch data belongs to the visitor's browser.
    @app.before_request
    def hosted_routes():
        if request.endpoint in {"snapshot", "domain_page", "monitor_add",
                                "monitor_delete", "monitor_check_now"}:
            return redirect(url_for("monitor_page"))

app.jinja_env.globals["hosted"] = HOSTED

limiter = RateLimiter(limit=10, window=60)   # manual checks per IP per minute
INTERVALS = (5, 15, 30, 60)
DEFAULT_INTERVAL = 15
EXAMPLES = ["google.com", "example.com", "thisdomaindoesnotexist12345.com"]


# ----------------------------------------------------------- template glue
app.jinja_env.filters.update(fmt_time=fmt_time, ago=ago, display=to_unicode)
app.jinja_env.globals.update(
    server_meta=present.server_meta, status_meta=present.status_meta, severity_meta=present.severity_meta,
    query_meta=present.query_meta, INTERVALS=INTERVALS, EXAMPLES=EXAMPLES,
    STAGE_INFO=hierarchy.STAGE_INFO, TRACE_TYPES=hierarchy.TRACE_TYPES)


def _limited():
    client = request.headers.get("x-vercel-forwarded-for") if HOSTED else None
    return not limiter.allow(client or request.remote_addr or "local")


def _interval(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_INTERVAL

    if value in INTERVALS:
        return value
    return DEFAULT_INTERVAL


# ------------------------------------------------------------------ pages
@app.get("/")
def index():
    return render_template("index.html", error=None, value="")


@app.get("/check")
def check():
    raw = request.args.get("domain", "")
    try:
        domain = validate_domain(raw)
    except InvalidDomain as exc:
        return render_template("index.html", error=str(exc), value=raw), 400
    if _limited():
        return render_template("error.html", code=429, title="Slow down a little",
                               message="Manual checks are limited to 10 per minute "
                                       "so public resolvers are not hammered. "
                                       "Try again in a moment."), 429
    result = run_check(domain, cache=True, refresh=request.args.get("fresh") == "1")
    return render_template("result.html", r=result, v=present.build_view(result),
                           watch=None if HOSTED else db.get_watch_by_domain(domain), snapshot=None)


@app.get("/snapshot/<int:snapshot_id>")
def snapshot(snapshot_id):
    row, result = db.get_snapshot(snapshot_id)
    if row is None:
        return render_template("error.html", code=404, title="Snapshot not found",
                               message="That snapshot no longer exists (only the "
                                       "latest 200 are kept)."), 404
    return render_template("result.html", r=result, v=present.build_view(result),
                           watch=db.get_watch_by_domain(result["domain"]), snapshot=row)


def _trace_type():
    qtype = request.args.get("type", "A").upper()
    return qtype if qtype in hierarchy.TRACE_TYPES else "A"


@app.get("/trace")
def trace_page():
    raw, qtype = request.args.get("domain", ""), _trace_type()
    if not raw.strip():
        return render_template("trace.html", result=None, error=None, value="", qtype=qtype)
    try:
        domain = validate_domain(raw)
    except InvalidDomain as exc:
        return render_template("trace.html", result=None, error=str(exc), value=raw,
                               qtype=qtype), 400
    if _limited():
        return render_template("error.html", code=429, title="Slow down a little",
                               message="Manual checks are limited to 10 per minute."), 429
    return render_template("trace.html", result=run_trace(domain, qtype), error=None,
                           value=to_unicode(domain), qtype=qtype)


@app.get("/api/trace")
def api_trace():
    try:
        domain = validate_domain(request.args.get("domain", ""))
    except InvalidDomain as exc:
        return jsonify(error=str(exc)), 400
    if _limited():
        return jsonify(error="Rate limit: 10 checks per minute."), 429
    return jsonify(run_trace(domain, _trace_type()))


@app.get("/servers")
def servers_page():
    raw = request.args.get("domain", "")
    if not raw.strip():
        return render_template("servers.html", result=None, error=None, value="")
    try:
        domain = validate_domain(raw)
    except InvalidDomain as exc:
        return render_template("servers.html", result=None, error=str(exc), value=raw), 400
    if _limited():
        return render_template("error.html", code=429, title="Slow down a little",
                               message="Manual checks are limited to 10 per minute."), 429
    return render_template("servers.html", result=run_servers(domain), error=None,
                           value=to_unicode(domain))


@app.get("/api/servers")
def api_servers():
    try:
        domain = validate_domain(request.args.get("domain", ""))
    except InvalidDomain as exc:
        return jsonify(error=str(exc)), 400
    if _limited():
        return jsonify(error="Rate limit: 10 checks per minute."), 429
    return jsonify(run_servers(domain))


@app.get("/api/check")
def api_check():
    try:
        domain = validate_domain(request.args.get("domain", ""))
    except InvalidDomain as exc:
        return jsonify(error=str(exc)), 400
    if _limited():
        return jsonify(error="Rate limit: 10 checks per minute."), 429
    return jsonify(run_check(domain, cache=True, refresh=request.args.get("fresh") == "1"))


# ---------------------------------------------------------------- monitor
@app.get("/monitor")
def monitor_page():
    if HOSTED:
        return render_template("browser_monitor.html")
    rows = db.list_watched()
    counts = {"Healthy": 0, "Needs attention": 0, "Broken": 0}
    for r in rows:
        if r["last_status"] in counts:
            counts[r["last_status"]] += 1
    return render_template("monitor.html", rows=rows, counts=counts, **db.recent_summary())


@app.post("/monitor/add")
def monitor_add():
    raw = request.form.get("domain", "")
    try:
        domain = validate_domain(raw)
    except InvalidDomain as exc:
        flash(str(exc), "error")
        return redirect(url_for("monitor_page"))
    if db.add_watch(domain, _interval(request.form.get("interval_min"))) is None:
        flash(f"{to_unicode(domain)} is already watched.", "info")
        return redirect(url_for("monitor_page"))
    if not _limited():                      # first snapshot right away
        monitor.check_and_record(domain)
    flash(f"Now watching {to_unicode(domain)}.", "success")
    return redirect(url_for("monitor_page"))


@app.post("/monitor/<int:watch_id>/delete")
def monitor_delete(watch_id):
    domain = db.remove_watch(watch_id)
    flash(f"Stopped watching {to_unicode(domain)}." if domain else "Domain not found.",
          "success" if domain else "error")
    return redirect(url_for("monitor_page"))


@app.post("/monitor/<int:watch_id>/check-now")
def monitor_check_now(watch_id):
    row = db.get_watch(watch_id)
    if not row:
        flash("Domain not found.", "error")
    elif _limited():
        flash("Too many manual checks. Wait a minute and try again.", "error")
    else:
        monitor.check_and_record(row["domain"])
        flash(f"Checked {to_unicode(row['domain'])}.", "success")
    nxt = request.form.get("next", "")
    detail = url_for("domain_page", domain=row["domain"]) if row else None
    return redirect(detail if detail and nxt == detail else url_for("monitor_page"))


@app.get("/domain/<domain>")
def domain_page(domain):
    row = db.get_watch_by_domain(domain)
    if row is None:
        return render_template("error.html", code=404, title="Not on the watch list",
                               message="Add this domain to the watch list to start "
                                       "recording history."), 404
    snaps = db.list_snapshots(domain, 50)
    return render_template("domain.html", w=row, events=db.list_events(domain, 100),
                           snaps=snaps, timeline=list(reversed(snaps)))


@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, title="Page not found",
                           message="That page does not exist."), 404


# ------------------------------------------------------------------- main
if __name__ == "__main__" and not HOSTED:
    # use_reloader=False so the scheduler does not start twice (PRD §10.6)
    monitor.start()
    app.run(host="127.0.0.1", port=app.config["DNSCARE_PORT"],
            debug=os.environ.get("DNSCARE_DEBUG") == "1", use_reloader=False)
