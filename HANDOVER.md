# Handover — Weekly Update Tool

Last updated: 2026-12-10. Keep this file current: add a line to the **Log** when work lands, and update **In progress** / **Next**.

Detailed per-function reference: `docs/function.md`. Plans and specs: `docs/superpowers/`.

## What the tool does

Saigon Digital's internal web app (Next.js UI in `web/` + FastAPI backend at the repo root) for two recurring reports.

**1. Bi-weekly SEO client report**
- Sign in with Google (OAuth + PKCE, 30-day sessions, optional domain allow-list).
- **Setup**: pick the period (defaults to the latest day Search Console has data), the SEO sheet tab (newest first, new tabs tagged "New"), a writing style and the clients.
- **Generate**: a background job per client pulls Search Console numbers, draws a chart, reads the SEO team's sheet notes and "SEO Trends/News" cell, and asks Gemini to write the email.
- **Review**: each email is split into parts with source tags. You can confirm, edit, delete, reorder, flag or "Confirm all", regenerate with a prompt or another style, and retry a client.
- **Output**: a Word file (one page per client with chart and links), downloaded or uploaded to the shared Google Drive folder. A Google Doc publish route also exists, but the UI no longer uses it.
- **Clients page**: greeting name per client ("Hi Ben,"), category tags.
- **Voice rules**: several writing styles. You can draft one from a pasted email with Gemini.

**2. Account Manager end-of-week report**
- Reads SD Friday **read-only** (`SDF_READONLY_DB_URL`, role `wut_readonly`).
- Builds per-person workload pictures (This week / Next week), client bullets, blockers and status groups.
- Form with "Fill from SD Friday", then exports a styled `.docx` from `am_template.json` (unfilled prompts are highlighted) or uploads it to Drive.

**Other**: `WUT_DEMO=1` runs the whole flow on fake data. Mac installer/launcher/uninstaller `.command` files. `./dev.sh` runs both dev servers with auto-reload. The original command-line tool (`run.py`, `weekly-report.command`) still works (see the end of this file).

## Log (what we have done)

| Date | Work |
|---|---|
| 2026-10-21 | First commit (files date from 2026-10-05): command-line bi-weekly report (Search Console → chart → Gemini → Google Doc). |
| 2026-10-21 | Next.js UI + FastAPI backend, Google sign-in, writing styles, Settings dialog (import client secret and `.env`), Mac installer/launcher/uninstaller, SEO notes cleaning, how-to PDF. |
| 2026-10-21 | Account Manager report: SD Friday client, workload maths and pictures, bullets/blockers, styled docx, API and page. |
| 2026-10-22 | Review email part by part with source tags, Confirm all, reorder parts, SEO Trends/News part (only if confirmed), Clients page with greeting names, sheet tab ordering and "New" tags, bold headings in Word/Doc. |
| 2026-10-23 | Category tag picker on Clients page; friendlier wording for SEO notes/trends; Copy sheet link button; trends column fix. |
| 2026-11-05 | Lam Thuy Khanh added to the SEO roster; hydration warning fix; `dev.sh`. |
| 2026-12-04 | **Uncommitted** (see In progress): Upload to Drive, keep the report open after a refresh, shared-account sign-out fix, Vercel plan. |
| 2026-12-10 | GitNexus installed (global `gitnexus` 1.6.12) and repo indexed (1,549 symbols, 130 flows). It generated `CLAUDE.md`, `AGENTS.md` and `.claude/skills/`. `.gitnexus/` is excluded through `.git/info/exclude`. Test suite: 221 passed. |

## In progress (uncommitted on `main` as of 2026-12-10)

- **Upload to Drive** (`drive_upload.py`, new): saves a report into a dated folder (Vietnam time) inside the report folder (`report_drive_folder_id` in `config.json` overrides the default). It re-uploads over the same file using an `appProperties` tag.
  - SEO: `POST /api/jobs/{id}/upload`, one file per period plus client set.
  - AM: `POST /api/am-report/upload`, one file per week.
  - UI buttons added in `report-screen.tsx`/`run.tsx` and `am-report.tsx`.
