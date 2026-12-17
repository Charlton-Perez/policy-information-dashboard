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
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from modules.common import load_expertise  # noqa: E402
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
    return {"updated": state.get("updated"), "roles": roles}


def _open_items(path: Path, key: str, keep: tuple[str, ...]) -> dict:
    """Open items from a module state file, trimmed to what the page shows, soonest deadline first."""
    if not path.exists():
        return {"updated": None, "items": []}
    state = json.loads(path.read_text())
    items = [{k: it.get(k) for k in keep} | {"matches": [
                {k: m[k] for k in ("theme", "score", "matched")} for m in it.get("matches") or []]}
             for it in state[key].values() if it.get("open")]
    items.sort(key=lambda it: it.get("deadline_iso") or "9999")
    return {"updated": state.get("updated"), "items": items}


def short(text: str | None, n: int = 260) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def load_select_committees() -> dict:
    d = _open_items(DATA / "select_committees" / "calls.json", "calls",
                    ("id", "title", "url", "type", "committees", "house", "opened",
                     "deadline_iso", "deadline_time", "first_seen", "scope"))
    for it in d["items"]:
        it["summary"] = short(it.pop("scope"))
        it["meta"] = " · ".join(x for x in [", ".join(it.pop("committees") or []), it.pop("house")] if x)
    return d


def load_gov_consultations() -> dict:
    d = _open_items(DATA / "gov_consultations" / "consultations.json", "consultations",
                    ("id", "title", "url", "summary", "organisations", "opened",
                     "deadline_iso", "deadline_time", "first_seen", "respond_url"))
    for it in d["items"]:
        it["summary"] = short(it["summary"])
        it["meta"] = " · ".join(it.pop("organisations") or [])
    return d


def load_regulator_consultations() -> dict:
    d = _open_items(DATA / "regulator_consultations" / "consultations.json", "consultations",
                    ("id", "title", "url", "summary", "regulator", "deadline_iso", "first_seen"))
    for it in d["items"]:
        it["summary"] = short(it["summary"])
        it["meta"] = it.pop("regulator")
    # last run's status per regulator, so the page can say which couldn't be reached
    path = DATA / "regulator_consultations" / "consultations.json"
    sources = json.loads(path.read_text()).get("sources", {}) if path.exists() else {}
    names = {"ofgem": "Ofgem", "ofcom": "Ofcom", "fca": "Financial Conduct Authority",
             "boe": "Bank of England"}
    d["sources"] = [{"name": s.get("name") or names.get(k, k), "ok": s.get("ok", False),
                     "error": s.get("error"), "last_ok": s.get("last_ok")}
                    for k, s in sources.items()]
    return d


# id -> (title, loader). Order here is the order of the tabs.
PANELS = {
    "public_appointments": ("Public appointments", load_public_appointments),
    "select_committees": ("Select committee inquiries", load_select_committees),
    "gov_consultations": ("Government consultations", load_gov_consultations),
    "regulator_consultations": ("Regulator consultations", load_regulator_consultations),
}


def main() -> None:
    payload = {
        "built": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "panels": [{"id": pid, "title": title} for pid, (title, _) in PANELS.items()],
        "data": {pid: loader() for pid, (_, loader) in PANELS.items()},
        "themes": [{"name": t["name"], "contacts": t.get("contacts", [])}
                   for t in load_expertise()["themes"]],
    }
    html = (REPO / "site" / "template.html").read_text()
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    OUT.mkdir(exist_ok=True)
    (OUT / "index.html").write_text(html.replace("/*__DATA__*/null", blob))
    d = payload["data"]
    print(f"wrote {OUT / 'index.html'}: {len(d['public_appointments']['roles'])} public appointments, "
          f"{len(d['select_committees']['items'])} calls for evidence, "
          f"{len(d['gov_consultations']['items'])} government and "
          f"{len(d['regulator_consultations']['items'])} regulator consultations open")


if __name__ == "__main__":
    main()
