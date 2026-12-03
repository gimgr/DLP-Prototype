import csv
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

LOG_DATABASE = "logs.db"

# Events
LOGIN = "LOGIN"
LOGOUT = "LOGOUT"
FILE_ACCESS = "FILE_ACCESS"
FILE_EDIT = "FILE_EDIT"
FILE_DELETE = "FILE_DELETE"
FILE_EXPORT = "FILE_EXPORT"
ROLE_CHANGE = "ROLE_CHANGE"
USER_CREATED = "USER_CREATED"
USER_DELETED = "USER_DELETED"

SUCCESS = "SUCCESS"
DENIED = "DENIED"
FAILURE = "FAILURE"

_write_lock = threading.Lock()

def _connect():
    return sqlite3.connect(LOG_DATABASE, isolation_level=None)

def create_log_database():
    conn = _connect()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, -- UTC, ISO 8601
            event_type TEXT NOT NULL,
            username TEXT NOT NULL,
            outcome TEXT NOT NULL,
            role TEXT,
            target TEXT,
            sensitivity TEXT,
            details TEXT,
            previous_hash TEXT NOT NULL,
            hash TEXT NOT NULL
        )
    ''')

    conn.execute('CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events (username, timestamp)')
    conn.execute('''
        CREATE TRIGGER IF NOT EXISTS events_no_update
        BEFORE UPDATE ON events
        BEGIN SELECT RAISE(ABORT, 'Log is append only'); END
        ''')
    conn.execute('''
        CREATE TRIGGER IF NOT EXISTS events_no_delete
        BEFORE DELETE ON events
        BEGIN SELECT RAISE(ABORT, 'Log is append only'); END
        ''')
    conn.close()

_GENESIS = "0" * 64
_HASHED_FIELDS = (
    "timestamp",
    "event_type",
    "username",
    "outcome",
    "role",
    "target",
    "sensitivity",
    "details",
    "previous_hash",
)

# Tamper protections
def _compute_hash(record):
    payload = json.dumps(
        {k: record[k] for k in _HASHED_FIELDS},
        sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode()).hexdigest()

def verify_integrity():
    conn = _connect()
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
    conn.close()
    previous = _GENESIS
    for row in rows:
        record = dict(row)
        if record["previous_hash"] != previous or _compute_hash(record) != record["hash"]:
            return False, record["id"]
        previous = record["hash"]
    return True, None

# Populate log
def log_event(event_type, username, outcome=SUCCESS, target=None, role=None, sensitivity=None, details=None):
    if isinstance(details, (dict, list)):
        details = json.dumps(details, sort_keys=True)
    with _write_lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            last = conn.execute("SELECT hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
            record = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type,
                "username": username or "UNKNOWN",
                "outcome": outcome,
                "role": role,
                "target": target,
                "sensitivity": sensitivity,
                "details": details,
                "previous_hash": last[0] if last else _GENESIS,
            }
            record["hash"] = _compute_hash(record)
            columns = ", ".join(record)
            marks = ", ".join("?" * len(record))
            cur = conn.execute(f"INSERT INTO events ({columns}) VALUES ({marks})", list(record.values()),
                               )
            record["id"] = cur.lastrowid
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
    return record

def _outcome(allowed):
    return SUCCESS if allowed else DENIED

# Event types
def login(username, success, role=None, reason=None):
    return log_event(LOGIN, username, _outcome(success), role=role, details={"reason": reason} if reason else None)

def logout(username, role=None):
    return log_event(LOGOUT, username, role=role)

def file_access(username, filename, allowed=True, role=None, sensitivity=None, details=None):
    return log_event(FILE_ACCESS, username, _outcome(allowed), filename, role, sensitivity, details)

def file_edit(username, filename, allowed=True, role=None, sensitivity=None, details=None):
    return log_event(FILE_EDIT, username, _outcome(allowed), filename, role, sensitivity, details)

def file_delete(username, filename, allowed=True, role=None, sensitivity=None, details=None):
    return log_event(FILE_DELETE, username, _outcome(allowed), filename, role, sensitivity, details)

def role_change(admin_username, target_username, old_role, new_role, allowed=True, role=None):
    return log_event(ROLE_CHANGE, admin_username, _outcome(allowed), target_username, details={"old role": old_role, "new role": new_role},)

def user_created(created_username, by=None, role=None):
    return log_event(USER_CREATED, by or created_username, SUCCESS, created_username, role)

def user_deleted(admin_username, deleted_username, role=None):
    return log_event(USER_DELETED, admin_username, SUCCESS, deleted_username, role)

def get_events(limit=200):
    conn = _connect()
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, timestamp, event_type, username, outcome, role, target, sensitivity, details FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

create_log_database()