- **Report survives a refresh**: `app-shell.tsx` keeps the job id in `localStorage` and reloads it. If the server restarted (404), it shows a "generate it again" notice. `email-parts.tsx` warns before leaving with unsaved edits.
- **Shared Google account**: on sign-out, the Google token is kept while another session for the same email is still active (`sessions.signed_in`, `auth_web.logout`). Tests: `tests/test_sessions.py`.
- Tests updated: `test_am_web.py`, `test_review_parts_api.py`.

## Next

- Commit the work above once reviewed.
- **Vercel hosting**: `docs/superpowers/plans/2026-12-04-vercel-deployment.md` (draft, waiting for approval; planned for the week of 7 Dec). Key points: Neon Postgres for storage, generate one client per request, lock sign-in to `developers@`. Needs Vercel team access, a Neon account, a domain and a Google OAuth redirect URI.
- Jobs live in memory (`JOBS`), so a server restart loses open reports. The Vercel plan fixes this.

## GitNexus

- Re-index after changes: `gitnexus analyze` (or `node .gitnexus/run.cjs analyze`) from the repo root.
- The `gitnexus` MCP server in `~/.claude.json` still points to `/projects/digital-timesheet/node_modules/.bin/gitnexus`, which is missing, so it fails to connect. Point it at the global binary (`gitnexus mcp`) and restart Claude Code.

---

# Legacy: Bi-weekly SEO Report (command-line tool) — how to run it

## Every 2 weeks

1. **Unzip** the folder somewhere easy to find. **Avoid Desktop, Documents and Downloads** — macOS protects those folders and can block the tool there. Your Home folder is a safe spot.
2. **Open the folder.**
3. **Set the current SEO tab** in `config.json` (see the next section).
4. **Double-click `weekly-report.command`.**
5. A black Terminal window opens and shows progress, client by client.
   **Just wait** — it takes a few minutes for all the clients.
6. When it finishes, it prints a **Google Doc link** and opens the report in your browser.
   That Doc is your bi-weekly report.

That's it.

## Setting the current SEO tab

The SEO sheet has a new tab every 2 weeks. Tell the report which one to read:

1. In the folder, **double-click `config.json`** → open it with **TextEdit**.
2. Near the top, find this line:

   `"seo_sheet_tab": "20/7-24/7",`

3. Change the dates to **the current tab name**, typed exactly as it appears on the sheet's tab (e.g. `27/7-31/7`). **Keep the quotes and the comma.**
4. **Save** (⌘S) and close.

If you skip this or the name doesn't match a tab, the report still builds — it just won't include the SEO team's notes that time.

## The very first time only

- **Right-click `weekly-report.command` → Open** (instead of double-clicking), then click **Open** in the pop-up. macOS only asks this once; after that you can double-click normally.
- The first run spends **1–2 extra minutes** installing what it needs. This happens only once. Later runs are quicker.

## Good to know

- The window shows a line per client, like `[ 3/30] Acuro … ✓ 984 clicks, 88,284 impressions`. A `⚠ skipped` line just means one client had no data this period — the rest still run.
- The report covers the **last 14 days, ending 2 days ago** (Google Search Console data is ~2 days behind), compared with the 14 days before that.
- When it's done it says **"All done — press any key to close this window."**

## If something looks wrong

- It says **"Python 3 isn't installed"** → click **Install** on the macOS pop-up, wait for it to finish, then double-click again.
- **Library install failed** → check your internet connection and double-click again.
- It says **"macOS is blocking this tool from reading its own folder"** (or shows `Operation not permitted`) → the folder is in a place macOS protects (Desktop, Documents, Downloads). Fix it one of two ways:
  - **Move the folder** somewhere else — your Home folder is fine — then double-click again. Nothing else changes.
  - Or grant Terminal access once: **System Settings → Privacy & Security → Full Disk Access → turn on "Terminal"**, then quit and reopen Terminal.
- Anything else → send a screenshot of the Terminal window to **Tri Dev**.
