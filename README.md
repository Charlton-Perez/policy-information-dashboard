# Policy Information Dashboard

A weekly dashboard of policy-relevant information for the University of Reading.
It's built from modules, one tab each, all matched against the same Reading expertise themes
so relevant items are easy to find and pass on:

- **Public appointments**: open roles on
  [Apply for a public appointment](https://apply-for-public-appointment.service.gov.uk/roles).
- **Select committee inquiries**: Commons, Lords and joint committee inquiries accepting written
  evidence, from the [UK Parliament Committees API](https://committees-api.parliament.uk).
- **Government consultations**: open consultations on GOV.UK, from the GOV.UK Search and Content APIs.
- **Regulator consultations**: Ofgem, Ofcom, the FCA and the Bank of England (including the PRA),
  which consult on their own websites. Found through their sitemaps. (Ofwat blocks automated requests.)

Each Monday a GitHub Action:

1. runs each module, which fetches what's open and scores it against `modules/expertise.yml`
2. commits the refreshed data and each module's `data/<module>/digest.md`
3. rebuilds the dashboard page and publishes it on GitHub Pages

## Run locally

```bash
pip install -r requirements.txt
python -m modules.public_appointments.scrape
python -m modules.select_committees.fetch
python -m modules.gov_consultations.fetch
python -m modules.regulator_consultations.fetch    # ~15 min on a first run, a few minutes after
python site/build.py
python -m http.server -d public 8000    # then open http://localhost:8000
```

## Set up on GitHub

1. Create the repo and push (`gh repo create policy-information-dashboard --source . --push`).
2. Settings → Actions → General → Workflow permissions: **Read and write**.
3. Settings → Pages → Source: **GitHub Actions** (on GitHub Free the repo must be public).
4. Actions → *Update policy information dashboard* → **Run workflow**.

## Tune the matching

Edit `modules/expertise.yml`. You can change keywords, named organisations and committees,
and thresholds. Every run re-scores everything, on every tab.

## Export a list

Each tab has an **Export PDF** button. Filter the tab (theme, search), then press it and choose
"Save as PDF" in the print dialog. The PDF lists what's shown, with working links and each
item's full web address.

Matching is keyword-based. A match is a prompt to look at a role, not an assessment of fit.
