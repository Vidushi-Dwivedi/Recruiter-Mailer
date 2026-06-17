"""Google Sheets as the single data store — one spreadsheet, two tabs.

  Input tab     : email, recruiter_name, company_name, role, notes, scheduled_time
  Generated tab : the Input columns + Subject, Body, Approved, Status, Sent At

Rows are matched across tabs by the composite key recruiter_name+email+company_name
(trimmed, lower-cased), because one company can have multiple recruiters.

The client reads/writes whole tabs (read-modify-write). Volumes here are small
(tens to low-hundreds of rows), so this is simpler and safer than tracking cell
indices, and stays well within Sheets API quotas.
"""
from __future__ import annotations

from pathlib import Path

from googleapiclient.discovery import build

from .gauth import get_credentials

INPUT_HEADERS = ["email", "recruiter_name", "company_name", "role", "notes", "scheduled_time"]
GENERATED_HEADERS = INPUT_HEADERS + ["Subject", "Body", "Approved", "Status", "Sent At"]


def row_key(row: dict) -> str:
    """Composite identity: recruiter_name + email + company_name (normalized)."""
    parts = [
        (row.get("recruiter_name") or "").strip().lower(),
        (row.get("email") or "").strip().lower(),
        (row.get("company_name") or "").strip().lower(),
    ]
    return "|".join(parts)


def _quote_tab(tab: str) -> str:
    return "'" + tab.replace("'", "''") + "'"


class SheetsClient:
    def __init__(self, client_secret: Path, token: Path, scopes: list[str], sheet_id: str):
        creds = get_credentials(client_secret, token, scopes)
        self.service = build("sheets", "v4", credentials=creds)
        self.sheet_id = sheet_id

    # ----- tab/header management ------------------------------------------- #
    def _existing_tabs(self) -> set[str]:
        meta = self.service.spreadsheets().get(spreadsheetId=self.sheet_id).execute()
        return {s["properties"]["title"] for s in meta.get("sheets", [])}

    def ensure_tabs(self, input_tab: str, generated_tab: str) -> list[str]:
        """Create missing tabs and write header rows. Returns tabs that were created."""
        existing = self._existing_tabs()
        requests = []
        created = []
        for tab in (input_tab, generated_tab):
            if tab not in existing:
                requests.append({"addSheet": {"properties": {"title": tab}}})
                created.append(tab)
        if requests:
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=self.sheet_id, body={"requests": requests}
            ).execute()
        # Make sure each tab has its header row.
        self._ensure_header(input_tab, INPUT_HEADERS)
        self._ensure_header(generated_tab, GENERATED_HEADERS)
        return created

    def _values(self):
        return self.service.spreadsheets().values()

    def _ensure_header(self, tab: str, headers: list[str]) -> None:
        resp = self._values().get(
            spreadsheetId=self.sheet_id, range=f"{_quote_tab(tab)}!1:1"
        ).execute()
        if not resp.get("values"):
            self._values().update(
                spreadsheetId=self.sheet_id,
                range=f"{_quote_tab(tab)}!A1",
                valueInputOption="RAW",
                body={"values": [headers]},
            ).execute()

    # ----- read / write ---------------------------------------------------- #
    def read_dicts(self, tab: str) -> list[dict]:
        resp = self._values().get(
            spreadsheetId=self.sheet_id, range=f"{_quote_tab(tab)}!A1:Z100000"
        ).execute()
        rows = resp.get("values", [])
        if not rows:
            return []
        headers = rows[0]
        out = []
        for r in rows[1:]:
            rec = {headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))}
            if any((v or "").strip() for v in rec.values()):  # skip blank rows
                out.append(rec)
        return out

    def write_dicts(self, tab: str, headers: list[str], rows: list[dict]) -> None:
        """Replace the whole tab with header + rows."""
        body_rows = [[r.get(h, "") for h in headers] for r in rows]
        self._values().clear(
            spreadsheetId=self.sheet_id, range=_quote_tab(tab)
        ).execute()
        self._values().update(
            spreadsheetId=self.sheet_id,
            range=f"{_quote_tab(tab)}!A1",
            valueInputOption="RAW",
            body={"values": [headers] + body_rows},
        ).execute()
