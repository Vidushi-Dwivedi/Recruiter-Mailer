# recruiter-mailer

A small command-line tool that:

1. reads your recruiter list from a **Google Sheet** (the `Input` tab),
2. uses a **free** LLM + **live web search** to write a **personalized** email per
   recruiter — grounded in the company's *current* news, not stale guesses,
3. writes each email's **Subject** and **Body** back to the sheet (the `Generated`
   tab) where you review/edit and mark `Approved`,
4. **sends** the approved ones through your own Gmail with your **resume attached**,
   on a schedule, and
5. lets you **resend** any of them later.

No paid subscription required — free LLM API tier + free Gmail/Sheets API.

> Commands are written **for Windows** first, with **macOS/Linux** equivalents
> underneath. The Python is identical on all three.

---

## The data model (all in one Google Sheet)

One spreadsheet, two tabs:

- **`Input`** — *you* fill this in:
  `email · recruiter_name · company_name · role · notes · scheduled_time`
- **`Generated`** — *the tool* manages this: the Input columns **plus**
  `Subject · Body · Approved · Status · Sent At`

Rows are linked between tabs by **recruiter_name + email + company_name** (so one
company can have several recruiters). There are **no local CSV/draft files** — the
sheet is the single source of truth. (Your `data/profile.md` stays local; it's
your private background used to write the emails.)

## The flow

```
 generate ─► review in the sheet ─► send ─► resend (later)
  writes        edit Subject/Body,   sends      sends again
  Subject/Body  set Approved=yes     approved    on demand
  per recruiter                      + due rows
```

Nothing sends unless you set **`Approved=yes`** on that row.

---

## One-time setup

### 1. Install Python + dependencies
Install Python 3.10+ from <https://python.org> (tick *"Add python.exe to PATH"*).

**Windows (PowerShell), in the project folder:**
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
**macOS/Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Create your Google Sheet
1. Make a new, empty Google Sheet (in your own Drive — private is fine).
2. Copy its id from the URL — the part between `/d/` and `/edit`:
   `https://docs.google.com/spreadsheets/d/`**`THIS_PART`**`/edit`

