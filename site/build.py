#!/usr/bin/env python3
"""
Build the Policy Information Dashboard into public/index.html.

Each module writes its data under data/<module>/. This script gathers what each
panel needs into one JSON object, inlines it into site/template.html, and
writes public/index.html: a single static page with no external requests.

To add a panel: write a loader below, add it to PANELS, and add a matching
<section data-panel="..."> plus a render function in template.html.

Run from the repo root:  python site/build.py
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"
OUT = REPO / "public"


def load_public_appointments() -> dict:
    path = DATA / "public_appointments" / "roles.json"
    if not path.exists():
        return {"updated": None, "roles": []}
    state = json.loads(path.read_text())
    keep = ("id", "title", "url", "organisation", "sponsor_department", "location",
            "sectors", "skills", "remuneration", "time_commitment", "deadline",
            "deadline_iso", "opening_date", "first_seen", "matches")
    roles = [{k: r.get(k) for k in keep} for r in state["roles"].values() if r.get("open")]
    for r in roles:  # contacts live in the theme list, not per role
        r["matches"] = [{k: m[k] for k in ("theme", "score", "matched")} for m in r["matches"] or []]
    roles.sort(key=lambda r: r.get("deadline_iso") or "9999")
    from modules.public_appointments.scrape import load_expertise  # noqa: E402
    themes = [{"name": t["name"], "contacts": t.get("contacts", [])}
              for t in load_expertise()["themes"]]
    return {"updated": state.get("updated"), "roles": roles, "themes": themes}


# id -> (title, loader). Order here is the order of the tabs.
PANELS = {
    "public_appointments": ("Public appointments", load_public_appointments),
}


def main() -> None:
    import sys
    sys.path.insert(0, str(REPO))
    payload = {
        "built": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "panels": [{"id": pid, "title": title} for pid, (title, _) in PANELS.items()],
        "data": {pid: loader() for pid, (_, loader) in PANELS.items()},
    }
    html = (REPO / "site" / "template.html").read_text()
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    OUT.mkdir(exist_ok=True)
    (OUT / "index.html").write_text(html.replace("/*__DATA__*/null", blob))
    n = len(payload["data"]["public_appointments"]["roles"])
    print(f"wrote {OUT / 'index.html'} ({n} open public appointments)")


if __name__ == "__main__":
    main()
