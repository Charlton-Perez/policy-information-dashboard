#!/usr/bin/env python3
"""
Open UK government consultations, for the University of Reading.

Uses the GOV.UK Search API to list every consultation that is open now
(document type open_consultation), then the GOV.UK Content API once per new
consultation for its full text and response link. Scores each against
modules/expertise.yml and writes:

  data/gov_consultations/consultations.json - every open consultation seen (state; the site reads this)
  data/gov_consultations/digest.md          - new matches + all open matches, by theme
  data/gov_consultations/new_matches.md     - new matches only, for the weekly issue (absent if none)

Run from the repo root:  python -m modules.gov_consultations.fetch

Covers consultations published on GOV.UK: UK government departments and their agencies.
Devolved governments and some regulators run their own consultation sites.
"""
from __future__ import annotations

import json
import os
import sys

import requests

from modules.common import (DATA, clean, drop_old_closed, get_json, html_to_text,
                            load_expertise, now_iso, render, score, session, stamp,
                            today, write_new_matches)

GOVUK = "https://www.gov.uk"
SEARCH = GOVUK + "/api/search.json"
CONTENT = GOVUK + "/api/content"
OUT = DATA / "gov_consultations"
STATE = OUT / "consultations.json"
DELAY = float(os.environ.get("SCRAPE_DELAY", "1"))
PAGE = 100
FIELDS = "title,link,description,organisations,start_date,end_date,public_timestamp"

S = session()


# ---------------------------------------------------------------- fetch
def fetch_open() -> list[dict]:
    items, start = [], 0
    while True:
        page = get_json(S, SEARCH, DELAY, filter_content_store_document_type="open_consultation",
                        fields=FIELDS, count=PAGE, start=start, order="-public_timestamp")
        batch = page.get("results", [])
        items += batch
        start += PAGE
        if not batch or start >= page.get("total", 0):
            return [parse_result(r) for r in items]


def parse_result(r: dict) -> dict:
    orgs = r.get("organisations") or []
    return {
        "id": r["link"],
        "title": clean(r.get("title")),
        "url": GOVUK + r["link"],
        "summary": clean(r.get("description")),
        "organisations": [clean(o.get("title")) for o in orgs if o.get("title")],
        "acronyms": [o["acronym"] for o in orgs if o.get("acronym")],
        "opened": (r.get("start_date") or r.get("public_timestamp") or "")[:10] or None,
        "deadline_iso": (r.get("end_date") or "")[:10] or None,
        "deadline_time": (r.get("end_date") or "")[11:16] or None,
    }


def fetch_detail(c: dict) -> None:
    """Body text and where to respond: one request, once per new consultation."""
    d = get_json(S, CONTENT + c["id"], DELAY)
    det = d.get("details") or {}
    c["body"] = html_to_text(det.get("body"))
    c["respond_url"] = det.get("held_on_another_website_url")
    if det.get("closing_date"):  # the content item is the authority on dates
        c["deadline_iso"] = det["closing_date"][:10]
        c["deadline_time"] = det["closing_date"][11:16]


def score_consultation(c: dict, cfg: dict) -> list[dict]:
    orgs = " ".join((c.get("organisations") or []) + (c.get("acronyms") or []))
    headline = f"{c.get('title') or ''} {orgs}"
    body = f"{c.get('summary') or ''} {c.get('body') or ''}"
    return score(headline, body, f"{headline} {body}", cfg)


# ---------------------------------------------------------------- output
def consultation_line(c: dict, hit: dict) -> str:
    bits = [f"**[{c['title']}]({c['url']})**"]
    if c.get("organisations"):
        bits.append(" · ".join(c["organisations"]))
    if c.get("deadline_iso"):
        bits.append(f"Closes: {c['deadline_iso']}")
    bits.append(f"_Matched: {', '.join(hit['matched'])} (score {hit['score']})_")
    return "- " + "  \n  ".join(bits)


def main() -> int:
    cfg = load_expertise()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"consultations": {}}
    known = state["consultations"]

    listing = fetch_open()
    print(f"{len(listing)} consultations open", file=sys.stderr)

    new_ids = []
    for c in listing:
        if c["id"] in known:
            # keep the content item's dates, refresh the rest
            known[c["id"]].update({k: v for k, v in c.items()
                                   if v and k not in ("deadline_iso", "deadline_time")})
            continue
        try:
            fetch_detail(c)
        except requests.RequestException as e:
            print(f"detail {c['id']} failed: {e}", file=sys.stderr)
        c["first_seen"] = today()
        known[c["id"]] = c
        new_ids.append(c["id"])

    open_ids = {c["id"] for c in listing}
    for cid, c in known.items():
        c["open"] = cid in open_ids and not (c.get("deadline_iso") and c["deadline_iso"] < today())
        c["matches"] = score_consultation(c, cfg)
    drop_old_closed(known)

    state["updated"] = now_iso()
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    new_matches = [known[i] for i in new_ids if known[i]["matches"]]
    open_matches = [c for c in known.values() if c["open"] and c["matches"]]
    write_new_matches(OUT, new_matches and render(
        new_matches, "Government consultations", cfg, consultation_line))
    (OUT / "digest.md").write_text(
        f"# Government consultations: Reading expertise watch\n\nUpdated {stamp()}. "
        f"{len(listing)} open consultations, {len(open_matches)} match a Reading theme.\n\n"
        + render(new_matches, "New this week", cfg, consultation_line) + "\n"
        + render(open_matches, "All open matches", cfg, consultation_line))
    print(f"{len(new_ids)} new, {len(new_matches)} new matches, "
          f"{len(open_matches)} open matches", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
