"""Thin Gmail wrapper: OAuth + send a message directly (with attachment).

We send directly (no intermediate Gmail draft) because the review now happens in
the Google Sheet. The gmail.compose scope covers sending. A copy still lands in
your Gmail Sent folder.
"""
from __future__ import annotations

import base64
import mimetypes
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

from googleapiclient.discovery import build

from .format_email import markdown_to_html
from .gauth import get_credentials


class GmailClient:
    def __init__(self, client_secret: Path, token: Path, scopes: list[str]):
        creds = get_credentials(client_secret, token, scopes)
        self.service = build("gmail", "v1", credentials=creds)

    def _build_raw(self, to: str, subject: str, body: str, attachment: Optional[Path]) -> dict:
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        # Plain-text fallback (the markdown itself is readable) + HTML alternative.
        msg.set_content(body)
        msg.add_alternative(markdown_to_html(body), subtype="html")
        if attachment is not None:
            if not attachment.exists():
                raise FileNotFoundError(f"Resume/attachment not found: {attachment}")
            ctype, _ = mimetypes.guess_type(str(attachment))
            maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
            msg.add_attachment(
                attachment.read_bytes(),
                maintype=maintype,
                subtype=subtype,
                filename=attachment.name,
            )
        return {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}

    def send(self, to: str, subject: str, body: str, attachment: Optional[Path] = None) -> str:
        """Send an email immediately. Returns the sent message id."""
        message = self._build_raw(to, subject, body, attachment)
        sent = self.service.users().messages().send(userId="me", body=message).execute()
        return sent["id"]
