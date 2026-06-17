"""Live web research about a company, so the email's opening hook is grounded in
*current* facts rather than the model's stale training data.

Two backends, selected by SEARCH_PROVIDER in .env:
  - "duckduckgo" (default): free, no API key. Uses the `ddgs` package.
  - "tavily": more reliable + dated results. Free tier, needs TAVILY_API_KEY.

Either way this returns a plain-text block of snippets that gets pasted into the
prompt. The model is instructed to use ONLY facts found here for company claims.
If research fails or finds nothing, we return "" and the email falls back to a
sincere-but-general opening (never a fabricated specific).
"""
from __future__ import annotations

from .config import Config


def research_company(cfg: Config, company: str, role: str) -> str:
    if not cfg.enable_web_research or not company.strip():
        return ""
    if cfg.search_provider.lower() == "tavily":
        return _tavily(cfg, company)
    return _duckduckgo(cfg, company)


def _duckduckgo(cfg: Config, company: str) -> str:
    try:
        try:
            from ddgs import DDGS  # current package name
        except ImportError:
            from duckduckgo_search import DDGS  # older name, fallback
    except ImportError:
        return ""  # library not installed; skip research silently

    n = cfg.research_results
    items: list[str] = []
    try:
        with DDGS() as ddgs:
            # News first — these carry dates, best for "current events".
            try:
                for r in ddgs.news(company, max_results=n):
                    date = r.get("date", "")
                    items.append(
                        f"- [{date}] {r.get('title','')} — {r.get('body','')} "
                        f"(source: {r.get('source','')})"
                    )
            except Exception:
                pass
            # General text — scale / product / customer facts.
            try:
                for r in ddgs.text(
                    f"{company} customers funding product scale", max_results=n
                ):
                    items.append(f"- {r.get('title','')} — {r.get('body','')}")
            except Exception:
                pass
    except Exception:
        return ""
    return "\n".join(items[: n * 2])


def _tavily(cfg: Config, company: str) -> str:
    if not cfg.tavily_api_key:
        return ""
    try:
        from tavily import TavilyClient
    except ImportError:
        return ""
    try:
        client = TavilyClient(api_key=cfg.tavily_api_key)
        resp = client.search(
            query=f"{company} recent news funding product launch customers",
            topic="news",
            max_results=cfg.research_results,
            days=180,
        )
    except Exception:
        return ""
    items = []
    for r in resp.get("results", []):
        date = r.get("published_date", "")
        prefix = f"[{date}] " if date else ""
        items.append(f"- {prefix}{r.get('title','')} — {r.get('content','')} "
                     f"({r.get('url','')})")
    return "\n".join(items)
