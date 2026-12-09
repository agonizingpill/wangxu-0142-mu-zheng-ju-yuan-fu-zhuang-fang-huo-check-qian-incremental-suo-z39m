"""Open the small SQLite store and apply local migrations atomically."""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import threading

from runtime.errors import BusinessError

BASE = Path(__file__).resolve().parents[1]
DOMAIN = BASE / "domain"

# Within one process a given file database only needs schema initialization
# once: every later connection to the same path finds the applied metadata.
# In-memory databases are never cached because each connection is a new store.
_INITIALIZED_PATHS: set[str] = set()

# One idle, long-lived peer connection per file database. Closing the last
# SQLite connection in WAL mode runs a checkpoint and removes the WAL files,
# which costs several milliseconds on container volumes; keeping an anchor
# makes every short-lived command connection's close cheap (needed for the
# 5 ms p95 order-opening budget on the command/HTTP path).
_ANCHORS: dict[str, sqlite3.Connection] = {}
_ANCHOR_LOCK = threading.Lock()


def location():
    return Path(os.environ.get("SERVICE_DATABASE", "./data/service.sqlite3"))


def db_key(path=None):
    path = Path(path) if path is not None else location()
    return str(path.resolve())


def statements(path):
    buffer = []
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        buffer.append(line)
        value = "".join(buffer)
        if sqlite3.complete_statement(value):
            yield value.strip()
            buffer.clear()
    if any(line.strip() and not line.lstrip().startswith("--") for line in buffer):
        raise RuntimeError(f"Incomplete SQL in {path.name}")


def initialize(conn):
    db_file = conn.execute("PRAGMA database_list").fetchone()[2] or ""
    if db_file and db_file != ":memory:" and db_file in _INITIALIZED_PATHS:
        return
    schema = DOMAIN / "schema.sql"
    migrations = sorted((DOMAIN / "migrations").glob("*.sql"))
    known = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='service_metadata'"
    ).fetchone()
    if known and not migrations and conn.execute(
        "SELECT 1 FROM service_metadata WHERE name='schema:domain'"
    ).fetchone():
        if db_file and db_file != ":memory:":
            _INITIALIZED_PATHS.add(db_file)
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for sql in statements(BASE / "runtime" / "schema.sql"):
            conn.execute(sql)
        for key, path in [("schema:domain", schema), *((f"schema:{p.name}", p) for p in migrations)]:
            if not path.is_file() or conn.execute(
                "SELECT 1 FROM service_metadata WHERE name=?", (key,),
            ).fetchone():
                continue
            for sql in statements(path):
                conn.execute(sql)
            conn.execute("INSERT INTO service_metadata VALUES (?, 'applied')", (key,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    if db_file and db_file != ":memory:":
        _INITIALIZED_PATHS.add(db_file)


def connect(path=None):
    path = Path(path) if path is not None else location()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
        path = path.resolve()
    conn = sqlite3.connect(path, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        # WAL keeps committed transactions durable across process crashes;
        # NORMAL avoids an fsync per commit so short command paths (e.g. the
        # 5 ms p95 order-opening SLA) stay fast on container volumes.
        conn.execute("PRAGMA synchronous=NORMAL")
        initialize(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def anchor(path=None):
    """Return the process-wide idle anchor connection for a file database."""
    key = db_key(path)
    with _ANCHOR_LOCK:
        conn = _ANCHORS.get(key)
        if conn is None:
            conn = connect(key)
            _ANCHORS[key] = conn
        return conn


@contextmanager
def transaction(path=None, *, write=True):
    raw_path = Path(path) if path is not None else location()
    if str(raw_path) != ":memory:":
        anchor(path)
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except sqlite3.IntegrityError as error:
        conn.rollback()
        raise BusinessError("This record conflicts with persistent constraints", code="constraint") from error
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
