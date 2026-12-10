# Vary the Opening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A per-style "Vary the opening" toggle; when on, each email in a report opens differently from the others already written.

**Architecture:** New `openings.py` (pure: extract opening, similarity, prompt note). `pipeline` passes the report's other openings
into the prompt and retries once if the result is too close. Toggle stored on the style (`vary_opening`) and shown in Voice rules.

**Tech Stack:** Python 3.12 / FastAPI / pytest; Next.js (React, TypeScript).

**Spec:** `docs/superpowers/specs/2026-12-10-vary-opening-design.md`

## Global Constraints
- Off by default; with it off, prompts and output are exactly as today.
- Too close = same first three words (lowercase, letters/digits only) OR word Jaccard >= 0.5 with any other opening.
- At most one retry; the retry's result is kept either way.
- Demo mode (`WUT_DEMO=1`) makes no Gemini calls and is unaffected.

## Review Focus
- A report where the other clients failed or are still pending: only generated (`status == "ok"`) clients count; none → no note.
- The client being regenerated must not be compared with its own old opening.
- An opening part the user deleted or edited: use kept parts' current text.
- Very short openings (1–2 words): three-word rule uses what is there; must not crash.
- Old saved styles without the field load as off.

---

### Task 1: `openings.py`

**Files:** Create `openings.py`; Test `tests/test_openings.py`

**Interfaces — Produces:**
- `first_sentence(text: str) -> str` — up to and including the first `.`, `!` or `?` followed by space/end; whole text if none; whitespace collapsed.
- `of_sections(sections: list[dict]) -> str` — first sentence of the first section with non-empty text.
- `of_client(c: dict) -> str` — first sentence of the first kept (`email_parts.kept`) part of kind `section`; `""` if none.
- `too_close(opening: str, others: list[str]) -> bool`
- `note(others: list[str], strong: bool = False) -> str` — prompt text listing the others in quotes, asking for different first words and sentence pattern, same tone; `strong` adds "Your last try was too close; start with a completely different word."

- [ ] Step 1: tests — `first_sentence("It is a pleasure. More.") == "It is a pleasure."`; `too_close("It is a pleasure to share our update.", ["It is a pleasure to connect again."])` is True (same first 3 words); `too_close("Great news on traffic this period.", ["It is a pleasure to connect again."])` is False; Jaccard case True with different first words but ≥0.5 overlap; `too_close("Hi", ["Hi"])` True and no crash; `too_close("x", [])` False; `of_client` skips a deleted section and returns `""` with no sections; `note` contains each other opening.
- [ ] Step 2: run `.venv/bin/python -m pytest tests/test_openings.py -q` → FAIL (module missing).
- [ ] Step 3: implement.
- [ ] Step 4: same command → PASS.

### Task 2: style toggle

**Files:** Modify `voice_store.py` (`_check_style`), `web/app/lib/api.ts` (`Style` type), `web/app/components/report/voice-manager.tsx`; Test `tests/test_voice_structure.py`

**Interfaces — Produces:** style dict key `vary_opening: bool` (default False).

- [ ] Step 1: test `test_vary_opening_saves_and_defaults_off` — save a style with `vary_opening: True`, load → True; a style without it → False.
- [ ] Step 2: run → FAIL. Step 3: `_check_style` sets `out["vary_opening"] = bool(s.get("vary_opening", False))`. Step 4: PASS.
- [ ] Step 5: `Style` gets `vary_opening?: boolean`; voice-manager shows a `Checkbox` "Vary the opening" with one line of help ("Each email in a report starts differently from the others.") near the style's top fields. `npx tsc --noEmit` clean.

### Task 3: use it when generating

**Files:** Modify `pipeline.py` (`generate_client`, `run_client`, `regenerate_client`/`regenerate`); Test `tests/test_jobs.py`

**Interfaces — Consumes:** Task 1 functions, Task 2 key. **Produces:** `_write(gemini, prompt, structured, others) -> str` — calls `_generate`; when `others` non-empty adds `openings.note(others)`, and if `openings.too_close(openings.of_sections(email_parts.from_generation(...)), others)` calls once more with `note(others, strong=True)`.

- [ ] Step 1: tests (monkeypatch `pipeline._generate` with a fake returning queued texts, call `pipeline._write` directly): note appears in prompt only with others; too-close first answer → exactly 2 calls and second kept; fine first answer → 1 call; empty others → prompt unchanged.
- [ ] Step 2: test `_other_openings(job, name)` returns openings of `ok` clients except `name`.
- [ ] Step 3: run → FAIL. Step 4: implement; `generate_client` and `regenerate_client` use `_write` with `others = _other_openings(job, name)` only when the style has `vary_opening`. Step 5: full suite PASS.

### Task 4: ship
- [ ] `gitnexus detect-changes`, full tests, commit, fast-forward/push `main`, `vercel deploy --prod`.
