# Handover — Weekly Update Tool

Last updated: 2026-12-18. Keep this file current: add a line to the **Log** when work lands, and update **In progress** / **Next**.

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
| 2026-12-04 | Upload to Drive (`drive_upload.py`, SEO and AM reports), keep the open report after a refresh, shared-account sign-out fix, Vercel plan. Committed 2026-12-10 (`4b7cd47`). |
| 2026-12-10 | GitNexus installed (global `gitnexus` 1.6.12) and repo indexed (1,549 symbols, 130 flows). It generated `CLAUDE.md`, `AGENTS.md` and `.claude/skills/`. `.gitnexus/` is excluded through `.git/info/exclude`. |
| 2026-12-10 | **Vercel hosting** (branch `vercel-deploy`), see below. Next.js 16.4.2 → 16.4.6 (security fixes; 16.4.2 refused to build). Tests: 241 passed. |
| 2026-12-18 | Add client from the Clients page: website picked from the signed-in account's Search Console, name checked against the newest SEO tab. New `POST /api/clients` and `GET /api/clients/options`; saving the page no longer drops clients added elsewhere or settings such as `sheet_key`. Deployed (`59511ac`); GitHub is now connected to Vercel, so a push to `main` deploys. |
| 2026-12-18 | Fixed sheet tab order: tabs dated more than 60 days ahead count as last year's (June tabs topped the list in December). `fd64214`, deployed. Consolidocs added on the hosted app. |
| 2026-12-18 | Phone layout: two-row header, smaller padding and stat tiles, compact download bar; checked at 360, 390, 768 and 1280 px. Installable as an app (`web/app/manifest.ts`, icons in `web/public/icons/`), no service worker or offline use. |

## Hosting on Vercel (2026-12-10)

- **Where**: Vercel team SaigonDigital (`sd-develop`), project `weekly-update-tool`, region Singapore (`sin1`). URL: https://weekly-update-tool.vercel.app. Deployed from this machine with the Vercel CLI (`vercel deploy --prod`); GitHub is not connected yet.
- **One project, two services** (Vercel Services, Beta), set in `vercel.json`: `web/` (Next.js) and the repo root (FastAPI `server:app`). `/api/*` goes to Python, everything else to Next.
- **Database**: Neon Postgres, free plan, `weekly-update-tool-db`, added through the Vercel Marketplace. Vercel sets `DATABASE_URL`. Separate from SD Friday.
- **`store.py`**: everything the app saves goes into one table `wut_store` (key → bytes) when `DATABASE_URL` is set, otherwise into files under `data/` as before. Used by sessions, Google tokens (encrypted with `WUT_TOKEN_KEY`), writing styles, AM settings, seen tabs, `config.json` (`app_config.py`), report jobs, charts and AM workload pictures. Jobs and pictures expire after 30 days.
- **Report generation**: no background thread any more. `POST /api/jobs` reads the sheet, then the browser calls `POST /api/jobs/{id}/clients/{name}/generate` for each client in turn (loop in `app-shell.tsx`). It resumes after a refresh; a client stuck "running" for over 5.5 minutes is run again; two tabs get a 409 instead of doubling up. The tab must stay open while generating.
- **Locked down when hosted**: sign-in only for `WUT_ALLOWED_EMAILS` (`developers@saigon.digital`); with no allow-list nobody can sign in. The Settings dialog cannot write files. Secrets come from env vars.
- **`.vercelignore`** keeps `config.json`, `client_secret.json`, `token.json`, `.env*` and `data/` from ever being uploaded.
- **Env vars on Vercel**: `DATABASE_URL` (Neon), `WUT_ALLOWED_EMAILS`, `WUT_PUBLIC_URL`; secrets set with `./vercel-secrets.sh <web-client.json>`: `GEMINI_API_KEY`, `SDF_READONLY_DB_URL`, `GOOGLE_CLIENT_SECRET_JSON`, `WUT_TOKEN_KEY`.
- **Data**: `import_local_data.py` copied `config.json` (without secrets), `voice.json` and `seen_tabs.json` into Neon. Sessions and tokens were not copied.
- **Local running is unchanged**: `./dev.sh`, files in `data/`. Old local sessions are gone after this change (sign in again once).
- **Checked**: full report flow on Postgres through the Next proxy, a backend restart with an empty scratch folder (job, edits, chart and Word export all survived), and the live URL (pages, API, 401 when signed out).

## Next

- **Google Cloud (Vi)**: create an OAuth client of type **Web application** (the current one is a desktop client), redirect URI `https://weekly-update-tool.vercel.app/api/auth/callback`, download its JSON. Check the consent screen is "In production", or add `developers@saigon.digital` as a test user.
- Run `./vercel-secrets.sh <that file>`, then `vercel deploy --prod`. Then test: sign in, SEO report, AM report, Drive upload.
- Review and merge `vercel-deploy` into `main`; connect GitHub to the Vercel project later for push-to-deploy.
- AM report on Vercel needs SD Friday (Supabase) to accept connections from Vercel. Check once secrets are in.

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
