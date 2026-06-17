"""Orchestration — all data lives in the Google Sheet (two tabs).

Generated-tab lifecycle per row:
    (generate/regenerate)  Subject+Body written, Approved="no", Status=""
    (you, in the sheet)    edit text, set Approved="yes"
    (send)                 Status="SENT", Sent At set
    (resend)               re-sends using current Subject+Body
"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime
from typing import Optional

from rich.console import Console
from rich.table import Table

from .config import Config, GOOGLE_SCOPES
from .gmail_client import GmailClient
from .llm import generate_email, make_client
from .research import research_company
from .sheets_client import (
    GENERATED_HEADERS,
    INPUT_HEADERS,
    SheetsClient,
    row_key,
)

console = Console()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d%H:%M",
"%Y-%m-%d%H:%M:%S", "%Y-%m-%d", "%H:%M", "%Y/%m/%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _sheets(cfg: Config) -> SheetsClient:
    if not cfg.gsheet_id:
        raise RuntimeError(
            "GSHEET_ID is not set in .env. Create a Google Sheet, copy its id from "
            "the URL (between /d/ and /edit), and put it in .env."
        )
    return SheetsClient(cfg.gmail_client_secret, cfg.gmail_token, GOOGLE_SCOPES, cfg.gsheet_id)


def parse_when(value: str, default_hhmm: str) -> Optional[datetime]:
    value = (value or "").strip()
    if not value:
        if not default_hhmm:
            return None
        value = default_hhmm
    for fmt in TIME_FORMATS:
        try:
            dt = datetime.strptime(value, fmt)
            if fmt == "%H:%M":
                now = datetime.now()
                dt = dt.replace(year=now.year, month=now.month, day=now.day)
            return dt
        except ValueError:
            continue
    raise ValueError(
        f"Could not parse scheduled_time '{value}'. Use 'YYYY-MM-DD HH:MM' or 'HH:MM' or blank."
    )


def _is_yes(value: str) -> bool:
    return (value or "").strip().lower() in ("yes", "y", "true", "1")


def _load_research_cache(cfg: Config) -> dict:
    if cfg.research_cache_path.exists():
        try:
            return json.loads(cfg.research_cache_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _save_research_cache(cfg: Config, cache: dict) -> None:
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    cfg.research_cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")


def _research_cached(cfg: Config, cache: dict, company: str, role: str) -> str:
    """Look up company research in the cache; fetch + store on a miss.

    Delete output/research_cache.json to force fresh research everywhere.
    """
    if not cfg.enable_web_research or not company.strip():
        return ""
    key = company.strip().lower()
    if key in cache:
        return cache[key]
    try:
        text = research_company(cfg, company, role)
    except Exception:  # noqa: BLE001
        text = ""
    cache[key] = text
    return text


def _make_email(cfg: Config, client, profile: str, cache: dict, row: dict, idx: int) -> tuple[str, str]:
    """Run research (cached) + LLM for one row, with simple pacing + retry."""
    company = (row.get("company_name") or "").strip()
    if idx > 0 and cfg.llm_min_seconds_between_calls > 0:
        time.sleep(cfg.llm_min_seconds_between_calls)
    context = _research_cached(cfg, cache, company, (row.get("role") or "").strip())
    last_err = None
    for attempt in range(3):
        try:
            return generate_email(
                cfg,
                client,
                profile=profile,
                recruiter_name=(row.get("recruiter_name") or "there").strip(),
                company_name=company,
                role=(row.get("role") or "").strip(),
                notes=(row.get("notes") or "").strip(),
                company_context=context,
            )
        except Exception as exc:  # noqa: BLE001 — retry transient/rate-limit errors
            last_err = exc
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"LLM failed after retries: {last_err}")


def _new_generated_row(input_row: dict, subject: str, body: str, prior: Optional[dict]) -> dict:
    rec = {h: (input_row.get(h, "") or "") for h in INPUT_HEADERS}
    rec["Subject"] = subject
    rec["Body"] = body
    rec["Approved"] = "no"  # always require review of fresh text
    rec["Status"] = (prior or {}).get("Status", "")
    rec["Sent At"] = (prior or {}).get("Sent At", "")
    return rec


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
def cmd_init(cfg: Config) -> None:
    # Scaffold local files from samples (never overwrite existing).
    import shutil

    for src, dst in [
        (cfg.root / ".env.example", cfg.root / ".env"),
        (cfg.data_dir / "profile.sample.md", cfg.profile_path),
    ]:
        if dst.exists():
            console.print(f"[dim]exists, leaving as-is:[/dim] {dst.name}")
        elif src.exists():
            shutil.copy(src, dst)
            console.print(f"[green]created:[/green] {dst.name}")
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    (cfg.gmail_client_secret.parent).mkdir(parents=True, exist_ok=True)

    if not cfg.gsheet_id:
        console.print(
            "\n[yellow]Next:[/yellow] set [bold]GSHEET_ID[/bold] in .env (create an empty Google "
            "Sheet, copy the id from its URL between /d/ and /edit), then run init again to "
            "create the tabs."
        )
        return
    try:
        created = _sheets(cfg).ensure_tabs(cfg.input_tab, cfg.generated_tab)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Could not set up the sheet:[/red] {exc}")
        return
    if created:
        console.print(f"[green]Created tab(s):[/green] {', '.join(created)}")
    console.print(
        f"Sheet ready. Tabs: [bold]{cfg.input_tab}[/bold] (you fill) and "
        f"[bold]{cfg.generated_tab}[/bold] (tool writes Subject/Body).\n"
        f"Next: fill the [bold]{cfg.input_tab}[/bold] tab, set up data/profile.md, "
        f"then run [bold]python rmail.py generate[/bold]."
    )


def _generate(cfg: Config, only_missing: bool) -> None:
    """Shared engine for generate (only_missing=True) and regenerate (False)."""
    if not cfg.profile_path.exists():
        console.print(
            f"[red]No profile at {cfg.profile_path}.[/red] "
            "Copy data/profile.sample.md to data/profile.md and fill it in."
        )
        return
    sheets = _sheets(cfg)
    sheets.ensure_tabs(cfg.input_tab, cfg.generated_tab)
    input_rows = sheets.read_dicts(cfg.input_tab)
    if not input_rows:
        console.print(f"[yellow]The '{cfg.input_tab}' tab is empty.[/yellow]")
        return

    generated = sheets.read_dicts(cfg.generated_tab)
    by_key = {row_key(r): r for r in generated}
    profile = cfg.profile_path.read_text(encoding="utf-8")
    cache = _load_research_cache(cfg)
    client = make_client(cfg)

    todo = []
    for r in input_rows:
        k = row_key(r)
        prior = by_key.get(k)
        if only_missing and prior and (prior.get("Subject") or prior.get("Body")):
            continue  # incremental: skip rows that already have content
        todo.append((k, r, prior))

    if not todo:
        console.print("[green]Nothing to generate — every Input row already has content.[/green]")
        return

    action = "Generating" if only_missing else "Regenerating"
    console.print(f"{action} {len(todo)} email(s)...")
    done = 0
    for i, (k, r, prior) in enumerate(todo):
        company = (r.get("company_name") or r.get("email") or "?").strip()
        console.print(f"  [{i+1}/{len(todo)}] {company} ...")
        try:
            subject, body = _make_email(cfg, client, profile, cache, r, i)
        except Exception as exc:  # noqa: BLE001
            console.print(f"    [red]skipped:[/red] {exc}")
            continue
        by_key[k] = _new_generated_row(r, subject, body, prior)
        done += 1
        _save_research_cache(cfg, cache)  # persist research as we go

    sheets.write_dicts(cfg.generated_tab, GENERATED_HEADERS, list(by_key.values()))
    _save_research_cache(cfg, cache)
    console.print(
        f"\n[green]Wrote {done} email(s) to the '{cfg.generated_tab}' tab.[/green] "
        "Review the Subject/Body there and set [bold]Approved=yes[/bold] on the ones to send."
    )


def cmd_generate(cfg: Config) -> None:
    _generate(cfg, only_missing=True)


def cmd_regenerate(cfg: Config) -> None:
    _generate(cfg, only_missing=False)


def cmd_send(cfg: Config, dry_run: bool = False) -> None:
    sheets = _sheets(cfg)
    rows = sheets.read_dicts(cfg.generated_tab)
    if not rows:
        console.print(f"[yellow]The '{cfg.generated_tab}' tab is empty. Run generate first.[/yellow]")
        return

    today = datetime.now().date().isoformat()
    sent_today = sum(
        1 for r in rows if r.get("Status") == "SENT" and (r.get("Sent At") or "").startswith(today)
    )
    remaining = max(0, cfg.daily_send_cap - sent_today)
    now = datetime.now()

    due = []
    for r in rows:
        if not _is_yes(r.get("Approved", "")) or r.get("Status") == "SENT":
            continue
        if not EMAIL_RE.match((r.get("email") or "").strip()):
            r["Status"], r["Sent At"] = "FAILED: bad email", ""
            continue
        when = parse_when(r.get("scheduled_time", ""), cfg.default_scheduled_time)
        if when is None or when <= now:
            due.append((when or now, r))
    due.sort(key=lambda t: t[0])

    if not due:
        console.print("[dim]Nothing approved + due to send right now.[/dim]")
        return

    console.print(
        f"{len(due)} due. Daily cap {cfg.daily_send_cap}, sent today {sent_today}, "
        f"can send {remaining} more."
    )
    gmail = None if dry_run else GmailClient(cfg.gmail_client_secret, cfg.gmail_token, GOOGLE_SCOPES)
    count = 0
    for _, r in due:
        if count >= remaining:
            console.print("[yellow]Daily cap reached — stopping.[/yellow]")
            break
        company = (r.get("company_name") or r.get("email")).strip()
        if dry_run:
            console.print(f"[blue]DRY-RUN would send[/blue] -> {company} ({r['email']})")
            count += 1
            continue
        if not _send_one(cfg, gmail, r):
            continue
        count += 1
        console.print(f"[green]sent[/green] -> {company} ({r['email']})")
        sheets.write_dicts(cfg.generated_tab, GENERATED_HEADERS, rows)  # persist each send
        if count < remaining:
            time.sleep(cfg.min_seconds_between_sends + random.uniform(0, cfg.send_jitter_seconds))

    if not dry_run:
        sheets.write_dicts(cfg.generated_tab, GENERATED_HEADERS, rows)
    console.print(f"\n[green]Done. {count} {'would send' if dry_run else 'sent'}.[/green]")


def _send_one(cfg: Config, gmail: GmailClient, r: dict) -> bool:
    subject = (r.get("Subject") or "").strip()
    body = (r.get("Body") or "").strip()
    if not subject or not body:
        r["Status"] = "FAILED: empty subject/body"
        return False
    if cfg.signature:
        body = f"{body}\n\n{cfg.signature}"
    try:
        gmail.send(r["email"].strip(), subject, body, cfg.resume_path)
        r["Status"] = "SENT"
        r["Sent At"] = datetime.now().isoformat(timespec="seconds")
        return True
    except Exception as exc:  # noqa: BLE001
        r["Status"] = f"FAILED: {exc}"
        return False


def cmd_resend(
    cfg: Config,
    email: str = "",
    company: str = "",
    recruiter: str = "",
    all_: bool = False,
    regenerate: bool = False,
    at: str = "",
) -> None:
    """Re-queue rows so the scheduled sender (Apps Script trigger, or `send`)
    dispatches them again. Clears Status; reuses the saved Subject/Body unless
    --regenerate rewrites them.
    """
    if not (all_ or email or company or recruiter):
        console.print(
            "[red]Specify what to resend:[/red] --email, --company, --recruiter, or --all."
        )
        return
    sheets = _sheets(cfg)
    input_rows = sheets.read_dicts(cfg.input_tab)
    gen_by_key = {row_key(r): r for r in sheets.read_dicts(cfg.generated_tab)}

    def matches(r: dict) -> bool:
        if all_:
            return True
        if email and (r.get("email") or "").strip().lower() == email.strip().lower():
            return True
        if company and (r.get("company_name") or "").strip().lower() == company.strip().lower():
            return True
        if recruiter and (r.get("recruiter_name") or "").strip().lower() == recruiter.strip().lower():
            return True
        return False

    targets = [r for r in input_rows if matches(r)]
    if not targets:
        console.print("[yellow]No matching rows in the Input tab.[/yellow]")
        return

    profile = cfg.profile_path.read_text(encoding="utf-8") if regenerate else ""
    client = make_client(cfg) if regenerate else None
    cache = _load_research_cache(cfg) if regenerate else {}

    requeued = 0
    needs_review = 0
    for i, inp in enumerate(targets):
        k = row_key(inp)
        gen = gen_by_key.get(k)
        name = (inp.get("company_name") or inp.get("email")).strip()

        if regenerate:
            try:
                subject, body = _make_email(cfg, client, profile, cache, inp, i)
                gen = _new_generated_row(inp, subject, body, gen)  # Approved reset to "no"
                gen_by_key[k] = gen
                needs_review += 1
            except Exception as exc:  # noqa: BLE001
                console.print(f"  [red]regenerate failed[/red] -> {inp.get('email')}: {exc}")
                continue

        if not gen or not (gen.get("Subject") or "").strip() or not (gen.get("Body") or "").strip():
            console.print(
                f"  [yellow]skip[/yellow] {name}: no generated email yet "
                "(run generate, or use --regenerate)."
            )
            continue

        gen["Status"] = ""
        gen["Sent At"] = ""
        gen["scheduled_time"] = at.strip()  # blank = due now / next trigger
        if not regenerate:
            gen["Approved"] = "yes"  # text was already reviewed; keep it sendable
        requeued += 1
        console.print(f"[green]re-queued[/green] -> {name} ({inp.get('email')})")

    if regenerate:
        _save_research_cache(cfg, cache)
    sheets.write_dicts(cfg.generated_tab, GENERATED_HEADERS, list(gen_by_key.values()))
    msg = (
        f"\n[green]Re-queued {requeued} row(s).[/green] They'll be sent by the next scheduled "
        "run (Apps Script), or run [bold]python rmail.py send[/bold] to send now."
    )
    if needs_review:
        msg += (
            f"\n[yellow]{needs_review} were regenerated and set Approved=no[/yellow] — "
            "re-approve them in the sheet before they can send."
        )
    console.print(msg)


def cmd_status(cfg: Config) -> None:
    rows = _sheets(cfg).read_dicts(cfg.generated_tab)
    if not rows:
        console.print(f"[yellow]The '{cfg.generated_tab}' tab is empty. Run generate first.[/yellow]")
        return
    table = Table(title="recruiter-mailer (Generated tab)")
    for col in ("company", "recruiter", "email", "approved", "status", "sent at"):
        table.add_column(col, overflow="fold")
    for r in rows:
        status = r.get("Status", "")
        color = "green" if status == "SENT" else ("red" if status.startswith("FAILED") else "white")
        table.add_row(
            r.get("company_name", ""),
            r.get("recruiter_name", ""),
            r.get("email", ""),
            "[green]yes[/green]" if _is_yes(r.get("Approved", "")) else "no",
            f"[{color}]{status or '-'}[/{color}]",
            r.get("Sent At", ""),
        )
    console.print(table)
