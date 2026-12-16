"""Offline test for the select committees module: mocks the Committees API (shapes as of Dec 2026)."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modules.select_committees import fetch  # noqa: E402


def item(i, title, end):
    return {"id": i, "title": title, "type": {"name": "Inquiry"}, "openDate": "2026-09-30T00:00:00",
            "openSubmissionPeriods": [{"endDate": end, "submissionType": "WrittenEvidence",
                                       "statusMessage": "<p>Deadline <strong>10 Jan 2027</strong>.</p>"}]}


LIST = [item(1, "AI adoption, safety and governance", "2027-01-10T23:00:00"),
        item(2, "Land use and nature", "2027-01-15T23:59:00"),
        item(3, "Electronic voting", "2027-01-29T17:00:00"),
        item(4, "Closed but still listed", "2020-01-01T00:00:00")]
SCOPE = {1: "<p>How should the UK govern <b>artificial intelligence</b>?</p>",
         2: "<p>Habitat restoration, farming and land use under ELMs.</p>",
         3: "<p>Should MPs vote electronically?</p>", 4: ""}
COMMITTEE = {1: "Business, Innovation, Science and Trade Committee",
             2: "Environment, Food and Rural Affairs Committee", 3: "Procedure Committee", 4: "X"}
calls = []


def fake_get(path, **params):
    calls.append(path)
    if path == "/CommitteeBusiness":
        skip, take = params["Skip"], params["Take"]
        return {"items": LIST[skip:skip + take], "totalResults": len(LIST)}
    if path.startswith("/CommitteeBusiness/"):
        return {"scope": SCOPE[int(path.rsplit("/", 1)[1])]}
    if path == "/Committees":
        cid = int(params["CommitteeBusinessId"])
        return {"items": [{"name": COMMITTEE[cid], "house": "Commons"}]}
    raise AssertionError(path)


def main():
    tmp = Path(tempfile.mkdtemp())
    fetch.OUT, fetch.STATE, fetch.get, fetch.PAGE = tmp, tmp / "calls.json", fake_get, 3  # 3 → tests paging
    os.environ.pop("GITHUB_OUTPUT", None)

    fetch.main()
    state = json.loads(fetch.STATE.read_text())["calls"]
    ai, land, vote, old = state["1"], state["2"], state["3"], state["4"]
    assert ai["deadline_iso"] == "2027-01-10" and ai["url"].endswith("/work/1/")
    assert ai["committees"] == [COMMITTEE[1]] and "artificial intelligence" in ai["scope"]
    assert ai["matches"][0]["theme"].startswith("Research"), ai["matches"]
    assert {m["theme"][:11] for m in land["matches"]} >= {"Environment", "Agriculture"}, land["matches"]
    assert not vote["matches"], vote["matches"]
    assert not old["open"], "past deadline should be closed"
    assert (tmp / "new_matches.md").exists()

    n_lists = calls.count("/CommitteeBusiness")
    assert n_lists == 2, f"expected 2 list pages, got {n_lists}"
    calls.clear()
    fetch.main()  # second run: nothing new, no detail requests, no new_matches file
    assert calls == ["/CommitteeBusiness"] * 2, calls
    assert not (tmp / "new_matches.md").exists()
    print((tmp / "digest.md").read_text())
    print("ALL OK")


if __name__ == "__main__":
    main()
