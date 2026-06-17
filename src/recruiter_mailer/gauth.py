"""Shared Google OAuth credentials for both Gmail and Sheets.

One token file is used for all Google APIs. The set of scopes is decided by the
caller (Gmail always; Sheets only when a shared sheet is configured), and the
SAME scope list is passed to every client so the token doesn't thrash between
consent prompts.

If you enable the shared sheet *after* first authorizing Gmail, the saved token
won't have the Sheets scope — `has_scopes` catches that and re-runs consent
automatically (you'll see one more browser prompt).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"


def get_credentials(client_secret: Path, token: Path, scopes: list[str]) -> Credentials:
    creds: Optional[Credentials] = None
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), scopes)
    # Force re-consent if the saved token is missing any scope we now need.
    if creds and not creds.has_scopes(scopes):
        creds = None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:  # noqa: BLE001 — fall through to full re-auth
                creds = None
        if not creds or not creds.valid:
            if not client_secret.exists():
                raise FileNotFoundError(
                    f"Google OAuth client secret not found at {client_secret}. "
                    "See the README 'Gmail setup' section."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), scopes)
            creds = flow.run_local_server(port=0)
        token.parent.mkdir(parents=True, exist_ok=True)
        token.write_text(creds.to_json())
    return creds
