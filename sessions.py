# sessions.py — 30-day login sessions and per-user Google tokens, kept in the store (./data on a laptop, Postgres when hosted).
#
# A session is a random 256-bit id. The browser holds the id in an HttpOnly cookie; we store only its
# SHA-256 hash, so a leaked store cannot be replayed as a cookie. Google tokens are encrypted when
# WUT_TOKEN_KEY is set (required when hosted).
import hashlib, json, os, secrets, time

import store

DATA_DIR = os.environ.get("WUT_DATA", "data")       # kept for older callers; the store reads WUT_DATA itself
SESSION_DAYS = 30
SESSION_SECONDS = SESSION_DAYS * 24 * 3600


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _key(sid: str) -> str:
    return f"sessions/{_hash(sid)}.json"


def create(user: dict) -> str:
    """Start a session for user {email, name, picture}; returns the raw id for the cookie."""
    sid = secrets.token_urlsafe(32)
    store.put(_key(sid), json.dumps({**user, "expires": time.time() + SESSION_SECONDS}), ttl_days=SESSION_DAYS)
    store.maybe_sweep()
    return sid


def _read(text: str | None) -> dict | None:
    try:
        s = json.loads(text) if text else None
    except ValueError:
        return None
    return s if isinstance(s, dict) and s.get("expires", 0) > time.time() else None


def get(sid: str | None) -> dict | None:
    if not sid:
        return None
    return _read(store.get(_key(sid)))


def delete(sid: str | None) -> None:
    if sid:
        store.delete(_key(sid))


def signed_in(email: str) -> bool:
    """Is any unexpired session left for this account?"""
    return any((s := _read(text)) and s.get("email") == email for _, text in store.items("sessions"))


# ---- the user's Google tokens (access + refresh), one entry per account ----

def _token_key(email: str) -> str:
    return f"tokens/{_hash(email.lower())[:24]}.json"


def _fernet():
    key = os.environ.get("WUT_TOKEN_KEY", "")
    if not key:
        if os.environ.get("VERCEL"):
            raise RuntimeError("WUT_TOKEN_KEY is not set: Google tokens cannot be stored safely.")
        return None
    from cryptography.fernet import Fernet
    return Fernet(key.encode())


def save_token(email: str, creds_json: str) -> None:
    f = _fernet()
    store.put(_token_key(email), f.encrypt(creds_json.encode()).decode() if f else creds_json)


def load_token(email: str) -> dict | None:
    text = store.get(_token_key(email))
    if not text:
        return None
    f = _fernet()
    if f and not text.lstrip().startswith("{"):
        from cryptography.fernet import InvalidToken
        try:
            text = f.decrypt(text.encode()).decode()
        except InvalidToken:
            return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def delete_token(email: str) -> None:
    store.delete(_token_key(email))
