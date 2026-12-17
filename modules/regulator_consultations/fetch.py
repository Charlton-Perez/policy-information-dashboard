#!/usr/bin/env python3
"""
Consultations from UK regulators that publish on their own websites, not GOV.UK:
Ofgem, Ofcom, the FCA and the Bank of England (including the PRA).

None of them has a consultations API or feed that lists open consultations and their
closing dates. So, for each regulator:

  1. read its XML sitemap(s), which robots.txt allows, and keep URLs that look like
     consultations and changed recently (lastmod within WINDOW_DAYS);
  2. fetch each candidate page once, and read the title, summary and closing date;
  3. keep it as open while the closing date has not passed.

Writes:
  data/regulator_consultations/consultations.json - every page checked (state; the site reads open ones)
  data/regulator_consultations/digest.md          - new matches + all open matches, by theme
  data/regulator_consultations/new_matches.md     - new matches only, for the weekly issue (absent if none)

Run from the repo root:  python -m modules.regulator_consultations.fetch [--dry-run]

Ofwat is not included: its website refuses scripted requests (HTTP 403), and this
dashboard doesn't work around blocks.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

from modules.common import (DATA, clean, drop_old_closed, load_expertise, now_iso, render,
                            score, session, stamp, today, write_new_matches)

OUT = DATA / "regulator_consultations"
STATE = OUT / "consultations.json"
DELAY = float(os.environ.get("SCRAPE_DELAY", "3"))  # seconds between requests to one site
WINDOW_DAYS = 180       # only consider pages changed this recently
MAX_NEW_PER_SOURCE = 200  # cap detail fetches per regulator per run; the rest wait a week
SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"

S = session()


@dataclass
class Source:
    key: str
    name: str
    sitemaps: list[str]                 # sitemap or sitemap-index URLs
    url_pattern: str                    # regex a candidate URL must match
    sitemap_filter: str = ""            # for an index: only follow child sitemaps matching this
    skip_pattern: str = ""              # regex for URLs to ignore
    extra: dict = field(default_factory=dict)


YEAR = date.today().year
RECENT_YY = f"({str(YEAR)[2:]}|{str(YEAR - 1)[2:]})"
RECENT_YYYY = f"({YEAR}|{YEAR - 1})"

SOURCES = [
    Source("ofgem", "Ofgem", ["https://www.ofgem.gov.uk/sitemap.xml"],
           r"^https://www\.ofgem\.gov\.uk/(consultation|call-for-input)/[^/?#]+$"),
    Source("ofcom", "Ofcom", ["https://www.ofcom.org.uk/sitemap.xml"],
           r"^https://www\.ofcom\.org\.uk/[^?#]*consultation[^?#]*$",
           sitemap_filter=r"/en/", skip_pattern=r"\.pdf$|/siteassets/|/cy/"),
    Source("fca", "Financial Conduct Authority", ["https://www.fca.org.uk/sitemap-main.xml"],
           rf"^https://www\.fca\.org\.uk/publications/(consultation-papers/cp{RECENT_YY}-|"
           rf"discussion-papers/dp{RECENT_YY}-|calls-for-input/)[^?#]+$"),
    Source("boe", "Bank of England", ["https://www.bankofengland.co.uk/_api/sitemap/getsitemap"],
           rf"^https://www\.bankofengland\.co\.uk/[^?#]*/{RECENT_YYYY}/[^?#]*"
           r"(consultation-paper|discussion-paper|call-for-input|consultation)[^?#]*$",
           skip_pattern=r"/events/|/news/|/speech/|response|policy-statement"),
]

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE_TEXT = rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS})\s+(20\d\d)"
DATE_NUM = r"(\d{1,2})/(\d{1,2})/(20\d\d)"
LABELLED = re.compile(
    r"(Closing date|Consultation closes|Consultation closed|Deadline for (?:responses|comments)|"
    r"Response deadline|Closes|Closed)\s*:?\s*\|?\s*(?:on\s+)?(?:\w+day,?\s+)?"
    rf"(?:{DATE_TEXT}|{DATE_NUM})", re.I)
INVITES_BY = re.compile(
    rf"(?:responses?|comments?|views)\b[^.|]{{0,120}}?\bby\s+(?:\d{{1,2}}(?:am|pm|:\d\d)?\s*(?:on\s+)?)?"
    rf"(?:\w+day,?\s+)?{DATE_TEXT}", re.I)
CLOSES_ON = re.compile(
    r"(?:will close|closes|is open until|will be open until|open until|runs until)\s+(?:on\s+)?"
    rf"(?:\w+day,?\s+)?{DATE_TEXT}", re.I)
STATUS = re.compile(r"Status\s*:?\s*\|?\s*(Open|Closed)\b", re.I)


# ---------------------------------------------------------------- fetching
_last: dict[str, float] = {}


def get(url: str) -> requests.Response:
    """GET with a per-site delay, so each regulator sees at most one request every DELAY seconds."""
    host = url.split("/")[2]
    wait = _last.get(host, 0) + DELAY - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    for attempt in (1, 2):  # one retry after a pause: these sites sometimes drop a connection
        try:
            r = S.get(url, timeout=90)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
            time.sleep(30)
        finally:
            _last[host] = time.monotonic()


def sitemap_urls(src: Source) -> list[tuple[str, str]]:
    """(url, lastmod) pairs from a source's sitemaps, following sitemap indexes one level down."""
    out, todo, seen = [], list(src.sitemaps), set()
    while todo:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        root = ET.fromstring(get(sm).content)
        if root.tag == SM + "sitemapindex":
            for loc in root.iter(SM + "loc"):
                u = (loc.text or "").strip()
                if not src.sitemap_filter or re.search(src.sitemap_filter, u):
                    todo.append(u)
            continue
        for url in root.iter(SM + "url"):
            loc, mod = url.find(SM + "loc"), url.find(SM + "lastmod")
            out.append(((loc.text or "").strip(), (mod.text or "").strip() if mod is not None else ""))
    return out


