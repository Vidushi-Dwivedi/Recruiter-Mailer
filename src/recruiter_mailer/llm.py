"""Email generation via any OpenAI-compatible chat-completions endpoint."""
from __future__ import annotations

import json

from openai import OpenAI

from .config import Config
from .templates import SYSTEM_PROMPT, build_user_prompt


def make_client(cfg: Config) -> OpenAI:
    if not cfg.llm_api_key:
        raise RuntimeError(
            "LLM_API_KEY is not set. Add it to your .env file "
            "(see .env.example for provider options)."
        )
    return OpenAI(base_url=cfg.llm_base_url, api_key=cfg.llm_api_key)


def generate_email(
    cfg: Config,
    client: OpenAI,
    *,
    profile: str,
    recruiter_name: str,
    company_name: str,
    role: str,
    notes: str,
    company_context: str = "",
) -> tuple[str, str]:
    """Return (subject, body) for one recipient."""
    user_prompt = build_user_prompt(
        profile=profile,
        sender_name=cfg.sender_name,
        recruiter_name=recruiter_name,
        company_name=company_name,
        role=role,
        notes=notes,
        company_context=company_context,
        tone=cfg.email_tone,
        max_words=cfg.email_max_words,
    )
    resp = client.chat.completions.create(
        model=cfg.llm_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.7,
    )
    content = (resp.choices[0].message.content or "").strip()
    return _parse_subject_body(content)


def _parse_subject_body(content: str) -> tuple[str, str]:
    """Parse the model's JSON output, tolerating code fences and stray text."""
    text = content.strip()
    if text.startswith("```"):
        # strip a leading ```json / ``` fence and the trailing fence
        text = text.split("```", 2)[1] if text.count("```") >= 2 else text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError(f"Could not parse model output as JSON:\n{content}")
        data = json.loads(text[start : end + 1])
    subject = str(data.get("subject", "")).strip()
    body = str(data.get("body", "")).strip()
    if not subject or not body:
        raise ValueError(f"Model output missing subject/body:\n{content}")
    return subject, body
