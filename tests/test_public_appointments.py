"""Offline test for the public appointments module: mocks the site with HTML shaped like the real pages (Dec 2026)."""
import json, os, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from modules.public_appointments import scrape  # noqa: E402


def item(rid, title, dept, sectors, skills):
    rows = "".join(
        f'<div class="govuk-summary-list__row"><dt class="govuk-summary-list__key">{k}</dt>'
        f'<dd class="govuk-summary-list__value">{v}</dd></div>'
        for k, v in [("Sponsor department", dept), ("Location", "Various"),
                     ("Sectors", sectors), ("Skills", skills), ("Number of vacancies", "1")])
    return (f'<li class="app-search__results-list-item"><h3 class="govuk-heading-m">'
            f'<a class="govuk-link" href="/roles/{rid}?null=">{title}</a></h3>'
            f'<dl class="govuk-summary-list">{rows}</dl></li>')


LISTING = ('<main><ul class="app-search__results-list">'
           + item(9586, "Chair of the Reserve Forces and Cadets Association (RFCA) Board",
                  "Ministry of Defence", "Defence", "Audit and Risk, Business, Education")
           + item(9901, "Non-Executive Director, Met Office",
                  "Department for Science, Innovation and Technology", "Science and Technology",
                  "Technology / Digital, Regulation")
           + item(9902, "Member, Scientific Advisory Committee on Nutrition",
                  "Department of Health and Social Care", "Health", "Science")
           + "</ul></main>")


def detail(title, about, spec):
    return f"""<main><h1>{title}</h1>
    <h2 id="summary">Summary</h2><dl class="govuk-summary-list">
      <div class="govuk-summary-list__row"><dt>Remuneration</dt><dd>£550 per day</dd></div>
      <div class="govuk-summary-list__row"><dt>Time commitment</dt><dd>20 day(s) per annum</dd></div></dl>
    <h2>Timeline for this appointment</h2><ol class="app-timeline">
      <li class="app-timeline__item"><h3 class="app-timeline__title">Opening date</h3>
        <p><span class="app-timeline__date">15 December 2026</span></p></li>
      <li class="app-timeline__item"><h3 class="app-timeline__title">Application deadline</h3>
        <p><span class="app-timeline__date">10am on 21 January 2027</span></p></li></ol>
    <h2 id="about-the-appointment">About</h2><div><h3>Appointment description</h3><p>{about}</p></div>
    <h2 id="person-specification">Person spec</h2><p>{spec}</p>
    <h2 id="contact-details">Contact</h2><p>Ignore me: weather climate meteorology</p></main>"""


DETAILS = {
    "9586": detail("RFCA Chair", "Oversee cadet estates and governance.", "Board experience."),
    "9901": detail("NED, Met Office",
                   "The Met Office is the UK's national weather service, delivering climate science.",
                   "Experience of science organisations or climate risk."),
    "9902": detail("SACN member", "Advises on nutrition and diet.", "Expertise in nutrition science."),
}

calls = []


def fake_get(url, **params):
    calls.append((url, params))
    from bs4 import BeautifulSoup
    if url.endswith("/roles"):
        return BeautifulSoup(LISTING if params.get("page") == 1 else "<main></main>", "html.parser")
    return BeautifulSoup(DETAILS[url.rsplit("/", 1)[1]], "html.parser")


def main():
    tmp = Path(tempfile.mkdtemp())
    scrape.OUT, scrape.STATE, scrape.get = tmp, tmp / "roles.json", fake_get
    os.environ.pop("GITHUB_OUTPUT", None)

    scrape.main()
    state = json.loads(scrape.STATE.read_text())["roles"]
    met, sacn, rfca = state["9901"], state["9902"], state["9586"]
    assert met["deadline"] == "10am on 21 January 2027", met["deadline"]
    assert met["remuneration"] == "£550 per day"
    assert met["deadline_iso"] == "2027-01-21"
    assert "Ignore me" not in met["about"] + met["person_spec"], "section leaked past next h2"
    assert met["matches"][0]["theme"].startswith("Weather"), met["matches"]
    assert any(m["theme"].startswith("Agriculture") for m in sacn["matches"]), sacn["matches"]
    assert not rfca["matches"], f"RFCA should not match: {rfca['matches']}"

    n_detail_first = sum(1 for u, _ in calls if not u.endswith("/roles"))
    calls.clear()
    scrape.main()  # second run: nothing new, no detail fetches
    assert sum(1 for u, _ in calls if not u.endswith("/roles")) == 0
    assert n_detail_first == 3
    print((tmp / "digest.md").read_text())
    print("ALL OK")


if __name__ == "__main__":
    main()
