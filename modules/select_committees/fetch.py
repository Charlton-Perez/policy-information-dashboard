#!/usr/bin/env python3
"""
Select committee calls for evidence, for the University of Reading.

Uses the UK Parliament Committees API (https://committees-api.parliament.uk), which
covers Commons, Lords and joint committees. It lists committee business (mostly
inquiries) currently accepting written evidence, fetches each new item's scope and
committee once, scores it against modules/expertise.yml, and writes:

  data/select_committees/calls.json       - every open call seen (state; the site reads this)
  data/select_committees/digest.md        - new matches + all open matches, by theme
  data/select_committees/new_matches.md   - new matches only, for the weekly issue (absent if none)

Run from the repo root:  python -m modules.select_committees.fetch

The committees website itself blocks scripted requests, so this uses only the API.
"""
from __future__ import annotations

import json
import os
import sys

import requests

from modules.common import (DATA, clean, drop_old_closed, get_json, html_to_text,
                            load_expertise, now_iso, render, score, session, stamp,
                            today,
                            write_new_matches)

API = "https://committees-api.parliament.uk/api"
SITE = "https://committees.parliament.uk"
OUT = DATA / "select_committees"
STATE = OUT / "calls.json"
DELAY = float(os.environ.get("SCRAPE_DELAY", "1"))
PAGE = 50

S = session()


def get(path: str, **params) -> dict | list:
    return get_json(S, API + path, DELAY, **params)


# ---------------------------------------------------------------- fetch
def fetch_open() -> list[dict]:
    """Committee business accepting evidence now, one dict per item, from the list endpoint."""
    items, skip = [], 0
    while True:
        page = get("/CommitteeBusiness", CurrentlyAcceptingEvidence="true",
                   ShowOnWebsiteOnly="true", Take=PAGE, Skip=skip)
        batch = page.get("items", [])
        items += batch
        skip += PAGE
        if not batch or skip >= page.get("totalResults", 0):
            return [parse_item(i) for i in items]


def parse_item(i: dict) -> dict:
    periods = [p for p in i.get("openSubmissionPeriods") or []
               if p.get("submissionType") == "WrittenEvidence"] or i.get("openSubmissionPeriods") or []
    ends = sorted(p["endDate"] for p in periods if p.get("endDate"))
    return {
        "id": str(i["id"]),
        "title": clean(i.get("title")),
        "type": (i.get("type") or {}).get("name"),
        "url": f"{SITE}/work/{i['id']}/",
        "opened": (i.get("openDate") or "")[:10] or None,
        "deadline_iso": ends[0][:10] if ends else None,
        "deadline_time": ends[0][11:16] if ends else None,
        "deadline_note": html_to_text(periods[0].get("statusMessage"), 400) if periods else "",
    }


def fetch_detail(item: dict) -> None:
    """Scope text and committee(s): two requests, once per new item."""
    d = get(f"/CommitteeBusiness/{item['id']}")
    item["scope"] = html_to_text(d.get("scope"))
    cm = get("/Committees", CommitteeBusinessId=item["id"])
    cm = cm.get("items", []) if isinstance(cm, dict) else cm
    item["committees"] = [clean(c.get("name")) for c in cm if c.get("name")]
    item["house"] = (cm[0].get("house") if cm else None)


def score_call(c: dict, cfg: dict) -> list[dict]:
    headline = " ".join([c.get("title") or ""] + (c.get("committees") or []))
    body = c.get("scope") or ""
    return score(headline, body, headline + " " + body, cfg)


# ---------------------------------------------------------------- output
def call_line(c: dict, hit: dict) -> str:
    bits = [f"**[{c['title']}]({c['url']})**"]
    meta = " · ".join(x for x in [", ".join(c.get("committees") or []), c.get("house")] if x)
    if meta:
        bits.append(meta)
    if c.get("deadline_iso"):
        bits.append(f"Written evidence deadline: {c['deadline_iso']}")
    bits.append(f"_Matched: {', '.join(hit['matched'])} (score {hit['score']})_")
    return "- " + "  \n  ".join(bits)


def main() -> int:
    cfg = load_expertise()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"calls": {}}
    known = state["calls"]

    listing = fetch_open()
    print(f"{len(listing)} calls for evidence open", file=sys.stderr)

    new_ids = []
    for c in listing:
        if c["id"] in known:
            known[c["id"]].update({k: v for k, v in c.items() if v})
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
        c["matches"] = score_call(c, cfg)
    drop_old_closed(known)

    state["updated"] = now_iso()
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    new_matches = [known[i] for i in new_ids if known[i]["matches"]]
    open_matches = [c for c in known.values() if c["open"] and c["matches"]]
    write_new_matches(OUT, new_matches and render(
        new_matches, "Select committee calls for evidence", cfg, call_line))
    (OUT / "digest.md").write_text(
        f"# Select committee calls for evidence: Reading expertise watch\n\nUpdated {stamp()}. "
        f"{len(listing)} open calls, {len(open_matches)} match a Reading theme.\n\n"
        + render(new_matches, "New this week", cfg, call_line) + "\n"
        + render(open_matches, "All open matches", cfg, call_line))
    print(f"{len(new_ids)} new, {len(new_matches)} new matches, "
          f"{len(open_matches)} open matches", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
