"""
Shared pieces for the dashboard modules: the Reading expertise themes, keyword scoring,
a polite HTTP session, and the markdown digest used for the weekly GitHub issue.

Every module scores its items against the same themes in modules/expertise.yml, so a
theme edited there changes the matching on every tab at the next run.
"""
from __future__ import annotations

import html
import os
import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

MODULES = Path(__file__).resolve().parent
REPO = MODULES.parent
DATA = REPO / "data"

UA = os.environ.get(
    "SCRAPE_USER_AGENT",
    "UoR-PolicyInformationDashboard/0.2 (University of Reading; "
    "contact: a.j.charlton-perez@reading.ac.uk)",
)


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-GB"})
    return s


def get_json(s: requests.Session, url: str, delay: float, **params) -> dict:
    time.sleep(delay)
    r = s.get(url, params=params or None, timeout=60)
    r.raise_for_status()
    return r.json()


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def html_to_text(markup: str | None, limit: int = 8000) -> str:
    """Rough tag stripper: good enough for keyword matching and short summaries."""
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", markup or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return clean(html.unescape(text))[:limit]


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%d %B %Y")


# ---------------------------------------------------------------- matching
def load_expertise() -> dict:
    with open(MODULES / "expertise.yml") as f:
        return yaml.safe_load(f)


def compile_terms(terms: list[str]) -> list[tuple[str, re.Pattern]]:
    return [(t, re.compile(r"\b" + re.escape(t) + r"\b", re.I)) for t in terms]


def score(headline: str, body: str, org_text: str, cfg: dict) -> list[dict]:
    """
    Themes an item matches, best first.

    headline: short, high-signal text (title, organisation, department, sectors)
    body:     longer text (advert, scope, summary); each keyword counts up to 3 hits
    org_text: where a named organisation counts (title, organisation, body)
    """
    w = cfg.get("weights", {})
    w_head, w_body, w_org = w.get("headline", 3), w.get("body", 1), w.get("organisation", 5)
    hits = []
    for theme in cfg["themes"]:
        pts, matched = 0, set()
        for term, rx in compile_terms(theme.get("keywords", [])):
            if rx.search(headline):
                pts += w_head
                matched.add(term)
            elif rx.search(body):
                pts += w_body * min(len(rx.findall(body)), 3)
                matched.add(term)
        orgs = theme.get("organisations", []) + theme.get("committees", [])
        for term, rx in compile_terms(orgs):
            if rx.search(org_text):
                pts += w_org
                matched.add(term)
        if pts >= theme.get("threshold", cfg.get("threshold", 4)):
            hits.append({"theme": theme["name"], "score": pts, "matched": sorted(matched)})
    return sorted(hits, key=lambda h: -h["score"])


# ---------------------------------------------------------------- output
def render(items: list[dict], title: str, cfg: dict, line: Callable[[dict, dict], str]) -> str:
    """Markdown list of items grouped under their top two themes, with who to forward to."""
    by_theme: dict[str, list] = {}
    for it in items:
        for hit in it["matches"][:2]:
            by_theme.setdefault(hit["theme"], []).append((it, hit))
    if not by_theme:
        return f"## {title}\n\nNo matches.\n"
    contacts = {t["name"]: t.get("contacts", []) for t in cfg["themes"]}
    out = [f"## {title}\n"]
    for theme in sorted(by_theme):
        who = ", ".join(contacts.get(theme) or [])
        out.append(f"### {theme}" + (f"\nForward to: {who}" if who else "") + "\n")
        for it, hit in sorted(by_theme[theme], key=lambda x: -x[1]["score"]):
            out.append(line(it, hit))
        out.append("")
    return "\n".join(out)


def write_new_matches(out: Path, text: str | None) -> None:
    """data/<module>/new_matches.md feeds the weekly issue; absent means nothing new."""
    path = out / "new_matches.md"
    if text:
        path.write_text(text)
    elif path.exists():
        path.unlink()


def drop_old_closed(items: dict, days: int = 90) -> None:
    """Forget closed items first seen more than `days` ago, to keep state files small."""
    cutoff = datetime.now(timezone.utc).date().toordinal() - days
    for k in [k for k, it in items.items()
              if not it.get("open") and datetime.fromisoformat(it["first_seen"]).toordinal() < cutoff]:
        del items[k]
