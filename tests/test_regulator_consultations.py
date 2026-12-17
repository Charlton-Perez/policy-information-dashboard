"""Offline test for the regulator consultations module: mock sitemaps and pages shaped like
Ofgem, Ofcom, FCA and Bank of England pages (Dec 2026)."""
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modules.regulator_consultations import fetch  # noqa: E402
from modules.regulator_consultations.fetch import Source  # noqa: E402

TODAY = date.today()
SOON = (TODAY + timedelta(days=40)).strftime("%d %B %Y").lstrip("0")
PAST = (TODAY - timedelta(days=5)).strftime("%d/%m/%Y")
RECENT = (TODAY - timedelta(days=3)).isoformat()
OLD = (TODAY - timedelta(days=400)).isoformat()
NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'


def urlset(*pairs):
    return (f"<urlset {NS} xmlns:xhtml='http://www.w3.org/1999/xhtml'>" + "".join(
        f"<url><loc>{u}</loc><xhtml:link rel='alternate' href='{u}'/><lastmod>{m}</lastmod></url>"
        for u, m in pairs) + "</urlset>")


A = "https://a.example"
PAGES = {
    f"{A}/sitemap.xml": f"<sitemapindex {NS}><sitemap><loc>{A}/en/s1.xml</loc></sitemap>"
                        f"<sitemap><loc>{A}/cy/s1.xml</loc></sitemap></sitemapindex>",
    f"{A}/en/s1.xml": urlset((f"{A}/consultation/flood-resilience", RECENT),
                             (f"{A}/consultation/old-thing", OLD),
                             (f"{A}/consultation/fca-closed", RECENT),
                             (f"{A}/consultation/pra-cp", RECENT),
                             (f"{A}/consultation/tariffs", RECENT),
                             (f"{A}/about", RECENT)),
    # Ofgem-style: labelled closing date and status
    f"{A}/consultation/flood-resilience":
        f"<html><head><meta name='description' content='Climate adaptation and flood risk for networks.'></head>"
        f"<body><header>Closing date: 1 January 2000</header><main><h1>Network climate resilience</h1>"
        f"<dl><dt>Closing date:</dt><dd>{SOON}</dd><dt>Status:</dt><dd>Open</dd></dl>"
        f"<p>Weather and climate change risks to the energy network.</p></main></body></html>",
    # FCA-style: closed with a dd/mm/yyyy date
    f"{A}/consultation/fca-closed":
        f"<main><h1>CP26/35: Fund terms</h1><div>Consultation closed</div><div>{PAST}</div>"
        f"<p>This consultation has now closed.</p></main>",
    # PRA-style: date only in the text
    f"{A}/consultation/pra-cp":
        f"<main><h1>CP18/26 – Depositor protection</h1><p>The PRA invites responses to the proposals "
        f"set out in this consultation by Monday {SOON}.</p><p>Banking and financial services.</p></main>",
    # Ofcom-style, no Reading theme
    f"{A}/consultation/tariffs":
        f"<main><h1>Consultation: Radio key commitments</h1><p>Consultation closes: {SOON}</p>"
        f"<p>Status: Open</p></main>",
}
calls = []


class Resp:
    def __init__(self, text):
        self.text, self.content = text, text.encode()


def fake_get(url):
    calls.append(url)
    return Resp(PAGES[url])


def main():
    tmp = Path(tempfile.mkdtemp())
    fetch.OUT, fetch.STATE, fetch.get = tmp, tmp / "c.json", fake_get
    fetch.SOURCES = [Source("t", "Test Regulator", [f"{A}/sitemap.xml"],
                            rf"^{A}/consultation/[^/]+$", sitemap_filter=r"/en/")]

    fetch.main([])
    st = json.loads(fetch.STATE.read_text())["consultations"]
    assert f"{A}/cy/s1.xml" not in calls, "Welsh sitemap should be skipped"
    assert f"{A}/consultation/old-thing" not in st, "outside the lastmod window"
    flood = st[f"{A}/consultation/flood-resilience"]
    assert flood["open"] and flood["status"] == "Open", flood
    assert flood["deadline_iso"] == (TODAY + timedelta(days=40)).isoformat(), "header date leaked"
    assert flood["matches"][0]["theme"].startswith("Weather"), flood["matches"]
    fca = st[f"{A}/consultation/fca-closed"]
    assert not fca["open"] and fca["deadline_iso"] == (TODAY - timedelta(days=5)).isoformat(), fca
    pra = st[f"{A}/consultation/pra-cp"]
    assert pra["open"] and pra["deadline_iso"] == flood["deadline_iso"], pra
    assert not st[f"{A}/consultation/tariffs"]["matches"]
    assert (tmp / "new_matches.md").exists()

    calls.clear()
    fetch.main([])  # second run: sitemaps only, no page fetches
    assert all("/consultation/" not in u for u in calls), calls
    assert not (tmp / "new_matches.md").exists()
    print((tmp / "digest.md").read_text())
    print("ALL OK")


if __name__ == "__main__":
    main()