### 3. Scaffold local files
```powershell
python rmail.py init
```
Creates `.env` and `data/profile.md` from samples (won't overwrite existing).

### 4. Configure `.env`
- `LLM_API_KEY` — get a free key at <https://z.ai> (default model GLM-4.7-Flash).
- `GSHEET_ID` — paste the id from step 2.
- `SENDER_NAME`, `SIGNATURE`, and `RESUME_PATH` (put your resume at `data/resume.pdf`).

### 5. Create the sheet tabs
```powershell
python rmail.py init
```
Run it again now that `GSHEET_ID` is set — it creates the `Input` and `Generated`
tabs with headers. (First call to Google opens a browser to authorize **Gmail +
Sheets**; the token is cached afterwards.)

### 6. Google API access (one-time, ~5 min)
1. <https://console.cloud.google.com> → create a project.
2. **APIs & Services → Library →** enable **Gmail API** *and* **Google Sheets API**.
3. **OAuth consent screen →** *External* → add **your own Gmail as a Test user**.
4. **Credentials → Create Credentials → OAuth client ID → Desktop app** → download.
5. Save it as `credentials/client_secret.json`.

### 7. Fill in your content
- `data/profile.md` — your skills, experience, quantified achievements. The bullet
  "snapshot" in each email is built from this. Vague profile → vague email.
- The **`Input` tab** of your sheet — one row per recruiter.

---

## Daily usage

```powershell
python rmail.py generate          # write Subject/Body for NEW Input rows
python rmail.py status            # see the Generated tab
#  → in the sheet: edit Subject/Body, set Approved=yes (+ scheduled_time if you want)
python rmail.py send --dry-run    # preview what would send now
python rmail.py send              # send approved + due rows (resume attached)

python rmail.py regenerate        # rewrite ALL emails (e.g. after editing your profile)
python rmail.py resend --email jane@acme.com   # send a past email again
```

- **`generate`** is incremental — it only writes rows that don't have a
  Subject/Body yet, so re-running is cheap.
- **`regenerate`** rewrites every row and resets their `Approved` to `no` (since
  the text changed, you re-review before it can send).
- **`scheduled_time`** is `YYYY-MM-DD HH:MM` (local), or `HH:MM` (today), or blank
  (send as soon as due).

## Resending

```powershell
python rmail.py resend --email jane@acme.com           # reuse the saved email
python rmail.py resend --company Acme                   # everyone at a company
python rmail.py resend --recruiter "Jane Doe"           # by recruiter name
python rmail.py resend --all                            # everyone in Input
python rmail.py resend --email jane@acme.com --regenerate     # fresh text first
python rmail.py resend --email jane@acme.com --at "2026-06-25 10:00"
python rmail.py resend --all --dry-run                  # preview
```

`resend` looks up who to contact in the `Input` tab, finds their `Subject`/`Body`
in the `Generated` tab, and sends again (ignoring the once-only guard — that's the
point). `--regenerate` rewrites the text first.

---

## Personalization & freshness (web research)

During `generate`/`regenerate` the tool runs a **live web search per company** and
feeds real, recent results to the model, which is told to use **only** those facts
for company claims (and to fall back to a general opening rather than invent
anything). Each email is structured: greeting → current company hook → one-line
intro (title/years/employer) → a 3-4 bullet snapshot → a closing on the roles you
want.

- Default: **DuckDuckGo** (`SEARCH_PROVIDER=duckduckgo`) — free, no key, can be flaky.
- Better: **Tavily** (`SEARCH_PROVIDER=tavily`) — reliable, dated; free ~1,000/mo.
  Set `TAVILY_API_KEY` and `pip install tavily-python`.
- Results are **cached** in `output/research_cache.json`, so `regenerate` reuses a
  company's search instead of re-hitting the API. Delete that file to force fresh
  research.

## Free-tier API limits — good to know

Each email = **1 LLM call + 1 web search**. So `regenerate` over N rows = N of each.

- **Daily caps aren't the problem** (z.ai ~1,000/day, Gemini ~1,500/day) — a
  job-search list of tens-to-hundreds is well under.
- **Per-minute rate is** — so the tool **paces** LLM calls via
  `LLM_MIN_SECONDS_BETWEEN_CALLS` (default 20s for z.ai's ~3/min). A big
  `regenerate` just runs slower. For faster runs use Gemini (set it to 6) or Groq (2).
- **Tavily** free tier is ~1,000 searches/**month** — the research cache keeps
  `regenerate` from burning through it. DuckDuckGo has no monthly cap.

---

## Scheduling the send (Google Apps Script — laptop can be OFF)

Gmail's API cannot use Gmail's native "Schedule send", so scheduling is done by a
small **Google Apps Script** bound to your sheet, running on **Google's servers**
via an **hourly trigger**. Your computer does not need to be on.

How it works: put a full **date + time** in each row's `scheduled_time`
(`YYYY-MM-DD HH:MM`). Every hour the script scans the `Generated` tab and sends
rows that are `Approved=yes`, not yet `SENT`, and whose time has passed — then
writes `Status`/`Sent At` back. A row timed `11:00` goes out on the run at the top
of the next hour (≈ hourly granularity, not to-the-second).

Setup (one time):
1. In your sheet: **Extensions → Apps Script**. Delete the sample code, paste in
   the contents of **`apps_script/Code.gs`** (ships in this project), and Save.
2. Edit its `CONFIG` block: `RESUME_FILE_ID` (your resume's Google Drive file id),
   `SENDER_NAME`, `SIGNATURE`.
3. In the Apps Script editor, pick **`installHourlyTrigger`** from the function
   dropdown and click **Run**. Authorize when prompted (Gmail send + Drive +
   Sheets). Done.

- Test immediately: run **`sendDueEmails`** manually — it sends anything already due.
- Stop scheduling: run **`removeTriggers`**.
- Your resume must be uploaded to Google Drive (the script attaches it by file id).

> The Python `send` command still works for **manual / immediate** sends from your
> machine (handy for testing), and respects the same `Approved`/`Status` columns,
> so the two never double-send. `resend` re-queues rows (clears `Status`) for the
> Apps Script to pick up on its next run.

<details>
<summary>Alternative: run Python <code>send</code> on a schedule instead (needs the machine awake)</summary>

Ready-made `run_send.bat` (Windows) and `run_send.sh` (macOS/Linux) ship in the
folder. Windows Task Scheduler:
```powershell
$action  = New-ScheduledTaskAction -Execute "C:\full\path\to\recruiter-mailer\run_send.bat"
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
           -RepetitionInterval (New-TimeSpan -Minutes 60)
Register-ScheduledTask -TaskName "recruiter-mailer-send" -Action $action -Trigger $trigger
```
cron: `0 * * * * /path/to/recruiter-mailer/run_send.sh`
This only fires while the machine is awake — which is exactly why the Apps Script
approach above is recommended.
</details>

---

## Safety & guardrails

- **Approval gate** — only `Approved=yes` rows send.
- **Send-once** — a `SENT` row never re-sends (use `resend` to override deliberately).
- **Daily cap + spacing/jitter** between sends.
- **Dry-run** — `send --dry-run` / `resend --dry-run`.
- **No fabrication** — the model uses only your profile + the web-search facts.
  Still: read every email in the sheet before approving.
- **Secrets stay local** — `.env`, `credentials/`, `output/` are gitignored.

## Commands

| Command | Does |
|---|---|
| `init` | scaffold `.env`/`profile.md`; create the `Input`+`Generated` tabs |
| `generate` | write Subject/Body for new Input rows (incremental) |
| `regenerate` | rewrite Subject/Body for all Input rows (resets Approved) |
| `status` | print the Generated tab |
| `send` | send approved + due rows (`--dry-run` to preview) |
| `resend` | send matching rows again (`--email/--company/--recruiter/--all`, `--regenerate`, `--at`, `--dry-run`) |

## Troubleshooting

- **`GSHEET_ID is not set`** — fill it in `.env`.
- **`LLM_API_KEY is not set`** — fill it in `.env`.
- **OAuth/browser fails** — your Gmail must be a *Test user* on the consent screen;
  `client_secret.json` must be a **Desktop app** credential; both **Gmail API** and
  **Sheets API** must be enabled.
- **Rate-limit / 429 errors** — raise `LLM_MIN_SECONDS_BETWEEN_CALLS`.
- **Emails feel generic** — ensure `ENABLE_WEB_RESEARCH=true` (try Tavily if DDG
  returns nothing), and enrich `data/profile.md` + each row's `notes`.
- **Nothing sends** — `python rmail.py status`: rows need `Approved=yes`, not
  already `SENT`, and `scheduled_time` due.
