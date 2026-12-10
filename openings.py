# openings.py — keep the emails in one report from all opening the same way ("Vary the opening" on a writing style).
# Each email is written by Gemini on its own, so it cannot see the others: the app shows it the openings already
# used and checks the result. "Too close" = same first three words, or half or more of the words shared.
import re

import email_parts

_SENTENCE = re.compile(r"^(.+?[.!?])(\s|$)", re.S)
_WORD = re.compile(r"[a-z0-9']+")


def first_sentence(text: str) -> str:
    text = " ".join((text or "").split())
    m = _SENTENCE.match(text)
    return m.group(1) if m else text


def of_sections(sections: list[dict]) -> str:
    """The opening of freshly generated sections: the first sentence of the first non-empty one."""
    return next((first_sentence(s["text"]) for s in sections if (s.get("text") or "").strip()), "")


def of_client(c: dict) -> str:
    """The opening of a client's email as it stands: the first sentence of its first kept section."""
    return next((first_sentence(p["text"]) for p in email_parts.kept(c.get("parts") or [])
                 if p["kind"] == "section" and (p.get("text") or "").strip()), "")


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def too_close(opening: str, others: list[str]) -> bool:
    words = _words(opening)
    if not words:
        return False
    for other in others:
        theirs = _words(other)
        if not theirs:
            continue
        if words[:3] == theirs[:3]:
            return True
        a, b = set(words), set(theirs)
        if len(a & b) / len(a | b) >= 0.5:
            return True
    return False


def note(others: list[str], strong: bool = False) -> str:
    listed = "\n".join(f'- "{o}"' for o in others)
    text = ("\n\nOther emails in this same report already open like this:\n" + listed +
            "\nOpen this email differently: use other first words and a different sentence pattern, and do not copy "
            "their phrasing. Keep the same warm tone.")
    if strong:
        text += " Your last try was too close to these; start with a completely different word and idea."
    return text
