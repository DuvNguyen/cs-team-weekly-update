# Plan: host the weekly update tool on Vercel

Status: **implemented 2026-12-10 on branch `vercel-deploy`** (one Vercel project using Services instead of two projects). See HANDOVER.md, "Hosting on Vercel".

## Goal
Vi and Mimi open a web link and use the tool. A push to GitHub updates it. Nobody pulls code onto a laptop.

## Decisions so far
- Host on the agency's Vercel Pro plan.
- Sign in with Google using the `developers@` account, as today. Separate browser sessions.
- Anything extra must be free. (Our reading of "free solution outside": confirm.)

## Not doing
- No new features, no new sign-in method, no per-person accounts.
- Local running (`./dev.sh`) must keep working.

## Approach
| Need | Choice | Why |
|---|---|---|
| Data storage | One free Postgres database (Neon free tier), separate from SD Friday | One service. Supabase free is the alternative, but pauses idle projects |
| Chart and workload pictures | Stored in the same database | Small files, no second service. Delete after 30 days |
| Report generation | The browser asks for one client at a time | Replaces the background thread, no queue service |
| Layout | Two Vercel projects from this repo: Next.js (`web/`) and FastAPI (root). Next forwards `/api/*` using `WUT_API` | `next.config.ts` already supports this |

Alternatives considered: a server with a permanent disk (little rewriting, but not Vercel); Vercel's own storage and workflow add-ons (more moving parts, may cost extra).

Trade-off: during generation the tab must stay open. Reopening it continues from the next unfinished client.

## Steps
Each step keeps the tests passing and local mode working.

1. **Check limits first** (before writing code)
   - Python bundle size with matplotlib and the Google libraries against Vercel's function limit.
   - Function time limit on Pro against the slowest single client.
   - Response size limit against a Word file with every client.
   - Neon free tier limits.
   - If bundle size fails, stop and reconsider the host.
2. **Storage layer**: new `store.py` with get/put/delete. Postgres when `DATABASE_URL` is set, files otherwise.
3. **Move saved data onto it**: `sessions.py` (sessions, Google tokens), `voice_store.py`, `am_settings.py`, `seen_tabs.py`, client list and sheet/folder ids from `config.json` (`pipeline.py`). Encrypt Google tokens with a key held in an environment variable.
4. **Move report jobs onto it**: replace `JOBS`; save after every change and refuse stale writes, so two requests cannot overwrite each other.
5. **Generate per client**: replace the thread in `pipeline.start_job` with a prepare call (sheet, trends) and one call per client. Update `run.tsx`.
6. **Pictures and temporary files**: charts and workload pictures into the store; build `.docx` files in `/tmp`.
7. **Lock it down**: `WUT_ALLOWED_EMAILS` limits sign-in to `developers@`, and refuses everyone if unset when hosted. Turn off the Settings file import when hosted. Google client secret comes from an environment variable.
8. **Import script**: copy the current `config.json` and `data/` into the database once. Do not copy sessions.
9. **Deploy a preview**, then production.

## Needed from Vi
- Access to the agency's Vercel team, and who may connect the GitHub repo (it is under a personal account).
- A Neon account for the database.
- The web address to use.
- In Google Cloud: add `<address>/api/auth/callback` as a redirect URI; confirm the consent screen is not in "Testing".
- Environment values: `GEMINI_API_KEY`, `SDF_READONLY_DB_URL`, `WUT_PUBLIC_URL`.

## Done when
On the web address, signed in as `developers@`:
- Generate an SEO report, review it, refresh, download and upload it.
- Fill, download and upload an AM report.
- Redeploy: clients, writing styles and the open report are still there.
- Signing out in one browser leaves the other signed in.
- Any other Google account is refused.

## Before starting
The current uncommitted work (Drive upload, refresh recovery, logout fix) should be tried locally and committed.
