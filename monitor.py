"""Continuous monitoring: scheduled checks, snapshots, change detection."""
import logging
from datetime import datetime, timedelta, timezone

import db
from checker import run_check
from rules import FAIL, ok_values, outcomes

log = logging.getLogger("dnscare.monitor")
_scheduler = None


# ------------------------------------------------------------------ diff
def _event(event_type, severity, message):
    return {"event_type": event_type, "severity": severity, "message": message}


def _fmt(values):
    """Join values for a message; long ones (TXT, SOA) are shortened."""
    short = [v if len(v) <= 60 else v[:59] + "…" for v in values]
    return ", ".join(short) if short else "(none)"


def diff(old, new):
    """Pure function: two result dicts in, a list of events out (FR-21)."""
    events = []

    # 1. Overall status
    if old["status"] != new["status"]:
        sev = {"Broken": "error", "Needs attention": "warning"}.get(new["status"], "info")
        events.append(_event("STATUS_CHANGED", sev,
                             f"Status changed: {old['status']} -> {new['status']}"))

    # 2. Record sets. Skipped when every resolver failed for that type: that
    #    is an outage (reported through status and findings), not a change.
    for key in new["records"]:
        if key not in old["records"]:
            continue
        if any(not any(o["status"] not in FAIL for o in outcomes(result, key))
               for result in (old, new)):
            continue
        before, after = ok_values(old, key), ok_values(new, key)
        if set(before) != set(after):
            events.append(_event("RECORD_CHANGED", "warning",
                                 f"{key} changed: {_fmt(before)} -> {_fmt(after)}"))

    # 3. Findings (R15 'all good' is noise, so it is ignored)
    old_f = {f["id"]: f for f in old.get("findings", []) if f["id"] != "R15"}
    new_f = {f["id"]: f for f in new.get("findings", []) if f["id"] != "R15"}
    for fid, f in new_f.items():
        if fid not in old_f:
            events.append(_event("FINDING_NEW", f["severity"] if f["severity"] != "ok" else "info",
                                 f"New finding {fid}: {f['title']}"))
    for fid, f in old_f.items():
        if fid not in new_f:
            events.append(_event("FINDING_RESOLVED", "info",
                                 f"Resolved {fid}: {f['title']}"))
    return events


# ------------------------------------------------------------ run + save
def check_and_record(domain):
    """The one code path for scheduled runs and 'Check now'."""
    watch = db.get_watch_by_domain(domain)
    new = run_check(domain)
    if not watch:
        return new, []
    # Never hold a database lock during network I/O. Reject stale completions
    # if another check won the race or the watch was removed and recreated.
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute("SELECT last_checked FROM watched_domains WHERE id=?",
                               (watch["id"],)).fetchone()
        if not current or current["last_checked"] != watch["last_checked"]:
            return new, []
        old = db.last_snapshot(domain, conn=conn)
        events = diff(old, new) if old else []
        db.save_snapshot(domain, new, conn=conn)
        db.add_events(domain, events, new["checked_at"], conn=conn)
        db.update_watch(domain, new["status"], new["checked_at"], conn=conn)
    for e in events:                          # FR-23: console alert
        level = logging.WARNING if e["severity"] in ("error", "warning") else logging.INFO
        log.log(level, "[%s] %s %s", domain, e["event_type"], e["message"])
    return new, events


def tick():
    """Runs every minute; checks the domains that are due."""
    for row in db.due_domains():
        try:
            check_and_record(row["domain"])
        except Exception:  # one bad domain must not stop the others
            log.exception("Check failed for %s", row["domain"])


def start():
    """Start the background scheduler once (call with use_reloader=False)."""
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    from apscheduler.schedulers.background import BackgroundScheduler
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(tick, "interval", minutes=1, id="dnscare-tick",
                       max_instances=1, coalesce=True,
                       next_run_time=datetime.now(timezone.utc) + timedelta(seconds=10))
    _scheduler.start()
    log.info("Monitor scheduler started")
    return _scheduler
