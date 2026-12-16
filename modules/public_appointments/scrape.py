#!/usr/bin/env python3
"""
Public appointments watch for the University of Reading.

Scrapes open vacancies from https://apply-for-public-appointment.service.gov.uk/roles,
scores each against the expertise themes in modules/expertise.yml, and writes:

  data/public_appointments/roles.json   - every open role seen, parsed fields + matches (state; the site reads this)
  data/public_appointments/digest.md    - new matches + all open matches, grouped by theme
  data/public_appointments/new_matches.md - new matches only, for the weekly issue (git-ignored; absent if none)

Run from the repo root:  python -m modules.public_appointments.scrape

Plain keyword matching, no AI. Polite: one request every few seconds,
identifies itself, and only fetches detail pages for roles it hasn't seen.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup, NavigableString

from modules.common import (UA, drop_old_closed, load_expertise, render, score,
                            write_new_matches)
from modules.common import stamp as common_stamp

BASE = "https://apply-for-public-appointment.service.gov.uk"
LIST_URL = BASE + "/roles"
MODULE = Path(__file__).parent
REPO = MODULE.parent.parent
OUT = REPO / "data" / "public_appointments"
STATE = OUT / "roles.json"
DELAY = float(os.environ.get("SCRAPE_DELAY", "3"))  # seconds between requests
MAX_PAGES = 30


session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en-GB"})


def get(url: str, **params) -> BeautifulSoup:
    time.sleep(DELAY)
    r = session.get(url, params=params or None, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def summary_rows(node) -> dict[str, str]:
    """Parse a GOV.UK summary list (dt/dd pairs) into a dict."""
    out = {}
    for row in node.select(".govuk-summary-list__row"):
        dt, dd = row.select_one("dt"), row.select_one("dd")
        if dt and dd:
            out[clean(dt.get_text())] = clean(dd.get_text(" "))
    return out


# ---------------------------------------------------------------- listing
def parse_listing(soup: BeautifulSoup) -> list[dict]:
    roles = []
    for li in soup.select("li.app-search__results-list-item"):
        a = li.select_one("h3 a[href*='/roles/']")
        if not a:
            continue
        m = re.search(r"/roles/(\d+)", a["href"])
        if not m:
            continue
        rid = m.group(1)
        roles.append(
            {
                "id": rid,
                "title": clean(a.get_text()),
                "url": f"{BASE}/roles/{rid}",
                **{k.lower().replace(" ", "_"): v for k, v in summary_rows(li).items()},
            }
        )
    return roles


def fetch_open_roles() -> list[dict]:
    roles, seen = [], set()
    for page in range(1, MAX_PAGES + 1):
        soup = get(LIST_URL, page=page, sort="openingAt:desc", status="open")
        batch = [r for r in parse_listing(soup) if r["id"] not in seen]
        if not batch:
            break
        roles += batch
        seen.update(r["id"] for r in batch)
    return roles


# ---------------------------------------------------------------- detail
def section_text(soup: BeautifulSoup, h2_id: str, limit: int = 8000) -> str:
    """All text after <h2 id=...> up to the next <h2>."""
    h2 = soup.find("h2", id=h2_id)
    if not h2:
        return ""
    parts = []
    for el in h2.next_elements:
        if getattr(el, "name", None) == "h2":
            break
        if isinstance(el, NavigableString):
            parts.append(str(el))
    return clean(" ".join(parts))[:limit]


def parse_detail(soup: BeautifulSoup) -> dict:
    main = soup.select_one("main") or soup
    h1 = main.select_one("h1")
    timeline = {}
    for item in main.select(".app-timeline__item"):
        t, d = item.select_one(".app-timeline__title"), item.select_one(".app-timeline__date")
        if t and d:
            timeline[clean(t.get_text())] = clean(d.get_text())
    fields = {k.lower().replace(" ", "_"): v for k, v in summary_rows(main).items()}
    return {
        "title": clean(h1.get_text()) if h1 else None,
        **fields,
        "opening_date": timeline.get("Opening date"),
        "deadline": timeline.get("Application deadline") or fields.get("application_deadline"),
        "about": section_text(soup, "about-the-appointment"),
        "person_spec": section_text(soup, "person-specification"),
    }


def deadline_iso(text: str | None) -> str | None:
    """'10am on 21 January 2027' -> '2027-01-21'."""
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text or "")
    if not m:
        return None
    try:
        return datetime.strptime(" ".join(m.groups()), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


# ---------------------------------------------------------------- matching
def score_role(role: dict, cfg: dict) -> list[dict]:
    """Themes a role matches, best first (see modules/common.py for the scoring)."""
    headline = " ".join(
        str(role.get(k) or "")
        for k in ("title", "organisation", "sponsor_department", "sectors", "skills")
    )
    body = " ".join(str(role.get(k) or "") for k in ("about", "person_spec"))
    org_text = " ".join(str(role.get(k) or "") for k in ("title", "organisation", "about"))
    return score(headline, body, org_text, cfg)


# ---------------------------------------------------------------- output
def role_line(r: dict, hit: dict) -> str:
    bits = [f"**[{r['title']}]({r['url']})**"]
    meta = [r.get("sponsor_department"), r.get("location")]
    meta = " · ".join(m for m in meta if m)
    if meta:
        bits.append(meta)
    if r.get("deadline"):
        bits.append(f"Deadline: {r['deadline']}")
    if r.get("remuneration"):
        bits.append(f"Pay: {r['remuneration']}")
    if r.get("time_commitment"):
        bits.append(f"Time: {r['time_commitment']}")
    bits.append(f"_Matched: {', '.join(hit['matched'])} (score {hit['score']})_")
    return "- " + "  \n  ".join(bits)


def main() -> int:
    cfg = load_expertise()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"roles": {}}
    known = state["roles"]

    listing = fetch_open_roles()
    print(f"{len(listing)} open roles listed", file=sys.stderr)

    new_ids = []
    for r in listing:
        if r["id"] not in known:
            try:
                for k, v in parse_detail(get(r["url"])).items():
                    if v and not r.get(k):  # keep listing values, add what the detail page has
                        r[k] = v
            except requests.RequestException as e:
                print(f"detail {r['id']} failed: {e}", file=sys.stderr)
            r["first_seen"] = datetime.now(timezone.utc).date().isoformat()
            known[r["id"]] = r
            new_ids.append(r["id"])
        else:
            known[r["id"]].update({k: v for k, v in r.items() if v})  # refresh listing fields

    open_ids = {r["id"] for r in listing}
    for rid, r in known.items():
        r["open"] = rid in open_ids
        r["deadline_iso"] = deadline_iso(r.get("deadline"))
        if r["open"] and r["deadline_iso"] and r["deadline_iso"] < datetime.now(timezone.utc).date().isoformat():
            r["open"] = False  # listed but past deadline
        r["matches"] = score_role(r, cfg)  # re-score every run, so editing expertise.yml takes effect

    drop_old_closed(known)

    state["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    new_matches = [known[i] for i in new_ids if known[i]["matches"]]
    open_matches = [r for r in known.values() if r["open"] and r["matches"]]
    stamp = common_stamp()

    write_new_matches(OUT, new_matches and (
        render(new_matches, "Public appointments", cfg, role_line)
        + f"\n{len(new_ids)} new roles this run, {len(new_matches)} matched. "
          "All open matches: data/public_appointments/digest.md.\n"))
    (OUT / "digest.md").write_text(
        f"# Public appointments: Reading expertise watch\n\nUpdated {stamp}. "
        f"{len(listing)} open roles, {len(open_matches)} match a Reading theme.\n\n"
        + render(new_matches, "New this week", cfg, role_line) + "\n"
        + render(open_matches, "All open matches", cfg, role_line)
    )
    # tell the workflow whether to open an issue
    if gh_out := os.environ.get("GITHUB_OUTPUT"):
        with open(gh_out, "a") as f:
            f.write(f"new_matches={len(new_matches)}\n")
    print(f"{len(new_ids)} new, {len(new_matches)} new matches, "
          f"{len(open_matches)} open matches", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
