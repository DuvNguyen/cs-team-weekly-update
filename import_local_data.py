# import_local_data.py — copy this laptop's saved data into the hosted database, once.
#
#   DATABASE_URL=postgres://... .venv/bin/python import_local_data.py [--force]
#
# Copies config.json (without secrets), data/voice.json, data/am_settings.json and data/seen_tabs.json.
# Never copies sessions or Google tokens: everyone signs in again on the hosted app.
# Refuses to overwrite something already in the database unless --force is given.
import json
import os
import sys

import store

SECRET_KEYS = ("gemini_api_key", "client_secret_path")
DATA_FILES = ("voice.json", "am_settings.json", "seen_tabs.json")


def main(force: bool) -> int:
    if not store.database_url():
        print("Set DATABASE_URL to the hosted database first.")
        return 1
    local_data = os.environ.get("WUT_LOCAL_DATA", "data")
    items = {}
    with open(os.environ.get("WUT_CONFIG", "config.json")) as f:
        config = json.load(f)
    items["config.json"] = json.dumps({k: v for k, v in config.items() if k not in SECRET_KEYS}, indent=2, ensure_ascii=False)
    for name in DATA_FILES:
        path = os.path.join(local_data, name)
        if os.path.isfile(path):
            with open(path) as f:
                text = f.read()
            json.loads(text)                                  # only valid JSON goes in
            items[name] = text
    for key, text in items.items():
        if store.get(key) is not None and not force:
            print(f"skip   {key} (already in the database; --force to overwrite)")
            continue
        store.put(key, text)
        print(f"copied {key}")
    return 0


if __name__ == "__main__":
    sys.exit(main("--force" in sys.argv[1:]))
