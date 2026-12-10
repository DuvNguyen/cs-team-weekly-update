# Vary the opening of each email

Status: approved 2026-12-10.

## Why
In one report, every client's email opens almost the same way ("It is a pleasure to connect with you again to share…").
Style rules saying "vary the opening" do not help: each email is written by Gemini in its own request and never sees the others.

## What
A **Vary the opening** toggle on each writing style (Voice rules page), off by default. When on, each email in a report opens
differently from the others already written in that report: roughly half different (other first words, other sentence
pattern), same tone. Off: unchanged behaviour.

## Approaches
- **Chosen: show Gemini the openings already used in this report**, and check the result; retry once if it is too close.
  Natural wording, no list to maintain, little extra cost.
- A list of opening lines the app hands out: more reliable, but fixed lines and something to maintain. Later, maybe.
- Generate all openings up front in one call: cannot use each client's numbers, which are not known yet.

## Design
- Style field `vary_opening: bool` (validated in `voice_store`, default false); toggle in `voice-manager.tsx`.
- The opening = first sentence of the first kept part after the greeting.
- `run_client` and `regenerate` collect the openings of the report's other generated clients and pass them to the prompt with
  an instruction to start differently (different first words and structure, do not copy phrasing).
- Too close = same first three words, or word overlap (Jaccard on lowercase words) of 0.5 or more with any of them.
  Then one more Gemini call with a stronger instruction; the second result is kept either way.
- Not in scope: across reports (a client's last opening), "most recent" or "usual" opening modes.

## Tests
Toggle saves and loads; the prompt carries the other openings only when on; a too-close opening triggers one retry; the
similarity check.
