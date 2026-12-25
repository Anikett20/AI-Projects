import sqlite3
from contextlib import contextmanager

POLICY = {
    "refund": "R7 · Delivered goods qualify within 30 days inclusive. Full refunds require review.",
    "track": "S2 · Transit takes 3–5 business days. Tracking reflects the latest warehouse scan.",
    "account": "A4 · Profile reset requires manual identity review. Never share passwords.",
    "ticket": "T3 · A specialist reviews damaged goods and billing disputes. Drafts stay local.",
}
ORDERS = [
    ("4101", "Mira", "Canvas satchel", "delivered", 8, 249900),
    ("4102", "Mira", "Travel mug", "transit", 0, 89900),
    ("4103", "Mira", "Oak stand", "delivered", 41, 179900),
    ("4104", "Mira", "Desk mat", "delivered", 30, 99900),
    ("4105", "Mira", "Cable kit", "cancelled", 0, 54900),
    ("5101", "Dev", "Studio lamp", "delivered", 12, 349900),
    ("5102", "Dev", "Wool throw", "transit", 0, 220000),
]


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, browser TEXT, owner TEXT,
      waiting TEXT, reset INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS orders(num TEXT PRIMARY KEY, owner TEXT, item TEXT,
      status TEXT, days INTEGER, paise INTEGER);
    CREATE TABLE IF NOT EXISTS policies(topic TEXT PRIMARY KEY, body TEXT);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, sid TEXT, nonce TEXT,
      message TEXT, result TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(sid,nonce));
    CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY, sid TEXT, kind TEXT,
      target TEXT, summary TEXT, status TEXT DEFAULT 'pending', UNIQUE(sid,kind,target));
    """)
    db.executemany("INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?,?)", ORDERS)
    db.executemany("INSERT OR IGNORE INTO policies VALUES(?,?)", POLICY.items())


@contextmanager
def connection(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()
