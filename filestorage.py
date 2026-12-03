import os
import sqlite3
import uuid
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "files.db")
FILES_DIR = os.path.join(BASE_DIR, "testfiles")
os.makedirs(FILES_DIR, exist_ok=True)

LABELS = ["Public", "Internal", "Confidential", "Restricted"]
DEFAULT = "Unlabeled"
ALL_LABELS = [DEFAULT] + LABELS

# Sensitivity & role access
RANK = {
    "Public": 1,
    "Internal": 2,
    "Confidential": 3,
    "Restricted": 4
}
CLEARANCE = {
    "User": 2,
    "Manager": 3,
    "Administrator": 4
}

def allow_access(role, label):
    return CLEARANCE.get(role, 0) >= RANK.get(label, 4)

def _connect():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def create_file_database():
    conn = _connect()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            stored_filename TEXT NOT NULL UNIQUE,
            sensitivity TEXT NOT NULL,
            uploaded_by TEXT NOT NULL,
            uploaded_at TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

# File interactions
def add_file(filename, data, uploaded_by):
    safe_name = os.path.basename(filename) or "unnamed"
    stored_filename = uuid.uuid4().hex
    with open(os.path.join(FILES_DIR, stored_filename), "wb") as f:
        f.write(data)
    conn = _connect()
    cur = conn.execute('''
        INSERT INTO files (filename, stored_filename, sensitivity, uploaded_by, uploaded_at)
        VALUES (?, ?, ?, ?, ?)''',
        (safe_name, stored_filename, DEFAULT, uploaded_by, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    file_id = cur.lastrowid
    conn.close()
    return file_id

def list_files():
    conn = _connect()
    row = conn.execute("SELECT * FROM files ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in row]

def get_file(file_id):
    conn = _connect()
    row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def read_file(file_id):
    record = get_file(file_id)
    if record is None:
        return b""
    path = os.path.join(FILES_DIR, record["stored_filename"])
    if not os.path.exists(path):
        return b""
    with open(path, "rb") as f:
        return f.read()

def delete_file(file_id):
    record = get_file(file_id)
    if record is None:
        return
    path = os.path.join(FILES_DIR, record["stored_filename"])
    if os.path.exists(path):
        os.remove(path)
    conn = _connect()
    conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
    conn.commit()
    conn.close()

def set_sensitivity(file_id, label):
    conn = _connect()
    conn.execute("UPDATE files SET sensitivity = ? WHERE id = ?", (label, file_id))
    conn.commit()
    conn.close()

create_file_database()