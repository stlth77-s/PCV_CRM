"""SQLite storage. Tables and new columns are created from the module definitions at start-up."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from .registry import SETTINGS, SQL_TYPES, TABLES

DATA_DIR = os.environ.get("PCV_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
TZ = ZoneInfo("America/Los_Angeles")


def path():
    return os.path.join(DATA_DIR, "pcv.db")


def now():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def today():
    fake = os.environ.get("PCV_TODAY")  # used only by the tests
    return datetime.strptime(fake, "%Y-%m-%d").date() if fake else datetime.now(TZ).date()


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(path(), timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def write():
    """One all-or-nothing change. The write lock is taken first, so two people can't take the same site."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


@contextmanager
def read():
    con = connect()
    try:
        yield con
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args)]


def one(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def val(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return r[0] if r else None


def insert(con, tname, row):
    row = {**row, "created_at": now(), "updated_at": now()}
    cols = list(row)
    cur = con.execute(f"INSERT INTO {tname} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", list(row.values()))
    return cur.lastrowid


def update(con, tname, rid, row):
    row = {**row, "updated_at": now()}
    con.execute(f"UPDATE {tname} SET {','.join(c + '=?' for c in row)} WHERE id=?", [*row.values(), rid])


def migrate():
    with write() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE,
            name TEXT, role TEXT, pw TEXT, active INTEGER DEFAULT 1, created_at TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, at TEXT, user TEXT, action TEXT,
            tname TEXT, rid INTEGER, detail TEXT)""")
        # Online PINs live apart from accounts so no list or export can ever include them.
        con.execute("CREATE TABLE IF NOT EXISTS portal_pins (account_id INTEGER PRIMARY KEY, pw TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS attempts (who TEXT, at REAL)")
        # One row per booked night. The key makes double-booking a site impossible.
        con.execute("""CREATE TABLE IF NOT EXISTS reservation_nights (site_id INTEGER NOT NULL, night TEXT NOT NULL,
            reservation_id INTEGER NOT NULL, cls TEXT, free INTEGER DEFAULT 0, rate REAL DEFAULT 0,
            PRIMARY KEY (site_id, night))""")
        con.execute("CREATE INDEX IF NOT EXISTS rn_res ON reservation_nights(reservation_id)")
        con.execute("CREATE INDEX IF NOT EXISTS rn_night ON reservation_nights(night)")
        for name, t in TABLES.items():
            con.execute(f"CREATE TABLE IF NOT EXISTS {name} (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, updated_at TEXT)")
            have = {r["name"] for r in con.execute(f"PRAGMA table_info({name})")}
            for f in t["fields"]:
                if f["name"] not in have:
                    con.execute(f"ALTER TABLE {name} ADD COLUMN {f['name']} {SQL_TYPES.get(f['type'], 'TEXT')}")
                if f["type"] == "ref":
                    con.execute(f"CREATE INDEX IF NOT EXISTS ix_{name}_{f['name']} ON {name}({f['name']})")
    con = connect()
    con.execute("PRAGMA journal_mode=WAL")
    con.close()


def setting(con, key):
    raw = val(con, "SELECT value FROM settings WHERE key=?", (key,))
    d = SETTINGS.get(key, {"type": "text", "default": ""})
    if raw is None:
        return d["default"]
    if d["type"] in ("int",):
        return int(raw)
    if d["type"] in ("num", "money"):
        return float(raw)
    if d["type"] == "bool":
        return raw == "1"
    return raw


def set_setting(con, key, value):
    if isinstance(value, bool):
        value = "1" if value else "0"
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def log(con, user, action, tname="", rid=None, detail=None):
    con.execute("INSERT INTO audit(at,user,action,tname,rid,detail) VALUES(?,?,?,?,?,?)",
                (now(), user or "system", action, tname, rid, json.dumps(detail, default=str) if detail else ""))
