#!/usr/bin/env bash
# ============================================================
#  recruiter-mailer scheduled sender (macOS/Linux cron)
#  Sends approved + due Gmail drafts, then appends to a log.
# ============================================================
cd "$(dirname "$0")" || exit 1
.venv/bin/python rmail.py send >> output/send.log 2>&1
