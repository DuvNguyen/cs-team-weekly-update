# store.py — where the app keeps what it saves: sessions, Google tokens, styles, settings, report jobs, pictures.
#
# With DATABASE_URL set (hosted on Vercel) everything goes into one Postgres table. Without it, each key is a file
# under DATA_DIR (./data), so running on a laptop keeps working exactly as before, with the same file names.
#
# Keys look like paths: "voice.json", "tokens/ab12.json", "charts/job1_Acme.png". Values are bytes; get/put take text.
import datetime as dt
import os
import re
import threading
import time
from contextlib import contextmanager

_KEY = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
_lock = threading.RLock()            # file backend: one writer at a time in this process
_local = threading.local()           # Postgres: one connection per thread, reused across requests

SCHEMA = """
CREATE TABLE IF NOT EXISTS wut_store (
    key        TEXT PRIMARY KEY,
    value      BYTEA,
    expires_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)"""


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "")


def data_dir() -> str:
    return os.environ.get("WUT_DATA", "data")


def out_dir() -> str:
    """Scratch folder for files being built (charts, .docx). On Vercel only /tmp is writable."""
    return os.environ.get("WUT_OUT") or ("/tmp/out" if os.environ.get("VERCEL") else "out")


def _check(key: str) -> str:
    if not _KEY.match(key) or ".." in key.split("/"):
        raise ValueError(f"Bad store key: {key!r}")
    return key


# ---------------- Postgres ----------------

def _connect():
    import psycopg
    conn = psycopg.connect(database_url(), autocommit=True, connect_timeout=10)
    conn.execute(SCHEMA)
    return conn


@contextmanager
def _db():
    """A live connection; reconnects once if the pooled one was closed by the server (Neon idles connections out)."""
    conn = getattr(_local, "conn", None)
    if conn is None or conn.closed:
        conn = _local.conn = _connect()
    try:
        yield conn
    except Exception as e:
        import psycopg
        if isinstance(e, psycopg.OperationalError):
            _local.conn = None
        raise


def _retry(fn):
    """Run fn(conn), retrying once on a dropped connection."""
    import psycopg
    for attempt in (1, 2):
        try:
            with _db() as conn:
                return fn(conn)
        except psycopg.OperationalError:
            if attempt == 2:
                raise


def _expiry(ttl_days: float | None):
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=ttl_days) if ttl_days else None


# ---------------- files ----------------

def _path(key: str) -> str:
    return os.path.join(data_dir(), *key.split("/"))


def _write_file(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)                      # atomic: a crash never leaves half a file


# ---------------- API ----------------

def get_bytes(key: str) -> bytes | None:
    _check(key)
    if database_url():
        row = _retry(lambda c: c.execute(
            "SELECT value FROM wut_store WHERE key = %s AND (expires_at IS NULL OR expires_at > now())", (key,)).fetchone())
        return bytes(row[0]) if row and row[0] is not None else None
    try:
        with open(_path(key), "rb") as f:
            return f.read()
    except (FileNotFoundError, IsADirectoryError):
        return None


def put_bytes(key: str, value: bytes, ttl_days: float | None = None) -> None:
    """Save value under key. ttl_days: drop it after that many days (report jobs and pictures)."""
    _check(key)
    if database_url():
        _retry(lambda c: c.execute(
            "INSERT INTO wut_store (key, value, expires_at, updated_at) VALUES (%s, %s, %s, now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, expires_at = EXCLUDED.expires_at, updated_at = now()",
            (key, value, _expiry(ttl_days))))
        return
    with _lock:
        _write_file(_path(key), value)


def get(key: str) -> str | None:
    data = get_bytes(key)
    return data.decode("utf-8") if data is not None else None


def put(key: str, value: str, ttl_days: float | None = None) -> None:
    put_bytes(key, value.encode("utf-8"), ttl_days)


def delete(key: str) -> None:
    _check(key)
    if database_url():
        _retry(lambda c: c.execute("DELETE FROM wut_store WHERE key = %s", (key,)))
        return
    with _lock:
        try:
            os.remove(_path(key))
        except FileNotFoundError:
            pass


def items(prefix: str) -> list[tuple[str, str]]:
    """Every (key, text) whose key starts with prefix + "/" — e.g. items("sessions")."""
    _check(prefix)
    if database_url():
        rows = _retry(lambda c: c.execute(
            "SELECT key, value FROM wut_store WHERE key LIKE %s AND value IS NOT NULL "
            "AND (expires_at IS NULL OR expires_at > now())",
            (prefix.replace("_", r"\_").replace("%", r"\%") + "/%",)).fetchall())
        return [(k, bytes(v).decode("utf-8")) for k, v in rows]
    folder, out = _path(prefix), []
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return []
    for name in names:
        if name.endswith(".tmp") or not os.path.isfile(os.path.join(folder, name)):
            continue
        text = get(f"{prefix}/{name}")
        if text is not None:
            out.append((f"{prefix}/{name}", text))
    return out


def update(key: str, fn, ttl_days: float | None = None):
    """Read-modify-write as one step, even with several servers: fn(old text or None) -> new text (None deletes).
    Returns what fn returned. Postgres locks the row for the transaction; files use a lock in this process."""
    _check(key)
    if database_url():
        def run(conn):
            with conn.transaction():
                conn.execute("INSERT INTO wut_store (key, value) VALUES (%s, NULL) ON CONFLICT (key) DO NOTHING", (key,))
                row = conn.execute("SELECT value, expires_at FROM wut_store WHERE key = %s FOR UPDATE", (key,)).fetchone()
                expired = row[1] is not None and row[1] <= dt.datetime.now(dt.timezone.utc)
                old = bytes(row[0]).decode("utf-8") if row[0] is not None and not expired else None
                new = fn(old)
                if new is None:
                    conn.execute("DELETE FROM wut_store WHERE key = %s", (key,))
                else:
                    conn.execute("UPDATE wut_store SET value = %s, expires_at = %s, updated_at = now() WHERE key = %s",
                                 (new.encode("utf-8"), _expiry(ttl_days), key))
                return new
        return _retry(run)
    with _lock:
        new = fn(get(key))
        if new is None:
            delete(key)
        else:
            put(key, new)
        return new


def sweep() -> None:
    """Remove expired rows (Postgres). Called now and then; files are left to the person's own clean-up."""
    if database_url():
        _retry(lambda c: c.execute("DELETE FROM wut_store WHERE expires_at IS NOT NULL AND expires_at <= now()"))


_last_sweep = [0.0]


def maybe_sweep() -> None:
    if time.time() - _last_sweep[0] > 3600:
        _last_sweep[0] = time.time()
        try:
            sweep()
        except Exception:
            pass
