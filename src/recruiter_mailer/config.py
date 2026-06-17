"""Configuration loading. Reads .env from the project root.

All recruiter data lives in one Google Sheet (two tabs). The only local files are
.env, credentials/, data/profile.md, and an output/ folder for logs + a research
cache.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .gauth import GMAIL_SCOPE, SHEETS_SCOPE

# Project root = two levels up from this file (src/recruiter_mailer/config.py)
ROOT = Path(__file__).resolve().parents[2]

load_dotenv(ROOT / ".env")


def _resolve(value: str) -> Path:
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p


@dataclass
class Config:
    # LLM
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_min_seconds_between_calls: float
    # Identity
    sender_name: str
    resume_path: Path
    signature: str
    # Content
    email_tone: str
    email_max_words: int
    # Web research
    enable_web_research: bool
    search_provider: str
    tavily_api_key: str
    research_results: int
    # Google auth
    gmail_client_secret: Path
    gmail_token: Path
    # Google Sheet (one spreadsheet, two tabs)
    gsheet_id: str
    input_tab: str
    generated_tab: str
    # Sending
    daily_send_cap: int
    min_seconds_between_sends: int
    send_jitter_seconds: int
    default_scheduled_time: str
    # Paths
    root: Path
    data_dir: Path
    output_dir: Path
    profile_path: Path
    research_cache_path: Path


def load_config() -> Config:
    data_dir = ROOT / "data"
    output_dir = ROOT / "output"
    return Config(
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.z.ai/api/paas/v4").strip(),
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_model=os.getenv("LLM_MODEL", "glm-4.7-flash").strip(),
        llm_min_seconds_between_calls=float(os.getenv("LLM_MIN_SECONDS_BETWEEN_CALLS", "20")),
        sender_name=os.getenv("SENDER_NAME", "").strip(),
        resume_path=_resolve(os.getenv("RESUME_PATH", "data/resume.pdf")),
        signature=os.getenv("SIGNATURE", "").replace("\\n", "\n"),
        email_tone=os.getenv("EMAIL_TONE", "warm, concise, professional").strip(),
        email_max_words=int(os.getenv("EMAIL_MAX_WORDS", "230")),
        enable_web_research=os.getenv("ENABLE_WEB_RESEARCH", "true").strip().lower()
        in ("true", "1", "yes"),
        search_provider=os.getenv("SEARCH_PROVIDER", "duckduckgo").strip(),
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        research_results=int(os.getenv("RESEARCH_RESULTS", "5")),
        gmail_client_secret=_resolve(
            os.getenv("GMAIL_CLIENT_SECRET", "credentials/client_secret.json")
        ),
        gmail_token=_resolve(os.getenv("GMAIL_TOKEN", "credentials/token.json")),
        gsheet_id=os.getenv("GSHEET_ID", "").strip(),
        input_tab=os.getenv("GSHEET_INPUT_TAB", "Input").strip(),
        generated_tab=os.getenv("GSHEET_GENERATED_TAB", "Generated").strip(),
        daily_send_cap=int(os.getenv("DAILY_SEND_CAP", "25")),
        min_seconds_between_sends=int(os.getenv("MIN_SECONDS_BETWEEN_SENDS", "45")),
        send_jitter_seconds=int(os.getenv("SEND_JITTER_SECONDS", "30")),
        default_scheduled_time=os.getenv("DEFAULT_SCHEDULED_TIME", "").strip(),
        root=ROOT,
        data_dir=data_dir,
        output_dir=output_dir,
        profile_path=data_dir / "profile.md",
        research_cache_path=output_dir / "research_cache.json",
    )


# Gmail (send) + Sheets (read/write) — the tool needs both.
GOOGLE_SCOPES = [GMAIL_SCOPE, SHEETS_SCOPE]