def candidates(src: Source, pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    since = (date.today() - timedelta(days=WINDOW_DAYS)).isoformat()
    keep = {}
    for u, mod in pairs:
        if re.search(src.url_pattern, u) and not (src.skip_pattern and re.search(src.skip_pattern, u, re.I)):
            if not mod or mod[:10] >= since:
                keep[u] = mod[:10]
    return sorted(keep.items(), key=lambda x: x[1], reverse=True)


# ---------------------------------------------------------------- parsing
def to_iso(groups: tuple) -> str | None:
    d, mon, y, nd, nm, ny = (list(groups) + [None] * 6)[:6]
    try:
        if d:
            return datetime.strptime(f"{d} {mon} {y}", "%d %B %Y").date().isoformat()
        if nd:
            return date(int(ny), int(nm), int(nd)).isoformat()  # UK order: dd/mm/yyyy
    except ValueError:
        return None
    return None


def parse_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.select("header, footer, nav, script, style, noscript"):
        el.decompose()
    h1 = soup.select_one("h1")
    meta = (soup.find("meta", attrs={"name": "description"})
            or soup.find("meta", attrs={"property": "og:description"}))
    main = soup.select_one("main") or soup
    text = clean(main.get_text(" | ", strip=True))

    closing = None
    if m := LABELLED.search(text):
        closing = to_iso(m.groups()[1:])
    elif m := CLOSES_ON.search(text.replace(" | ", " ")):
        closing = to_iso(m.groups())
    elif m := INVITES_BY.search(text.replace(" | ", " ")):
        closing = to_iso(m.groups())
    status = (m.group(1).capitalize() if (m := STATUS.search(text)) else None)
    if not status and re.search(r"(This consultation has (now )?closed|Consultation closed)", text, re.I):
        status = "Closed"
    body = clean(" ".join(p.get_text(" ", strip=True) for p in main.select("p")))[:6000]
    return {
        "title": clean(h1.get_text(" ")) if h1 else None,
        "summary": clean(meta.get("content")) if meta else "",
        "body": body,
        "deadline_iso": closing,
        "status": status,
    }


def is_open(c: dict) -> bool:
    if c.get("status") == "Closed":
        return False
    if c.get("deadline_iso"):
        return c["deadline_iso"] >= today()
    return c.get("status") == "Open"  # open with no date we could read: keep, flagged on the page


def score_item(c: dict, cfg: dict) -> list[dict]:
    headline = f"{c.get('title') or ''} {c.get('regulator') or ''}"
    body = f"{c.get('summary') or ''} {c.get('body') or ''}"
    return score(headline, body, f"{headline} {body}", cfg)


# ---------------------------------------------------------------- output
def line(c: dict, hit: dict) -> str:
    bits = [f"**[{c['title']}]({c['url']})**", c["regulator"]]
    if c.get("deadline_iso"):
        bits.append(f"Closes: {c['deadline_iso']}")
    bits.append(f"_Matched: {', '.join(hit['matched'])} (score {hit['score']})_")
    return "- " + "  \n  ".join(bits)


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    cfg = load_expertise()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"consultations": {}, "sources": {}}
    known = state["consultations"]
    new_ids = []

    for src in SOURCES:
        try:
            cands = candidates(src, sitemap_urls(src))
        except (requests.RequestException, ET.ParseError) as e:
            print(f"{src.name}: sitemap failed: {e}", file=sys.stderr)
            prev = state["sources"].get(src.key, {})
            state["sources"][src.key] = {"name": src.name, "ok": False, "error": str(e)[:200],
                                         "checked": now_iso(), "last_ok": prev.get("last_ok")}
            continue
        # new pages, plus pages where we found neither a date nor a status (re-read each week,
        # so a parser fix or an edited page is picked up)
        todo = [(u, mod) for u, mod in cands
                if u not in known or not (known[u].get("deadline_iso") or known[u].get("status"))
                ][:MAX_NEW_PER_SOURCE]
        print(f"{src.name}: {len(cands)} candidate pages, {len(todo)} to check", file=sys.stderr)
        if dry:
            for u, mod in todo[:5]:
                print(f"   {mod} {u}", file=sys.stderr)
            continue
        fetched = 0
        for u, mod in todo:
            try:
                page = parse_page(get(u).text)
            except requests.RequestException as e:
                print(f"   {u} failed: {e}", file=sys.stderr)
                continue
            fetched += 1
            seen_before = known.get(u, {}).get("first_seen")
            known[u] = {"id": u, "url": u, "regulator": src.name, "source": src.key,
                        "lastmod": mod, "first_seen": seen_before or today(), **page}
            if is_open(known[u]) and not seen_before:
                new_ids.append(u)
        state["sources"][src.key] = {"name": src.name, "ok": True, "candidates": len(cands),
                                     "fetched": fetched, "checked": now_iso(), "last_ok": now_iso()}

    if dry:
        return 0

    for c in known.values():
        c["open"] = is_open(c)
        c["matches"] = score_item(c, cfg) if c["open"] else []
    # keep closed pages long enough that the sitemap window doesn't make us fetch them again
    drop_old_closed(known, days=WINDOW_DAYS + 30)

    state["updated"] = now_iso()
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    open_items = [c for c in known.values() if c["open"]]
    new_matches = [known[i] for i in new_ids if known[i]["matches"]]
    open_matches = [c for c in open_items if c["matches"]]
    write_new_matches(OUT, new_matches and render(new_matches, "Regulator consultations", cfg, line))
    (OUT / "digest.md").write_text(
        f"# Regulator consultations: Reading expertise watch\n\nUpdated {stamp()}. "
        f"{len(open_items)} open consultations, {len(open_matches)} match a Reading theme.\n\n"
        + render(new_matches, "New this week", cfg, line) + "\n"
        + render(open_matches, "All open matches", cfg, line))
    by = {}
    for c in open_items:
        by[c["regulator"]] = by.get(c["regulator"], 0) + 1
    print(f"{len(new_ids)} newly found open, {len(open_items)} open {by}, "
          f"{len(open_matches)} open matches", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
