"""Command-line entry point.

Usage (from the project root):
    python rmail.py init           # create the Input + Generated tabs in your sheet
    python rmail.py generate       # write Subject/Body for new Input rows
    python rmail.py regenerate     # rewrite Subject/Body for ALL Input rows
    python rmail.py status         # show the Generated tab
    python rmail.py send            # send approved + due rows
    python rmail.py send --dry-run
    python rmail.py resend --email jane@acme.com [--regenerate] [--at "2026-06-25 10:00"]
"""
from __future__ import annotations

import argparse

from rich.console import Console

from .config import load_config
from . import pipeline

console = Console()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rmail", description="Personalized recruiter outreach via Gmail + Google Sheets."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create the Input + Generated tabs in your Google Sheet")
    sub.add_parser("generate", help="write Subject/Body for new Input rows (incremental)")
    sub.add_parser("regenerate", help="rewrite Subject/Body for ALL Input rows")
    sub.add_parser("status", help="show the Generated tab")

    p_send = sub.add_parser("send", help="send approved + due rows")
    p_send.add_argument("--dry-run", action="store_true", help="show what would send")

    p_resend = sub.add_parser("resend", help="send matching rows again")
    p_resend.add_argument("--email", default="", help="resend to this email")
    p_resend.add_argument("--company", default="", help="resend to this company")
    p_resend.add_argument("--recruiter", default="", help="resend to this recruiter name")
    p_resend.add_argument("--all", action="store_true", help="resend everyone in the Input tab")
    p_resend.add_argument(
        "--regenerate", action="store_true", help="rewrite the email first (fresh LLM + research)"
    )
    p_resend.add_argument("--at", default="", help="schedule 'YYYY-MM-DD HH:MM' (default: now)")

    args = parser.parse_args(argv)
    cfg = load_config()

    if args.command == "init":
        pipeline.cmd_init(cfg)
    elif args.command == "generate":
        pipeline.cmd_generate(cfg)
    elif args.command == "regenerate":
        pipeline.cmd_regenerate(cfg)
    elif args.command == "status":
        pipeline.cmd_status(cfg)
    elif args.command == "send":
        pipeline.cmd_send(cfg, dry_run=args.dry_run)
    elif args.command == "resend":
        pipeline.cmd_resend(
            cfg,
            email=args.email,
            company=args.company,
            recruiter=args.recruiter,
            all_=args.all,
            regenerate=args.regenerate,
            at=args.at,
        )
    return 0
