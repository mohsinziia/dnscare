"""SQLite storage: watch list, snapshots, events (PRD section 9)."""
import json
import os
import sqlite3
from contextlib import contextmanager, nullcontext
from datetime import timedelta

from utils import iso, now_utc, parse_iso

DB_PATH = os.environ.get("DNSCARE_DB") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "dnscare.db")
KEEP_SNAPSHOTS = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS watched_domains (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT UNIQUE NOT NULL,
    interval_min INTEGER NOT NULL DEFAULT 15,
    last_status TEXT,
    last_checked TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL,
    detected_at TEXT NOT NULL,
    event_type TEXT NOT NULL,   -- STATUS_CHANGED | RECORD_CHANGED | FINDING_NEW | FINDING_RESOLVED
    severity TEXT NOT NULL,     -- error | warning | info
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snap_domain ON snapshots(domain, id);
CREATE INDEX IF NOT EXISTS idx_evt_domain ON events(domain, id);
CREATE INDEX IF NOT EXISTS idx_evt_time ON events(detected_at);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Creates the file and tables automatically (edge case: DB missing)."""
    with connect() as c:
        c.executescript(SCHEMA)


# ------------------------------------------------------------ watch list
def add_watch(domain, interval_min=15):
    """Returns the new id, or None if the domain is already watched."""
    try:
        with connect() as c:
            cur = c.execute(
                "INSERT INTO watched_domains(domain, interval_min, created_at) "
                "VALUES (?, ?, ?)", (domain, interval_min, iso()))
            return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get_watch(watch_id):
    with connect() as c:
        return c.execute("SELECT * FROM watched_domains WHERE id=?", (watch_id,)).fetchone()


def get_watch_by_domain(domain):
    with connect() as c:
        return c.execute("SELECT * FROM watched_domains WHERE domain=?", (domain,)).fetchone()


def list_watched():
    with connect() as c:
        return c.execute("SELECT * FROM watched_domains ORDER BY domain").fetchall()


def remove_watch(watch_id):
    """Removes the domain and its history. Returns the domain or None."""
    with connect() as c:
        row = c.execute("SELECT domain FROM watched_domains WHERE id=?", (watch_id,)).fetchone()
        if not row:
            return None
        for table in ("watched_domains", "snapshots", "events"):
            col = "id" if table == "watched_domains" else "domain"
            val = watch_id if col == "id" else row["domain"]
            c.execute(f"DELETE FROM {table} WHERE {col}=?", (val,))
        return row["domain"]


def due_domains(now=None):
    """Watched domains whose last_checked + interval has passed."""
    now = now or now_utc()
    due = []
    for row in list_watched():
        if not row["last_checked"] or \
                parse_iso(row["last_checked"]) + timedelta(minutes=row["interval_min"]) <= now:
            due.append(row)
    return due


def update_watch(domain, status, checked_at, *, conn=None):
    with (nullcontext(conn) if conn is not None else connect()) as c:
        c.execute("UPDATE watched_domains SET last_status=?, last_checked=? WHERE domain=?",
                  (status, checked_at, domain))


# ------------------------------------------------------------- snapshots
def save_snapshot(domain, result, *, conn=None):
    with (nullcontext(conn) if conn is not None else connect()) as c:
        c.execute("INSERT INTO snapshots(domain, checked_at, status, result_json) "
                  "VALUES (?,?,?,?)",
                  (domain, result["checked_at"], result["status"], json.dumps(result)))
        c.execute("DELETE FROM snapshots WHERE domain=? AND id NOT IN "
                  "(SELECT id FROM snapshots WHERE domain=? ORDER BY id DESC LIMIT ?)",
                  (domain, domain, KEEP_SNAPSHOTS))   # retention


def last_snapshot(domain, *, conn=None):
    with (nullcontext(conn) if conn is not None else connect()) as c:
        row = c.execute("SELECT result_json FROM snapshots WHERE domain=? "
                        "ORDER BY id DESC LIMIT 1", (domain,)).fetchone()
    return json.loads(row["result_json"]) if row else None


def list_snapshots(domain, limit=50):
    with connect() as c:
        return c.execute("SELECT id, checked_at, status FROM snapshots WHERE domain=? "
                         "ORDER BY id DESC LIMIT ?", (domain, limit)).fetchall()


def get_snapshot(snapshot_id):
    with connect() as c:
        row = c.execute("SELECT * FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
    return (row, json.loads(row["result_json"])) if row else (None, None)


# ---------------------------------------------------------------- events
def add_events(domain, events, detected_at, *, conn=None):
    if not events:
        return
    with (nullcontext(conn) if conn is not None else connect()) as c:
        c.executemany(
            "INSERT INTO events(domain, detected_at, event_type, severity, message) "
            "VALUES (?,?,?,?,?)",
            [(domain, detected_at, e["event_type"], e["severity"], e["message"])
             for e in events])


def list_events(domain, limit=100):
    with connect() as c:
        return c.execute("SELECT * FROM events WHERE domain=? ORDER BY id DESC LIMIT ?",
                         (domain, limit)).fetchall()


def recent_summary(hours=24):
    """Count the whole window, but fetch only the six visible alerts."""
    since = iso(now_utc() - timedelta(hours=hours))
    with connect() as c:
        c.execute("BEGIN")
        counts = dict(c.execute(
            "SELECT severity, COUNT(*) FROM events WHERE detected_at>=? GROUP BY severity",
            (since,)))
        alerts = c.execute(
            "SELECT * FROM events WHERE detected_at>=? AND severity IN ('error','warning') "
            "ORDER BY id DESC LIMIT 6", (since,)).fetchall()
    errors = counts.get("error", 0)
    return dict(event_count=sum(counts.values()), alerts=alerts, has_errors=bool(errors),
                alert_count=errors + counts.get("warning", 0))
