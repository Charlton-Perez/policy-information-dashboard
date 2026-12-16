"""Offline test for the government consultations module: mocks the GOV.UK Search and Content APIs."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modules.gov_consultations import fetch  # noqa: E402


def result(slug, title, desc, org, acr, end):
    return {"title": title, "link": f"/government/consultations/{slug}", "description": desc,
            "organisations": [{"title": org, "acronym": acr}],
            "start_date": "2026-12-01T10:00:00.000+00:00", "end_date": end}


RESULTS = [
    result("flood", "National Flood and Coastal Erosion Risk Management Strategy",
           "Views on the strategy.", "Environment Agency", None, "2027-01-12T23:59:00.000+00:00"),
    result("gcse", "Changes to GCSEs from 2029", "Proposed changes.", "Ofqual", "Ofqual",
           "2027-02-08T23:59:00.000+00:00"),
    result("taxi", "National Standards for taxi licensing", "Taxi rules.", "Department for Transport",
           "DfT", "2027-03-08T23:59:00.000+00:00"),
]
BODY = {"flood": "<p>Flood risk and <em>climate change</em> adaptation.</p>",
        "gcse": "<p>Assessment and curriculum.</p>", "taxi": "<p>Licensing of drivers.</p>"}
calls = []


def fake_get_json(_session, url, _delay, **params):
    calls.append(url)
    if url == fetch.SEARCH:
        start, count = params["start"], params["count"]
        return {"results": RESULTS[start:start + count], "total": len(RESULTS)}
    slug = url.rsplit("/", 1)[1]
    det = {"body": BODY[slug]}
    if slug == "gcse":
        det |= {"closing_date": "2027-02-09T23:59:00.000+00:00",
                "held_on_another_website_url": "https://example.org/respond"}
    return {"details": det}


def main():
    tmp = Path(tempfile.mkdtemp())
    fetch.OUT, fetch.STATE, fetch.get_json, fetch.PAGE = tmp, tmp / "c.json", fake_get_json, 2
    os.environ.pop("GITHUB_OUTPUT", None)

    fetch.main()
    state = json.loads(fetch.STATE.read_text())["consultations"]
    flood = state["/government/consultations/flood"]
    gcse = state["/government/consultations/gcse"]
    taxi = state["/government/consultations/taxi"]
    assert flood["url"] == "https://www.gov.uk/government/consultations/flood"
    assert flood["matches"][0]["theme"].startswith("Weather"), flood["matches"]
    assert gcse["matches"][0]["theme"].startswith("Education"), gcse["matches"]
    assert gcse["deadline_iso"] == "2027-02-09", "content API date should win"
    assert gcse["respond_url"] == "https://example.org/respond"
    assert not taxi["matches"], taxi["matches"]
    assert sum(u == fetch.SEARCH for u in calls) == 2, "expected 2 search pages"

    calls.clear()
    fetch.main()  # second run: no content requests, dates from the content API kept
    assert all(u == fetch.SEARCH for u in calls), calls
    assert json.loads(fetch.STATE.read_text())["consultations"][
        "/government/consultations/gcse"]["deadline_iso"] == "2027-02-09"
    print((tmp / "digest.md").read_text())
    print("ALL OK")


if __name__ == "__main__":
    main()
