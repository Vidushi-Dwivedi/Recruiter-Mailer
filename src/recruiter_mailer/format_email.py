"""Convert the light markdown stored in the sheet's Body cell into HTML for sending.

Supported: **bold**, __bold__, *italic*, _italic_, [text](url), bare URLs,
and bullet lines starting with "- ", "* ", or "• ". Everything else is plain text
with line breaks preserved. Kept deliberately small and email-client-safe (inline
tags + <br>), and mirrored 1:1 in apps_script/Code.gs so both senders match.
"""
from __future__ import annotations

import html
import re


def markdown_to_html(text: str) -> str:
    t = html.escape(text or "", quote=False)
    # [text](url) links first, before bare-URL linkifying
    t = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r'<a href="\2">\1</a>', t)
    # bold
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", t)
    # italic (single * or _, not part of a ** pair)
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", t)
    t = re.sub(r"(?<!_)_([^_\n]+)_(?!_)", r"<em>\1</em>", t)
    # bare URLs -> links (skip ones already inside an href="..." or >text</a>)
    t = re.sub(r'(?<!["=>])(https?://[^\s<]+)', r'<a href="\1">\1</a>', t)
    # bullets + line breaks
    lines = []
    for ln in t.split("\n"):
        s = ln.lstrip()
        if s[:2] in ("- ", "* ") or s.startswith("• "):
            lines.append("&bull; " + s[2:])
        else:
            lines.append(ln)
    body = "<br>".join(lines)
    return (
        '<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5;">'
        f"{body}</div>"
    )
