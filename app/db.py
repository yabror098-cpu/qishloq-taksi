"""SQLite ma'lumotlar bazasi."""
import sqlite3

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS zones (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,            -- village | city
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    radius INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS drivers (
    id INTEGER PRIMARY KEY,
    tg_id INTEGER UNIQUE,
    name TEXT, phone TEXT, car TEXT, plate TEXT,
    seats INTEGER DEFAULT 4,
    token TEXT UNIQUE,
    status TEXT DEFAULT 'pending', -- pending | active | blocked
    last_lat REAL, last_lon REAL, last_loc_at REAL,
    stale_warned INTEGER DEFAULT 0,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS queue (
    driver_id INTEGER PRIMARY KEY,
    direction TEXT NOT NULL,       -- city (shaharga) | village (qishloqqa)
    zone_id INTEGER,
    joined_at REAL NOT NULL,
    seats_taken INTEGER DEFAULT 0,
    state TEXT DEFAULT 'open',     -- open | full_ask | full
    full_ask_at REAL,
    warn_at REAL
);
CREATE TABLE IF NOT EXISTS customers (
    tg_id INTEGER PRIMARY KEY,
    name TEXT, phone TEXT,
    noshows INTEGER DEFAULT 0,
    blocked_until REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    direction TEXT NOT NULL,
    zone_id INTEGER NOT NULL,      -- shaharga: qayerdan; qishloqqa: qayerga
    people INTEGER NOT NULL,
    door INTEGER DEFAULT 0,        -- eshikdan eshikkacha
    status TEXT NOT NULL,          -- searching | offered | accepted | done | cancelled | noshow | expired
    driver_id INTEGER,
    offered_at REAL,
    excluded TEXT DEFAULT '',      -- rad etgan haydovchilar: ",1,5,"
    notified_wait INTEGER DEFAULT 0,
    created_at REAL NOT NULL,
    finished_at REAL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    driver_id INTEGER NOT NULL,
    kind TEXT NOT NULL,            -- offer | warn | full_ask | info
    text TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

conn: sqlite3.Connection | None = None


def connect(path: str | None = None) -> sqlite3.Connection:
    global conn
    conn = sqlite3.connect(path or config.DB_PATH, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO zones(name, kind, lat, lon, radius) VALUES (?,?,?,?,?)", config.DEFAULT_ZONES
        )
    return conn


def q(sql, *args):
    return conn.execute(sql, args).fetchall()


def one(sql, *args):
    return conn.execute(sql, args).fetchone()


def run(sql, *args):
    cur = conn.execute(sql, args)
    return cur.lastrowid
