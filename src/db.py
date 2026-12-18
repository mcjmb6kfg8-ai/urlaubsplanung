"""Datenbankzugriff, Schema, Grunddaten und Protokollierung (SQLite)."""
import datetime as dt
import json
import sqlite3

from flask import g, has_request_context, request

DB_PATH = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  display_name TEXT NOT NULL,
  email TEXT,
  auth_type TEXT NOT NULL DEFAULT 'local' CHECK(auth_type IN ('local','ad')),
  password_hash TEXT,
  role TEXT NOT NULL DEFAULT 'mitarbeiter' CHECK(role IN ('mitarbeiter','teamleiter','admin')),
  active INTEGER NOT NULL DEFAULT 1,
  must_change_pw INTEGER NOT NULL DEFAULT 0,
  in_planner INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  default_allowance REAL NOT NULL DEFAULT 30,
  created_at TEXT NOT NULL,
  last_login TEXT
);

CREATE TABLE IF NOT EXISTS entry_types(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  short TEXT NOT NULL,
  color TEXT NOT NULL,
  count_mode TEXT NOT NULL DEFAULT 'workdays' CHECK(count_mode IN ('workdays','calendar','weekend')),
  vacation TEXT NOT NULL DEFAULT '' CHECK(vacation IN ('','geplant','genehmigt')),
  absent INTEGER NOT NULL DEFAULT 0,
  restricted INTEGER NOT NULL DEFAULT 0,
  approve_to INTEGER REFERENCES entry_types(id) ON DELETE SET NULL,
  duty INTEGER NOT NULL DEFAULT 0,
  show_in_stats INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  type_id INTEGER NOT NULL REFERENCES entry_types(id),
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  half_day INTEGER NOT NULL DEFAULT 0,
  note TEXT,
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_by INTEGER REFERENCES users(id),
  updated_at TEXT,
  approved_by INTEGER REFERENCES users(id),
  approved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_entries_range ON entries(start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_entries_user ON entries(user_id);

CREATE TABLE IF NOT EXISTS calendars(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  kind TEXT NOT NULL DEFAULT 'sonstig' CHECK(kind IN ('feiertag','ferien','sonstig')),
  color TEXT NOT NULL DEFAULT '#f4a261',
  visible INTEGER NOT NULL DEFAULT 1,
  source TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calendar_events(
  id INTEGER PRIMARY KEY,
  calendar_id INTEGER NOT NULL REFERENCES calendars(id) ON DELETE CASCADE,
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  title TEXT NOT NULL,
  uid TEXT
);
CREATE INDEX IF NOT EXISTS idx_calev_range ON calendar_events(start_date, end_date);

CREATE TABLE IF NOT EXISTS allowances(
  user_id INTEGER NOT NULL REFERENCES users(id),
  year INTEGER NOT NULL,
  days REAL NOT NULL,
  carryover REAL NOT NULL DEFAULT 0,
  PRIMARY KEY(user_id, year)
);

CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  actor_id INTEGER,
  actor_name TEXT,
  action TEXT NOT NULL,
  object_type TEXT,
  object_id INTEGER,
  target_user_id INTEGER,
  summary TEXT NOT NULL,
  details TEXT,
  ip TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);

-- Das Protokoll ist unveränderlich: Ändern und Löschen werden von der Datenbank abgewiesen.
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'Das Protokoll ist unveränderlich'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'Das Protokoll ist unveränderlich'); END;

CREATE TABLE IF NOT EXISTS settings(
  key TEXT PRIMARY KEY,
  value TEXT
);
"""

# name, kürzel, farbe, zählweise, urlaubskonto, abwesend, nur_teamleitung, dienst, sortierung
DEFAULT_TYPES = [
    ("Urlaub geplant",   "U?", "#8fbcef", "workdays", "geplant",   1, 0, 0, 10),
    ("Urlaub genehmigt", "U",  "#1f63c6", "workdays", "genehmigt", 1, 1, 0, 20),
    ("Nicht verfügbar",  "NV", "#8a94a3", "workdays", "",          1, 0, 0, 30),
    ("Berufsschule",     "BS", "#8a63c9", "workdays", "",          1, 0, 0, 40),
    ("Schulung",         "S",  "#e0a100", "workdays", "",          1, 0, 0, 50),
    ("Zeitausgleich",    "ZA", "#3fa56a", "workdays", "",          1, 0, 0, 60),
    ("Betriebsdienst",   "BD", "#14908a", "calendar", "",          0, 1, 1, 70),
    ("Rufbereitschaft",  "RB", "#e2603f", "calendar", "",          0, 1, 1, 80),
    ("Wochenendeinsatz", "WE", "#b3261e", "calendar", "",          0, 1, 1, 90),
    ("Fusion",           "FU", "#c2418f", "workdays", "",          0, 1, 0, 100),
]

DEFAULT_SETTINGS = {
    "app_title": "Urlaubsplanung",
    "min_staff": "0",
    "state": "HE",
    "max_weekends_quarter": "4",
}


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def connect(path=None):
    con = sqlite3.connect(path or DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def q(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    return get_db().execute(sql, args)


def init_schema(con):
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    for key, value in DEFAULT_SETTINGS.items():
        con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?,?)", (key, value))
    if con.execute("SELECT COUNT(*) FROM entry_types").fetchone()[0] == 0:
        for name, short, color, mode, vac, absent, restr, duty, order in DEFAULT_TYPES:
            con.execute(
                "INSERT INTO entry_types(name, short, color, count_mode, vacation, absent, restricted, duty, sort_order)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (name, short, color, mode, vac, absent, restr, duty, order),
            )
        planned = con.execute("SELECT id FROM entry_types WHERE name='Urlaub geplant'").fetchone()[0]
        approved = con.execute("SELECT id FROM entry_types WHERE name='Urlaub genehmigt'").fetchone()[0]
        con.execute("UPDATE entry_types SET approve_to=? WHERE id=?", (approved, planned))
    con.commit()


def get_settings(con=None):
    con = con or get_db()
    data = dict(DEFAULT_SETTINGS)
    for row in con.execute("SELECT key, value FROM settings"):
        data[row["key"]] = row["value"]
    return data


def audit(action, summary, object_type=None, object_id=None, target_user_id=None,
          details=None, actor=None, con=None):
    """Schreibt einen Eintrag ins (unveränderliche) Protokoll. Commit erfolgt durch den Aufrufer."""
    con = con or get_db()
    if actor is None and has_request_context():
        actor = getattr(g, "user", None)
    ip = request.remote_addr if has_request_context() else None
    con.execute(
        "INSERT INTO audit_log(ts, actor_id, actor_name, action, object_type, object_id, target_user_id, summary, details, ip)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            now(),
            actor["id"] if actor else None,
            actor["display_name"] if actor else "System",
            action,
            object_type,
            object_id,
            target_user_id,
            summary,
            json.dumps(details, ensure_ascii=False) if details is not None else None,
            ip,
        ),
    )
