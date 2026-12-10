# app_config.py — the app's config.json (clients, sheet and Drive ids, sender).
# On a laptop it is the file config.json (or WUT_CONFIG). When hosted (DATABASE_URL set) it lives in the store under
# the same name, imported once with import_local_data.py. Secrets never live in it when hosted: the Gemini key and the
# Google client secret come from environment variables.
import json
import os

import store

KEY = "config.json"


def hosted() -> bool:
    return bool(store.database_url())


def path() -> str:
    return os.environ.get("WUT_CONFIG", "config.json")


def read() -> dict:
    if hosted():
        text = store.get(KEY)
        if text is None:
            raise FileNotFoundError("No config in the database yet: run import_local_data.py once.")
        return json.loads(text)
    with open(path()) as f:
        return json.load(f)


def update(fn) -> dict:
    """Change the config in one step: fn(config) -> None, edits in place."""
    def apply(text):
        config = json.loads(text) if text else {}
        fn(config)
        return json.dumps(config, indent=2, ensure_ascii=False)

    if hosted():
        return json.loads(store.update(KEY, apply))
    with open(path()) as f:
        text = f.read()
    new = apply(text)
    with open(path(), "w") as f:
        f.write(new)
    return json.loads(new)


def client_secret() -> dict | None:
    """The Google OAuth client (app identity): GOOGLE_CLIENT_SECRET_JSON when hosted, else the file config points to."""
    raw = os.environ.get("GOOGLE_CLIENT_SECRET_JSON", "")
    if raw:
        return json.loads(raw)
    try:
        with open(read().get("client_secret_path", "client_secret.json")) as f:
            return json.load(f)
    except (OSError, ValueError, KeyError):
        return None
