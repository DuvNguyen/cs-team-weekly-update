# seen_tabs.py — remembers which SEO-sheet tabs the person has already looked at, so Setup can tag a new one "New".
# The first time a sheet is listed every tab counts as seen (nothing is new yet). A tab that shows up later stays new
# until it is picked once. Saved in the store as seen_tabs.json, one list per sheet id.
import json

import store

KEY = "seen_tabs.json"
MAX_TAB = 200


def _parse(text: str | None) -> dict:
    try:
        data = json.loads(text or "")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def new_tabs(sheet_id: str, tabs: list[str]) -> list[str]:
    """The tabs that were not in the sheet the last time it was listed and have not been picked since."""
    data = _parse(store.get(KEY))
    if isinstance(data.get(sheet_id), list):
        seen = set(data[sheet_id])
        return [t for t in tabs if t not in seen]

    def baseline(text):                                       # first look at this sheet: every tab counts as seen
        d = _parse(text)
        if not isinstance(d.get(sheet_id), list):
            d[sheet_id] = list(tabs)
        return _dump(d)

    store.update(KEY, baseline)
    return []


def mark_seen(sheet_id: str, tab: str) -> None:
    if not isinstance(tab, str) or not tab.strip() or len(tab) > MAX_TAB:
        return

    def add(text):
        d = _parse(text)
        seen = d.setdefault(sheet_id, [])
        if not isinstance(seen, list):
            seen = d[sheet_id] = []
        if tab not in seen:
            seen.append(tab)
        return _dump(d)

    store.update(KEY, add)
